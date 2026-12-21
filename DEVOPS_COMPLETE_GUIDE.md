# ChainVault FinOps — Complete DevOps Engineering & Demo Guide (V2)

> **Course:** CSC418 — DevOps for Cloud Computing (COMSATS University Islamabad, Abbottabad Campus)  
> **Repository:** `https://github.com/Shafahat565/DevOpsFinal`  
> **Docker Hub Images:** `shafahat565/chainvault-web` (`:1.0.0`, `:latest`) & `shafahat565/chainvault-witness` (`:1.0.0`, `:latest`)  
> **PDF Edition (with 8 Vector Diagrams):** `guides and docs/ChainVault_FinOps_Complete_DevOps_Demo_Guide.pdf`

---

## 1. Master Engineering Decision Matrix (What Used · Why · Pros · Exact Files · Result)

| DevOps Pillar | What We Used | Why & Key Pros | Exact Files Used | What It Achieves |
|---|---|---|---|---|
| **App & Dynamic FinOps** | Python 3.11, Flask, Free Public APIs (Azure Retail Prices + Open Exchange Rates) | Zero paid API keys, 5-min TTL cache + offline fallback, split-screen RBAC auth, GitHub+Docker UI | `cvf/web/app.py`, `cvf/finops/live_rates.py`, `cvf/finops/rules.py`, `templates/*.html`, `static/style.css` | Live USD/PKR cloud pricing, Custom Offers CRUD (`/offers/add`, `/offers/delete`), Verified Auto-Adjust (`/finops/auto-adjust`) with Final Verification checkbox |
| **Tamper-Evident Ledger** | MongoDB 7 (`rs0`) + Witness Microservice (`:9100`, SQLite) | ACID transactions via replica set; independent Witness prevents silent DB tampering | `cvf/ledger.py`, `cvf/store.py`, `witness/witness_server.py` | SHA-256 hash chain + HMAC Merkle root sealing & 1-click integrity verification |
| **Git & Branch Governance** | Git + GitHub (`Shafahat565/DevOpsFinal`) + Branch Protection | Blocks broken pushes to `main`, enforces peer review + CI check, allows owner bypass (`enforce_admins: false`) | `.gitignore`, `.github/PULL_REQUEST_TEMPLATE.md`, `docs/CICD_AND_GIT_GOVERNANCE.md` | Protected `main`, 5-member Circular Review Ring (`M1→M2→M3→M4→M5→M1`) |
| **Containers & Volumes** | Docker, Compose v2, 5 Named Volumes, 2 `:ro` Bind Mounts | Slim non-root images (~130MB), 2s cached rebuilds, data survives `docker compose down` | `Dockerfile`, `Dockerfile.witness`, `.dockerignore`, `docker-compose.yml`, `scripts/docker_entrypoint.py` | 1-command 5-container stack (`Up healthy`), public Docker Hub images |
| **Automated CI/CD** | GitHub Actions + Declarative Jenkinsfile | Automated Secret Hygiene + 44 `pytest` tests + immutable Commit-SHA image push | `.github/workflows/ci-cd.yml`, `Jenkinsfile` | Green PR checks (`Build, Secret Hygiene & Automated Tests`), hardened credential handling |
| **Kubernetes (Local $0)** | Docker Desktop Kubernetes (`kubectl` + 7 YAML manifests) | Proves Self-Healing, Rolling Update, Instant Rollback, HPA & Bound PVCs at **$0 Azure credit** | `k8s/00-namespace.yaml` – `k8s/06-hpa.yaml` | 3-replica web deployment, auto-recreated deleted pods, zero-downtime rollout & undo |
| **Cloud Hosting (PaaS)** | Microsoft Azure App Service (Linux Container, F1/B1) | Zero OS/Nginx upkeep, free managed HTTPS (`:443→:5000`), easy delete & recreate for Demo Day | Manual Azure Portal Steps (`shafahat565/chainvault-web:latest`, Port `5000`) | Public HTTPS URL (`https://<app>.azurewebsites.net/health`) protecting $100 student credit |
| **Observability & Tests** | Prometheus (`:9090`), Grafana (`:3000`), `pytest` (44 tests) | 10s pull scraping, 6-panel auto-provisioned dashboard, fast shift-left testing | `monitoring/prometheus.yml`, `monitoring/grafana-provisioning/*`, `tests/test_*.py` | Live metrics (`chainvault_up`, `chainvault_http_requests_total`, `chainvault_live_api_fetches_total`) & 44/44 passing tests |

---

## 2. PowerShell 5.1 Safe Command Playbook (With Exact WHERE-to-Run)

### 2.1 Local Verification & Automated Tests (WHERE: Local PC PowerShell)
```powershell
cd "C:\Users\shafa\Desktop\Uni\7th Sem\4Devops\Projects\chainvault-finops"
.\.venv\Scripts\pytest.exe -v
docker compose config --quiet; docker compose up -d --build; docker compose ps
docker volume ls
curl.exe -s http://localhost:5000/health
```

### 2.2 Publish Public Images to Docker Hub (WHERE: Local PC PowerShell)
```powershell
docker login
docker build -f Dockerfile -t shafahat565/chainvault-web:1.0.0 -t shafahat565/chainvault-web:latest .
docker build -f Dockerfile.witness -t shafahat565/chainvault-witness:1.0.0 -t shafahat565/chainvault-witness:latest .
docker push shafahat565/chainvault-web:1.0.0; docker push shafahat565/chainvault-web:latest
docker push shafahat565/chainvault-witness:1.0.0; docker push shafahat565/chainvault-witness:latest
```

### 2.3 Kubernetes Orchestration Proofs — Run Once Locally at $0 (WHERE: Local PC PowerShell, Docker Desktop K8s Enabled)
```powershell
kubectl apply -f k8s/00-namespace.yaml; kubectl apply -f k8s/01-configmap.yaml
kubectl create secret generic chainvault-secrets -n chainvault --from-literal=CV_SECRET_KEY=demo-secret --from-literal=WITNESS_SECRET=demo-witness --from-literal=CV_WITNESS_WRITE_TOKEN=sealer-token-change-me --from-literal=CV_WITNESS_READ_TOKEN=reader-token-change-me
kubectl apply -f k8s/03-mongodb.yaml; kubectl apply -f k8s/04-witness.yaml; kubectl apply -f k8s/05-web.yaml; kubectl apply -f k8s/06-hpa.yaml
kubectl get all,pvc,hpa -n chainvault
kubectl delete pod <one-web-pod-name> -n chainvault
kubectl set image deployment/chainvault-web web=shafahat565/chainvault-web:1.0.0 -n chainvault; kubectl rollout history deployment/chainvault-web -n chainvault
kubectl rollout undo deployment/chainvault-web -n chainvault
```

### 2.4 Azure App Service — Already Done Once vs New Web App Checklist (~3 Min)

**Already Done Once (Never Repeat):**
- **GitHub:** `Shafahat565/DevOpsFinal`, `main` protection (owner bypass), and Secrets (`DOCKER_USER`, `DOCKER_TOKEN`).
- **CI/CD:** `.github/workflows/ci-cd.yml` auto-runs Secret Hygiene + 44 `pytest` tests + pushes `:latest` & `:<sha>` to Docker Hub on `main`.
- **App PaaS Mode:** `CV_AUTO_INIT=false` auto-starts embedded DB + Witness (`admin` / `admin123`).
- **Local K8s ($0):** All 7 `k8s/` manifests & Screenshots `6.1`–`6.3` already completed.

**Every Time You Create a New Azure Web App (WHERE: Browser — Azure Portal & Docker Hub):**
1. **Create Web App (`App Services -> + Create -> Web App`):**
   - **Basics:** `Azure for Students` | RG: `csc418-chainvault-rg` | **Container** | **Linux** | Plan: **Free F1** *(or Basic B1)*.
   - **Container:** Other registries | **Public** | `https://index.docker.io` | **`shafahat565/chainvault-web:latest`** | Port **`5000`** | Startup: *blank*.
2. **Environment Variables (`Settings -> Environment variables -> + Add -> Apply`):**
   - `CV_AUTO_INIT` = `false`
   - `WEBSITES_PORT` = `5000`
3. **Auto-Deploy Webhook:**
   - *Configuration -> General settings:* **SCM Basic Auth** = **On** -> **Save**.
   - *Deployment Center -> Settings:* **Continuous deployment** = **On** -> **Save** -> copy **Webhook URL**.
   - *Docker Hub (`shafahat565/chainvault-web` -> Webhooks):* replace old URL with new Webhook URL -> **Create**.
4. **Test & Cleanup:**
   - Open `https://<app>.azurewebsites.net/login` (`admin`/`admin123`) & `/health`.
   - **Free F1:** keep running ($0). **Basic B1:** delete `csc418-chainvault-rg` after demo.

---

## 3. Full Visual Guide & Top 25 Viva Q&A
Open **`guides and docs/ChainVault_FinOps_Complete_DevOps_Demo_Guide.pdf`** for all **8 vector architecture diagrams**, **line-by-line Dockerfile/CI/CD/K8s breakdowns**, **10-minute 5-member demo script**, **Troubleshooting Matrix**, and **Top 25 Viva Questions & Model Answers**.
