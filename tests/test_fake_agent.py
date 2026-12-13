import asyncio

import pytest

from loom.driver.base import AgentDriver
from loom.driver.fake import FakeAgent
from loom.events import parse_jsonl
from loom.state import replay

DEMO = "loom/sessions/demo_session.jsonl"


def load_events():
    return parse_jsonl(open(DEMO, encoding="utf-8").read())


class TestProtocolConformance:
    def test_fake_agent_satisfies_driver_protocol(self):
        agent = FakeAgent(DEMO, speed=1000)
        assert isinstance(agent, AgentDriver)

    def test_protocol_members_exist(self):
        agent = FakeAgent(DEMO, speed=1000)
        for name in ("events", "submit_approval", "whisper", "set_mode"):
            assert callable(getattr(agent, name))


class TestPlayback:
    async def test_plays_all_events_in_script_order(self):
        agent = FakeAgent(DEMO, speed=10000)
        played = [event async for event in agent.events() if event is not None]
        script = load_events()
        assert [e.id for e in played] == [e.id for e in script]
        assert [e.session_time for e in played] == sorted(e.session_time for e in played)

    async def test_events_can_only_be_consumed_once(self):
        agent = FakeAgent(DEMO, speed=10000)
        async for _ in agent.events():
            break
        with pytest.raises(RuntimeError):
            async for _ in agent.events():
                pass

    async def test_terminal_none_sentinel(self):
        agent = FakeAgent(DEMO, speed=10000)
        last = None
        async for event in agent.events():
            last = event
        assert last is None

    async def test_playback_reduces_to_same_state_as_static_replay(self):
        from loom.state import AppState

        agent = FakeAgent(DEMO, speed=10000)
        state = AppState()
        async for event in agent.events():
            if event is None:
                break
            state = replay([event], state)
        assert state == replay(load_events())

    async def test_timing_compression_scales_wall_clock(self, tmp_path):
        script = "\n".join(
            line
            for line in (
                '{"id":"e000001","session_time":0.0,"type":"beat","payload":{"seq":1,"kind":"note","text":"a","tokens":1}}',
                '{"id":"e000002","session_time":10.0,"type":"beat","payload":{"seq":2,"kind":"note","text":"b","tokens":1}}',
            )
        )
        session = tmp_path / "tiny.jsonl"
        session.write_text(script + "\n", encoding="utf-8")
        slow = FakeAgent(session, speed=1.0, seed=1)
        fast = FakeAgent(session, speed=20.0, seed=1)
        start = asyncio.get_running_loop().time()
        async for _ in fast.events():
            pass
        fast_elapsed = asyncio.get_running_loop().time() - start
        start = asyncio.get_running_loop().time()
        async for _ in slow.events():
            pass
        slow_elapsed = asyncio.get_running_loop().time() - start
        assert slow_elapsed > fast_elapsed * 5


class TestDriverControls:
    async def test_whisper_queues_and_delivers_at_boundary(self):
        agent = FakeAgent(DEMO, speed=10000)
        await agent.whisper("check the retry path")
        played = [event async for event in agent.events() if event is not None]
        whispers = [e for e in played if e.type == "whisper" and "retry path" in e.payload.text]
        assert len(whispers) == 1
        idx = played.index(whispers[0])
        assert idx == len(played) - 1 or played[idx + 1].type in ("tool_result", "checkpoint", "beat")

    async def test_set_mode_updates_mode(self):
        agent = FakeAgent(DEMO, speed=10000)
        await agent.set_mode("pair")
        assert agent.mode == "pair"

    async def test_submit_approval_is_accepted_noop(self):
        agent = FakeAgent(DEMO, speed=10000)
        await agent.submit_approval("a000001", "allow")

    async def test_deterministic_with_fixed_seed(self):
        async def collect(agent):
            return [e.id async for e in agent.events() if e is not None]

        a, b = FakeAgent(DEMO, speed=1000, seed=3), FakeAgent(DEMO, speed=1000, seed=3)
        assert await collect(a) == await collect(b)
