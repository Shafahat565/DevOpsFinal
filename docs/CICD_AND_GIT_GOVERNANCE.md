# CI/CD & Git Governance Guide (Member 3 Ownership)

This document defines branch protection, secret management, Jenkins setup, and the **Member 3 -> Member 4** peer-review checklist for **ChainVault FinOps**.

---

## 1. GitHub Branch Protection (`main`)
Go to **GitHub Repo -> Settings -> Branches -> Add branch protection rule**:
- **Branch name pattern:** `main`
- Enable **Require a pull request before merging** (Required approvals: `1`).
- Enable **Require status checks to pass before merging** -> select `Build, Secret Hygiene & Automated Tests`.
- Enable **Do not allow bypassing the above settings** (optional for strict demo proof).

---

## 2. GitHub Actions Secrets
Go to **Settings -> Secrets and variables -> Actions -> New repository secret**:

| Secret Name | Value | Required? |
|---|---|---|
| `DOCKER_USER` | Your Docker Hub username | Required for Docker Hub push |
| `DOCKER_TOKEN` | Docker Hub Personal Access Token (Read & Write) | Required for Docker Hub push |
| `KUBE_CONFIG_DATA` | Base64-encoded `~/.kube/config` (`base64 -w 0 ~/.kube/config`) | Optional (for automated AKS deploy) |

> **Why we fixed `ci-cd.yml`:** GitHub Actions fails with **0 jobs** if `secrets.*` is referenced directly inside a step `if:` expression (`Unrecognized named-value: 'secrets'`). Our hardened workflow binds secrets via `env:` and checks `[ -n "$DOCKER_USER" ]` safely inside bash.

---

## 3. Jenkins Declarative Pipeline Setup (`Jenkinsfile`)
1. Run Jenkins (locally or on Azure Ubuntu VM):
   ```bash
   docker run -d --name jenkins -p 8080:8080 -p 50000:50000 \
     -v jenkins_home:/var/jenkins_home \
     -v /var/run/docker.sock:/var/run/docker.sock \
     jenkins/jenkins:lts
   ```
2. Add Credentials (**Manage Jenkins -> Credentials -> System -> Global**):
   - ID `dockerhub-creds` (*Username with password*): Docker Hub username + Access Token.
   - ID `kubeconfig-file` (*Secret file*): your AKS kubeconfig file.
3. Create a **Multibranch Pipeline** job -> *Branch Sources: GitHub* -> repo URL -> Script Path: `Jenkinsfile` (required so `when { branch 'main' }` stages run on merges to `main`).
4. Enable **GitHub hook trigger for GITScm polling** (plus Webhook `http://<JENKINS_IP>:8080/github-webhook/`), or rely on the built-in `pollSCM('H/5 * * * *')` fallback.

> **Why every `sh` block starts with `#!/usr/bin/env bash`:** On Debian/Ubuntu Jenkins agents, `/bin/sh` is `dash`, which crashes on `set -euo pipefail`. Explicit `#!/usr/bin/env bash` ensures `pipefail` works reliably across Jenkins builds.

---

## 4. Current Test & CI Status
- Automated test suite: **44 `pytest` tests** across `tests/test_*.py` (`test_hashing` 5, `test_integrity` 16, `test_ledger` 7, `test_scanner` 7, `test_web` 8, `test_witness` 1).
- Secret hygiene gate in both `.github/workflows/ci-cd.yml` and `Jenkinsfile` blocks `.env`, `k8s/02-secret.yaml`, `*.pem`, `*.key`, `*.ppk`, `id_rsa`, and `kubeconfig` at any path depth.
- Job timeouts enabled (`timeout-minutes: 15` / `20` in GitHub Actions; `timeout(15m)` in Jenkins).

---

## 5. Peer-Review Checklist (Member 3 -> Member 4: Cloud & K8s)
When Member 4 opens a PR touching `k8s/` or `infra/`, Member 3 verifies:
- [x] Every `Service.spec.selector` matches its `Deployment`/`StatefulSet` `template.metadata.labels` (`mongodb`, `chainvault-witness`, `chainvault-web`).
- [x] `k8s/02-secret.yaml` is **not** committed (only `k8s/02-secret.example.yaml` with placeholders).
- [x] `k8s/05-web.yaml` defines `resources.requests` and `limits` (required by `06-hpa.yaml`).
- [x] `livenessProbe` and `readinessProbe` point to `/health` on ports `5000` (web) and `9100` (witness).
- [x] `infra/azure-aks-setup.sh` and `infra/azure-vm-setup.sh` use `set -euo pipefail` and contain no hardcoded passwords or tokens.
