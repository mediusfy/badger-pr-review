# Technical debt

- **File/module:** `.github/workflows/org-pr-review.yml`, runner creation.
  **Complexity:** The pinned upstream action checks only the first default page of registered runners during creation. Verified paginated teardown prevents routine accumulation, but more than 30 concurrent registrations can still exceed that lookup.
  **Proposed refactoring:** Upstream a paginated creation lookup and update the action pin after integration verification.

- **File/module:** `.github/workflows/org-pr-review.yml`, job credentials.
  **Complexity:** The pinned engine and token-minting steps share a disposable VM, while GitHub makes named workflow-call secrets available to the job context. Trusted engine code remains inside the credential trust boundary even though PR code is never executed.
  **Proposed refactoring:** Isolate token issuance from the review worker in a dedicated credential broker; retain separate source-read and target-review scopes. Runner-management tokens must be restricted to the managed repositories and rotated by their owner.

- **File/module:** `.github/workflows/org-pr-review.yml`, cleanup pagination.
  **Complexity:** Cleanup deliberately fails after ten full pages instead of deregistering from a partial inventory.
  **Proposed refactoring:** Alert on registration growth and move to repository-specific runner groups or a durable cleanup worker before reaching 1000 registrations.

- **File/module:** `.github/workflows/org-pr-review.yml`, interrupted cleanup.
  **Complexity:** A full rerun creates a new attempt and does not reconcile earlier attempts; operators must use the exact-name recovery procedure in README.
  **Proposed refactoring:** A durable reconciliation worker should retry failed teardown after verifying the original attempt has ended. Numbered GitHub pagination can also race concurrent deletions; repeated complete scans reduce leftovers but cannot provide an atomic inventory.
