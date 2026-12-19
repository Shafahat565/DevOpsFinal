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
3. Create a **Pipeline** job -> *Pipeline script from SCM* -> Git -> repo URL -> Script Path: `Jenkinsfile`.
4. Enable **GitHub hook trigger for GITScm polling** (plus Webhook `http://<JENKINS_IP>:8080/github-webhook/`), or rely on the built-in `pollSCM('H/5 * * * *')` fallback.

---

## 4. Peer-Review Checklist (Member 3 -> Member 4: Cloud & K8s)
When Member 4 opens a PR touching `k8s/` or `infra/`, Member 3 verifies:
- [ ] Every `Service.spec.selector` matches its `Deployment`/`StatefulSet` `template.metadata.labels`.
- [ ] `k8s/02-secret.yaml` is **not** committed (only `k8s/02-secret.example.yaml` with placeholders).
- [ ] `k8s/05-web.yaml` defines `resources.requests` and `limits` (required by `06-hpa.yaml`).
- [ ] `livenessProbe` and `readinessProbe` point to `/health` on ports `5000` (web) and `9100` (witness).
- [ ] `infra/azure-aks-setup.sh` and `infra/azure-vm-setup.sh` have no hardcoded passwords or tokens.
