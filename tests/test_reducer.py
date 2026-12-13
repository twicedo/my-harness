import copy

from loom.events import parse_event
from loom.state import AppState, reduce, replay, undo_last


def ev(i, t, payload, time=0.0):
    return parse_event({"id": f"e{i:06d}", "session_time": time, "type": t, "payload": payload})


def tool_call(i=1, call_id="c000001", file="src/auth.ts", time=1.0):
    return ev(i, "tool_call", {"call_id": call_id, "tool": "Read", "summary": file, "file": file}, time)


def test_initial_state_is_quiet():
    s = AppState()
    assert s.focus_path is None
    assert s.queue == []
    assert s.ghost is None
    assert s.mode == "watch"
    assert s.started is False


def test_reduce_does_not_mutate_input():
    s0 = AppState()
    snapshot = copy.deepcopy(s0)
    reduce(s0, tool_call())
    assert s0 == snapshot


def test_focus_follows_tool_file():
    s = reduce(AppState(), tool_call(time=5))
    assert s.focus_path == "src/auth.ts"
    assert s.session_time == 5.0
    s2 = reduce(s, ev(2, "edit_proposal", {"proposal_id": "p000001", "path": "src/token.ts", "hunks": [{"old": "a", "new": "b"}], "added": 1, "removed": 1}))
    assert s2.focus_path == "src/token.ts"
    assert s2.focus_modified is True


def test_tool_call_without_file_keeps_focus():
    s = reduce(AppState(), tool_call())
    s2 = reduce(s, ev(2, "tool_call", {"call_id": "c000002", "tool": "Bash", "summary": "npm test", "file": None}))
    assert s2.focus_path == "src/auth.ts"


def test_edit_proposal_shows_ghost_until_response():
    s = reduce(AppState(), ev(1, "edit_proposal", {"proposal_id": "p000001", "path": "src/auth.ts", "hunks": [{"old": "a", "new": "b"}], "added": 1, "removed": 1}))
    s = reduce(s, ev(2, "approval_request", {"request_id": "a000001", "tier": 2, "tool": "Edit", "summary": "src/auth.ts", "proposal_id": "p000001"}))
    assert s.ghost is not None and s.ghost_request_id == "a000001"
    s = reduce(s, ev(3, "approval_response", {"request_id": "a000001", "action": "allow"}))
    assert s.ghost is None
    assert s.added == 1 and s.removed == 1
    assert s.ledger[0]["path"] == "src/auth.ts"


def test_ghost_reject_discards_without_ledger():
    s = reduce(AppState(), ev(1, "edit_proposal", {"proposal_id": "p000001", "path": "f", "hunks": [], "added": 3, "removed": 2}))
    s = reduce(s, ev(2, "approval_request", {"request_id": "a000001", "tier": 2, "tool": "Edit", "summary": "f", "proposal_id": "p000001"}))
    s = reduce(s, ev(3, "approval_response", {"request_id": "a000001", "action": "deny"}))
    assert s.ghost is None
    assert s.ledger == [] and s.added == 0


def test_tier1_and_2_queue_fifo_and_never_block():
    s = AppState()
    for i in (1, 2):
        s = reduce(s, ev(i, "approval_request", {"request_id": f"a{i:06d}", "tier": 1, "tool": "Bash", "summary": f"cmd{i}"}))
    assert [q.request_id for q in s.queue] == ["a000001", "a000002"]
    assert s.pending_modal is None
    s = reduce(s, ev(3, "approval_response", {"request_id": "a000001", "action": "allow"}))
    assert [q.request_id for q in s.queue] == ["a000002"]


def test_tier3_escalates_to_modal():
    s = reduce(AppState(), ev(1, "approval_request", {"request_id": "a000001", "tier": 3, "tool": "Bash", "summary": "rm -rf node_modules"}))
    assert s.queue == []
    assert s.pending_modal is not None
    s = reduce(s, ev(2, "approval_response", {"request_id": "a000001", "action": "deny"}))
    assert s.pending_modal is None


def test_always_allow_records_pattern():
    s = reduce(AppState(), ev(1, "approval_request", {"request_id": "a000001", "tier": 1, "tool": "Bash", "summary": "npm test"}))
    s = reduce(s, ev(2, "approval_response", {"request_id": "a000001", "action": "always_allow"}))
    assert "Bash" in s.always_allow


def test_plan_snapshot_replaces_whole_tree():
    s = reduce(AppState(), ev(1, "plan_update", {"steps": [{"id": "s1", "title": "a", "status": "active"}]}))
    s = reduce(s, ev(2, "plan_update", {"steps": [
        {"id": "s1", "title": "a", "status": "done", "elapsed_s": 3.0},
        {"id": "s2", "title": "b", "status": "active"},
    ]}))
    assert [step.status for step in s.plan] == ["done", "active"]


def test_context_usage_and_token_history():
    s = reduce(AppState(), ev(1, "context_usage", {"tokens": 100, "budget": 200, "segments": {"sys": 50, "tools": 50}}))
    s = reduce(s, ev(2, "beat", {"seq": 1, "kind": "note", "text": "x", "tokens": 20}, time=9))
    assert s.context.tokens == 100
    assert s.token_history == [(0.0, 100), (9.0, 120)]


def test_checkpoints_accumulate():
    s = reduce(AppState(), ev(1, "checkpoint", {"checkpoint_id": "k000001", "event_id": "e000001", "label": "start"}))
    s = reduce(s, ev(2, "checkpoint", {"checkpoint_id": "k000002", "event_id": "e000001"}))
    assert len(s.checkpoints) == 2


def test_whisper_registered_then_delivered_updates_in_place():
    s = reduce(AppState(), ev(1, "whisper", {"whisper_id": "w000001", "text": "hi"}))
    assert s.whispers[0].delivered is False
    s = reduce(s, ev(2, "whisper", {"whisper_id": "w000001", "text": "hi", "delivered": True, "delivered_at": 4.0}))
    assert len(s.whispers) == 1 and s.whispers[0].delivered is True
    assert s.thread[-1].kind == "whisper_delivered"


def test_mode_change():
    s = reduce(AppState(), ev(1, "mode_change", {"mode": "pair"}))
    assert s.mode == "pair"


def test_beats_append_to_thread_and_beats():
    s = AppState()
    for i in range(1, 4):
        s = reduce(s, ev(i, "beat", {"seq": i, "kind": "decision", "text": f"b{i}"}, time=float(i)))
    assert len(s.beats) == 3 and len(s.thread) == 3
    assert s.beats[2].text == "b3"


def test_replay_full_session_shape():
    events = [
        tool_call(1, time=1),
        ev(2, "tool_result", {"call_id": "c000001", "ok": True, "duration_ms": 100, "tokens": 50}, time=2),
        ev(3, "edit_proposal", {"proposal_id": "p000001", "path": "f", "hunks": [], "added": 2, "removed": 1}, time=3),
        ev(4, "approval_request", {"request_id": "a000001", "tier": 2, "tool": "Edit", "summary": "f", "proposal_id": "p000001"}, time=4),
        ev(5, "approval_response", {"request_id": "a000001", "action": "allow"}, time=5),
    ]
    s = replay(events)
    assert s.session_time == 5
    assert s.focus_path == "f"
    assert s.added == 2 and s.removed == 1
    assert len(s.thread) == 5


def test_undo_last_pops_ledger():
    s = reduce(AppState(), ev(1, "edit_proposal", {"proposal_id": "p000001", "path": "f", "hunks": [], "added": 5, "removed": 2}))
    s = reduce(s, ev(2, "approval_request", {"request_id": "a000001", "tier": 2, "tool": "Edit", "summary": "f", "proposal_id": "p000001"}))
    s = reduce(s, ev(3, "approval_response", {"request_id": "a000001", "action": "allow"}))
    s2 = undo_last(s)
    assert s2.ledger == []
    assert s2.added == 0 and s2.removed == 0
    assert s.added == 5


def test_invalid_payload_kind_fails_at_parse_time():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        parse_event({"id": "e000001", "session_time": 0, "type": "beat", "payload": {"seq": 0, "kind": "nope", "text": ""}})
