"""Container entrypoint for ChainVault FinOps Web Service.

Waits until MongoDB is reachable, ensures collections/indexes/demo users exist
(idempotent), and launches the Flask web server bound to 0.0.0.0.
"""
import os
import sys
import time

from cvf.config import get_settings
from cvf.db import Store
from cvf.schema import init_db
from cvf.web.app import create_app


def wait_for_mongo(max_attempts: int = 30, delay_seconds: float = 2.0) -> Store:
    settings = get_settings()
    last_err = None
    for attempt in range(1, max_attempts + 1):
        try:
            store = Store(settings=settings)
            store.client.admin.command("ping")
            print(f"[entrypoint] Connected to MongoDB on attempt {attempt}", flush=True)
            return store
        except Exception as exc:
            last_err = exc
            print(f"[entrypoint] Waiting for MongoDB ({attempt}/{max_attempts}): {exc}", flush=True)
            time.sleep(delay_seconds)
    print(f"[entrypoint] Failed to connect to MongoDB: {last_err}", file=sys.stderr, flush=True)
    sys.exit(1)


def main():
    host = os.environ.get("CV_HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))

    if os.environ.get("CV_AUTO_INIT", "true").lower() in ("1", "true", "yes"):
        store = wait_for_mongo()
        try:
            for line in init_db(store):
                print(f"[entrypoint] init_db: {line}", flush=True)
        except Exception as exc:
            print(f"[entrypoint] init_db note: {exc}", flush=True)
        finally:
            store.close()

    print(f"[entrypoint] Starting ChainVault FinOps web app on http://{host}:{port}", flush=True)
    app = create_app()
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
