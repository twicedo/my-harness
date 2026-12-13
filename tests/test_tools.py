from pathlib import Path

from loom.tools import classify_tier, execute


def test_read_and_list(tmp_path: Path):
    (tmp_path / "a.txt").write_text("hello")
    (tmp_path / "sub").mkdir()
    r = execute("read_file", {"path": "a.txt"}, tmp_path)
    assert r.ok and r.output == "hello" and r.tier == 0 and r.file == "a.txt"
    r = execute("list_dir", {"path": "."}, tmp_path)
    assert r.ok and "a.txt" in r.output and "sub/" in r.output


def test_write_and_edit(tmp_path: Path):
    r = execute("write_file", {"path": "x.py", "content": "a\nb\n"}, tmp_path)
    assert r.ok and r.added == 2 and r.removed == 0 and r.hunks
    r = execute("edit_file", {"path": "x.py", "old": "b", "new": "bb"}, tmp_path)
    assert r.ok and r.added == 1 and r.removed == 1
    assert (tmp_path / "x.py").read_text() == "a\nbb\n"
    r = execute("edit_file", {"path": "x.py", "old": "nope", "new": "z"}, tmp_path)
    assert not r.ok and "not found" in r.output
    assert (tmp_path / "x.py").read_text() == "a\nbb\n"


def test_tiers_and_destructive_detection():
    assert classify_tier("read_file", {}) == 0
    assert classify_tier("list_dir", {}) == 0
    assert classify_tier("plan", {"steps": []}) == 0
    assert classify_tier("bash", {"command": "npm test"}) == 2
    assert classify_tier("bash", {"command": "rm -rf /"}) == 3
    assert classify_tier("bash", {"command": "git push --force origin main"}) == 3
    assert classify_tier("write_file", {"path": "f"}) == 2
    assert classify_tier("edit_file", {"path": "f"}) == 2


def test_bash_captures_output_and_exit(tmp_path: Path):
    r = execute("bash", {"command": "echo hi && exit 3"}, tmp_path)
    assert not r.ok and "hi" in r.output
    r = execute("bash", {"command": "echo ok"}, tmp_path)
    assert r.ok and "ok" in r.output


def test_execute_errors_come_back_as_failed_results(tmp_path: Path):
    r = execute("read_file", {"path": "missing.txt"}, tmp_path)
    assert not r.ok and "missing" in r.output.lower() or "Error" in r.output or "No such" in r.output
    r = execute("bash", {"command": "exit 1"}, tmp_path)
    assert not r.ok
