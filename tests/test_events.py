import pytest
from pydantic import ValidationError

from loom.events import (
    encode_event,
    next_event_id,
    parse_event,
    parse_jsonl,
)


def beat(t=0.0, seq=1, **kw):
    payload = {"seq": seq, "kind": "note", "text": "hello", "tokens": 10}
    payload.update(kw)
    return {"id": f"e{seq + 1:06d}", "session_time": t, "type": "beat", "payload": payload}


class TestEnvelope:
    def test_round_trip(self):
        event = parse_event(beat(session_time := 12.5))
        assert event.id == "e000002"
        assert event.session_time == session_time
        assert event.payload.text == "hello"
        assert encode_event(event) == encode_event(parse_event(encode_event(event)))

    def test_unknown_type_rejected(self):
        with pytest.raises(ValidationError):
            parse_event({"id": "e000001", "session_time": 0, "type": "teleport", "payload": {}})

    def test_bad_id_format(self):
        with pytest.raises(ValidationError):
            parse_event({"id": "evt-1", "session_time": 0, "type": "beat", "payload": beat()["payload"]})

    def test_extra_payload_fields_rejected(self):
        p = beat()["payload"] | {"sneaky": 1}
        with pytest.raises(ValidationError):
            parse_event({"id": "e000001", "session_time": 0, "type": "beat", "payload": p})

    def test_negative_session_time_rejected(self):
        with pytest.raises(ValidationError):
            parse_event({"id": "e000001", "session_time": -1, "type": "beat", "payload": beat()["payload"]})

    def test_all_eleven_types_parse(self):
        samples = {
            "beat": {"seq": 1, "kind": "decision", "text": "t", "tokens": 1},
            "tool_call": {"call_id": "c000001", "tool": "Bash", "summary": "ls"},
            "tool_result": {"call_id": "c000001", "ok": True, "duration_ms": 5},
            "edit_proposal": {"proposal_id": "p000001", "path": "a.ts", "hunks": [], "added": 0, "removed": 0},
            "approval_request": {"request_id": "a000001", "tier": 2, "tool": "Edit", "summary": "a.ts"},
            "approval_response": {"request_id": "a000001", "action": "allow"},
            "plan_update": {"steps": [{"id": "s1", "title": "x", "status": "pending"}]},
            "context_usage": {"tokens": 1, "budget": 10, "segments": {"sys": 1}},
            "checkpoint": {"checkpoint_id": "k000001", "event_id": "e000001"},
            "whisper": {"whisper_id": "w000001", "text": "hi"},
            "mode_change": {"mode": "pair"},
        }
        for i, (etype, payload) in enumerate(samples.items(), start=1):
            event = parse_event({"id": f"e{i:06d}", "session_time": float(i), "type": etype, "payload": payload})
            assert event.type == etype

    def test_invalid_mode_rejected(self):
        with pytest.raises(ValidationError):
            parse_event({"id": "e000001", "session_time": 0, "type": "mode_change", "payload": {"mode": "yolo"}})

    def test_parse_jsonl_skips_blank_lines_and_reports_line_numbers(self):
        good = parse_event(beat(seq=1))
        text = "\n" + encode_event(good) + "\n\n"
        assert [e.id for e in parse_jsonl(text)] == ["e000002"]
        with pytest.raises(ValueError, match="line 1"):
            parse_jsonl("not json\n")


def test_next_event_id():
    assert next_event_id(None) == "e000001"
    assert next_event_id("e000041") == "e000042"
