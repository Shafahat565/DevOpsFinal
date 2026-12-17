from cvf.hashing import canonical_json, event_hash, merkle_root, merkle_proof, verify_proof, GENESIS


def test_canonical_json_is_order_independent():
    assert canonical_json({"b": 1, "a": [2, {"y": 1, "x": 2}]}) == canonical_json({"a": [2, {"x": 2, "y": 1}], "b": 1})


def test_event_hash_ignores_id_and_entryhash():
    e = {"recordId": "p/r/x", "seq": 1, "payload": {"a": 1}}
    h = event_hash(e)
    assert event_hash({**e, "_id": "abc", "entryHash": "zzz"}) == h
    assert event_hash({**e, "seq": 2}) != h


def test_merkle_root_changes_when_any_leaf_changes():
    leaves = [f"{i:064x}" for i in range(7)]
    root = merkle_root(leaves)
    for i in range(7):
        t = list(leaves); t[i] = "f" * 64
        assert merkle_root(t) != root
    assert merkle_root(list(reversed(leaves))) != root     # order matters


def test_merkle_proofs_for_every_size():
    for n in range(1, 18):
        leaves = [f"{i:064x}" for i in range(n)]
        root = merkle_root(leaves)
        for i in range(n):
            assert verify_proof(leaves[i], merkle_proof(leaves, i), root)
        assert not verify_proof("e" * 64, merkle_proof(leaves, 0), root)


def test_empty_and_genesis():
    assert len(merkle_root([])) == 64 and GENESIS == "0" * 64
