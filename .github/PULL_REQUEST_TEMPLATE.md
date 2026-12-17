## What changed and why
<!-- Describe the change in 1–3 clear sentences -->

## Related Issue
<!-- Example: Closes #3 -->

## Checklist (CSC418 DevOps Best Practices)
- [ ] Branch created from up-to-date `main` (small, focused change)
- [ ] Commit messages use imperative mood under 50 characters (e.g., `Add health endpoint`)
- [ ] No passwords, tokens, `.env`, or secret files committed
- [ ] Automated tests pass locally (`pytest -v`)
- [ ] Docker build succeeds cleanly (`docker build -t chainvault-web:test .`)
- [ ] Reviewed by at least one teammate before merging into `main`
