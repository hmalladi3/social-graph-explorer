"""Tests for the STORE segment. See docs/specs/graph-store.md.

Each test cites the STORE-NNN spec it exercises. The store is a thin layer over
Cypher, so assertions read state back through the driver.
"""
from __future__ import annotations

import logging

import pytest

FAR_FUTURE = 9_999_999_999_999  # ms; far beyond any real server clock


# --- read helpers -----------------------------------------------------------

def acct(uid: str, **kw) -> dict:
    return {"userId": uid, **kw}


def get_node(store, uid: str):
    with store.driver.session() as s:
        rec = s.run("MATCH (u:User {userId:$id}) RETURN u", id=uid).single()
        return dict(rec["u"]) if rec else None


def get_edge(store, src: str, dst: str):
    with store.driver.session() as s:
        rec = s.run(
            "MATCH (:User {userId:$s})-[r:FOLLOWS]->(:User {userId:$d}) RETURN r",
            s=src, d=dst,
        ).single()
        return dict(rec["r"]) if rec else None


def count_nodes(store) -> int:
    with store.driver.session() as s:
        return s.run("MATCH (u:User) RETURN count(u) AS c").single()["c"]


def count_edges(store) -> int:
    with store.driver.session() as s:
        return s.run("MATCH ()-[r:FOLLOWS]->() RETURN count(r) AS c").single()["c"]


# --- Identity & schema -------------------------------------------------------

# @spec STORE-001, STORE-002
def test_ensure_schema_is_idempotent_and_creates_userid_constraint(store):
    store.ensure_schema()  # second call must not error
    with store.driver.session() as s:
        cons = s.run(
            "SHOW CONSTRAINTS YIELD labelsOrTypes, properties "
            "RETURN labelsOrTypes, properties"
        ).data()
    assert any(
        c["labelsOrTypes"] == ["User"] and c["properties"] == ["userId"] for c in cons
    )


# --- Account upsert ----------------------------------------------------------

# @spec STORE-003
def test_upsert_account_merges_no_duplicate(store):
    store.upsert_accounts([acct("1")])
    store.upsert_accounts([acct("1")])
    assert count_nodes(store) == 1


# @spec STORE-004
def test_firstseen_set_once(store):
    store.upsert_accounts([acct("1", username="a")])
    first = get_node(store, "1")["firstSeen"]
    store.upsert_accounts([acct("1", username="b")])
    assert get_node(store, "1")["firstSeen"] == first


# @spec STORE-005
def test_lastseen_never_goes_backward(store):
    store.upsert_accounts([acct("1", username="a")])
    with store.driver.session() as s:
        s.run("MATCH (u:User {userId:'1'}) SET u.lastSeen=$f", f=FAR_FUTURE)
    store.upsert_accounts([acct("1", username="a")])  # 'now' < FAR_FUTURE
    assert get_node(store, "1")["lastSeen"] == FAR_FUTURE


# @spec STORE-006
def test_null_and_empty_do_not_clobber_populated_fields(store):
    store.upsert_accounts([acct(
        "1", username="alice", fullName="Alice A",
        isPrivate=True, isVerified=True, followerCount=1000,
    )])
    # sparse sighting: empty string, null booleans, omitted count
    store.upsert_accounts([acct("1", username="alice", fullName="", isPrivate=None, isVerified=None)])
    n = get_node(store, "1")
    assert n["fullName"] == "Alice A"      # empty string shielded
    assert n["isPrivate"] is True          # null bool shielded
    assert n["isVerified"] is True
    assert n["followerCount"] == 1000      # omitted -> preserved


# @spec STORE-006
def test_zero_count_is_a_real_value_and_overwrites(store):
    store.upsert_accounts([acct("1", followerCount=1000)])
    store.upsert_accounts([acct("1", followerCount=0)])
    assert get_node(store, "1")["followerCount"] == 0


# @spec STORE-007
def test_duplicate_userid_in_batch_last_write_wins(store):
    store.upsert_accounts([acct("1", username="a"), acct("1", username="b")])
    assert get_node(store, "1")["username"] == "b"


# @spec STORE-008
def test_empty_account_batch_is_noop(store):
    store.upsert_accounts([])
    assert count_nodes(store) == 0


# @spec STORE-009
def test_upsert_accounts_does_not_touch_expansion_fields(store):
    store.upsert_accounts([acct("1")])
    store.mark_expanded("1", True)
    before = get_node(store, "1")
    store.upsert_accounts([acct("1", username="x")])
    after = get_node(store, "1")
    assert after["expandedAt"] == before["expandedAt"]
    assert after["expandComplete"] == before["expandComplete"]


# --- Edge upsert -------------------------------------------------------------

# @spec STORE-010
def test_edge_merge_is_directed_and_deduped(store):
    store.upsert_accounts([acct("1"), acct("2")])
    store.upsert_edges([("1", "2")])
    store.upsert_edges([("1", "2")])
    assert count_edges(store) == 1
    assert get_edge(store, "1", "2") is not None
    assert get_edge(store, "2", "1") is None  # direction preserved


# @spec STORE-011
def test_edge_with_missing_endpoint_is_dropped_and_logged(store, caplog):
    caplog.set_level(logging.WARNING)
    store.upsert_accounts([acct("1")])          # only the source exists
    store.upsert_edges([("1", "2")])            # dst "2" never upserted
    assert get_edge(store, "1", "2") is None
    assert get_node(store, "2") is None         # no half-created node
    assert any(r.levelno >= logging.WARNING for r in caplog.records)


# @spec STORE-012
def test_edge_firstseen_set_once(store):
    store.upsert_accounts([acct("1"), acct("2")])
    store.upsert_edges([("1", "2")])
    first = get_edge(store, "1", "2")["firstSeen"]
    store.upsert_edges([("1", "2")])
    assert get_edge(store, "1", "2")["firstSeen"] == first


# @spec STORE-013
def test_edge_lastseen_never_goes_backward(store):
    store.upsert_accounts([acct("1"), acct("2")])
    store.upsert_edges([("1", "2")])
    with store.driver.session() as s:
        s.run(
            "MATCH (:User{userId:'1'})-[r:FOLLOWS]->(:User{userId:'2'}) SET r.lastSeen=$f",
            f=FAR_FUTURE,
        )
    store.upsert_edges([("1", "2")])
    assert get_edge(store, "1", "2")["lastSeen"] == FAR_FUTURE


# @spec STORE-014
def test_self_loop_is_skipped(store):
    store.upsert_accounts([acct("1")])
    store.upsert_edges([("1", "1")])
    assert count_edges(store) == 0


# @spec STORE-015
def test_empty_edge_batch_is_noop(store):
    store.upsert_accounts([acct("1"), acct("2")])
    store.upsert_edges([])
    assert count_edges(store) == 0


# --- Expansion frontier ------------------------------------------------------

# @spec STORE-016
def test_mark_expanded_overwrites_expandedat(store):
    store.upsert_accounts([acct("1")])
    store.mark_expanded("1", True)
    assert get_node(store, "1")["expandedAt"] is not None
    with store.driver.session() as s:
        s.run("MATCH (u:User{userId:'1'}) SET u.expandedAt=$f", f=FAR_FUTURE)
    store.mark_expanded("1", True)
    # overwritten with current time, NOT max() -> strictly less than the future value
    assert get_node(store, "1")["expandedAt"] < FAR_FUTURE


# @spec STORE-017
def test_mark_expanded_errors_on_missing_node(store):
    # Specific type, not bare Exception — otherwise a missing method would
    # falsely satisfy this. The store raises ValueError when the node is absent.
    with pytest.raises(ValueError):
        store.mark_expanded("does-not-exist", True)
    assert get_node(store, "does-not-exist") is None  # did not create it


# @spec STORE-020
def test_mark_expanded_sets_complete_flag(store):
    store.upsert_accounts([acct("1")])
    store.mark_expanded("1", False)
    assert get_node(store, "1")["expandComplete"] is False
    store.mark_expanded("1", True)
    assert get_node(store, "1")["expandComplete"] is True


# --- Cross-cutting invariants ------------------------------------------------

# @spec STORE-018
def test_one_clock_per_batch(store):
    store.upsert_accounts([acct("1"), acct("2"), acct("3")])
    stamps = {get_node(store, u)["firstSeen"] for u in ("1", "2", "3")}
    assert len(stamps) == 1  # all rows in one batch share a single timestamp


# @spec STORE-019
def test_lastseen_ge_firstseen_for_nodes_and_edges(store):
    store.upsert_accounts([acct("1"), acct("2")])
    n = get_node(store, "1")
    assert n["lastSeen"] >= n["firstSeen"]
    store.upsert_edges([("1", "2")])
    e = get_edge(store, "1", "2")
    assert e["lastSeen"] >= e["firstSeen"]
