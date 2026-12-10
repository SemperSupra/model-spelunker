#!/usr/bin/env python3
"""Validate a portable qualification launch packet against local contract inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


from qualification.run_task import tree_digest

ROOT=Path(__file__).resolve().parents[1]


def canonical_digest(value: object) -> str:
    payload=json.dumps(value,sort_keys=True,separators=(",",":")).encode("utf-8")
    return "sha256:"+hashlib.sha256(payload).hexdigest()


def read(path: Path) -> dict:
    value=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value,dict):
        raise ValueError(f"{path}: expected JSON object")
    return value


def validate_harness_realization_binding(actor: dict, repository_root: Path) -> None:
    """Bind optional harness build/target realization without changing v1 receipts.

    The actor's full candidate metadata already enters configuration_digest.
    This additional check prevents a referenced realization profile from drifting.
    """
    harness=actor.get("harness") or {}
    binding=harness.get("realization")
    if binding is None:
        return
    if not isinstance(binding,dict):
        raise ValueError("harness realization binding must be an object")
    if set(binding)!={"profile_ref","profile_digest"}:
        raise ValueError("harness realization binding requires profile_ref and profile_digest")
    ref=binding["profile_ref"]
    digest=binding["profile_digest"]
    if not isinstance(ref,str) or not ref.startswith("qualification/harness-realizations/") or not ref.endswith(".json"):
        raise ValueError("harness realization reference must be a repository qualification profile")
    if not isinstance(digest,str) or len(digest)!=71 or not digest.startswith("sha256:"):
        raise ValueError("harness realization digest must be sha256")
    root=repository_root.resolve()
    target=(root/ref).resolve()
    if root not in target.parents or ".." in Path(ref).parts:
        raise ValueError("harness realization path escapes repository")
    value=read(target)
    if value.get("record_type")!="harness-realization-profile" or value.get("schema_version")!=1:
        raise ValueError("unsupported harness realization profile")
    identity=value.get("harness") or {}
    if identity.get("name")!=harness.get("name"):
        raise ValueError("harness realization name mismatch")
    actual=canonical_digest(value)
    if actual!=digest:
        raise ValueError(f"harness realization profile digest mismatch: {actual} != {digest}")


def validate_packet(
    packet: dict,
    schema: dict | None,
    task_dir: Path,
    actor_profile: Path,
    substrate_profile: Path,
) -> tuple[dict, dict, dict]:
    task=read(task_dir/"task.json")
    actor=read(actor_profile)
    substrate=read(substrate_profile)

    required_top={"schema_version","launch_id","task","actor","substrate","authority","limits","credentials","outputs"}
    if set(packet) != required_top:
        missing=sorted(required_top-set(packet))
        extra=sorted(set(packet)-required_top)
        raise ValueError(f"launch packet shape mismatch: missing={missing} extra={extra}")
    if packet.get("schema_version") != 1:
        raise ValueError("unsupported launch packet schema_version")

    if schema is not None:
        import jsonschema
        jsonschema.Draft7Validator(schema).validate(packet)

    if packet["task"]["profile_ref"] != (task_dir/"task.json").as_posix():
        raise ValueError("task profile_ref does not match supplied task package")
    actual_task_digest=tree_digest(task_dir)
    if packet["task"]["package_digest"] != actual_task_digest:
        raise ValueError(
            f"task package digest mismatch: {packet['task']['package_digest']} != {actual_task_digest}"
        )

    if packet["actor"]["profile_ref"] != actor_profile.as_posix():
        raise ValueError("actor profile_ref does not match supplied actor profile")

    validate_harness_realization_binding(actor, ROOT)

    if packet["substrate"]["profile_ref"] != substrate_profile.as_posix():
        raise ValueError("substrate profile_ref does not match supplied substrate profile")
    actual_substrate_digest=canonical_digest(substrate)
    if packet["substrate"]["profile_digest"] != actual_substrate_digest:
        raise ValueError(
            f"substrate profile digest mismatch: {packet['substrate']['profile_digest']} "
            f"!= {actual_substrate_digest}"
        )

    if packet["authority"]["profile_ref"] != actor["authority_profile"]:
        raise ValueError("authority profile disagrees with configured actor")

    required_tools=sorted(f"tool:{name}" for name in task.get("projected_tools") or [])
    if sorted(packet["authority"]["tool_refs"]) != required_tools:
        raise ValueError("launch tool refs disagree with task projection")

    actor_tools=sorted(f"tool:{name}" for name in actor.get("toolset") or [])
    if actor_tools != required_tools:
        raise ValueError("configured actor toolset disagrees with task projection")

    if packet["limits"]["wall_seconds"] != task["limits"]["wall_seconds"]:
        raise ValueError("launch wall limit disagrees with task package")

    forbidden_fragments=("GITHUB_WORKSPACE","RUNNER_TEMP","github.run_id","docker pull","docker create")
    serialized=json.dumps(packet,sort_keys=True)
    for fragment in forbidden_fragments:
        if fragment in serialized:
            raise ValueError(f"venue-specific launch content is prohibited: {fragment}")

    return task, actor, substrate


def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument("packet",type=Path)
    parser.add_argument("--schema",type=Path,default=Path("qualification/portable-launch-packet.schema.json"))
    parser.add_argument("--task-dir",type=Path,required=True)
    parser.add_argument("--actor-profile",type=Path,required=True)
    parser.add_argument("--substrate-profile",type=Path,required=True)
    args=parser.parse_args()

    packet=read(args.packet)
    schema=read(args.schema)
    task,actor,substrate=validate_packet(
        packet,
        schema,
        args.task_dir,
        args.actor_profile,
        args.substrate_profile,
    )

    print(
        "PASS portable launch packet "
        f"{packet['launch_id']} task={task['id']} actor={actor['id']} substrate={substrate['id']}"
    )
    return 0


if __name__=="__main__":
    raise SystemExit(main())
