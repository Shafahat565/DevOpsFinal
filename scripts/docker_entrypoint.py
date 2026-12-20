"""Container entrypoint for ChainVault FinOps Web Service.

- Standard mode (CV_AUTO_INIT=true, used in Docker Compose & Kubernetes):
  Waits until MongoDB is reachable, ensures collections/indexes/demo users exist
  (idempotent), and launches Flask connected to MongoDB + Witness container.
- Standalone PaaS mode (CV_AUTO_INIT=false or CV_STANDALONE_DEMO=true, used on
  single-container Azure App Service):
  Boots with an embedded in-memory MongoDB store + in-process Witness anchor
  pre-seeded with demo users (admin/admin123) and FinOps data so Login,
  Dashboard, Live Cloud Rates, Custom Offers CRUD, Verified Auto-Adjust, and
  Integrity Verification all work interactively on Azure HTTPS with zero DB setup.
"""
import os
import sys
import tempfile
import threading
import time

from cvf.config import get_settings
from cvf.db import Store
from cvf.finops import datagen, scanner
from cvf.integrity.witness_client import WitnessClient
from cvf.schema import init_db
from cvf.web.app import create_app


def wait_for_mongo(max_attempts: int = 30, delay_seconds: float = 2.0) -> Store:
    last_err = None
    for attempt in range(1, max_attempts + 1):
        try:
            store = Store()
            store.client.admin.command("ping")
            print(f"[entrypoint] Connected to MongoDB on attempt {attempt}", flush=True)
            return store
        except Exception as exc:
            last_err = exc
            print(f"[entrypoint] Waiting for MongoDB ({attempt}/{max_attempts}): {exc}", flush=True)
            time.sleep(delay_seconds)
    print(f"[entrypoint] Failed to connect to MongoDB: {last_err}", file=sys.stderr, flush=True)
    sys.exit(1)


def create_standalone_paas_app():
    """Build a fully interactive self-contained app for single-container Azure App Service."""
    from cvf import inmemory_db
    from witness.witness_server import make_server

    settings = get_settings()
    inmemory_db.reset()
    store = Store(inmemory_db.MongoClient("mongodb://primary"), db_name="cvf_paas", majority=True)
    for line in init_db(store):
        print(f"[entrypoint-paas] init_db: {line}", flush=True)
    datagen.generate(store, settings.project)
    scanner.run_scan(store, settings.project, "admin")

    db_path = os.path.join(tempfile.gettempdir(), "chainvault_paas_witness.db")
    srv, _ = make_server(
        "127.0.0.1",
        0,
        db_path,
        secret=settings.secret_key,
        write_token=settings.witness_write_token,
        read_token=settings.witness_read_token,
    )
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    witness_url = f"http://127.0.0.1:{srv.server_address[1]}"
    witness = WitnessClient(witness_url, settings.witness_write_token, settings.witness_read_token)
    print(f"[entrypoint-paas] Embedded in-memory MongoDB + Witness ready at {witness_url}", flush=True)
    return create_app(store=store, witness=witness, sources_factory=lambda: [])


def main():
    host = os.environ.get("CV_HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", os.environ.get("WEBSITES_PORT", "5000")))

    auto_init = os.environ.get("CV_AUTO_INIT", "true").lower() in ("1", "true", "yes")
    standalone = os.environ.get("CV_STANDALONE_DEMO", "false").lower() in ("1", "true", "yes")

    if standalone or not auto_init:
        print(f"[entrypoint] Launching Standalone PaaS Mode on http://{host}:{port}", flush=True)
        app = create_standalone_paas_app()
    else:
        store = wait_for_mongo()
        try:
            for line in init_db(store):
                print(f"[entrypoint] init_db: {line}", flush=True)
        except Exception as exc:
            print(f"[entrypoint] init_db note: {exc}", flush=True)
        finally:
            store.client.close()
        print(f"[entrypoint] Starting ChainVault FinOps web app on http://{host}:{port}", flush=True)
        app = create_app()

    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
