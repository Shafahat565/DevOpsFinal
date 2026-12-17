import os
import fakemongo
from cvf.finops import datagen, scanner
from cvf.hashing import event_hash
from cvf.integrity import backup, monitor, recovery, sealer, verifier
from cvf.integrity.witness_client import WitnessClient

P = "demo-co"


def prepared(store, witness, fclock):
    """Run one scan, let the minute end, seal and anchor it."""
    datagen.generate(store, P); scanner.run_scan(store, P, "analyst")
    fclock.advance(minutes=2)
    sealer.seal_due(store, witness, grace=5)


def kinds(rep): return [p["kind"] for p in rep["layer2"]["problems"]]


def test_clean_database_verifies(store, witness, fclock):
    prepared(store, witness, fclock)
    rep = verifier.verify_all(store, witness)
    assert rep["ok"] and rep["layer2"]["checked"] == 1 and rep["layer1"]["issues"] == []
    assert store.receipts.count_documents({}) == 1 and witness.health()


def test_open_minute_is_not_sealed_until_it_ends(store, witness, fclock):
    datagen.generate(store, P); scanner.run_scan(store, P, "a")
    assert sealer.seal_due(store, witness, grace=5) == []
    fclock.advance(seconds=30); assert sealer.seal_due(store, witness, grace=5) == []
    fclock.advance(seconds=40); assert len(sealer.seal_due(store, witness, grace=5)) == 1


def test_edit_without_recompute(store, witness, fclock):
    prepared(store, witness, fclock)
    store.events.update_one({"recordId": f"{P}/FO-04/vm-dev-02", "seq": 1}, {"$set": {"payload.monthlySaving": 9999.0}})
    rep = verifier.verify_all(store, witness)
    assert not rep["ok"] and "MODIFIED" in kinds(rep) and rep["layer1"]["issues"]


def test_edit_with_recomputed_hash_is_caught_only_by_the_witness(store, witness, fclock):
    prepared(store, witness, fclock)
    ev = store.events.find_one({"recordId": f"{P}/FO-04/vm-dev-02", "seq": 1})
    ev["payload"]["monthlySaving"] = 9999.0
    ev["entryHash"] = event_hash(ev)                      # a clever attacker fixes the hash too
    store.events.replace_one({"_id": ev["_id"]}, ev)
    rep = verifier.verify_all(store, witness)
    assert rep["layer1"]["issues"] == []                  # Layer 1 is fooled ...
    assert "MODIFIED" in kinds(rep)                       # ... Layer 2 is not


def test_deleting_last_event_fools_layer1_but_not_layer2(store, witness, fclock):
    prepared(store, witness, fclock)
    store.events.delete_one({"recordId": f"{P}/FO-02/account-budget", "seq": 1})
    rep = verifier.verify_all(store, witness)
    assert rep["layer1"]["issues"] == [] and kinds(rep) == ["MISSING"]


def test_extra_event_is_detected(store, witness, fclock):
    prepared(store, witness, fclock)
    from cvf.ledger import make_event
    from cvf.hashing import GENESIS
    fake = make_event(f"{P}/FO-99/fake", 1, "FINDING_FIXED", {"project": P, "rule": "FO-99"}, "mallory", GENESIS, ts="2026-11-11T12:00:01.000Z")
    store.events.insert_one(fake)
    assert "EXTRA" in kinds(verifier.verify_all(store, witness))


def test_tampered_batch_and_witness_mismatch(store, witness, fclock):
    prepared(store, witness, fclock)
    b = store.batches.find_one({})
    store.batches.update_one({"_id": b["_id"]}, {"$set": {"root": "a" * 64}})
    k = kinds(verifier.verify_all(store, witness))
    assert "BATCH_TAMPERED" in k and "WITNESS_MISMATCH" in k


def test_witness_down_is_reported_not_hidden(store, witness, fclock):
    prepared(store, witness, fclock)
    dead = WitnessClient("http://127.0.0.1:1", "wt", "rt", timeout=0.3)
    rep = verifier.verify_all(store, dead)
    assert rep["layer2"]["witnessReachable"] is False and not rep["ok"]


def test_sealer_retries_anchoring_when_witness_was_down(store, witness, fclock):
    datagen.generate(store, P); scanner.run_scan(store, P, "a"); fclock.advance(minutes=2)
    dead = WitnessClient("http://127.0.0.1:1", "wt", "rt", timeout=0.3)
    res = sealer.seal_due(store, dead, grace=5)
    assert res[0].get("error") and store.receipts.count_documents({}) == 0 and store.batches.count_documents({}) == 1
    res = sealer.seal_due(store, witness, grace=5)
    assert res[0]["anchored"] and store.receipts.count_documents({}) == 1 and verifier.verify_all(store, witness)["ok"]


def test_witness_refuses_to_overwrite(store, witness, fclock):
    prepared(store, witness, fclock)
    b = store.batches.find_one({})
    forged = dict(b, batchHash="b" * 64)
    try:
        witness.anchor(forged); assert False, "should be refused"
    except Exception as e:
        assert "409" in str(e)


def test_inclusion_proof(store, witness, fclock):
    prepared(store, witness, fclock)
    r = verifier.prove_event(store, witness, f"{P}/FO-02/account-budget", 1)
    assert r["ok"] and r["rootFrom"] == "witness" and r["proofSteps"] >= 1


def test_wipe_and_recover_from_backup(store, witness, fclock, tmp_path):
    prepared(store, witness, fclock)
    folder, manifest = backup.make_backup(store, str(tmp_path))
    n = store.events.count_documents({})
    assert backup.check_backup(folder)[0] and manifest["files"]["events.jsonl"]["documents"] == n
    store.events.delete_many({})                           # ransomware
    rep = verifier.verify_all(store, witness)
    assert kinds(rep).count("MISSING") == n
    out = recovery.recover(store, witness, [recovery.BackupFileSource(folder)])
    assert out["restored"] == n and out["failed"] == 0 and out["after"]["ok"]


def test_recovery_from_delayed_replica_restores_only_damaged_records(store, witness, fclock):
    prepared(store, witness, fclock)
    fakemongo.clone_server("mongodb://primary", "mongodb://delayed")      # the delayed replica holds the older, clean copy
    from cvf.db import Store
    delayed = Store(fakemongo.MongoClient("mongodb://delayed"), db_name="cvf_test", majority=False)
    victim = {"recordId": f"{P}/FO-04/vm-dev-02", "seq": 1}
    store.events.update_one(victim, {"$set": {"payload.severity": "Low"}})
    store.events.delete_one({"recordId": f"{P}/FO-02/account-budget", "seq": 1})
    out = recovery.recover(store, witness, [recovery.DelayedReplicaSource(delayed)])
    assert out["restored"] == 2 and out["after"]["ok"]
    assert store.quarantine.count_documents({"recordId": victim["recordId"]}) == 1      # tampered copy kept as evidence
    assert store.events.find_one(victim)["payload"]["severity"] == "High"


def test_recovery_refuses_a_poisoned_backup(store, witness, fclock, tmp_path):
    prepared(store, witness, fclock)
    folder, _ = backup.make_backup(store, str(tmp_path))
    path = os.path.join(folder, "events.jsonl")
    txt = open(path, encoding="utf-8").read().replace('"severity": "High"', '"severity": "Low"')
    open(path, "w", encoding="utf-8").write(txt)
    assert not backup.check_backup(folder)[0]               # manifest checksum catches it
    store.events.delete_many({"recordId": f"{P}/FO-04/vm-dev-02"})
    out = recovery.recover(store, witness, [recovery.BackupFileSource(folder)])
    assert out["failed"] >= 1 and not out["after"]["ok"]    # hash mismatch: poisoned copy is NOT inserted
    assert store.events.count_documents({"recordId": f"{P}/FO-04/vm-dev-02"}) == 0


def test_monitor_alerts(store):
    assert monitor.handle_change(store, {"operationType": "insert", "ns": {"coll": "events"}}) is None
    a = monitor.handle_change(store, {"operationType": "update", "ns": {"coll": "events"}, "documentKey": {"_id": "x1"},
                                      "updateDescription": {"updatedFields": {"payload.severity": "Low"}}})
    assert a["severity"] == "critical" and a["kind"] == "EVENT_UPDATED" and a["detail"]["fields"] == ["payload.severity"]
    assert monitor.handle_change(store, {"operationType": "delete", "ns": {"coll": "alerts"}}) is None     # not a watched collection
    monitor.set_maintenance(store, True)
    b = monitor.handle_change(store, {"operationType": "delete", "ns": {"coll": "events"}, "documentKey": {"_id": "x2"}})
    assert b["severity"] == "info" and b["expected"] is True
    assert store.alerts.count_documents({}) == 2


def test_smart_edit_of_a_multi_event_chain_fools_layer1_only(store, witness, fclock):
    from cvf.integrity.attacks import smart_edit
    datagen.generate(store, P); scanner.run_scan(store, P, "a"); datagen.apply_fixes(store, P, 1); scanner.run_scan(store, P, "a")
    fclock.advance(minutes=2); sealer.seal_due(store, witness, grace=5)
    smart_edit(store, f"{P}/FO-04/vm-dev-02", 1, lambda e: e["payload"].__setitem__("monthlySaving", 9999.0))
    rep = verifier.verify_all(store, witness)
    assert rep["layer1"]["issues"] == []                                    # perfect-looking chain
    assert sorted((p["kind"], p["seq"]) for p in rep["layer2"]["problems"]) == [("MODIFIED", 1), ("MODIFIED", 2)]
