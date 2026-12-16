# Technical debt

- **File/module:** `.github/workflows/org-pr-review.yml`, runner creation.
  **Complexity:** The pinned upstream action checks only the first default page of registered runners during creation. Verified paginated teardown prevents routine accumulation, but more than 30 concurrent registrations can still exceed that lookup.
  **Proposed refactoring:** Upstream a paginated creation lookup and update the action pin after integration verification.
