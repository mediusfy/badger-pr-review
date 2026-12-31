import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = yaml.safe_load((ROOT / '.github/workflows/org-pr-review.yml').read_text())
SCRIPT = WORKFLOW['jobs']['cleanup']['steps'][0]['run'].split("<<'PYTHON'\n", 1)[1].rsplit('\nPYTHON', 1)[0]


class WorkflowTests(unittest.TestCase):
    def test_only_trusted_engine_is_executed_with_separate_tokens(self):
        jobs = WORKFLOW['jobs']
        self.assertIn('!github.event.pull_request.draft', jobs['create']['if'])
        self.assertIn('head.repo.full_name == github.repository', jobs['create']['if'])
        steps = jobs['review']['steps']
        checkouts = [s for s in steps if s.get('uses', '').startswith('actions/checkout@')]
        self.assertEqual(len(checkouts), 1)
        checkout = checkouts[0]['with']
        self.assertEqual(checkout['repository'], 'mediusfy/pr_pipeline')
        self.assertEqual(checkout['ref'], 'ce25ac0e6cc7b039ee535ad00f355e0d092258bd')
        self.assertIn(checkout['ref'][:7], (ROOT / 'README.md').read_text())
        self.assertEqual(jobs['create']['steps'][0]['with']['name'], jobs['cleanup']['steps'][0]['env']['REVIEW_RUNNER_NAME'])
        caller = yaml.safe_load((ROOT / '.github/workflows/review.yml').read_text())
        self.assertIn('pull_request', caller[True])
        self.assertFalse(checkout['persist-credentials'])
        tokens = [s['with'] for s in steps if s.get('uses', '').startswith('actions/create-github-app-token@')]
        self.assertEqual(len(tokens), 2)
        self.assertEqual(tokens[0]['repositories'], 'pr_pipeline')
        self.assertEqual(tokens[0]['permission-contents'], 'read')
        self.assertNotIn('permission-pull-requests', tokens[0])
        self.assertEqual(tokens[1]['repositories'], '${{ github.event.repository.name }}')
        self.assertEqual(tokens[1]['permission-pull-requests'], 'write')
        run = steps[-1]
        self.assertEqual(run['env']['PR_PIPELINE_DRY_RUN'], 'true')
        self.assertEqual(run['env']['PR_PIPELINE_CORRECTIVE_FIX_ENABLED'], 'false')
        self.assertIn('always()', jobs['cleanup']['if'])
        cleanup_env = jobs['cleanup']['steps'][0]['env']
        self.assertFalse(any(key.startswith(('RUNNER_', 'GITHUB_')) for key in cleanup_env))
        self.assertEqual(jobs['cleanup']['runs-on'], jobs['create']['runs-on'])
        self.assertEqual(jobs['create']['runs-on'], 'launcher')
        self.assertIn('github.event.repository.private &&', jobs['create']['if'])
        self.assertIn("needs.create.outputs.label != ''", jobs['review']['if'])
        self.assertIn("(vars.ORG_REVIEW_RUNNER_POOL || needs.create.outputs.label) || 'ubuntu-latest'", jobs['review']['runs-on'])
        # A shared pool replaces the per-run VM: create (and so cleanup) is skipped, review still runs.
        self.assertTrue(jobs['create']['if'].startswith("${{ vars.ORG_REVIEW_RUNNER_POOL == '' &&"))
        self.assertIn("vars.ORG_REVIEW_RUNNER_POOL != ''", jobs['review']['if'])
        self.assertIn('!cancelled()', jobs['review']['if'])
        for job in jobs.values():
            for step in job['steps']:
                if 'uses' in step:
                    self.assertRegex(step['uses'], r'@[0-9a-f]{40}$')
                self.assertNotIn('${{', step.get('run', ''))

    def test_token_ceilings_come_from_variables(self):
        env = WORKFLOW['jobs']['review']['steps'][-1]['env']
        for name in (
            'PR_PIPELINE_MAX_TOKENS_PER_RUN',
            'PR_PIPELINE_WARN_TOKENS_PER_RUN',
            'PR_PIPELINE_HARD_MAX_TOKENS_PER_RUN',
        ):
            with self.subTest(name=name):
                self.assertEqual(env[name], '${{ vars.%s }}' % name)

    def cleanup(self, mode):
        calls = []
        removed = False
        deregistered = False

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def answer(self, code, body):
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                calls.append(('GET', self.path))
                if self.path.startswith('/cloud/servers?'):
                    rows = [{'id': 42, 'name': 'pr-review-123-456-1'}]
                    if mode == 'absent':
                        rows = []
                    if mode == 'wrong-name':
                        rows[0]['name'] = 'another-server'
                    if mode in ('malformed-id', 'boolean-id'):
                        rows[0]['id'] = True if mode == 'boolean-id' else '42'
                    self.answer(200, {'servers': rows})
                elif self.path == '/cloud/servers/42':
                    self.answer(503 if mode == 'verify-fails' else 404, {})
                elif self.path.endswith('page=1') or (mode == 'page-limit' and '/runners?' in self.path):
                    rows = [{'id': i + 100, 'name': 'another-runner'} for i in range(100)]
                    if mode == 'page-limit':
                        rows[0] = {'id': 9, 'name': 'pr-review-123-456-1'}
                    self.answer(200, {'runners': rows})
                elif self.path.endswith('page=2'):
                    self.answer(200, {'runners': [] if deregistered else [{'id': 9, 'name': 'pr-review-123-456-1'}]})
                else:
                    self.answer(500, {})

            def do_DELETE(self):
                nonlocal removed, deregistered
                calls.append(('DELETE', self.path))
                if self.path == '/cloud/servers/42':
                    removed = True
                    self.answer(202, {})
                elif self.path.endswith('/runners/9'):
                    if mode == 'busy':
                        self.answer(422, {})
                        return
                    if mode != 'absent' and not removed:
                        self.answer(500, {})
                    else:
                        deregistered = True
                        self.answer(204, {})
                else:
                    self.answer(500, {})

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            env = dict(os.environ, RUNNER_NAME='GitHub-hosted-runner', REVIEW_HCLOUD_API_ROOT=base + '/cloud', REVIEW_GITHUB_API_ROOT=base + '/github',
                       HCLOUD_TOKEN='test-only-cloud', REVIEW_RUNNER_API_TOKEN='test-only-runner',
                       REVIEW_RUNNER_NAME='pr-review-123-456-1', REVIEW_REPOSITORY='acme/widgets', NO_PROXY='127.0.0.1')
            script = SCRIPT.replace(' + 720', ' + 0.1').replace('time.sleep(2)', 'time.sleep(0.01)') if mode == 'busy' else SCRIPT
            result = subprocess.run([sys.executable, '-c', script], env=env,
                                    capture_output=True, text=True, timeout=15, check=False)
        finally:
            server.shutdown()
            worker.join()
            server.server_close()
        return result, calls

    def test_removal_is_confirmed_before_paginated_deregistration(self):
        result, calls = self.cleanup('normal')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(calls.index(('GET', '/cloud/servers/42')),
                        calls.index(('DELETE', '/github/repos/acme/widgets/actions/runners/9')))
        self.assertIn(('GET', '/github/repos/acme/widgets/actions/runners?per_page=100&page=2'), calls)
        self.assertNotIn('test-only-', result.stdout + result.stderr)

    def test_absent_vm_still_removes_matching_registration(self):
        result, calls = self.cleanup('absent')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(('DELETE', '/github/repos/acme/widgets/actions/runners/9'), calls)

    def test_failed_vm_verification_preserves_registration(self):
        result, calls = self.cleanup('verify-fails')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any('/runners' in path for _, path in calls))

    def test_pagination_exhaustion_never_deregisters_partial_results(self):
        result, calls = self.cleanup('page-limit')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('runner pagination limit exceeded', result.stderr)
        self.assertFalse(any(method == 'DELETE' and '/runners/' in path for method, path in calls))

    def test_busy_registration_retry_stops_at_deadline(self):
        result, calls = self.cleanup('busy')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('runner cleanup deadline exceeded', result.stderr)
        self.assertTrue(any(method == 'DELETE' and '/runners/9' in path for method, path in calls))

    def test_invalid_identity_never_deletes_a_resource(self):
        for mode in ('wrong-name', 'malformed-id', 'boolean-id'):
            with self.subTest(mode=mode):
                result, calls = self.cleanup(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any(method == 'DELETE' for method, _ in calls))


if __name__ == '__main__':
    unittest.main()
