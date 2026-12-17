import os, sys, threading
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import fakemongo
try:                      # use the real PyMongo if it is installed, otherwise the in-memory stand-in
    import pymongo  # noqa
    REAL = True
except ImportError:
    fakemongo.install(); REAL = False

import pytest
from cvf import clock
from cvf.db import Store
from cvf.schema import init_db
from cvf.integrity.witness_client import WitnessClient
from witness.witness_server import make_server


class FakeClock:
    def __init__(self): self.t = datetime(2026, 11, 11, 12, 0, 0, tzinfo=timezone.utc)
    def __call__(self): return self.t
    def advance(self, seconds=0, minutes=0): self.t += timedelta(seconds=seconds, minutes=minutes)


@pytest.fixture
def fclock():
    c = FakeClock(); clock.set_clock(c)
    yield c
    clock.set_clock(None)


@pytest.fixture
def store(fclock):
    fakemongo.reset()
    s = Store(fakemongo.MongoClient("mongodb://primary"), db_name="cvf_test", majority=True)
    init_db(s)
    return s


@pytest.fixture
def witness(tmp_path):
    srv, _ = make_server("127.0.0.1", 0, str(tmp_path / "w.db"), secret="s", write_token="wt", read_token="rt")
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    yield WitnessClient(f"http://127.0.0.1:{srv.server_address[1]}", "wt", "rt")
    srv.shutdown(); srv.server_close()
