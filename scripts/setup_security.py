"""OPTIONAL (advanced): create least-privilege roles and users.  Run AFTER you have started mongod with --auth + a keyFile
(see docs).  Shows the 'insert-only' idea: the application account can add events but never update or delete them.

   python scripts/setup_security.py --admin-uri "mongodb://root:rootpw@localhost:27017/?replicaSet=rs0&authSource=admin"
"""
import argparse
from pymongo import MongoClient

ap = argparse.ArgumentParser(); ap.add_argument("--admin-uri", required=True); ap.add_argument("--db", default="chainvault_finops")
a = ap.parse_args()
db = MongoClient(a.admin_uri)[a.db]


def priv(coll, *actions): return {"resource": {"db": a.db, "collection": coll}, "actions": list(actions)}


ROLES = {
    "cvAppWriter": [priv("events", "find", "insert"), priv("batches", "find", "insert"), priv("receipts", "find", "insert"),
                    priv("alerts", "find", "insert", "update"), priv("findings_current", "find", "insert", "update", "remove"),
                    priv("resources", "find", "insert", "update", "remove"), priv("cost_items", "find", "insert", "remove"),
                    priv("budgets", "find", "insert", "update", "remove"), priv("users", "find", "insert"), priv("maintenance", "find", "insert", "update")],
    "cvAuditor": [priv("", "find")],
    "cvRestorer": [priv("events", "find", "insert", "remove"), priv("quarantine", "find", "insert"), priv("maintenance", "find", "insert", "update")],
}
for role, privs in ROLES.items():
    try:
        db.command("createRole", role, privileges=privs, roles=[]); print("created role", role)
    except Exception as e:
        print("role", role, "->", getattr(e, "details", e))
for user, pw, role in [("cv_app", "app-pw-change-me", "cvAppWriter"), ("cv_auditor", "auditor-pw-change-me", "cvAuditor"),
                       ("cv_restorer", "restorer-pw-change-me", "cvRestorer")]:
    try:
        db.command("createUser", user, pwd=pw, roles=[role]); print("created user", user, "with role", role)
    except Exception as e:
        print("user", user, "->", getattr(e, "details", e))
print("\nPoint CV_MONGO_URI at the cv_app user for the web app/sealer; use cv_restorer only during recovery.")
