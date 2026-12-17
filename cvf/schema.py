"""Collections, JSON-Schema validators, indexes and demo users.  Run once: python scripts/init_db.py"""
import hashlib, os

from pymongo.errors import OperationFailure

HEX64 = "^[0-9a-f]{64}$"
ISO_TS = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$"
INT = ["int", "long"]


def _schema(required, props):
    return {"$jsonSchema": {"bsonType": "object", "required": required, "properties": props}}


VALIDATORS = {
    "events": _schema(
        ["recordId", "seq", "type", "payload", "actor", "ts", "bucket", "prevHash", "entryHash", "v"],
        {"recordId": {"bsonType": "string", "minLength": 3},
         "seq": {"bsonType": INT, "minimum": 1},
         "type": {"enum": ["FINDING_RAISED", "FINDING_FIXED", "FINDING_REOPENED", "SCAN_DONE"]},
         "payload": {"bsonType": "object"}, "actor": {"bsonType": "string"},
         "ts": {"bsonType": "string", "pattern": ISO_TS}, "bucket": {"bsonType": "string", "minLength": 16},
         "prevHash": {"bsonType": "string", "pattern": HEX64}, "entryHash": {"bsonType": "string", "pattern": HEX64},
         "v": {"bsonType": INT}}),
    "batches": _schema(
        ["bucket", "count", "root", "leaves", "prevBatchHash", "batchHash", "sealedAt"],
        {"bucket": {"bsonType": "string"}, "count": {"bsonType": INT, "minimum": 0},
         "root": {"bsonType": "string", "pattern": HEX64}, "leaves": {"bsonType": "array"},
         "prevBatchHash": {"bsonType": "string", "pattern": HEX64}, "batchHash": {"bsonType": "string", "pattern": HEX64}}),
    "receipts": _schema(["bucket", "batchHash", "signature", "receivedAt"],
                        {"bucket": {"bsonType": "string"}, "batchHash": {"bsonType": "string", "pattern": HEX64}}),
    "findings_current": _schema(
        ["recordId", "project", "rule", "stage", "severity", "resource", "status"],
        {"severity": {"enum": ["High", "Medium", "Low"]}, "status": {"enum": ["OPEN", "FIXED"]},
         "stage": {"enum": ["Inform", "Optimize", "Operate"]}}),
    "resources": _schema(["resourceId", "project", "type"],
                         {"type": {"enum": ["vm", "disk", "snapshot", "bucket", "lb"]}, "tags": {"bsonType": "object"}}),
    "cost_items": _schema(["date", "month", "resourceId", "service", "project", "costUSD"],
                          {"costUSD": {"bsonType": "number", "minimum": 0}, "date": {"bsonType": "string", "minLength": 10}}),
    "budgets": _schema(["project", "monthlyBudget"], {"monthlyBudget": {"bsonType": "number", "minimum": 0}}),
    "alerts": _schema(["ts", "severity", "kind"], {"severity": {"enum": ["critical", "warning", "info"]}}),
    "users": _schema(["username", "role", "salt", "pwHash"], {"role": {"enum": ["analyst", "reviewer", "admin"]}}),
}

A, D = 1, -1
INDEXES = {
    "events": [([("recordId", A), ("seq", A)], True, "uq_record_seq"),      # chain lookup + blocks duplicate seq
               ([("bucket", A), ("recordId", A), ("seq", A)], False, "ix_bucket_record_seq"),  # sealer / verifier
               ([("actor", A), ("ts", D)], False, "ix_actor_ts"),            # who did what
               ([("type", A), ("ts", D)], False, "ix_type_ts")],             # score trend (SCAN_DONE)
    "batches": [([("bucket", A)], True, "uq_bucket")],
    "receipts": [([("bucket", A)], True, "uq_bucket")],
    "findings_current": [([("recordId", A)], True, "uq_record"), ([("status", A), ("sevRank", D)], False, "ix_status_sev")],
    "resources": [([("resourceId", A)], True, "uq_resource")],
    "cost_items": [([("project", A), ("date", A), ("resourceId", A)], False, "ix_project_date_res"),
                   ([("month", A), ("service", A)], False, "ix_month_service")],
    "budgets": [([("project", A)], True, "uq_project")],
    "alerts": [([("ts", D)], False, "ix_ts")],
    "users": [([("username", A)], True, "uq_username")],
    "quarantine": [([("recordId", A), ("seq", A)], False, "ix_record_seq")],
}

DEMO_USERS = [("analyst", "analyst123", "analyst"), ("reviewer", "reviewer123", "reviewer"), ("admin", "admin123", "admin")]


def hash_password(password, salt=None):
    salt = salt or os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()
    return salt, h


def check_password(password, salt, pw_hash):
    return hash_password(password, salt)[1] == pw_hash


def init_db(store, seed_users=True):
    """Create collections with validators, create indexes, seed demo users. Safe to run twice."""
    log = []
    existing = set(store.db.list_collection_names())
    for name in list(VALIDATORS) + ["quarantine", "maintenance"]:
        validator = VALIDATORS.get(name)
        if name not in existing:
            store.db.create_collection(name, validator=validator) if validator else store.db.create_collection(name)
            log.append(f"created collection {name}")
        elif validator:
            store.db.command("collMod", name, validator=validator, validationLevel="strict", validationAction="error")
            log.append(f"updated validator on {name}")
    for name, idx in INDEXES.items():
        for keys, unique, iname in idx:
            store.db[name].create_index(keys, unique=unique, name=iname)
            log.append(f"index {name}.{iname}{' (unique)' if unique else ''}")
    if seed_users:
        for u, pw, role in DEMO_USERS:
            if store.users.count_documents({"username": u}) == 0:
                salt, h = hash_password(pw)
                store.users.insert_one({"username": u, "role": role, "salt": salt, "pwHash": h})
                log.append(f"seeded demo user {u} ({role})")
    return log
