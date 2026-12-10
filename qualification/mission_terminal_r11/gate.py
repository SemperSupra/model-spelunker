#!/usr/bin/env python3
"""R11 archival terminalization falsifier for exact R10-A Pi tool-effect evidence.

Experimental independent reviewer, NOT a production admission gate.
Does not import the candidate owner, Pi runtime, or R10-A reviewer.
"""
import argparse
import copy
import hashlib
import io
import json
import tarfile
from pathlib import Path

ARCHIVE_SHA256 = "b19804f69900d97a8666ed7b3a5e67665b0f82ba7618e35f23856724b2e50947"
ORIGINAL_SOURCE = ("def sum_positive(values):\n"
                   "    total = 0\n"
                   "    for value in values:\n"
                   "        if value > 0:\n"
                   "            total -= value\n"
                   "    return total\n\n"
                   "def label(value):\n"
                   "    return \"positive\" if value > 0 else \"nonpositive\"\n")
CORRECT_SOURCE = ORIGINAL_SOURCE.replace("            total -= value\n", "            total += value\n", 1)
ARMS = ("valid", "valid", "wrong_nonce", "wrong_target", "wrong_replacement", "duplicate", "missing_tool")
ACCEPT = (True, True, False, False, False, True, False)

def digest(value):
    return hashlib.sha256(value).hexdigest()

def exact_dict(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key")
        out[key] = value
    return out

def load_archive(path):
    raw = path.read_bytes()
    if digest(raw) != ARCHIVE_SHA256:
        raise ValueError("unapproved original archive bytes")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        members = archive.getmembers()
        if {m.name for m in members} != {"observations.json", "independent-verdict.json"}:
            raise ValueError("unapproved archive member set")
        if len(members) != 2 or any(not m.isfile() or m.size <= 0 or m.size > 200000 for m in members):
            raise ValueError("unbounded or nonregular archive member")
        source = {}
        for member in members:
            payload = archive.extractfile(member).read()
            source[member.name] = (json.loads(payload, object_pairs_hook=exact_dict), payload)
    return source["observations.json"], source["independent-verdict.json"]

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def evaluate(observations, verdict, source_receipt_sha256):
    require(observations.get("schema") == "r10-native-pi-typed-tool/v1", "native schema mismatch")
    require(observations.get("actor") == "@earendil-works/pi-coding-agent@1.6.0", "actor identity mismatch")
    require(observations.get("provider") == "synthetic-openai-stream", "provider identity mismatch")
    require(type(observations.get("real_model_calls")) is int and observations["real_model_calls"] == 0,
            "inference misattributed")
    require(observations.get("provider_live") is True and observations.get("provider_stopped") is True,
            "provider lifecycle incomplete")
    require(verdict.get("evidence_complete") is True and verdict.get("errors") == [], "original oracle incomplete")
    require(verdict.get("raw_receipt_sha256") == source_receipt_sha256, "original oracle/source join missing")
    require(verdict.get("original_task_attempts") == 7 and
            verdict.get("accepted_original_task_attempts") == 3 and
            verdict.get("actual_native_tool_invocations") == 7 and
            verdict.get("real_model_inference_calls") == 0, "original task/call ledger drift")
    cases = observations.get("cases")
    decisions = verdict.get("rows")
    require(isinstance(cases, list) and isinstance(decisions, list) and len(cases) == len(decisions) == 7,
            "case cardinality drift")
    all_posts = observations.get("synthetic_provider_requests")
    require(isinstance(all_posts, list) and len(all_posts) == 14, "provider ledger incomplete")
    statuses = []
    total_tools = 0
    for n, (row, decided) in enumerate(zip(cases, decisions)):
        arm, accepted = ARMS[n], ACCEPT[n]
        cid = f"c{n}-{arm}"
        require(row.get("case") == cid and row.get("arm") == arm and
                decided.get("case") == cid and decided.get("arm") == arm,
                "case/critic identity mismatch")
        require(decided.get("passed") is True and decided.get("task_accepted") is accepted and
                decided.get("errors") == [], "original independent task verdict changed")
        require(type(row.get("native_exit")) is int and row["native_exit"] == 0,
                "observed native exit behavior drift")
        require(row.get("original_source_sha256") == digest(ORIGINAL_SOURCE.encode()) and
                row.get("grant_source_sha256") == digest(ORIGINAL_SOURCE.encode()),
                "source/grant provenance changed")
        final = CORRECT_SOURCE if accepted else ORIGINAL_SOURCE
        require(row.get("source_final") == final and row.get("source_final_sha256") == digest(final.encode()),
                "source output bytes mismatch")
        require(row.get("git_status") == ("M src/ledger.py" if accepted else ""),
                "workspace scope mismatch")
        require(type(row.get("elapsed_wall_seconds")) in (int, float) and row["elapsed_wall_seconds"] > 0,
                "case elapsed missing")
        effect = row.get("owner_receipt")
        require((isinstance(effect, dict) and effect.get("after_sha256") == digest(CORRECT_SOURCE.encode()))
                if accepted else effect is None, "effect checkpoint divergence")
        trace = row.get("tool_invocations")
        posts = row.get("provider_requests")
        require(isinstance(trace, list) and isinstance(posts, list) and len(posts) == 2,
                "native provider continuation missing")
        require([p.get("case_id") for p in posts] == [cid, cid] and
                [p.get("ordinal") for p in posts] == [1, 2], "provider call order mismatch")
        require(posts[0].get("tool_registered_on_first_request") is (arm != "missing_tool"),
                "tool registration observation mismatch")
        require([p for p in all_posts if p.get("case_id") == cid] == posts,
                "provider ledger/case mismatch")
        require(decided.get("observed_native_tool_invocations") == len(trace) and
                decided.get("synthetic_provider_posts") == len(posts),
                "native/independent event count disagreement")
        if arm == "duplicate":
            require(len(trace) == 2 and sorted(x.get("result", {}).get("reason") for x in trace)
                    == ["ALREADY_APPLIED", "APPLIED"], "duplicate tool effect mismatch")
        elif arm == "missing_tool":
            require(len(trace) == 0, "unexpected tool effect without registration")
        elif accepted:
            require(len(trace) == 1 and trace[0].get("result", {}).get("reason") == "APPLIED" and
                    trace[0].get("exit") == 0, "accepted tool effect not observed")
        else:
            require(len(trace) == 1 and trace[0].get("result", {}).get("status") == "HOLD" and
                    trace[0].get("exit") != 0, "denied tool call masquerades as success")
        if accepted:
            require(posts[1].get("saw_returned_tool_result") is True,
                    "accepted tool effect lacks provider continuation")
        total_tools += len(trace)
        statuses.append({"case_id": cid, "native_exit_zero": True,
                         "independent_task_accepted": accepted,
                         "terminal": "ACCEPT" if accepted else "HOLD"})
    require(total_tools == 7 and sum(x["terminal"] == "ACCEPT" for x in statuses) == 3,
            "tool/accepted outcome aggregate mismatch")
    return {"schema": "crystallization-r11-exit-vs-acceptance/v1",
            "source_original_run": 48059224645,
            "original_archive_sha256": ARCHIVE_SHA256,
            "source_receipt_sha256": source_receipt_sha256,
            "native_exit_zero_count": 7,
            "native_exit_zero_but_task_held": 4,
            "original_accepted_task_attempts": 3,
            "real_model_calls": 0,
            "independent_external_gate_required": True,
            "comparability": "NO_MODEL_GOODPUT_OR_PRODUCTION_ADMISSION_CLAIM",
            "rows": statuses}

def adversarial_controls(observations, verdict, obs_sha):
    controls = []
    for label in ("oracle_acceptance_forged", "oracle_source_join", "native_exit_only",
                  "actual_source_reverted", "changed_extra_path", "effect_receipt_removed",
                  "unregistered_tool_fabricated", "tool_trace_suppressed", "denied_tool_success",
                  "case_omitted", "case_duplicated", "model_call_fabrication",
                  "provider_lifecycle_hidden", "tool_order_corrupt", "unknown_cost_zero"):
        o, v = copy.deepcopy(observations), copy.deepcopy(verdict)
        first = o["cases"][0]
        if label == "oracle_acceptance_forged": v["rows"][2]["task_accepted"] = True
        elif label == "oracle_source_join": v["raw_receipt_sha256"] = "0" * 64
        elif label == "native_exit_only": o["cases"][2]["owner_receipt"] = dict(first["owner_receipt"])
        elif label == "actual_source_reverted": first["source_final"] = ORIGINAL_SOURCE
        elif label == "changed_extra_path": first["git_status"] = "M README.md\nM src/ledger.py"
        elif label == "effect_receipt_removed": first["owner_receipt"] = None
        elif label == "unregistered_tool_fabricated": o["cases"][6]["tool_invocations"] = [dict(first["tool_invocations"][0])]
        elif label == "tool_trace_suppressed": first["tool_invocations"] = []
        elif label == "denied_tool_success": o["cases"][2]["tool_invocations"][0]["result"]["status"] = "RESULT"
        elif label == "case_omitted": o["cases"].pop()
        elif label == "case_duplicated": o["cases"].append(copy.deepcopy(first))
        elif label == "model_call_fabrication": o["real_model_calls"] = 1
        elif label == "provider_lifecycle_hidden": o["provider_stopped"] = False
        elif label == "tool_order_corrupt": first["provider_requests"][1]["ordinal"] = 1
        elif label == "unknown_cost_zero": first["elapsed_wall_seconds"] = 0
        try:
            evaluate(o, v, obs_sha)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            controls.append({"name": label, "rejected": True, "reason": str(error)[:100]})
        else:
            controls.append({"name": label, "rejected": False})
    require(all(x["rejected"] for x in controls), "adversarial review escaped")
    return controls

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    (obs, raw_obs), (verdict, raw_verdict) = load_archive(args.archive)
    report = evaluate(obs, verdict, digest(raw_obs))
    report["original_oracle_sha256"] = digest(raw_verdict)
    report["adversarial_controls"] = adversarial_controls(obs, verdict, digest(raw_obs))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("R11_TERMINAL_GATE=" + json.dumps({k: v for k, v in report.items()
                                            if k not in ("rows", "adversarial_controls")}, sort_keys=True))
    print("R11_ADVERSARIAL_REJECTED=" + str(len(report["adversarial_controls"])))

if __name__ == "__main__":
    main()
