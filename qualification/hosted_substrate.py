"""Bind qualification receipts to the public GitHub-hosted substrate declaration."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess

from qualification.validate_portable_launch_packet import canonical_digest

ROOT = Path(__file__).resolve().parents[1]
PROFILE_REF = "qualification/hosted-substrate-profiles.json"
RECEIPT_SCHEMA = ROOT / "qualification/run-receipt.schema.json"


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], stderr=subprocess.DEVNULL)


def resolve_binding(commit: str, profile_id: str, *, check_runner: bool = False) -> dict[str, str]:
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or git("rev-parse", "HEAD").decode().strip() != commit:
        raise ValueError("substrate profile commit must be the full checked-out Git HEAD")
    declaration = json.loads(git("show", f"{commit}:{PROFILE_REF}"))
    if declaration["schema_version"] != 1 or profile_id not in declaration["profile_ids"]:
        raise ValueError("unknown hosted substrate profile")
    runner = declaration["runner"]
    if check_runner:
        release = platform.freedesktop_os_release()
        actual = (
            os.environ.get("GITHUB_ACTIONS"),
            os.environ.get("RUNNER_OS"),
            os.environ.get("RUNNER_ARCH"),
            release.get("ID"),
            release.get("VERSION_ID"),
        )
        expected = ("true", runner["os"], runner["arch"], runner["distribution"], runner["version"])
        if actual != expected:
            raise ValueError("runtime does not match the declared GitHub-hosted substrate")
    return {
        "profile_id": profile_id,
        "profile_commit": commit,
        "profile_digest": canonical_digest({
            "schema_version": declaration["schema_version"], "id": profile_id, "runner": runner,
        }),
    }


def validate_receipt(receipt: dict, binding: dict[str, str]) -> None:
    from jsonschema.exceptions import ValidationError
    from jsonschema.validators import validator_for

    schema = json.loads(RECEIPT_SCHEMA.read_bytes())
    try:
        validator_for(schema)(schema).validate(receipt)
    except ValidationError as error:
        raise ValueError(f"run receipt schema mismatch at {error.json_path}: {error.validator}") from None
    if receipt["substrate"] != binding or receipt["task"]["source_commit"] != binding["profile_commit"]:
        raise ValueError("receipt does not match the checked-out task and substrate binding")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit", help="full checked-out Git commit")
    parser.add_argument("profile_id")
    parser.add_argument("--check-runner", action="store_true")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    try:
        binding = resolve_binding(args.commit, args.profile_id, check_runner=args.check_runner)
        if args.receipt is None:
            print(binding["profile_digest"])
        else:
            validate_receipt(json.loads(args.receipt.read_bytes()), binding)
            print("PASS run receipt schema and hosted substrate binding")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
