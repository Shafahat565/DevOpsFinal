"""Start / stop / inspect a MongoDB replica set on this computer (works on Windows, macOS, Linux).

Members: 27017, 27018, 27019 = three normal voting members (one becomes primary);
         27020 = hidden, NON-voting member that stays N seconds behind (the "time machine" used for recovery).
The delayed member does NOT vote and never takes part in w:majority, so it can never slow down writes or elections.

   python scripts/replset.py start --delay 120
   python scripts/replset.py status
   python scripts/replset.py stop

Needs the 'mongod' program (MongoDB Community Server) on your PATH, or pass --mongod "C:/path/to/mongod.exe".
"""
import argparse, os, subprocess, sys, time

from pymongo import MongoClient

PORTS = (27017, 27018, 27019, 27020)


def direct(port, **kw):
    return MongoClient(f"mongodb://localhost:{port}", directConnection=True, serverSelectionTimeoutMS=2500, **kw)


def start(a):
    base = os.path.abspath(a.data)
    for i, port in enumerate(PORTS, 1):
        dbpath = os.path.join(base, f"node{i}"); os.makedirs(dbpath, exist_ok=True)
        os.makedirs(os.path.join(base, "logs"), exist_ok=True)
        try:
            direct(port).admin.command("ping"); print(f"port {port}: already running"); continue
        except Exception:
            pass
        cmd = [a.mongod, "--replSet", "rs0", "--port", str(port), "--dbpath", dbpath, "--bind_ip", "localhost",
               "--logpath", os.path.join(base, "logs", f"node{i}.log"), "--oplogSize", "128",
               "--wiredTigerCacheSizeGB", "0.25"]
        flags = subprocess.DETACHED_PROCESS if os.name == "nt" else 0
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
                         start_new_session=(os.name != "nt"))
        print(f"started mongod on port {port}  (data: {dbpath})")
    time.sleep(3)
    c = direct(PORTS[0])
    try:
        c.admin.command("replSetGetStatus"); print("replica set already initiated")
    except Exception:
        cfg = {"_id": "rs0", "members": [
            {"_id": 0, "host": f"localhost:{PORTS[0]}", "priority": 2},
            {"_id": 1, "host": f"localhost:{PORTS[1]}", "priority": 1},
            {"_id": 2, "host": f"localhost:{PORTS[2]}", "priority": 1},
            {"_id": 3, "host": f"localhost:{PORTS[3]}", "priority": 0, "votes": 0, "hidden": True, "secondaryDelaySecs": a.delay}]}
        c.admin.command("replSetInitiate", cfg)
        print(f"replica set rs0 initiated; 4th member (port 27020) is hidden, non-voting and delayed by {a.delay} s")
    for _ in range(40):
        if c.admin.command("hello").get("isWritablePrimary"):
            print("primary is ready on port", PORTS[0]); return
        time.sleep(1)
    print("WARNING: no primary elected yet - run 'status' in a few seconds")


def status(a):
    for port in PORTS:
        try:
            h = direct(port).admin.command("hello")
            role = "PRIMARY" if h.get("isWritablePrimary") else "SECONDARY" if h.get("secondary") else "other"
            print(f"port {port}: up, {role}{', hidden, delayed (non-voting)' if h.get('hidden') else ''}")
        except Exception as e:
            print(f"port {port}: DOWN ({type(e).__name__})")


def stop(a):
    for port in PORTS:
        try:
            direct(port).admin.command("shutdown", force=True)
        except Exception:
            pass                        # the connection drops while it shuts down: that is expected
        print(f"stopped port {port}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["start", "status", "stop"])
    ap.add_argument("--delay", type=int, default=120, help="seconds the hidden member lags behind (demo: 120, production: 3600)")
    ap.add_argument("--data", default="mongo-data"); ap.add_argument("--mongod", default="mongod")
    args = ap.parse_args()
    {"start": start, "status": status, "stop": stop}[args.action](args)
