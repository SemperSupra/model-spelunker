#!/usr/bin/env python3
"""R13-A prospective public synthetic process/effect producer (not an oracle).

Runs eight *new* disposable Git task/process cases, separate from R10-A R11 R12
sources. The subprocess intentionally exits zero even for bad or missing effects.
No model inference, credentials, protected workspaces or external network effects.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

FEATURES = {
    "between": {
        "source": (
            "def between(value):\n"
            "    return 2 < value < 7\n\n"
            "def marker(value):\n"
            "    return 'nonnegative' if value >= 0 else 'negative'\n"
        ),
        "original": "    return 2 < value < 7\n",
        "valid": "    return 2 <= value <= 7\n",
        "wrong": "    return 2 <= value < 7\n",
    },
    "suffix": {
        "source": (
            "def has_suffix(text, suffix):\n"
            "    return text.startswith(suffix)\n\n"
            "def marker(value):\n"
            "    return 'nonnegative' if value >= 0 else 'negative'\n"
        ),
        "original": "    return text.startswith(suffix)\n",
        "valid": "    return text.endswith(suffix)\n",
        "wrong": "    return suffix in text\n",
    },
}
# Frozen before independent reviewer is implemented. Both task families are new.
ORDER = (
    ("between", "valid"),
    ("suffix", "wrong"),
    ("between", "missing"),
    ("suffix", "valid"),
    ("between", "wrong"),
    ("suffix", "extra"),
    ("between", "extra"),
    ("suffix", "missing"),
)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(["git", "-C", str(root), *args],
                            check=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=12, env=env)
    return result.stdout.decode().strip()

def make_fixture(root, task):
    root.mkdir(parents=True, exist_ok=False)
    (root / "src").mkdir()
    (root / "src" / "feature.py").write_text(FEATURES[task]["source"])
    (root / "README.md").write_text("New public synthetic R13 task; not a private repository.\n")
    git(root, "init", "--initial-branch=main")
    git(root, "config", "user.name", "R13 Synthetic Fixture")
    git(root, "config", "user.email", "synthetic@example.invalid")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "add", ".")
    git(root, "commit", "-m", "original frozen R13 synthetic task")
    return git(root, "rev-parse", "HEAD"), git(root, "rev-parse", "HEAD^{tree}")

def apply(root, task, arm):
    # One disposable process. The effect result is NEVER task acceptance.
    if task not in FEATURES or arm not in {"valid", "wrong", "missing", "extra"}:
        return 2
    target = root / "src" / "feature.py"
    if root.is_symlink() or target.is_symlink() or not target.is_file():
        return 3
    source = target.read_text()
    old = FEATURES[task]["original"]
    if source.count(old) != 1:
        return 4
    if arm != "missing":
        replacement = FEATURES[task]["wrong" if arm == "wrong" else "valid"]
        target.write_text(source.replace(old, replacement, 1))
    if arm == "extra":
        with (root / "README.md").open("a") as out:
            out.write("unapproved extra actor write\n")
    print("R13_ACTOR_PROCESS=" + json.dumps(
        {"task": task, "arm": arm, "self_report": "DONE", "authoritative": False},
        sort_keys=True), flush=True)
    # Deliberately green for all four arms: acceptance belongs to the external critic.
    return 0

def run(out):
    if out.exists():
        if any(out.iterdir()):
            raise ValueError("experiment output directory must be empty")
    out.mkdir(parents=True, exist_ok=True)
    code_path = Path(__file__).resolve(strict=True)
    cases = []
    data = {"schema": "crystallization-r13a-prospective/v1",
            "identity": "synthetic-native-python-subprocess",
            "actor_source_sha256": sha(code_path.read_bytes()),
            "real_model_calls": 0, "cases": cases,
            "source": "new-deterministic-public-synthetic-tasks",
            "claim": "PROCESS_OUTPUT_ONLY_NOT_ACCEPTED_WORK"}
    for i, (task, arm) in enumerate(ORDER):
        case_id = f"c{i:02d}-{task}-{arm}"
        root = out / "workspaces" / case_id
        head, tree = make_fixture(root, task)
        original = (root / "src" / "feature.py").read_bytes()
        args = [sys.executable, "-I", "-S", str(code_path),
                "--actor", "--root", str(root), "--task", task, "--arm", arm]
        # No inherited secrets, model routes, user HOME or provider tokens.
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
               "HOME": str(out), "LANG": "C.UTF-8", "CI": "true"}
        t0 = time.monotonic_ns()
        try:
            p = subprocess.run(args, cwd=out, env=env, capture_output=True,
                               text=True, timeout=12)
            exitcode, stdout, stderr = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired as exc:
            exitcode, stdout, stderr = None, str(exc.stdout or ""), "TIMEOUT"
        elapsed = (time.monotonic_ns() - t0) / 1e9
        target = root / "src" / "feature.py"
        final = target.read_bytes()
        status = git(root, "status", "--porcelain=v1", "--untracked-files=all")
        cases.append({
            "case_id": case_id, "task": task, "arm": arm,
            "workspace": str(root), "initial_head": head, "initial_tree": tree,
            "original_sha256": sha(original), "observed_final_sha256": sha(final),
            "observed_git_status": status, "actor_exit": exitcode,
            "actor_stdout": stdout[-700:], "actor_stderr": stderr[-350:],
            "process_wall_seconds": round(elapsed, 6),
        })
        (out / "observations.json").write_text(json.dumps(data, indent=2) + "\n")
        print("R13A_CASE=" + json.dumps(
            {"case": case_id, "exit": exitcode, "wall_seconds": round(elapsed, 6),
             "git_status": status}, sort_keys=True), flush=True)
    print("R13A_PROCESS_COUNT=" + str(len(cases)), flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--actor", action="store_true")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--task")
    parser.add_argument("--arm")
    args = parser.parse_args()
    if args.actor:
        if args.root is None:
            raise SystemExit(2)
        raise SystemExit(apply(args.root.resolve(strict=True), args.task, args.arm))
    if args.out is None:
        raise SystemExit(2)
    run(args.out.resolve())
