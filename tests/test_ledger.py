import pytest
from pymongo.errors import DuplicateKeyError, WriteError
from cvf.hashing import GENESIS
from cvf.ledger import append_event, verify_chains, history, make_event, rebuild_findings_current
from cvf.hashing import event_hash


def chain(store, n=3, rid="p/FO-04/vm-1"):
    for i in range(n):
        append_event(store, rid, "FINDING_RAISED" if i == 0 else "FINDING_FIXED",
                     {"project": "p", "rule": "FO-04", "stage": "Optimize", "severity": "High", "resource": "vm-1", "monthlySaving": 10.0}, "tester")


def test_chain_links_and_verifies(store):
    chain(store, 3)
    evs = history(store, "p/FO-04/vm-1")
    assert [e["seq"] for e in evs] == [1, 2, 3]
    assert evs[0]["prevHash"] == GENESIS and evs[1]["prevHash"] == evs[0]["entryHash"]
    r = verify_chains(store)
    assert r["issues"] == [] and r["events"] == 3 and r["chains"] == 1


def test_edit_is_detected_by_layer1(store):
    chain(store, 3)
    store.events.update_one({"recordId": "p/FO-04/vm-1", "seq": 2}, {"$set": {"payload.severity": "Low"}})
    probs = {i["problem"] for i in verify_chains(store)["issues"]}
    assert "BAD_HASH" in probs


def test_deleted_middle_event_is_detected(store):
    chain(store, 3)
    store.events.delete_one({"recordId": "p/FO-04/vm-1", "seq": 2})
    probs = {i["problem"] for i in verify_chains(store)["issues"]}
    assert "GAP" in probs and "BROKEN_LINK" in probs


def test_deleted_tail_is_NOT_detected_by_layer1(store):
    chain(store, 3)
    store.events.delete_one({"recordId": "p/FO-04/vm-1", "seq": 3})
    assert verify_chains(store)["issues"] == []          # the reason Layer 2 exists


def test_unique_index_blocks_duplicate_sequence(store):
    chain(store, 1)
    dup = make_event("p/FO-04/vm-1", 1, "FINDING_RAISED", {}, "x", GENESIS)
    with pytest.raises(DuplicateKeyError):
        store.events.insert_one(dup)


def test_validator_rejects_malformed_event(store):
    bad = make_event("p/FO-04/vm-1", 1, "FINDING_RAISED", {}, "x", GENESIS)
    bad["type"] = "SOMETHING_ELSE"
    with pytest.raises(WriteError):
        store.events.insert_one(bad)
    bad2 = make_event("p/FO-04/vm-1", 1, "FINDING_RAISED", {}, "x", GENESIS); bad2["prevHash"] = "short"
    with pytest.raises(WriteError):
        store.events.insert_one(bad2)


def test_rebuild_projection_from_events(store):
    from cvf.finops.datagen import generate
    from cvf.finops.scanner import run_scan
    generate(store, "demo-co"); run_scan(store, "demo-co", "t")
    before = {d["recordId"]: d["status"] for d in store.findings.find({})}
    store.findings.delete_many({})
    assert rebuild_findings_current(store) == len(before)
    assert {d["recordId"]: d["status"] for d in store.findings.find({})} == before
