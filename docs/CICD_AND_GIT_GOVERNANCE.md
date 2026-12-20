# CI/CD Pipeline & Source Control Governance Guide

> **Owner:** Member 3 — CI/CD Pipeline & Source Control Governance Lead  
> **Branch Prefix:** `feature/cicd-*`  
> **PR Review Partner:** Member 4 (Azure Cloud & Kubernetes YAML / IaC)  
> **Course:** CSC418 — DevOps for Cloud Computing (ChainVault FinOps)

---

## 1. Branching Strategy & Circular Review Ring

`main` is kept deployable at all times. Direct pushes to `main` are blocked once branch protection is enabled; every change lands through a short-lived feature branch and a reviewed Pull Request.

| Member | Primary Area | Branch Prefix | Reviews PRs From |
|---|---|---|---|
| **Member 1** | Project Leader & Core App | `feature/app-*` | Member 2 (Docker) |
| **Member 2** | Containerization & Registry | `feature/docker-*` | Member 3 (CI/CD) |
| **Member 3** | CI/CD & Source Control | `feature/cicd-*` | Member 4 (K8s/Azure) |
| **Member 4** | Azure Cloud & Kubernetes | `feature/k8s-*` | Member 5 (Monitor/QA) |
| **Member 5** | Monitoring, Testing & Docs | `feature/monitor-*` | Member 1 (App/Arch) |

### Standard Contributor Workflow
```bash
git switch main
git pull origin main
git switch -c feature/<role>-<short-task>
# Make small, focused edits and run pytest -v locally
git add <files>
git commit -m "Imperative message under 50 chars"
git push -u origin feature/<role>-<short-task>
```
Open a Pull Request on GitHub, complete the checklist in `.github/PULL_REQUEST_TEMPLATE.md`, wait for the **`Build, Secret Hygiene & Automated Tests`** check to pass, get approval from your assigned reviewer, and merge.

---

## 2. GitHub Branch Protection Setup (`main`)

Repository Owner (**Settings → Branches → Add branch protection rule**):
- **Branch name pattern:** `main`
- [x] **Require a pull request before merging**
  - [x] **Require approvals:** `1`
- [x] **Require status checks to pass before merging**
  - [x] **Require branches to be up to date before merging**
  - Required check: **`Build, Secret Hygiene & Automated Tests`** (from `.github/workflows/ci-cd.yml`)
- [x] **Do not allow bypassing the above settings** *(recommended before final demo)*

---

## 3. GitHub Actions CI/CD (`.github/workflows/ci-cd.yml`)

### Stages
1. **`Build, Secret Hygiene & Automated Tests`** (runs on every push to `main` and every PR targeting `main`):
   - Secret hygiene check (fails if `.env`, `k8s/02-secret.yaml`, `*.pem`, `*.key`, `*.ppk`, `id_rsa*`, or kubeconfig files are tracked)
   - Python 3.11 + `requirements-dev.txt`
   - `pytest -v --tb=short` (44 automated unit tests — Shift-Left gate)
   - Docker build verification for both `Dockerfile` and `Dockerfile.witness`
2. **`Push Images & Deploy to Kubernetes`** (runs only on push to `main` after Job 1 passes):
   - Passes secrets through step-level `env:` and checks them in Bash (no `secrets.*` in step `if:` conditionals)
   - Tags images with the immutable Git commit SHA (`:<sha>`) plus `:latest`
   - Pushes to Docker Hub when `DOCKER_USER` and `DOCKER_TOKEN` are set
   - Performs a zero-downtime rolling update on AKS when `KUBE_CONFIG_DATA` is also set
   - Cleans up `~/.kube/config` automatically via `trap` on step exit

### Required Repository Secrets (**Settings → Secrets and variables → Actions**)
| Secret Name | Purpose | Value |
|---|---|---|
| `DOCKER_USER` | Docker Hub username | Your Docker Hub username |
| `DOCKER_TOKEN` | Docker Hub access token | Read/Write PAT (never your account password) |
| `KUBE_CONFIG_DATA` | AKS cluster kubeconfig *(optional until AKS is up)* | Base64-encoded `~/.kube/config` |

Generate `KUBE_CONFIG_DATA` (Linux/macOS/Git Bash):
```bash
base64 -w 0 ~/.kube/config
```
On Windows PowerShell:
```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$HOME\.kube\config"))
```

*(Until these secrets are added, the `release-and-deploy` job completes cleanly with notice annotations instead of failing.)*

---

## 4. Jenkins Pipeline (`Jenkinsfile`)

### Stages
1. **Checkout** — computes `GIT_SHORT_SHA` and immutable `IMAGE_TAG` (`<sha>-<build#>`)
2. **Secret Hygiene Check** — blocks any tracked secret or private key
3. **Automated Tests (`pytest`)** — runs all 44 tests inside an isolated `.venv-ci`
4. **Build Docker Images** — builds both `chainvault-web` and `chainvault-witness`
5. **Push Images to Docker Hub** — runs on `main`/`master` using `dockerhub-creds` (`--password-stdin`)
6. **Deploy to Kubernetes** — runs on `main`/`master` using `kubeconfig-file` rolling update
- **`post.always`** — logs out of Docker and removes `.venv-ci` even if a stage fails
- Jenkins shell blocks use Bash with `set -euo pipefail` so failures stop the pipeline reliably.

### Quick Jenkins Setup (Docker)
```bash
docker run -d --name jenkins -p 8080:8080 -p 50000:50000 \
  -v jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  jenkins/jenkins:lts
```
1. **Manage Jenkins → Credentials → System → Global credentials:**
   - `dockerhub-creds` — *Username with password* (Docker Hub username + Access Token)
   - `kubeconfig-file` — *Secret file* (AKS kubeconfig)
2. Create a **Multibranch Pipeline** job pointing to `https://github.com/Shafahat565/DevOpsFinal.git` with Script Path `Jenkinsfile` (required for `branch 'main'` `when` conditions).
3. **Trigger:** Configure GitHub webhook `http://<JENKINS_PUBLIC_IP>:8080/github-webhook/` (Content type: `application/json`, event: *Just the push event*), or rely on the built-in `pollSCM('H/5 * * * *')` fallback for local Jenkins instances.

---

## 5. Member 3 → Member 4 PR Review Checklist (`k8s/` & `infra/`)

When reviewing Member 4's Pull Requests, verify:
- [ ] `k8s/02-secret.yaml` is **never** committed (only `k8s/02-secret.example.yaml`)
- [ ] Every `Service.spec.selector` matches its target Pod's `metadata.labels`:
  - `mongodb` → `app: mongodb`
  - `witness-svc` → `app: chainvault-witness`
  - `chainvault-web-svc` → `app: chainvault-web`
- [ ] All deployments specify `resources.requests` / `limits`, `livenessProbe`, and `readinessProbe`
- [ ] `infra/*.sh` scripts use `set -euo pipefail` and contain zero hardcoded passwords or tokens
- [ ] No live Azure resource group credentials or kubeconfigs appear in diffs
