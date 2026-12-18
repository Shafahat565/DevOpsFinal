## What changed and why
<!-- Describe the change in 1–3 clear sentences -->

## Member Role & Review Ring
- **Author Role:** <!-- Member 1 (App) | Member 2 (Docker) | Member 3 (CI/CD) | Member 4 (K8s/Azure) | Member 5 (Monitor/QA) -->
- **Branch Prefix:** <!-- feature/app-* | feature/docker-* | feature/cicd-* | feature/k8s-* | feature/monitor-* -->
- **Assigned Reviewer:** <!-- M1->M2 | M2->M3 | M3->M4 | M4->M5 | M5->M1 -->

## Related Issue
<!-- Example: Closes #3 -->

## Checklist (CSC418 DevOps Best Practices)
- [ ] Branch created from up-to-date `main` (small, focused change)
- [ ] Commit messages use imperative mood under 50 characters (e.g., `Add health endpoint`)
- [ ] No passwords, tokens, `.env`, private keys, or `k8s/02-secret.yaml` committed
- [ ] Automated tests pass locally (`pytest -v` — 41 tests)
- [ ] Docker builds succeed cleanly (`Dockerfile` and/or `Dockerfile.witness` if modified)
- [ ] GitHub Actions `Build & Automated Tests` check is green
- [ ] Reviewed and approved by assigned teammate before merging into `main`
