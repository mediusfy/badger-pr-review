# Badger PR Review — CI templates

Get an AI code review on every pull request by adding **one YAML file and one
secret** to the CI you already run. The review itself runs on Badger's
infrastructure — you never hold LLM keys, git-host PATs or webhook URLs, and
nothing from your PR is executed in your pipeline.

- **Injection-hardened**: PR content reaches the model only as inert, wrapped
  text; deterministic guardrails back the prompt rules.
- **No comment spam**: one atomic review per run, superseding the previous one.
- **Fail-safe**: comment-only by default. Blocking merge-gate mode is a
  per-repo opt-in you enable in Badger once you trust the reviewer.

## Two minutes to first review

1. **Connect your repo** in Badger (GitHub App install, or Settings →
   Connected repositories for GitLab / Azure DevOps).
2. **Create an org service token** with the `reviews:submit` scope
   (Settings → API tokens).
3. **Add the template for your host** (below) and store the token as the one
   secret it names. Open a PR — the review appears on it.

Reviews are metered in credits (one credit per review run); new orgs start
with a signup grant and a monthly free tier.

## Templates

| Host | Template | Secret to set |
|---|---|---|
| GitHub Actions | [`.github/workflows/pr-review.yml`](.github/workflows/pr-review.yml) (reusable) + [caller example](examples/github-caller.yml) | `BADGER_SERVICE_TOKEN` (Actions secret) |
| GitLab CI | [`examples/gitlab/badger-pr-review.yml`](examples/gitlab/badger-pr-review.yml) | `BADGER_SERVICE_TOKEN` (masked CI/CD variable) |
| Azure Pipelines | [`examples/azure/badger-pr-review.yml`](examples/azure/badger-pr-review.yml) | `BadgerServiceToken` (secret variable group) |

Pin reusable workflows and remote includes to a **commit SHA** of this repo,
never `@main`.

### GitHub

```yaml
# .github/workflows/pr-review.yml
name: PR Review
on:
  pull_request:
    types: [opened, synchronize, reopened]
permissions: {}
jobs:
  badger-review:
    uses: mediusfy/badger-pr-review/.github/workflows/pr-review.yml@<commit-sha>
    secrets:
      BADGER_SERVICE_TOKEN: ${{ secrets.BADGER_SERVICE_TOKEN }}
```

Fork PRs on public repos are skipped (they receive no secrets), so external
contributors never see an unfixable red check.

### GitLab

Copy the job from [`examples/gitlab/badger-pr-review.yml`](examples/gitlab/badger-pr-review.yml)
into `.gitlab-ci.yml`. It runs only on merge-request pipelines and derives the
project identity from `CI_PROJECT_PATH` (subgroups included).

### Azure Pipelines

Create a pipeline from [`examples/azure/badger-pr-review.yml`](examples/azure/badger-pr-review.yml),
link the `badger-pr-review` variable group, and attach the pipeline to your
target branch as a **Build Validation** policy (the `pr:` trigger alone does
not attach it).

## What the template does

One HTTPS call:

```
POST {BADGER_API}/api/v1/reviews/trigger
Authorization: Bearer <org service token>
{"provider": "github|gitlab|azuredevops",
 "owner": "...", "repo": "...", "pr_number": 123,
 "request_id": "<idempotency key>"}
```

Badger resolves your connected repo **within your org**, checks your credit
balance, and dispatches the review. The finished review posts to the PR/MR
itself; the job only reports whether the trigger was accepted:

| HTTP | Meaning |
|---|---|
| 202 | Review dispatched |
| 200 | Duplicate `request_id` on the same PR — the earlier run stands (idempotent retry; the same key on a different PR is a fresh review) |
| 402 | No review credits — top up in Badger |
| 403 | Manual triggers disabled by the repo's review policy |
| 404 | Repo not connected in your org — connect it first |

To read results programmatically, use the same token's `reviews:read` scope
against `GET /api/v1/reviews` and `GET /api/v1/reviews/{provider}/{id}`.

## Zero-YAML alternative

On GitHub you can skip CI entirely: install the **Badger PR Review** GitHub
App and reviews arrive automatically on every PR. The YAML path is for teams
that want the review inside a pipeline they control (and for GitLab / Azure
DevOps). Both paths meter the same way; pick one per repo to avoid double
reviews — the YAML path works with automatic reviews turned off.

## Security notes

- The token is an org-scoped Badger service token, not a git-host credential.
  It can trigger reviews and read results — nothing else.
- Your PR diff is fetched by Badger's runner with a short-lived, per-run
  credential scoped to the one repo; it is never executed.
- Failed-run debug artifacts containing diff content are retained for 1 day.
