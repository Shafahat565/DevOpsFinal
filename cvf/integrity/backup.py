"""Offsite backup: dump the ledger collections to JSON-lines files with a checksum manifest."""
import json, os

from .. import clock
from ..hashing import sha256_hex


def make_backup(store, backup_dir):
    stamp = clock.now().strftime("%Y%m%d-%H%M%S")
    folder = os.path.join(backup_dir, f"backup-{stamp}")
    os.makedirs(folder, exist_ok=True)
    manifest = {"createdAt": clock.now_iso(), "files": {}}
    for name in ("events", "batches", "receipts"):
        path = os.path.join(folder, f"{name}.jsonl")
        n = 0
        with open(path, "w", encoding="utf-8") as f:
            for doc in getattr(store, name).find({}).sort("_id", 1):
                doc.pop("_id", None)
                f.write(json.dumps(doc, sort_keys=True, ensure_ascii=False) + "\n"); n += 1
        with open(path, "rb") as f:
            manifest["files"][f"{name}.jsonl"] = {"documents": n, "sha256": sha256_hex(f.read())}
    with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return folder, manifest


def check_backup(folder):
    with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    bad = []
    for fn, meta in manifest["files"].items():
        with open(os.path.join(folder, fn), "rb") as f:
            if sha256_hex(f.read()) != meta["sha256"]:
                bad.append(fn)
    return not bad, bad
