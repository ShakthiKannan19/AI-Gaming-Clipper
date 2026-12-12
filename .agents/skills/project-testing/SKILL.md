---
name: project-testing
description: Use for automated tests, regression testing, debugging and development phase verification.
---

# Project Testing

- Follow AGENTS.md and docs/testing-strategy.md.
- Preserve existing passing tests.
- Add regression tests for significant bug fixes.
- Test normal, edge and failure cases.
- Use synthetic media and mocked services.
- Never require paid APIs for tests.
- Isolate test data from original media.
- Verify timestamp accuracy.
- Test interruption and checkpoint recovery.
- Verify subprocess and temporary-file cleanup.
- Run the complete test suite after code changes.
- Report actual test results.
- Never fabricate verification results.
- Mark phases PASS, PARTIAL or FAIL.

## Git Checkpoint Rules

- Every completed development phase must have a local Git checkpoint.
- Invoke relevant skills during implementation and verification.
- Run all relevant automated tests before committing.
- Generate or update the phase verification report.
- Review Git status, changes and staged files.
- Obtain user approval before creating the phase checkpoint.
- Use descriptive conventional commit messages.
- Never commit credentials, tokens, private media, generated audio, transcripts, model weights, virtual environments, caches or temporary files.
- Never automatically push to a remote repository.
- Never use destructive Git commands without explicit user approval.
- Do not begin the next phase until the current checkpoint is complete.
