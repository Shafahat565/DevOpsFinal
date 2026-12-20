# ChainVault FinOps

A small **cloud-cost (FinOps) best-practice checker** built on a **tamper-evident MongoDB database**.
Course project for CSC316 Advance Database Systems.

* The *app* is dynamic and production-ready: 8 FinOps rules, RBAC Login + User Registration (`/login`, `/register`), **6 web pages** including **Live Cloud Offers & Automation** (`/rates` & `/api/live-rates`) powered by free public APIs (Microsoft Azure Retail Prices + Open Exchange Rates), dynamic **Custom Offer CRUD** (add/delete offers), and a **Verified FinOps Auto-Adjustment Engine** with final confirmation checkboxes.
* The *database* is the point: JSON-Schema validation, purpose-built indexes, aggregation pipelines (`$group`, `$lookup`),
  multi-document transactions, write/read concern `majority`, a replica set with a hidden time-delayed member,
  change streams, least-privilege roles, hash-chained append-only events, Merkle-tree batches anchored in a separate witness,
  and surgical recovery.

Full documentation with diagrams and screenshots: `ChainVault_FinOps_Project_Documentation.docx`.

## CSC418 DevOps & Cloud Delivery

This repository is fully equipped for cloud-native DevOps delivery (Docker, Docker Compose, Jenkins, GitHub Actions, Kubernetes, Azure AKS/VM IaC, Prometheus & Grafana).

- **Complete Step-by-Step Guide, Diagrams & Viva Prep:** see [`DEVOPS_COMPLETE_GUIDE.md`](DEVOPS_COMPLETE_GUIDE.md)
- **One-Command Docker Stack (MongoDB + Witness + Web + Prometheus + Grafana):**
  ```bash
  docker compose up -d --build
  ```
  Then open Web App (`http://localhost:5000`), Prometheus (`http://localhost:9090`), and Grafana (`http://localhost:3000`).

## Quick start (about 15 minutes)

You need **Python 3.10+** and **MongoDB Community Server 6.0+** (`mongod` on your PATH). `mongosh` is optional.

```bash
# 1. install Python packages
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt

# 2. start the replica set: 3 voting members (27017-27019) + 1 hidden, non-voting member (27020) delayed 120 s
python scripts/replset.py start --delay 120
python scripts/replset.py status

# 3. start the witness in its own terminal and keep it running
python -m witness.witness_server --port 9100

# 4. create collections, validators, indexes and demo users
python scripts/init_db.py

# 5. start the web app in another terminal, then open http://127.0.0.1:5000
python -m cvf.web.app
```

Log in as `analyst / analyst123` (also `reviewer / reviewer123`, `admin / admin123`) and use **Demo controls**:
**Load demo data -> Run scan -> Apply quick fixes -> Run scan -> Seal now**, then **Integrity -> Verify now**.

Optional workers (each in its own terminal):

```bash
python scripts/run_sealer.py --loop        # seals every finished minute automatically
python scripts/run_monitor.py              # change-stream monitor: alerts on update/delete
```

## Run the whole story from the command line

```bash
python scripts/demo.py --pause             # data, scans, fixes, sealing, ATTACKS, detection, recovery
python scripts/demo.py --fake              # same with NO MongoDB at all (in-memory self-test)
```

Step by step:

```bash
python scripts/load_demo_data.py
python scripts/run_scan.py                 # score 19
python scripts/load_demo_data.py --fix 1
python scripts/run_scan.py                 # score 69
python scripts/run_sealer.py --force
python scripts/backup.py
python scripts/verify.py                   # ALL OK
python scripts/attack.py edit-smart        # insider edits a saving and repairs the hashes
python scripts/verify.py                   # MODIFIED: Layer 1 is fooled, the witness is not
python scripts/recover.py
python scripts/verify.py                   # ALL OK
python scripts/attack.py wipe              # ransomware
python scripts/recover.py
```

Other tools: `prove.py` (Merkle inclusion proof), `explain_demo.py` (index vs no index), `benchmark.py` (4 experiments),
`setup_security.py` (optional least-privilege roles).

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q          # 40 tests; no MongoDB needed (tests/fakemongo.py is an in-memory stand-in)
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `mongod` not found | Add MongoDB's `bin` folder to PATH, or `python scripts/replset.py start --mongod "C:\...\mongod.exe"` |
| `ServerSelectionTimeoutError` | Replica set not up: `python scripts/replset.py status`; wait about 10 s after start |
| "Transaction numbers are only allowed on a replica set member" | You are on a standalone mongod; use the replica set (step 2) |
| Integrity page says witness UNREACHABLE | Start the witness (step 3); tokens must match on both sides |
| Everything shows "not sealed" | Press **Seal now** or run `run_sealer.py --force` (normal sealing waits for the minute to end) |
| Recovery says NO_CLEAN_COPY | No backup and the delayed member already holds the damage: run `scripts/backup.py` before attacks |
