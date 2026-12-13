# my-harness / LOOM

A cockpit for AI coding agents — an instrument panel, not a chat log.
Think "Claude Code, but the UI shows the work": the file being touched, the live
plan, pending approvals, and a compressed beats transcript. Runs as a **web
page (React)** or a terminal UI (Textual) over the same driver core.

## Web cockpit (React)

The browser renders the five zones; the Python process runs the driver and
holds the API key. One WebSocket (`/ws`) streams the typed JSONL events; the
client mirrors `loom/state.py` with a TS reducer and renders with React.

```bash
# one-time: build the frontend (output goes to loom/web/static)
npm --prefix web install && npm --prefix web run build

# run (driver: llm with your NVIDIA/OpenAI-compatible key, or the fake demo)
uv run loom --web --driver llm --mode steer
# → http://127.0.0.1:8000  (type the task in the header, press Start)

# approvals: y / n / a keys or buttons; p pauses; 1/2/3 switches mode
# whispers: the composer sends them; tier-3 tools open a blocking modal

# frontend dev mode (hot reload, proxies /ws to :8000)
uv run loom --web &            # backend
npm --prefix web run dev       # → http://localhost:5173
```

Components: `web/src/components/` — `ThreadPane` (beats/tool stream),
`LatticePane` (plan), `QueuePane` (approval rail), `FocusPane` (file + ghost
edit), `StatusBar` (tokens/context gauge/mode), `ApprovalModal` (tier 3),
`Composer` (whispers). `web/src/reducer.ts` replays the event stream.

## Architecture

```
            JSONL (typed events)          AppState
LLMDriver ────────────────────────▶ reducer ────▶ Textual UI      Web UI (React)
(or FakeAgent)                     (pure         (render only,    /ws → reducer.ts →
  any OpenAI-compatible             function)     never thinks)    React components
  endpoint
```

- `loom/events.py` — 11 typed events (pydantic), JSONL in/out
- `loom/state.py` — pure reducer: events → AppState (no IO, no rendering)
- `loom/driver/` — `AgentDriver` protocol; `FakeAgent` (scripted demo) and
  `LLMDriver` (real agent loop over any OpenAI-compatible chat endpoint)
- `loom/tools.py` — generic toolbelt: read_file, list_dir, write_file,
  edit_file, bash, plan — with tiered risk (0 read · 2 write/exec · 3 destructive)
- `loom/ui/` — one-screen cockpit: FOCUS · LATTICE/QUEUE · THREAD · STATUS

## Run the demo (no API key, no LLM)

```bash
uv sync                # or: pip install -e .
uv run loom --demo --speed 8      # 5-min scripted session at 8× speed
uv run loom --headless            # replay + state summary, no TUI
uv run pytest -q                  # full test suite
```

## Run against a real model (NVIDIA Nemotron or any OpenAI-compatible API)

```bash
export LOOM_API_KEY=nvapi-...                 # or NVIDIA_API_KEY
# optional — these defaults target NVIDIA NIM:
export LOOM_BASE_URL=https://integrate.api.nvidia.com/v1
export LOOM_MODEL=nvidia/nemotron-3.5-super-vl-120b-a12b

# see which model ids your key can actually use (providers retire models often):
uv run loom --driver llm --list-models

uv run loom --driver llm "fix the failing auth test in src/auth.ts"
```

API errors (404/410 = unknown/retired model) are reported as a beat in the
THREAD pane instead of crashing; run `--list-models` and pass `--model <id>`.

Any OpenAI-compatible endpoint works the same way — point `LOOM_BASE_URL` at
OpenAI, Mistral, a local vLLM/Ollama server, and set `LOOM_MODEL`.

### Autonomy dial (also keys `1`/`2`/`3` at runtime)

- `--mode watch` — agent auto-approves reads/writes/commands; destructive (T3)
  still requires you (full-screen modal)
- `--mode steer` (default) — writes and commands queue in the rail; you batch
  them with `y`/`n`/`a` while the UI keeps rendering
- `--mode pair` — same, plus tighter interaction; use whispers to redirect

### Keys

`Tab` cycle panes · `y/n` apply/reject ghost edit · `a` always-allow ·
`v` queue detail · `w` whisper composer · `p` pause/resume ·
`Esc` close composer · `Esc Esc` timeline scrubber (`↑/↓` walk checkpoints, `b` fork) ·
`d` change ledger (one diff view) · `u` undo last ledger entry ·
`n` narration density (full/beats/silent) · `1/2/3` mode · `q` quit

Below 90 columns the layout collapses to a single column (FOCUS + THREAD);
below 60 it goes chat-only (THREAD + status bar). `NO_COLOR=1` strips all
color; glyphs carry the meaning.

Approvals block the *tool execution* in the driver, never the UI: tiers 1–2
sit in the rail, tier 3 opens a modal. Denied actions are reported back to the
model as failed tool results.

## Safety notes

`bash` runs in your project root with your user's permissions. Destructive
patterns (rm -rf, git push --force, …) are classified tier 3 and always
require the modal — but review commands yourself; the classifier is a heuristic.
