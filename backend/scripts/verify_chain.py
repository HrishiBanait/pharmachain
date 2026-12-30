"""Offline verification of an exported Fabric block chain (standard library only).

    python backend/scripts/verify_chain.py verify DIR [DIR ...]   DIR holds 0.block, 1.block, ... (raw protobuf blocks, one DIR per peer)
    python backend/scripts/verify_chain.py demo DIR               shows that tampering is detected (works on in-memory copies)

Per chain: consecutive block numbers; each data hash equals SHA-256 of the block's transaction envelopes; each previous hash equals the
header hash of the block before. With several DIRs it also compares header hashes at every common height: a chain rewritten from some
point on with all hashes recomputed passes its own checks but disagrees with another copy."""
from __future__ import annotations

import argparse
import hashlib
import sys
from dataclasses import dataclass, replace
from pathlib import Path


# ---------------------------------------------------------------- protobuf (just enough for common.Block)
def _varint(buf, i):
    shift = n = 0
    while True:
        if i >= len(buf):
            raise ValueError("truncated varint")
        b = buf[i]
        i += 1
        n |= (b & 0x7F) << shift
        if not b & 0x80:
            return n, i
        shift += 7
        if shift > 70:
            raise ValueError("varint too long")


def _fields(buf):
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _varint(buf, i)
        elif wt == 2:
            ln, i = _varint(buf, i)
            if i + ln > len(buf):
                raise ValueError("truncated field")
            v, i = buf[i:i + ln], i + ln
        elif wt in (1, 5):
            ln = 8 if wt == 1 else 4
            if i + ln > len(buf):
                raise ValueError("truncated field")
            v, i = buf[i:i + ln], i + ln
        else:
            raise ValueError(f"unsupported wire type {wt}")
        yield f, wt, v


def _enc_varint(n):
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _enc_bytes(field, b):
    return _enc_varint(field << 3 | 2) + _enc_varint(len(b)) + b


def _enc_uint(field, n):
    return _enc_varint(field << 3) + _enc_varint(n) if n else b""  # proto3 omits zero


# ---------------------------------------------------------------- blocks and hashes
@dataclass(frozen=True)
class Block:
    number: int
    previous_hash: bytes
    data_hash: bytes
    entries: tuple


def parse_block(raw: bytes) -> Block:
    header = data = b""
    for f, wt, v in _fields(raw):
        if f == 1 and wt == 2:
            header = v
        elif f == 2 and wt == 2:
            data = v
    number, prev, dhash = 0, b"", b""
    for f, wt, v in _fields(header):
        if f == 1 and wt == 0:
            number = v
        elif f == 2 and wt == 2:
            prev = v
        elif f == 3 and wt == 2:
            dhash = v
    return Block(number, prev, dhash, tuple(v for f, wt, v in _fields(data) if f == 1 and wt == 2))


def data_hash(entries) -> bytes:
    return hashlib.sha256(b"".join(entries)).digest()


def _der_len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def header_bytes(number: int, prev: bytes, dhash: bytes) -> bytes:
    """ASN.1 DER of SEQUENCE { INTEGER number, OCTET STRING previous_hash, OCTET STRING data_hash }: what a Fabric block header hashes."""
    n = number.to_bytes((number.bit_length() + 8) // 8, "big")
    body = b"\x02" + _der_len(len(n)) + n + b"\x04" + _der_len(len(prev)) + prev + b"\x04" + _der_len(len(dhash)) + dhash
    return b"\x30" + _der_len(len(body)) + body


def header_hash(number, prev, dhash) -> bytes:
    return hashlib.sha256(header_bytes(number, prev, dhash)).digest()


def encode_block(number, prev, dhash, entries) -> bytes:
    header = _enc_uint(1, number) + (_enc_bytes(2, prev) if prev else b"") + _enc_bytes(3, dhash)
    return _enc_bytes(1, header) + _enc_bytes(2, b"".join(_enc_bytes(1, e) for e in entries))


def make_block(number, prev, entries) -> bytes:
    return encode_block(number, prev, data_hash(entries), entries)


@dataclass
class Report:
    ok: bool
    blocks: int
    problems: list


def verify_chain(blocks) -> Report:
    problems, prev = [], None
    for idx, b in enumerate(blocks):
        want = blocks[0].number + idx if blocks else 0
        if b.number != want:
            problems.append(f"block at position {idx}: number {b.number}, expected {want}")
        if data_hash(b.entries) != b.data_hash:
            problems.append(f"block {b.number}: data hash does not match its transactions")
        if prev is not None and b.previous_hash != prev:
            problems.append(f"block {b.number}: previous hash does not match the block before it")
        if prev is None and b.number == 0 and b.previous_hash:
            problems.append("block 0: the genesis block must have an empty previous hash")
        prev = header_hash(b.number, b.previous_hash, b.data_hash)
    return Report(not problems, len(blocks), problems)


def compare(chains: dict) -> list:
    """Header hashes at every height held by two or more sources must agree."""
    by_height, problems = {}, []
    for name, blocks in chains.items():
        for b in blocks:
            by_height.setdefault(b.number, {})[name] = header_hash(b.number, b.previous_hash, b.data_hash)
    for n in sorted(by_height):
        if len(set(by_height[n].values())) > 1:
            problems.append(f"block {n}: " + " and ".join(sorted(by_height[n])) + " hold different blocks")
    return problems


def load_dir(path):
    files = sorted((p for p in Path(path).glob("*.block") if p.stem.isdigit()), key=lambda p: int(p.stem))
    out = []
    for p in files:
        try:
            out.append(parse_block(p.read_bytes()))
        except ValueError as e:
            raise ValueError(f"{p}: {e}") from e
    return out


def _flip(entry: bytes) -> bytes:
    return b"\x00" if not entry else bytes([entry[0] ^ 1]) + entry[1:]


def demo(blocks) -> list:
    """Four tampering attempts on in-memory copies; each tuple is (detected as expected, explanation)."""
    if len(blocks) < 3:
        return [(False, "at least 3 blocks are needed for the tamper demonstration")]
    mid, last, out = len(blocks) // 2, len(blocks) - 1, []

    t = list(blocks)
    t[mid] = replace(t[mid], entries=(_flip(t[mid].entries[0]),) + t[mid].entries[1:])
    r = verify_chain(t)
    out.append((not r.ok and any("data hash" in p for p in r.problems), f"altering one transaction in block {mid} is detected: {r.problems[:1]}"))

    t = list(blocks)
    forged = parse_block(make_block(mid, blocks[mid].previous_hash, (_flip(blocks[mid].entries[0]),) + blocks[mid].entries[1:]))
    t[mid] = forged
    r = verify_chain(t)
    out.append((not r.ok and any(f"block {mid + 1}: previous hash" in p for p in r.problems), f"rewriting block {mid} with a recomputed data hash breaks the link to block {mid + 1}: {r.problems[:1]}"))

    t = list(blocks)
    t[last] = parse_block(make_block(last, blocks[last].previous_hash, (_flip(blocks[last].entries[0]),) + blocks[last].entries[1:]))
    alone, cmp_ = verify_chain(t), compare({"original": blocks, "rewritten": t})
    out.append((alone.ok and bool(cmp_), f"rewriting the LAST block passes its own chain check ({alone.ok}) but a second copy exposes it: {cmp_[:1]}"))

    t = blocks[:mid] + blocks[mid + 1:]
    r = verify_chain(t)
    out.append((not r.ok, f"deleting block {mid} is detected: {r.problems[:1]}"))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="verify_chain")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify")
    v.add_argument("dirs", nargs="+")
    sub.add_parser("demo").add_argument("dir")
    a = ap.parse_args(argv)
    code = 0
    if a.cmd == "verify":
        chains = {}
        for d in a.dirs:
            chains[d] = load_dir(d)
            if not chains[d]:
                print(f"FAIL: {d} holds no blocks")
                code = 1
                continue
            r = verify_chain(chains[d])
            print(f"{'PASS' if r.ok else 'FAIL'}: {d}: {r.blocks} blocks, hash chain {'intact' if r.ok else 'BROKEN'}")
            for p in r.problems:
                print(f"  {p}")
            code |= 0 if r.ok else 1
        if len(chains) > 1:
            probs = compare(chains)
            print(f"{'PASS' if not probs else 'FAIL'}: the copies hold identical blocks at every common height")
            for p in probs:
                print(f"  {p}")
            code |= 1 if probs else 0
    else:
        for ok, msg in demo(load_dir(a.dir)):
            print(f"{'PASS' if ok else 'FAIL'}: {msg}")
            code |= 0 if ok else 1
    return code


if __name__ == "__main__":
    sys.exit(main())
