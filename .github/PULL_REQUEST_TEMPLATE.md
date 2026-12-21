## What changed and why
<!-- Describe the change in 1–3 clear sentences -->

## Related Issue
<!-- Example: Closes #3 -->

## Team Role & Circular Review Ring
- **Author Role:** `[ ] M1 Leader/App  [ ] M2 Docker  [ ] M3 CI/CD  [ ] M4 Azure/K8s  [ ] M5 Monitoring/QA`
- **Branch Prefix:** <!-- feature/app-* | feature/docker-* | feature/cicd-* | feature/k8s-* | feature/monitor-* -->
- **Assigned Reviewer:** _(Ring: M1 -> M2 -> M3 -> M4 -> M5 -> M1)_ `@reviewer-github-username`

## Checklist (CSC418 DevOps Best Practices)
- [ ] Branch created from up-to-date `main` (small, focused change)
- [ ] Commit messages use imperative mood under 50 characters (e.g., `Add health endpoint`)
- [ ] No passwords, tokens, `.env`, `.pem`/`.key`/`.ppk`, `id_rsa*`, kubeconfigs, or `k8s/02-secret.yaml` committed
- [ ] Automated tests pass locally (`pytest -v` — 44 tests)
- [ ] Docker builds succeed cleanly (`Dockerfile` and/or `Dockerfile.witness` if modified)
- [ ] GitHub Actions `Build, Secret Hygiene & Automated Tests` check is green
- [ ] Reviewed and approved by assigned circular review partner before merging into `main`
