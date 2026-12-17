"""Hashing and Merkle trees: the cryptographic heart of the project (standard library only)."""
import hashlib
import json

GENESIS = "0" * 64
_EXCLUDED = {"_id", "entryHash"}


def canonical_json(obj) -> str:
    """Same object -> same text, always (sorted keys, no spaces). Required for reproducible hashes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(data) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def event_hash(event: dict) -> str:
    """Hash of every field of an event except _id and entryHash itself."""
    body = {k: v for k, v in event.items() if k not in _EXCLUDED}
    return sha256_hex(canonical_json(body))


# ---- Merkle tree. 0x00 prefix for leaves and 0x01 for inner nodes (domain separation);
# ---- an odd node is promoted to the next level instead of duplicated (avoids duplicate-leaf ambiguity).
def _leaf(h: str) -> bytes:
    return hashlib.sha256(b"\x00" + bytes.fromhex(h)).digest()


def _node(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def merkle_root(hashes: list) -> str:
    if not hashes:
        return hashlib.sha256(b"").hexdigest()
    level = [_leaf(h) for h in hashes]
    while len(level) > 1:
        nxt = [_node(level[i], level[i + 1]) if i + 1 < len(level) else level[i] for i in range(0, len(level), 2)]
        level = nxt
    return level[0].hex()


def merkle_proof(hashes: list, index: int) -> list:
    """Inclusion proof for hashes[index]: a list of (side, sibling_hex) pairs, bottom to top."""
    level = [_leaf(h) for h in hashes]
    proof, i = [], index
    while len(level) > 1:
        sib = i ^ 1
        if sib < len(level):
            proof.append(("L" if sib < i else "R", level[sib].hex()))
        level = [_node(level[j], level[j + 1]) if j + 1 < len(level) else level[j] for j in range(0, len(level), 2)]
        i //= 2
    return proof


def verify_proof(leaf_hash: str, proof: list, root: str) -> bool:
    cur = _leaf(leaf_hash)
    for side, sib in proof:
        s = bytes.fromhex(sib)
        cur = _node(s, cur) if side == "L" else _node(cur, s)
    return cur.hex() == root
