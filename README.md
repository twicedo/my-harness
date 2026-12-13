# LOOM

A terminal UI cockpit for AI coding agents — an instrument panel, not a chat log.

The UI renders a typed JSONL event stream; it never talks to a model directly.
A pure reducer turns events into `AppState`; rendering is strictly separate.

Work in progress — milestones M0 (schema, reducer, FakeAgent driver, demo session)
through M5 (polish) are being built on `vibe/` branches.
