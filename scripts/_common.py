"""Shared start-up code for all scripts: path setup, store, witness client."""
import os, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def setup(fake=False, need_witness=True):
    """Returns (store, witness, settings, cleanup).  fake=True uses the in-memory stand-in (no MongoDB needed)."""
    cleanup = lambda: None
    if fake:
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        import fakemongo
        fakemongo.install()
    from cvf.config import get_settings
    from cvf.db import Store
    from cvf.integrity.witness_client import WitnessClient
    s = get_settings()
    if fake:
        import fakemongo, tempfile
        from witness.witness_server import make_server
        client = fakemongo.MongoClient("mongodb://fake-primary")
        store = Store(client, db_name=s.db_name, majority=False)
        srv, _ = make_server("127.0.0.1", 0, os.path.join(tempfile.mkdtemp(), "w.db"), secret="demo",
                             write_token=s.witness_write_token, read_token=s.witness_read_token)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        witness = WitnessClient(f"http://127.0.0.1:{srv.server_address[1]}", s.witness_write_token, s.witness_read_token)
        cleanup = srv.shutdown
    else:
        store = Store()
        witness = WitnessClient(s.witness_url, s.witness_write_token, s.witness_read_token)
    return store, witness, s, cleanup


def banner(text):
    print("\n" + "=" * 78 + f"\n  {text}\n" + "=" * 78)
