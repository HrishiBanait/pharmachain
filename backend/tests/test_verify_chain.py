import hashlib
import importlib.util
import sys
from dataclasses import replace
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("verify_chain", Path(__file__).resolve().parents[1] / "scripts" / "verify_chain.py")
vc = importlib.util.module_from_spec(spec)
sys.modules["verify_chain"] = vc
spec.loader.exec_module(vc)


def chain(n=5):
    blocks, prev = [], b""
    for i in range(n):
        b = vc.parse_block(vc.make_block(i, prev, [f"tx-{i}-a".encode(), f"tx-{i}-b".encode()]))
        blocks.append(b)
        prev = vc.header_hash(b.number, b.previous_hash, b.data_hash)
    return blocks


def write(dirpath, blocks):
    dirpath.mkdir(parents=True, exist_ok=True)
    for b in blocks:
        (dirpath / f"{b.number}.block").write_bytes(vc.encode_block(b.number, b.previous_hash, b.data_hash, b.entries))


def test_header_encoding_matches_hand_computed_der():
    assert vc.header_bytes(1, b"", b"") == bytes.fromhex("300702010104000400")
    assert vc.header_bytes(0, b"", b"") == bytes.fromhex("300702010004000400")
    assert vc.header_bytes(128, b"\xab", b"") == bytes.fromhex("3009020200800401ab0400")


def test_block_roundtrip_keeps_empty_entries_and_hashes():
    b = vc.parse_block(vc.make_block(7, b"\x01" * 32, [b"a", b"", b"ccc"]))
    assert b.number == 7 and b.previous_hash == b"\x01" * 32 and b.entries == (b"a", b"", b"ccc") and b.data_hash == hashlib.sha256(b"accc").digest()
    assert vc.parse_block(vc.make_block(0, b"", [b"g"])).previous_hash == b""


def test_an_untouched_chain_verifies():
    r = vc.verify_chain(chain())
    assert r.ok and r.blocks == 5 and r.problems == []


def test_altering_a_transaction_without_recomputing_hashes_is_detected():
    t = chain()
    t[2] = replace(t[2], entries=(b"EVIL",) + t[2].entries[1:])
    r = vc.verify_chain(t)
    assert not r.ok and any("block 2: data hash" in p for p in r.problems)


def test_rewriting_a_middle_block_with_a_recomputed_data_hash_breaks_the_next_link():
    t = chain()
    t[2] = vc.parse_block(vc.make_block(2, t[2].previous_hash, [b"EVIL"]))
    r = vc.verify_chain(t)
    assert not r.ok and any("block 3: previous hash" in p for p in r.problems) and not any("block 2: data hash" in p for p in r.problems)


def test_rewriting_the_last_block_passes_alone_but_a_second_copy_exposes_it():
    good = chain()
    forged = good[:4] + [vc.parse_block(vc.make_block(4, good[4].previous_hash, [b"EVIL"]))]
    assert vc.verify_chain(forged).ok
    assert any("block 4" in p for p in vc.compare({"a": good, "b": forged}))


def test_deleting_or_reordering_blocks_is_detected():
    good = chain()
    gap = vc.verify_chain(good[:2] + good[3:])
    assert not gap.ok and any("number" in p for p in gap.problems) and any("previous hash" in p for p in gap.problems)
    swapped = [good[0], good[2], good[1]] + good[3:]
    assert not vc.verify_chain(swapped).ok


def test_comparison_uses_common_heights_only():
    good = chain()
    assert vc.compare({"a": good, "b": good[:3]}) == [] and vc.compare({"a": good, "b": good}) == []


def test_loading_orders_numerically_ignores_other_files_and_names_bad_files(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    for n in (10, 2):
        (d / f"{n}.block").write_bytes(vc.make_block(n, b"", [b"x"]))
    (d / "notes.txt").write_text("hello")
    assert [b.number for b in vc.load_dir(d)] == [2, 10]
    (d / "3.block").write_bytes(b"\x0a\xff")
    with pytest.raises(ValueError, match=r"3\.block"):
        vc.load_dir(d)
    with pytest.raises(ValueError):
        vc.parse_block(b"\x0a\xff")


def test_command_line_verify_and_demo(tmp_path, capsys):
    a, b = tmp_path / "a", tmp_path / "b"
    good = chain()
    write(a, good)
    write(b, good)
    assert vc.main(["verify", str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert out.count("PASS") == 3 and "FAIL" not in out
    assert vc.main(["demo", str(a)]) == 0
    assert capsys.readouterr().out.count("PASS: ") == 4
    write(b, good[:4] + [vc.parse_block(vc.make_block(4, good[4].previous_hash, [b"EVIL"]))])
    assert vc.main(["verify", str(a), str(b)]) == 1
    assert "FAIL: the copies hold identical blocks" in capsys.readouterr().out
