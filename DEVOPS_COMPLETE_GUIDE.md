# ChainVault FinOps — Complete CSC418 DevOps & Cloud Engineering Guide

> **Course:** CSC418 — DevOps for Cloud Computing (COMSATS University Islamabad, Abbottabad Campus)  
> **Assessment:** Semester Project / Lab Final (CLO-5: *Develop cloud-native applications using current DevOps tools*)  
> **Application:** **ChainVault FinOps** — Cloud-Cost (FinOps) Best-Practice Checker with Tamper-Evident Ledger  
> **Goal of this Guide:** Follow **Step 0 → Step 8** in order. Every single course concept, code file, running mechanism, diagram, mind map, best practice, and viva question is explained here so that by the final step your entire project is **100% complete, live on the cloud, monitored, and demo-ready**.

---

## Table of Contents

1. [Course-to-Project Visual Mind Map](#1-course-to-project-visual-mind-map)
2. [DevOps Lifecycle Mapped to ChainVault FinOps](#2-devops-lifecycle-mapped-to-chainvault-finops)
3. [System Architecture & Visual Diagrams](#3-system-architecture--visual-diagrams)
4. [Complete Project Structure & Code Explanation](#4-complete-project-structure--code-explanation)
5. [Running Mechanisms (All 4 Execution Modes)](#5-running-mechanisms-all-4-execution-modes)
6. [Step-by-Step Project Completion Playbook (Step 0 to Step 8)](#6-step-by-step-project-completion-playbook-step-0-to-step-8)
7. [DevOps Best Practices (CALMS, DORA, Three Ways & 10 Rules)](#7-devops-best-practices-calms-dora-three-ways--10-rules)
8. [5-Member Group Split, 10-Minute Live Demo Script & Viva Q&A](#8-5-member-group-split-10-minute-live-demo-script--viva-qa)
9. [Troubleshooting Cheat Sheet](#9-troubleshooting-cheat-sheet)

---

## 1. Course-to-Project Visual Mind Map

Every chapter from **CSC418: From Code to Cloud** and every compulsory item from the **Lab Final Guidelines (100 Marks)** maps directly to concrete files inside `chainvault-finops/`:

```mermaid
flowchart LR
    ROOT["ChainVault FinOps\nCSC418 Lab Final (100 Marks)"]

    ROOT --> C1["Ch 1-2: DevOps & CI/CD"]
    ROOT --> C2["Ch 3: Git & GitHub (10 Marks)"]
    ROOT --> C3["Ch 4: Docker Containers (20 Marks)"]
    ROOT --> C4["Ch 5: Azure Cloud (20 Marks)"]
    ROOT --> C5["Ch 6: Kubernetes Orchestration"]
    ROOT --> C6["Ch 7: Testing & Monitoring (10 Marks)"]

    C1 --> C1A["CALMS + DORA + Three Ways"]
    C1 --> C1B["Jenkinsfile (Declarative Pipeline)"]
    C1 --> C1C[".github/workflows/ci-cd.yml"]

    C2 --> C2A["Feature Branches + PR Reviews"]
    C2 --> C2B[".gitignore + PR Template"]
    C2 --> C2C["Commits from all 5 Members"]

    C3 --> C3A["Dockerfile (Web Service :5000)"]
    C3 --> C3B["Dockerfile.witness (Witness :9100)"]
    C3 --> C3C["docker-compose.yml (5-Container Stack)"]
    C3 --> C3D[".dockerignore + Non-Root Users"]

    C4 --> C4A["Path A: Azure VM + Nginx (IaaS)\ninfra/azure-vm-setup.sh"]
    C4 --> C4B["Path B: Azure App Service (PaaS)"]
    C4 --> C4C["Path C: Azure AKS (Managed K8s)\ninfra/azure-aks-setup.sh"]

    C5 --> C5A["03-mongodb.yaml (StatefulSet + PVC)"]
    C5 --> C5B["04-witness.yaml (Deployment + PVC)"]
    C5 --> C5C["05-web.yaml (3 Replicas + RollingUpdate)"]
    C5 --> C5D["06-hpa.yaml (Autoscaling 2-6 Pods)"]

    C6 --> C6A["41 Automated pytest Unit Tests"]
    C6 --> C6B["/health & /metrics Endpoints"]
    C6 --> C6C["Prometheus + Grafana Dashboard"]
```

---

## 2. DevOps Lifecycle Mapped to ChainVault FinOps

In **Chapter 2**, DevOps is taught as an **infinity loop** (Dev on the left, Ops on the right) where monitoring feedback drives the next plan:

```mermaid
flowchart LR
    subgraph DEV["DEV SIDE (Build the Change)"]
        P["1. Plan\nGitHub Issues &\n5-Member Tasks"] --> CO["2. Code\nGit Feature Branch\n+ Pull Request"]
        CO --> B["3. Build\nDockerfile &\nDockerfile.witness"]
        B --> T["4. Test\npytest (41 Tests)\nShift-Left Gate"]
    end

    subgraph OPS["OPS SIDE (Ship & Run the Change)"]
        R["5. Release\nTag with Commit SHA\nPush to Docker Hub"] --> D["6. Deploy\nJenkins / GitHub Actions\nkubectl Rolling Update"]
        D --> O["7. Operate\nKubernetes (AKS)\nSelf-Heal + HPA"]
        O --> M["8. Monitor\n/metrics -> Prometheus\n-> Grafana Dashboard"]
    end

    T --> R
    M -. "Continuous Feedback Loop" .-> P
```

| Stage | Side | What Happens in ChainVault FinOps | Files / Tools Used |
|---|---|---|---|
| **1. Plan** | Dev | Split work across 5 members; track issues on GitHub Issues | GitHub Issues, PR Template |
| **2. Code** | Dev | Create branch `feature/<name>`, commit small logical changes, open PR | Git, GitHub, `.gitignore` |
| **3. Build** | Dev | Package Flask Web & Witness into slim, non-root Docker images | `Dockerfile`, `Dockerfile.witness`, `.dockerignore` |
| **4. Test** | Dev | Run 41 automated `pytest` tests — **stops a bad build automatically** | `tests/`, `pytest`, CI pipeline |
| **5. Release** | Ops | Tag immutable images with Git Commit SHA (`:<sha>`) & push to Docker Hub | Docker Hub, `Jenkinsfile`, `ci-cd.yml` |
| **6. Deploy** | Ops | Automatically update Kubernetes Deployments with zero downtime | `kubectl set image`, `kubectl apply -f k8s/` |
| **7. Operate** | Ops | Kubernetes keeps 3 web pods running, heals crashes, autoscales on CPU | `k8s/03-06*.yaml`, Azure AKS |
| **8. Monitor** | Ops | Scrape `/metrics` every 10s; visualize health, requests, findings & alerts | `monitoring/prometheus.yml`, Grafana |

---

## 3. System Architecture & Visual Diagrams

### 3.1 Three-Service Cloud-Native Architecture

The Lab Final PDF recommends splitting the app into **2–3 services** to showcase Docker and Kubernetes well. ChainVault FinOps runs as **3 core services + 2 observability services**:

```mermaid
flowchart TB
    USER["Users / Browser / Evaluator"]

    subgraph ENTRY["Public Entry Point"]
        LB["Azure LoadBalancer / Nginx\nPublic IP :80"]
    end

    subgraph APP["Application Tier (Stateless, Auto-Scaled)"]
        WEB1["chainvault-web Pod 1\nFlask :5000\n/health  /metrics"]
        WEB2["chainvault-web Pod 2\nFlask :5000\n/health  /metrics"]
        WEB3["chainvault-web Pod 3\nFlask :5000\n/health  /metrics"]
        HPA["HorizontalPodAutoscaler\nMin: 2 | Max: 6 | Target CPU: 70%"]
    end

    subgraph DATA["Data & Integrity Tier (Stateful + Persistent Storage)"]
        WIT["chainvault-witness\nHTTP Service :9100\nSQLite Merkle Anchors"]
        WPVC[("Witness PVC\n1Gi Volume")]
        MONGO["MongoDB 7 StatefulSet\nReplica Set rs0 :27017\nTransactions + Hash Chain"]
        MPVC[("MongoDB PVC\n2Gi Volume")]
    end

    subgraph OBS["Observability Stack (Monitoring)"]
        PROM["Prometheus :9090\nScrapes /metrics every 10s"]
        GRAF["Grafana :3000\nLive FinOps & Health Dashboard"]
    end

    USER --> LB
    LB --> WEB1 & WEB2 & WEB3
    HPA -. "Scales Replicas" .-> WEB1 & WEB2 & WEB3
    WEB1 & WEB2 & WEB3 --> MONGO
    WEB1 & WEB2 & WEB3 --> WIT
    WIT --> WPVC
    MONGO --> MPVC
    PROM -. "GET /metrics" .-> WEB1 & WEB2 & WEB3
    GRAF --> PROM
```

### 3.2 End-to-End CI/CD Pipeline Sequence

```mermaid
sequenceDiagram
    actor Dev as Developer (Team Member)
    participant GH as GitHub Repo (PR & main)
    participant CI as Jenkins / GitHub Actions
    participant DH as Docker Hub Registry
    participant K8S as Kubernetes (Azure AKS)
    participant MON as Prometheus & Grafana

    Dev->>GH: 1. git push feature/my-change & Open PR
    GH->>CI: 2. Trigger CI Pipeline (Webhook / Actions)
    CI->>CI: 3. Run pytest (41 Automated Tests)
    alt Tests Fail
        CI-->>GH: Block Merge (Red X) - Shift Left!
    else Tests Pass
        CI-->>GH: Checks Passed (Green Check)
        Dev->>GH: 4. Teammate Reviews & Merges PR to main
        GH->>CI: 5. Trigger Release & Deploy Stage
        CI->>CI: 6. Build Web & Witness Images (tag: commit SHA)
        CI->>DH: 7. docker push <user>/chainvault-web:<sha>
        CI->>K8S: 8. kubectl set image (Rolling Update)
        K8S->>DH: 9. Pull new image & swap Pods gradually (0 downtime)
        MON->>K8S: 10. Scrape /metrics & update Grafana Dashboard
    end
```

### 3.3 Git Four-Area Flow & Branching Strategy

```mermaid
flowchart LR
    WD["Working Directory\n(Modified files)"] -- "git add" --> ST["Staging Area / Index\n(Staged files)"]
    ST -- "git commit -m" --> LR["Local Repository\n(.git snapshots)"]
    LR -- "git push -u origin" --> RR["Remote Repository\n(GitHub)"]
    RR -. "git pull = fetch + merge" .-> WD
```

---

## 4. Complete Project Structure & Code Explanation

```text
chainvault-finops/
├── cvf/                            # Core Python Flask + FinOps + Tamper-Evident Ledger app
│   ├── config.py                   # 12-Factor App config (reads all settings from env vars)
│   ├── web/app.py                  # Flask routes + /health (probes) + /metrics (Prometheus)
│   └── ...                         # db.py, hashing.py, ledger.py, schema.py, finops/, integrity/
├── witness/
│   └── witness_server.py           # Independent HTTP cryptographic anchor microservice (:9100)
├── scripts/
│   ├── docker_entrypoint.py        # Container startup: waits for MongoDB -> init_db -> starts Flask
│   └── ...                         # init_db.py, demo.py, attack.py, recover.py, verify.py
├── tests/                          # 41 automated unit tests (in-memory FakeMongo — no DB needed!)
│   └── test_web.py                 # Includes test_health_and_prometheus_metrics
├── Dockerfile                      # Container recipe for Flask Web Service (non-root, :5000)
├── Dockerfile.witness              # Container recipe for Witness Microservice (non-root, :9100)
├── .dockerignore                   # Keeps secrets, .git, backups, and caches out of Docker builds
├── docker-compose.yml              # 1-command local stack (MongoDB + Witness + Web + Prom + Grafana)
├── Jenkinsfile                     # Declarative Jenkins CI/CD pipeline (Test -> Build -> Push -> Deploy)
├── .github/
│   ├── workflows/ci-cd.yml         # GitHub Actions CI/CD workflow (PR gate + main deploy)
│   └── PULL_REQUEST_TEMPLATE.md    # Enforces code review & security checklist on every PR
├── k8s/
│   ├── 00-namespace.yaml           # Isolates project in 'chainvault' Kubernetes Namespace
│   ├── 01-configmap.yaml           # Non-secret configuration injected as env vars
│   ├── 02-secret.example.yaml      # Template for K8s Secrets (real secrets NEVER committed!)
│   ├── 03-mongodb.yaml             # MongoDB StatefulSet + 2Gi PersistentVolumeClaim + rs0 init
│   ├── 04-witness.yaml             # Witness Deployment + 1Gi PVC + ClusterIP Service
│   ├── 05-web.yaml                 # Web Deployment (3 replicas, RollingUpdate, probes) + LoadBalancer
│   └── 06-hpa.yaml                 # HorizontalPodAutoscaler (scales 2 -> 6 pods at 70% CPU)
├── infra/
│   ├── azure-aks-setup.sh          # IaC script: creates Azure AKS cluster + deploys app + Helm monitoring
│   └── azure-vm-setup.sh           # IaC script: provisions Azure Ubuntu VM + Docker + Nginx reverse proxy
├── monitoring/
│   ├── prometheus.yml              # Prometheus scrape config targeting web:5000/metrics
│   └── grafana-provisioning/       # Auto-provisioned Prometheus datasource + live ChainVault dashboard
├── .gitignore                      # Blocks .env, logs/, .venv/, k8s/02-secret.yaml, mongo-data/
└── DEVOPS_COMPLETE_GUIDE.md        # This complete guide!
```

### Detailed Explanation of Every DevOps Component

#### A. Application Cloud-Native Enhancements (`cvf/web/app.py` & `scripts/docker_entrypoint.py`)
1. **`GET /health`**: Returns HTTP `200 OK` with JSON `{"status": "ok", "service": "chainvault-web", "version": "..."}`. Used by:
   - Docker `HEALTHCHECK` to mark containers `(healthy)`
   - Kubernetes `livenessProbe` (restarts crashed pods automatically) and `readinessProbe` (prevents traffic from hitting pods before they are ready).
2. **`GET /metrics`**: Returns standard Prometheus text metrics (`chainvault_up`, `chainvault_db_up`, `chainvault_http_requests_total`, `chainvault_open_findings_total`, `chainvault_critical_alerts_total`, `chainvault_events_total`).
3. **`scripts/docker_entrypoint.py`**: In containers, the web app may start a few seconds before MongoDB finishes booting. This entrypoint cleanly retries `ping` against MongoDB, runs `init_db(store)` idempotently (creating collections, indexes, and demo users), and binds Flask to `0.0.0.0:5000`.
   - **Course Exam/Viva Tip (Chapter 4, Q10):** Why `0.0.0.0` instead of `127.0.0.1`? Because `127.0.0.1` only accepts traffic from *inside* the container; `0.0.0.0` listens on all network interfaces so Docker port publishing (`-p 5000:5000`), Nginx, Azure App Service, and Kubernetes Services can reach the app!

#### B. Containerization (`Dockerfile`, `Dockerfile.witness`, `.dockerignore`, `docker-compose.yml`)
- **Layer Caching**: `COPY requirements.txt .` followed by `RUN pip install --no-cache-dir -r requirements.txt` is placed *before* `COPY cvf/ ./cvf/`. When you edit Python code, Docker reuses the cached dependency layer and rebuilds in ~2 seconds!
- **`RUN` vs `CMD` (Chapter 4, Q9)**: `RUN` executes **once at image build time** (baking installed packages into the read-only image). `CMD` executes **every time a container starts**.
- **Security (Least Privilege)**: Both Dockerfiles create and switch to non-root users (`appuser` and `witnessuser`) instead of running as `root`.
- **Persistence**: `docker-compose.yml` mounts named Docker volumes (`mongo_data`, `witness_data`, `backups_data`, `prometheus_data`, `grafana_data`) so data survives container restarts and recreations.

#### C. CI/CD Pipelines (`Jenkinsfile` & `.github/workflows/ci-cd.yml`)
- **Shift-Left Quality Gate**: Both pipelines run `pytest -v` (41 tests) **before** pushing or deploying. If any test fails, the pipeline halts immediately and blocks a bad release.
- **No Secrets in Git**: Docker Hub tokens and Kubernetes configs are injected at runtime using Jenkins Credentials (`withCredentials`) or GitHub Encrypted Secrets (`${{ secrets.DOCKER_USER }}`).
- **Immutable Image Tagging**: Production builds are tagged with the exact Git Commit SHA (`:<sha>`) in addition to `:latest`. This guarantees **traceability** and **exact rollbacks** (Chapter 7).

#### D. Kubernetes Manifests (`k8s/00` – `06`)
- **Declarative Desired State & Reconciliation Loop**: You declare `replicas: 3` in `05-web.yaml`. Kubernetes controllers constantly compare desired state vs actual state. If you run `kubectl delete pod <name> -n chainvault`, actual state drops to 2, so the ReplicaSet controller immediately spawns a replacement pod (**Self-Healing**!).
- **Zero-Downtime Rolling Updates**: `maxUnavailable: 0` and `maxSurge: 1` ensure Kubernetes spins up a new healthy pod (passing `/health` readiness) before terminating an old pod.
- **Why a `Service` instead of Pod IP? (Chapter 6, Q14)**: Pods are ephemeral and get new IPs every time they restart. A `Service` (`chainvault-web-svc`, `witness-svc`) provides a stable DNS name and load-balances across all healthy pods matching its `selector` label.
- **Persistent Storage**: MongoDB (`StatefulSet`) and Witness (`Deployment`) use `PersistentVolumeClaim` (PVC) so ledger events and cryptographic anchors survive pod restarts.
- **Autoscaling**: `06-hpa.yaml` (`HorizontalPodAutoscaler`) automatically scales `chainvault-web` from 2 up to 6 pods when CPU load crosses 70%.

---

## 5. Running Mechanisms (All 4 Execution Modes)

### Mode 1: Local Python & Automated Unit Tests (Fastest — Zero Docker/MongoDB Needed)
```powershell
cd "C:\Users\shafa\Desktop\Uni\7th Sem\4Devops\Projects\chainvault-finops"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest -v
```
Expected result: **41 passed** (uses `tests/fakemongo.py` in-memory stand-in).

---

### Mode 2: Full 5-Container Stack with Docker Compose (Recommended for Local Dev & Demo Prep)
Starts **MongoDB (rs0) + Witness + Web App + Prometheus + Grafana** in one command:
```powershell
docker compose up -d --build
docker compose ps
```
Open in your browser:
- **ChainVault FinOps Web App:** `http://localhost:5000` (Login: `admin` / `admin123` or `analyst` / `analyst123`)
- **Web Health Probe:** `http://localhost:5000/health`
- **Prometheus Metrics Endpoint:** `http://localhost:5000/metrics`
- **Witness Microservice Health:** `http://localhost:9100/health`
- **Prometheus UI:** `http://localhost:9090` (Check *Status -> Targets* — `chainvault-web` is **UP**)
- **Grafana Dashboard:** `http://localhost:3000` (Login: `admin` / `admin123` -> *Dashboards -> ChainVault -> ChainVault FinOps — Live Observability Dashboard*)

Stop when done:
```powershell
docker compose down          # keeps volumes/data
# docker compose down -v     # removes volumes too (fresh reset)
```

---

### Mode 3: Local Kubernetes (Docker Desktop Kubernetes or Minikube)
1. Enable Kubernetes in **Docker Desktop -> Settings -> Kubernetes -> Enable Kubernetes** (or run `minikube start`).
2. Build/push your images to Docker Hub (or load local images into Minikube), replace `<DOCKER_USER>` in `k8s/04-witness.yaml` and `k8s/05-web.yaml`, and change `type: LoadBalancer` to `type: NodePort` if using Minikube.
3. Apply manifests:
```bash
kubectl apply -f k8s/00-namespace.yaml
kubectl apply -f k8s/01-configmap.yaml
kubectl create secret generic chainvault-secrets -n chainvault \
  --from-literal=CV_SECRET_KEY="local-dev-secret" \
  --from-literal=WITNESS_SECRET="local-witness-secret" \
  --from-literal=CV_WITNESS_WRITE_TOKEN="sealer-token-change-me" \
  --from-literal=CV_WITNESS_READ_TOKEN="reader-token-change-me"
kubectl apply -f k8s/03-mongodb.yaml
kubectl apply -f k8s/04-witness.yaml
kubectl apply -f k8s/05-web.yaml
kubectl apply -f k8s/06-hpa.yaml
kubectl get all -n chainvault
```

---

### Mode 4: Cloud Production on Microsoft Azure
You have **two automated IaC paths** ready in `infra/`:
- **Path A — Azure Ubuntu VM + Docker + Nginx (IaaS, Chapter 5.1):** Run `sudo bash infra/azure-vm-setup.sh <repo-url>` on an Ubuntu 22.04 Azure VM with ports 22 & 80 open.
- **Path B — Azure Kubernetes Service / AKS (Managed K8s, Chapter 6.5 — Full Marks):** Run `DOCKER_USER=<your-user> bash infra/azure-aks-setup.sh`.

---

## 6. Step-by-Step Project Completion Playbook (Step 0 to Step 8)

Follow these steps **in exact order**. Do not skip a checkpoint!

### Step 0: Prerequisites & Accounts Setup
- [ ] Install **Git** (`git --version`), **Docker Desktop** (`docker --version`), **Python 3.11+** (`python --version`), **Azure CLI** (`az --version`), and **kubectl** (`kubectl version --client`).
- [ ] Configure Git identity (Chapter 3 / Git Lab Part 0):
  ```bash
  git config --global user.name "Your Full Name"
  git config --global user.email "your-github-email@example.com"
  git config --global init.defaultBranch main
  ```
- [ ] Create free accounts on **GitHub**, **Docker Hub** (generate a Personal Access Token for CI/CD), and **Microsoft Azure for Students**.

---

### Step 1: Initialize Git Repository & Push to GitHub (Source Control — 10 Marks)
1. Create a new empty repository named `chainvault-finops` on GitHub (do **not** tick README or `.gitignore` — we already have them!).
2. Initialize and push from your project folder:
   ```bash
   cd "C:\Users\shafa\Desktop\Uni\7th Sem\4Devops\Projects\chainvault-finops"
   git init
   git add .
   git status          # Verify .env, .venv/, logs/, backups/ are NOT listed!
   git commit -m "Initialize ChainVault FinOps with DevOps stack"
   git remote add origin https://github.com/<your-username>/chainvault-finops.git
   git push -u origin main
   ```
3. **Protect `main` branch** on GitHub: *Settings -> Branches -> Add branch protection rule* -> Branch name `main` -> Require a pull request before merging + Require status checks (`Build & Automated Tests`) to pass.
4. **Add all 4 teammates** as Collaborators (*Settings -> Collaborators*).
5. **Each of the 5 members** must follow the Feature Branch + PR workflow:
   ```bash
   git switch main
   git pull
   git switch -c feature/<member-task>
   # make a real edit, e.g. update docs, add a test, tweak dashboard/config
   git add <files>
   git commit -m "Add <clear imperative message under 50 chars>"
   git push -u origin feature/<member-task>
   # Open Pull Request on GitHub -> Teammate reviews & approves -> Merge!
   ```
- **Checkpoint 1:** `git log --oneline --graph --all` shows commits and merged PRs from all 5 group members, and `.env` is NOT on GitHub.

---

### Step 2: Run Automated Tests Locally (Automated Testing — 10 Marks)
```powershell
.\.venv\Scripts\pytest.exe -v
```
- **Checkpoint 2:** All **41 tests pass** (`test_hashing`, `test_integrity`, `test_ledger`, `test_scanner`, `test_web` including `test_health_and_prometheus_metrics`, and `test_witness`).

---

### Step 3: Build, Run & Verify Multi-Service Docker Stack (Containerization — 20 Marks)
1. Start the full 5-container stack:
   ```powershell
   docker compose up -d --build
   ```
2. Verify all 5 containers are running and healthy:
   ```powershell
   docker compose ps
   curl http://localhost:5000/health
   curl http://localhost:5000/metrics
   curl http://localhost:9100/health
   ```
3. Open `http://localhost:5000`, log in as `admin` / `admin123`, and click through **Load demo data -> Run scan -> Seal now -> Integrity -> Verify now**.
4. Open Grafana at `http://localhost:3000` (`admin` / `admin123`) and confirm the **ChainVault FinOps — Live Observability Dashboard** shows live metrics!
- **Checkpoint 3:** Web App, Witness, MongoDB, Prometheus, and Grafana all run cleanly via `docker compose up`.

---

### Step 4: Publish Docker Images to Docker Hub (Release Stage)
```bash
docker login
docker build -f Dockerfile -t <DOCKER_USER>/chainvault-web:1.0.0 -t <DOCKER_USER>/chainvault-web:latest .
docker build -f Dockerfile.witness -t <DOCKER_USER>/chainvault-witness:1.0.0 -t <DOCKER_USER>/chainvault-witness:latest .

docker push <DOCKER_USER>/chainvault-web:1.0.0
docker push <DOCKER_USER>/chainvault-web:latest
docker push <DOCKER_USER>/chainvault-witness:1.0.0
docker push <DOCKER_USER>/chainvault-witness:latest
```
- **Checkpoint 4:** Both `<DOCKER_USER>/chainvault-web` and `<DOCKER_USER>/chainvault-witness` are publicly visible on Docker Hub.

---

### Step 5: Configure CI/CD Pipeline (GitHub Actions & Jenkins — 20 Marks)
#### Option A: GitHub Actions (Automatic — Already in `.github/workflows/ci-cd.yml`)
1. On GitHub, go to *Settings -> Secrets and variables -> Actions -> New repository secret*.
2. Add:
   - `DOCKER_USER`: your Docker Hub username
   - `DOCKER_TOKEN`: your Docker Hub Access Token (never your password!)
   - `KUBE_CONFIG_DATA` *(after Step 6)*: base64-encoded `~/.kube/config` for automated AKS deploys.
3. Push a small change or open a PR -> watch the **Actions** tab turn green!

#### Option B: Jenkins (Declarative `Jenkinsfile` — Required if demonstrating Jenkins)
1. Run Jenkins (either on your Azure Ubuntu VM or locally via Docker):
   ```bash
   docker run -d --name jenkins -p 8080:8080 -p 50000:50000 \
     -v jenkins_home:/var/jenkins_home \
     -v /var/run/docker.sock:/var/run/docker.sock \
     jenkins/jenkins:lts
   ```
2. In Jenkins: *Manage Jenkins -> Credentials -> Add Credentials* -> add `dockerhub-creds` (Username + Docker Hub Token) and `kubeconfig-file` (Secret file).
3. Create a **Pipeline** job -> *Definition: Pipeline script from SCM -> Git* -> enter your GitHub repo URL -> Script Path: `Jenkinsfile`.
4. Enable **GitHub hook trigger for GITScm polling** (and add webhook `http://<JENKINS_IP>:8080/github-webhook/` in GitHub repo *Settings -> Webhooks*) OR keep the `pollSCM('H/5 * * * *')` trigger already in `Jenkinsfile`.
- **Checkpoint 5:** Pushing a commit to GitHub automatically triggers tests, builds Docker images, and pushes to Docker Hub.

---

### Step 6: Deploy to Microsoft Azure & Kubernetes (Cloud & Orchestration — 20 Marks)
1. Log in to Azure CLI:
   ```bash
   az login
   ```
2. Run our Infrastructure as Code script (from Git Bash / WSL / Linux / Azure Cloud Shell):
   ```bash
   export DOCKER_USER="<your-dockerhub-username>"
   bash infra/azure-aks-setup.sh
   ```
3. Get the public IP address assigned by Azure LoadBalancer:
   ```bash
   kubectl get svc chainvault-web-svc -n chainvault -w
   ```
   Once `EXTERNAL-IP` appears (e.g., `20.205.xxx.xxx`), open `http://<EXTERNAL-IP>` in your browser!
- **Checkpoint 6:** ChainVault FinOps is live and publicly reachable on an Azure Public IP!

---

### Step 7: Practice & Screenshot Required Kubernetes Demonstrations
Run and screenshot each of these for your **Project Report (PDF)** and **Live Demo**:
1. **Self-Healing:**
   ```bash
   kubectl get pods -n chainvault
   kubectl delete pod <one-chainvault-web-pod-name> -n chainvault
   kubectl get pods -n chainvault     # New pod spawns automatically within seconds!
   ```
2. **Rolling Update & Instant Rollback:**
   ```bash
   kubectl set image deployment/chainvault-web web=<DOCKER_USER>/chainvault-web:1.0.0 -n chainvault
   kubectl rollout status deployment/chainvault-web -n chainvault
   kubectl rollout history deployment/chainvault-web -n chainvault
   kubectl rollout undo deployment/chainvault-web -n chainvault
   ```
3. **Scaling (Manual & Autoscaling HPA):**
   ```bash
   kubectl get hpa -n chainvault
   kubectl scale deployment chainvault-web --replicas=5 -n chainvault
   kubectl get pods -n chainvault
   ```
4. **Persistent Storage Proof:**
   ```bash
   kubectl get pvc -n chainvault      # Shows mongo-storage-mongodb-0 (2Gi) and witness-pvc (1Gi) Bound
   ```
5. **Grafana Monitoring Dashboard on AKS:**
   ```bash
   # Get Grafana admin password from Helm release
   kubectl get secret --namespace monitoring monitoring-grafana -o jsonpath="{.data.admin-password}" | base64 -d
   kubectl port-forward svc/monitoring-grafana 3000:80 -n monitoring
   ```
   Open `http://localhost:3000` -> import `monitoring/grafana-provisioning/dashboards/chainvault-dashboard.json`!

---

### Step 8: Final Submission & Cost Cleanup
- [ ] Export screenshots of: GitHub PR history, passing CI/CD pipeline, Docker Hub images, `kubectl get all -n chainvault`, self-healing, rolling update, live public URL, and Grafana dashboard.
- [ ] Compile Project Report (PDF) + Contribution Statement (1 paragraph per member referencing their PRs/commits) + Presentation Slides.
- [ ] Submit on **CUOnline** by **December 20, 2026**.
- [ ] **After Demo Day:** Delete your Azure Resource Group to stop charges!
  ```bash
  az group delete --name csc418-chainvault-rg --yes --no-wait
  ```

---

## 7. DevOps Best Practices (CALMS, DORA, Three Ways & 10 Rules)

### 7.1 CALMS Five Pillars in ChainVault FinOps
| Pillar | How We Applied It |
|---|---|
| **Culture** | 5-member shared ownership, PR code reviews, `.github/PULL_REQUEST_TEMPLATE.md` |
| **Automation** | `Dockerfile`, `docker-compose.yml`, `Jenkinsfile`, `ci-cd.yml`, `infra/*.sh`, `kubectl apply` |
| **Lean** | Short-lived feature branches, small focused commits, slim Python images with layer caching |
| **Measurement** | 41 `pytest` tests, `/health`, `/metrics`, Prometheus scraping, Grafana dashboard |
| **Sharing** | Complete `README.md`, `DEVOPS_COMPLETE_GUIDE.md`, shared GitHub repo, IaC scripts |

### 7.2 DORA Four Metrics
- **Deployment Frequency (Higher is better):** Automated CI/CD lets us ship multiple times per day on every merge to `main`.
- **Lead Time for Changes (Shorter is better):** Commit -> `pytest` -> Docker build -> K8s rolling update finishes in ~2–3 minutes.
- **Change Failure Rate (Lower is better):** Automated 41-test suite + PR reviews + readiness probes stop broken builds before users see them.
- **Time to Restore Service (Shorter is better):** Kubernetes self-healing replaces dead pods in seconds; `kubectl rollout undo` reverts a bad release in one command.

### 7.3 Security Basics Applied (Compulsory)
- **No secrets in Git:** `.env` and `k8s/02-secret.yaml` are in `.gitignore`; CI/CD uses Jenkins Credentials & GitHub Secrets; K8s uses `Secret` objects.
- **Least-privilege users:** Containers run as non-root `appuser` / `witnessuser`; Azure VM script creates a non-root `devops` user.
- **SSH keys over passwords:** `az aks create --generate-ssh-keys` and SSH key auth for GitHub/Azure VMs.

---

## 8. 5-Member Group Split, 10-Minute Live Demo Script & Viva Q&A

### Recommended 5-Member Responsibility Split
| Member | Primary Ownership | Key Commits / PRs to Show |
|---|---|---|
| **Member 1** | App Enhancement & Automated Testing | `/health`, `/metrics`, `docker_entrypoint.py`, `tests/test_web.py` |
| **Member 2** | Containerization (Docker & Compose) | `Dockerfile`, `Dockerfile.witness`, `.dockerignore`, `docker-compose.yml`, Docker Hub |
| **Member 3** | CI/CD Pipeline & Git Governance | `Jenkinsfile`, `.github/workflows/ci-cd.yml`, PR template, branch protection |
| **Member 4** | Cloud & Kubernetes Orchestration | `k8s/00`–`06*.yaml`, `infra/azure-aks-setup.sh`, `infra/azure-vm-setup.sh` |
| **Member 5** | Monitoring, Report & Demo Coordination | `monitoring/prometheus.yml`, Grafana dashboard JSON, final PDF report & slides |

*(Remember: Every member must understand and be able to explain the **entire** system during the viva!)*

### Suggested 10-Minute Live Demo Script
1. **Minutes 0–2 (Architecture):** Show the 3-service architecture diagram and explain why ChainVault FinOps uses MongoDB StatefulSet + Witness + Flask Web.
2. **Minutes 2–5 (Live CI/CD Trigger):** Make a visible 1-line change (e.g., bump `APP_VERSION` or dashboard header text) on a branch -> push -> open PR -> merge -> show Jenkins / GitHub Actions running `pytest` (41 passed), building & pushing image, and triggering rolling update.
3. **Minutes 5–8 (Live Kubernetes & Cloud):** Open the live Azure public URL -> run `kubectl delete pod <pod> -n chainvault` to show live **self-healing** -> show `kubectl rollout status` / `kubectl get hpa,pvc -n chainvault`.
4. **Minutes 8–10 (Live Monitoring):** Open Grafana dashboard -> refresh the web app -> show `chainvault_http_requests_total` and `chainvault_open_findings_total` updating in real time!

### Top 10 Viva Questions & Crisp Answers
1. **What is the difference between `RUN` and `CMD` in a Dockerfile?**  
   `RUN` runs once during `docker build` and bakes the result into the image layer (e.g., `pip install`). `CMD` runs every time a container starts.
2. **Why did you bind Flask and Witness to `0.0.0.0` instead of `127.0.0.1`?**  
   `127.0.0.1` only accepts connections from inside the container itself; `0.0.0.0` allows external traffic from Docker port mapping, Nginx, and Kubernetes Services.
3. **Why use a Kubernetes `Service` instead of connecting directly to Pod IPs?**  
   Pods are ephemeral — when a pod crashes or updates, its IP changes. A `Service` gives a stable DNS name and load-balances across all healthy pods matching its selector.
4. **How does Kubernetes self-healing work?**  
   Via the **reconciliation loop**: controllers constantly compare desired state (e.g., `replicas: 3` in `etcd`) with actual state. If a pod dies, actual becomes 2, so the ReplicaSet controller creates a new pod automatically.
5. **Why is MongoDB a `StatefulSet` with a `PVC` instead of a plain `Deployment`?**  
   Databases need stable network identity (`mongodb-0`) and persistent disk storage (`PersistentVolumeClaim`) so data survives pod restarts.
6. **What is the difference between Continuous Delivery and Continuous Deployment?**  
   In Continuous Delivery, every passing commit is releasable, but a human approves the production deploy. In Continuous Deployment, every passing change goes live automatically with no manual gate.
7. **Why tag Docker images with the Git Commit SHA instead of only `:latest`?**  
   Commit SHA tags are immutable — you know the exact code running in production and can perform exact rollbacks.
8. **Why should you never commit a password or `.env` file even if you delete it later?**  
   Git retains every past commit in history; anyone can recover the secret. Always ignore `.env` and rotate any leaked credential at its source.
9. **What is the difference between `git restore` and `git revert`?**  
   `git restore` discards uncommitted local edits permanently. `git revert` creates a new commit that safely undoes an old commit without rewriting shared history.
10. **Compare Azure VM + Nginx (IaaS) vs Azure App Service (PaaS) vs Azure AKS (Managed Kubernetes).**  
    VM gives full OS control (you patch OS & Nginx); App Service manages the OS & HTTPS for simple container apps; AKS orchestrates many containers across multiple nodes with self-healing, rolling updates, and autoscaling.

---

## 9. Troubleshooting Cheat Sheet

| Symptom | Likely Cause | Fix |
|---|---|---|
| `ImagePullBackOff` in K8s | Wrong Docker Hub image name/tag or private repo | Check `kubectl describe pod <pod> -n chainvault`; ensure repo is Public or imagePullSecret is set |
| `CrashLoopBackOff` in K8s | Missing secret/env var or MongoDB not ready yet | Run `kubectl logs <pod> -n chainvault --previous` |
| `EXTERNAL-IP` stays `<pending>` | Running on local Minikube/kind (no cloud LB) | Change Service `type: LoadBalancer` to `NodePort` or run `minikube service chainvault-web-svc -n chainvault` |
| `Service has no endpoints` | Service `selector` doesn't match Pod `labels` | Run `kubectl get endpoints -n chainvault` and verify `app: chainvault-web` |
| `git push` rejected (`fetch first`) | Remote has commits you don't have locally | Run `git pull`, resolve any conflict, then `git push` |
| Grafana shows "No data" | Prometheus cannot scrape `web:5000/metrics` | Open `http://localhost:9090/targets` and verify `chainvault-web` target is `UP` |
