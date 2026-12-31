# Changelog

## Unreleased

- The organization review wrapper passes the per-review token ceilings (`PR_PIPELINE_MAX_TOKENS_PER_RUN`, `PR_PIPELINE_WARN_TOKENS_PER_RUN`, `PR_PIPELINE_HARD_MAX_TOKENS_PER_RUN`) from organization or repository variables to the engine.
- Add an organization review wrapper for public and private Mediusfy repositories, with pinned private engine code, separate source/review tokens, and verified paginated runner teardown.
