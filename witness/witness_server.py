"""
The Witness: a tiny, separate service that remembers the Merkle root of every sealed minute.

It uses only the Python standard library, has its OWN storage (SQLite file) and its OWN tokens.
Run it on a different machine/user than the database so that someone who can edit MongoDB
cannot also edit the witness.  It never overwrites: a second, different anchor for the same
bucket is refused with HTTP 409.

    python -m witness.witness_server --port 9100 --db witness_data/witness.db
"""
import argparse, hashlib, hmac, json, os, sqlite3, threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _now():
    d = datetime.now(timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


class WitnessStore:
    def __init__(self, path, secret):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.secret = secret.encode()
        self.db.execute("""CREATE TABLE IF NOT EXISTS anchors(
            bucket TEXT PRIMARY KEY, batch_hash TEXT NOT NULL, root TEXT NOT NULL, count INTEGER,
            prev_batch_hash TEXT, received_at TEXT NOT NULL, signature TEXT NOT NULL)""")
        self.db.commit()

    def sign(self, bucket, batch_hash, root, received_at):
        msg = f"{bucket}|{batch_hash}|{root}|{received_at}".encode()
        return hmac.new(self.secret, msg, hashlib.sha256).hexdigest()

    def _row(self, r):
        return None if r is None else {"bucket": r[0], "batchHash": r[1], "root": r[2], "count": r[3],
                                       "prevBatchHash": r[4], "receivedAt": r[5], "signature": r[6]}

    def anchor(self, d):
        with self.lock:
            row = self.db.execute("SELECT * FROM anchors WHERE bucket=?", (d["bucket"],)).fetchone()
            if row:
                if row[1] == d["batchHash"]:
                    return 200, self._row(row)
                return 409, {"error": "bucket already anchored with a different batchHash"}
            ts = _now()
            sig = self.sign(d["bucket"], d["batchHash"], d["root"], ts)
            self.db.execute("INSERT INTO anchors VALUES(?,?,?,?,?,?,?)",
                            (d["bucket"], d["batchHash"], d["root"], d.get("count", 0), d.get("prevBatchHash", ""), ts, sig))
            self.db.commit()
            return 201, self._row(self.db.execute("SELECT * FROM anchors WHERE bucket=?", (d["bucket"],)).fetchone())

    def get(self, bucket):
        with self.lock:
            return self._row(self.db.execute("SELECT * FROM anchors WHERE bucket=?", (bucket,)).fetchone())

    def list(self):
        with self.lock:
            return [self._row(r) for r in self.db.execute("SELECT * FROM anchors ORDER BY bucket")]

    def check(self, d):
        return hmac.compare_digest(self.sign(d["bucket"], d["batchHash"], d["root"], d["receivedAt"]), d.get("signature", ""))


def make_handler(store, write_token, read_token):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _send(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        def _tok(self): return self.headers.get("X-Witness-Token", "")
        def _can_read(self): return self._tok() in (write_token, read_token)
        def _can_write(self): return self._tok() == write_token

        def do_GET(self):
            if self.path == "/health": return self._send(200, {"ok": True, "anchors": len(store.list())})
            if not self._can_read(): return self._send(401, {"error": "bad token"})
            if self.path == "/anchors": return self._send(200, store.list())
            if self.path.startswith("/anchor/"):
                row = store.get(self.path[len("/anchor/"):].replace("%3A", ":"))
                return self._send(200, row) if row else self._send(404, {"error": "not found"})
            self._send(404, {"error": "unknown path"})

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            try: data = json.loads(self.rfile.read(n) or b"{}")
            except ValueError: return self._send(400, {"error": "bad json"})
            if self.path == "/anchor":
                if not self._can_write(): return self._send(401, {"error": "write token required"})
                if not all(k in data for k in ("bucket", "batchHash", "root")): return self._send(400, {"error": "missing fields"})
                code, obj = store.anchor(data); return self._send(code, obj)
            if self.path == "/check":
                if not self._can_read(): return self._send(401, {"error": "bad token"})
                return self._send(200, {"valid": store.check(data)})
            self._send(404, {"error": "unknown path"})
    return H


def make_server(host="127.0.0.1", port=9100, db_path="witness_data/witness.db", secret=None,
                write_token=None, read_token=None):
    secret = secret or os.environ.get("WITNESS_SECRET", "witness-signing-secret-change-me")
    write_token = write_token or os.environ.get("CV_WITNESS_WRITE_TOKEN", "sealer-token-change-me")
    read_token = read_token or os.environ.get("CV_WITNESS_READ_TOKEN", "reader-token-change-me")
    store = WitnessStore(db_path, secret)
    return ThreadingHTTPServer((host, port), make_handler(store, write_token, read_token)), store


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="ChainVault FinOps witness service")
    ap.add_argument("--host", default="127.0.0.1"); ap.add_argument("--port", type=int, default=9100)
    ap.add_argument("--db", default="witness_data/witness.db")
    a = ap.parse_args()
    srv, _ = make_server(a.host, a.port, a.db)
    print(f"witness listening on http://{a.host}:{a.port}  (db: {a.db})  Ctrl+C to stop")
    try: srv.serve_forever()
    except KeyboardInterrupt: print("stopped")
