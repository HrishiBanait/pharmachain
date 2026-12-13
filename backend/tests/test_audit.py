from sqlalchemy import text

from pharmaback.audit import AuditLog


def add(log, n, req="r"):
    return log.append(ts=f"2026-12-08T10:00:{n:02d}Z", actor_org="WhlOrg", actor_role="wholesaler", action="TransferCustody",
                      request_id=f"{req}{n}", request_payload={"qty": n}, reason_code="ERR_INSUFFICIENT_QUANTITY", detail=f"detail {n}")


def test_empty_and_clean_chain_verifies(engine):
    log = AuditLog(engine)
    assert log.verify().ok and log.head()[0] == 0
    for i in range(1, 6):
        add(log, i)
    r = log.verify()
    assert r.ok and r.checked == 5 and log.head()[0] == 5


def test_edit_in_the_middle_is_detected(engine):
    log = AuditLog(engine)
    for i in range(1, 6):
        add(log, i)
    with engine.begin() as c:
        c.execute(text("UPDATE rejected_attempts SET reason_code='ERR_NONE' WHERE seq=3"))
    r = log.verify()
    assert not r.ok and r.first_bad_seq == 3


def test_deleting_a_middle_row_is_detected(engine):
    log = AuditLog(engine)
    for i in range(1, 6):
        add(log, i)
    with engine.begin() as c:
        c.execute(text("DELETE FROM rejected_attempts WHERE seq=2"))
    r = log.verify()
    assert not r.ok and "gap" in r.reason


def test_recomputing_a_tampered_row_hash_still_breaks_the_next_link(engine):
    from pharmaback.audit import row_digest
    log = AuditLog(engine)
    for i in range(1, 5):
        add(log, i)
    row = log.rows()[1]
    row["detail"] = "forged"
    new_hash = row_digest(row["prev_hash"], row)
    with engine.begin() as c:
        c.execute(text("UPDATE rejected_attempts SET detail='forged', row_hash=:h WHERE seq=2"), {"h": new_hash})
    r = log.verify()
    assert not r.ok and r.first_bad_seq == 3


def test_tail_truncation_needs_an_anchored_head(engine):
    log = AuditLog(engine)
    for i in range(1, 6):
        add(log, i)
    anchored = log.head()
    with engine.begin() as c:
        c.execute(text("DELETE FROM rejected_attempts WHERE seq>=4"))
    assert log.verify().ok                      # limitation: undetectable on its own
    r = log.verify(expected_head=anchored)      # detectable once the head was anchored elsewhere
    assert not r.ok and "head" in r.reason


def test_request_payload_is_hashed_not_stored(engine):
    log = AuditLog(engine)
    row = add(log, 1)
    assert len(row["request_hash"]) == 64 and "qty" not in str(row)


def test_editing_only_the_stored_prev_hash_column_is_detected(engine):
    log = AuditLog(engine)
    for i in range(1, 5):
        add(log, i)
    with engine.begin() as c:
        c.execute(text("UPDATE rejected_attempts SET prev_hash='" + "f" * 64 + "' WHERE seq=3"))
    r = log.verify()
    assert not r.ok and r.first_bad_seq == 3 and "prev_hash" in r.reason
