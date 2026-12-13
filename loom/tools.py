"""Generic agent toolbelt: file, shell, and planning tools with tiered risk.

Tier 0 = read-only (never blocks) · Tier 2 = write/execute (approval per mode)
Tier 3 = destructive (always a blocking modal).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path

READ_LIMIT = 20000
BASH_TIMEOUT_S = 120

DESTRUCTIVE_PATTERNS = (
    "rm -rf", "rm -fr", "rm -r /", "mkfs", "dd if=", "sudo rm",
    "git push --force", "git push -f", "chmod -R 777 /", "> /dev/sd",
    "DROP TABLE", "shutdown", "reboot", ":(){:|:&};:",
)

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file. Prefer over bash cat.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List a directory's entries.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "default": "."}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a file with full content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Replace one exact occurrence of old with new in a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old": {"type": "string"},
                    "new": {"type": "string"},
                },
                "required": ["path", "old", "new"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "Run a shell command in the project root. Use for tests, builds, git.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plan",
            "description": "Publish or update the step plan. Call early, update as you go.",
            "parameters": {
                "type": "object",
                "properties": {
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "status": {"type": "string", "enum": ["pending", "active", "done"]},
                            },
                            "required": ["title", "status"],
                        },
                    }
                },
                "required": ["steps"],
            },
        },
    },
]

WRITING_TOOLS = {"write_file", "edit_file"}


@dataclass
class Outcome:
    ok: bool
    output: str
    tier: int
    file: str | None = None
    added: int = 0
    removed: int = 0
    hunks: list[dict] | None = None


def classify_tier(name: str, args: dict) -> int:
    if name in ("read_file", "list_dir", "plan"):
        return 0
    if name == "bash":
        cmd = args.get("command", "")
        low = cmd.lower()
        if any(p.lower() in low for p in DESTRUCTIVE_PATTERNS):
            return 3
        return 2
    if name in WRITING_TOOLS:
        return 2
    return 2


def _summary(name: str, args: dict) -> str:
    if name == "bash":
        return args.get("command", "")
    if name in WRITING_TOOLS or name == "read_file":
        return args.get("path", "")
    if name == "list_dir":
        return args.get("path", ".")
    if name == "plan":
        return f"{len(args.get('steps', []))} steps"
    return name


def execute(name: str, args: dict, root: Path) -> Outcome:
    try:
        return _execute(name, args, root)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as e:
        return Outcome(ok=False, output=f"{type(e).__name__}: {e}", tier=classify_tier(name, args))


def _execute(name: str, args: dict, root: Path) -> Outcome:
    if name == "read_file":
        path = _resolve(root, args["path"])
        text = path.read_text(encoding="utf-8", errors="replace")
        truncated = len(text) > READ_LIMIT
        return Outcome(
            ok=True,
            output=text[:READ_LIMIT] + ("\n…[truncated]" if truncated else ""),
            tier=0,
            file=args["path"],
        )

    if name == "list_dir":
        path = _resolve(root, args.get("path", "."))
        entries = sorted(
            (p.name + ("/" if p.is_dir() else "") for p in path.iterdir()),
        )
        return Outcome(ok=True, output="\n".join(entries) or "(empty)", tier=0, file=args.get("path", "."))

    if name == "write_file":
        path = _resolve(root, args["path"])
        old_text = path.read_text(encoding="utf-8") if path.exists() else ""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(args["content"], encoding="utf-8")
        removed = len(old_text.splitlines()) if old_text else 0
        added = len(args["content"].splitlines())
        return Outcome(
            ok=True,
            output=f"wrote {args['path']} ({added} lines)",
            tier=2,
            file=args["path"],
            added=added,
            removed=removed,
            hunks=[{"old": old_text, "new": args["content"]}] if old_text else [{"old": "", "new": args["content"]}],
        )

    if name == "edit_file":
        path = _resolve(root, args["path"])
        old_text = path.read_text(encoding="utf-8", errors="replace")
        old, new = args["old"], args["new"]
        if old not in old_text:
            return Outcome(ok=False, output=f"pattern not found in {args['path']}", tier=2, file=args["path"])
        updated = old_text.replace(old, new, 1)
        path.write_text(updated, encoding="utf-8")
        removed = len(old.splitlines())
        added = len(new.splitlines())
        return Outcome(
            ok=True,
            output=f"edited {args['path']} (+{added} −{removed})",
            tier=2,
            file=args["path"],
            added=added,
            removed=removed,
            hunks=[{"old": old, "new": new}],
        )

    if name == "bash":
        cmd = args["command"]
        proc = subprocess.run(
            cmd, check=False, shell=True, cwd=root, capture_output=True, text=True, timeout=BASH_TIMEOUT_S
        )
        output = (proc.stdout + proc.stderr).strip()
        if len(output) > READ_LIMIT:
            output = output[:READ_LIMIT] + "\n…[truncated]"
        return Outcome(
            ok=proc.returncode == 0,
            output=output or f"(exit {proc.returncode}, no output)",
            tier=classify_tier("bash", args),
        )

    if name == "plan":
        return Outcome(ok=True, output="plan updated", tier=0)

    return Outcome(ok=False, output=f"unknown tool {name}", tier=2)


def _resolve(root: Path, raw: str) -> Path:
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = root / p
    return p.resolve()


def args_json(args: dict) -> str:
    return json.dumps(args, separators=(",", ":"))


def execute_bash_cancellable(
    cmd: str, root: Path, timeout_s: int, registry: dict, call_id: str
) -> Outcome:
    """Run bash in its own process group and register it for cancellation."""
    try:
        proc = subprocess.Popen(
            cmd,
            shell=True,
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except (OSError, ValueError) as e:
        return Outcome(ok=False, output=f"{type(e).__name__}: {e}", tier=2)
    registry[call_id] = proc
    try:
        out, err = proc.communicate(timeout=timeout_s)
        output = (out + err).strip()
        if len(output) > READ_LIMIT:
            output = output[:READ_LIMIT] + "\n…[truncated]"
        return Outcome(
            ok=proc.returncode == 0,
            output=output or f"(exit {proc.returncode}, no output)",
            tier=2,
        )
    except subprocess.TimeoutExpired:
        kill_bash(proc)
        return Outcome(ok=False, output="stopped: bash timeout", tier=2)
    finally:
        registry.pop(call_id, None)


def kill_bash(proc: subprocess.Popen) -> None:
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except (ProcessLookupError, OSError):
            pass
