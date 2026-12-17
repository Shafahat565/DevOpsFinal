"""Surgical recovery: restore ONLY the damaged records, and only from copies that match the witnessed hash."""
import glob, json, os

from .. import clock
from ..hashing import event_hash
from .monitor import set_maintenance
from .verifier import verify_all


class BackupFileSource:
    name = "backup-file"

    def __init__(self, folder):
        self.folder, self.index = folder, {}
        path = os.path.join(folder, "events.jsonl")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    ev = json.loads(line)
                    self.index[(ev["recordId"], ev["seq"])] = ev

    def fetch(self, record_id, seq):
        return self.index.get((record_id, seq))


class DelayedReplicaSource:
    """Reads from the hidden, time-delayed replica-set member (connect directly to it)."""
    name = "delayed-replica"

    def __init__(self, store_like):
        self.events = store_like.events

    def fetch(self, record_id, seq):
        return self.events.find_one({"recordId": record_id, "seq": seq})


def latest_backup(backup_dir):
    dirs = sorted(glob.glob(os.path.join(backup_dir, "backup-*")))
    return dirs[-1] if dirs else None


def _clean_copy(sources, record_id, seq, expected_hash):
    for src in sources:
        cand = src.fetch(record_id, seq)
        if cand and event_hash(cand) == cand.get("entryHash") == expected_hash:
            return src.name, cand
    return None, None


def recover(store, witness, sources, actor="restorer"):
    """Verify -> for every problem find a verified clean copy -> restore -> verify again."""
    before = verify_all(store, witness)
    actions = []
    set_maintenance(store, True, "recovery in progress")
    try:
        for p in before["layer2"]["problems"]:
            kind = p["kind"]
            if kind not in ("MISSING", "MODIFIED", "EXTRA"):
                actions.append({"problem": kind, "bucket": p["bucket"], "result": "NEEDS_MANUAL_ACTION"}); continue
            rid, seq = p["recordId"], p["seq"]
            item = {"problem": kind, "recordId": rid, "seq": seq}
            if kind in ("MODIFIED", "EXTRA"):
                bad = store.events.find_one({"recordId": rid, "seq": seq})
                if bad is not None:
                    q = {k: v for k, v in bad.items() if k != "_id"}
                    store.quarantine.insert_one({"recordId": rid, "seq": seq, "reason": kind, "movedAt": clock.now_iso(), "actor": actor, "doc": q})
                    store.events.delete_one({"_id": bad["_id"]})
                    item["quarantined"] = True
            if kind == "EXTRA":
                item["result"] = "REMOVED"; actions.append(item); continue
            src, good = _clean_copy(sources, rid, seq, p["expected"])
            if good is None:
                item["result"] = "NO_CLEAN_COPY"
            else:
                good = {k: v for k, v in good.items() if k != "_id"}
                store.events.insert_one(good)
                item.update(result="RESTORED", source=src)
            actions.append(item)
    finally:
        set_maintenance(store, False, "recovery finished")
    after = verify_all(store, witness)
    return {"before": before, "actions": actions, "after": after,
            "restored": sum(1 for a in actions if a.get("result") == "RESTORED"),
            "failed": sum(1 for a in actions if a.get("result") in ("NO_CLEAN_COPY", "NEEDS_MANUAL_ACTION"))}
