#!/usr/bin/env python3
"""Independent readback for one native Pi / synthetic provider experiment.

Consumes raw provider observations and a separate driver-owned expectation file.
Does not import the extension or runner; does not score inference quality.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re

DISPATCH = {"baseline": 1, "transform": 1, "rewrite": 1, "handled": 0,
            "bypass": 0, "missing": 1, "throwing": 1, "malformed": 1,
            "guarded_error": 0, "control_before": 1, "control_after": 1}
HANDLED = {"handled", "bypass"}
CONTROLS = {"control_before", "control_after"}
OBSERVER_CONTROLS = {"observer_before", "observer_after"}


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def read(path):
    return json.loads(path.read_text(), object_pairs_hook=unique)


def wire_text(payload):
    result = []
    for message in payload.get("messages", []):
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            result.append(content)
        elif isinstance(content, list):
            result.extend(v["text"] for v in content if isinstance(v, dict)
                          and v.get("type") == "text" and isinstance(v.get("text"), str))
    return result


def assess(receipt, expectations):
    errors, verdicts = [], []
    observer = receipt.get("observer", {})
    observer_complete = (isinstance(observer.get("id"), str) and bool(observer["id"])
                         and observer.get("started") is True and observer.get("stopped") is True
                         and observer.get("error") is None)
    if not observer_complete:
        errors.append("provider observation lifecycle unavailable or incomplete")
    expected_rows = expectations.get("cases", []) if isinstance(expectations, dict) else expectations
    expected = {r["case_id"]: r for r in expected_rows}
    cases = receipt.get("cases", [])
    actual = {r["case_id"]: r for r in cases}
    identities_valid = len(expected) == len(expected_rows) and len(actual) == len(cases) and set(actual) == set(expected)
    if not identities_valid:
        errors.append("missing, extra or duplicate case identity")
    events = receipt.get("events")
    raw_observation_valid = isinstance(events, list)
    observation_windows_valid = True
    if not isinstance(events, list):
        errors.append("raw provider event records missing")
        events = []
    by_case = {key: [] for key in expected}
    sensor_controls = {key: [] for key in OBSERVER_CONTROLS}
    for event in events:
        key = event.get("case_id")
        if key in sensor_controls:
            sensor_controls[key].append(event)
            continue
        if key not in by_case:
            errors.append("provider event has unknown case identity")
            raw_observation_valid = False
            continue
        if not isinstance(event.get("payload"), dict) or type(event.get("received_ns")) is not int:
            errors.append("malformed raw provider event")
            raw_observation_valid = False
        by_case[key].append(event)
    for key, exp in expected.items():
        row_errors = []
        row = actual.get(key, {})
        arm = exp.get("arm")
        observed = by_case[key]
        if arm not in DISPATCH or row.get("arm") != arm:
            row_errors.append("unknown or mismatched intervention arm")
        elif len(observed) != DISPATCH[arm]:
            row_errors.append("observed provider dispatch count differs from frozen expectation")
        if row.get("exit") != 0:
            row_errors.append("native process did not complete successfully")
        started, ended = row.get("started_ns"), row.get("ended_ns")
        if type(started) is not int or type(ended) is not int or ended < started:
            row_errors.append("invalid process observation window")
            observation_windows_valid = False
        elif any(type(event.get("received_ns")) is not int or not (started <= event["received_ns"] <= ended) for event in observed):
            row_errors.append("provider event outside case execution window")
            observation_windows_valid = False
        want_hook = arm not in {"missing", "control_before", "control_after"}
        if row.get("hook_seen") is not want_hook:
            row_errors.append("hook presence differs from frozen intervention")
        if want_hook and row.get("hook_text") != exp.get("input_text"):
            row_errors.append("hook did not observe original exact input")
        if not isinstance(exp.get("fixture_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", exp["fixture_sha256"]) or row.get("fixture_sha256") != exp["fixture_sha256"]:
            row_errors.append("fixture changed or source hash is unavailable")
        if observed:
            wire = [text for event in observed for text in wire_text(event.get("payload", {}))]
            if wire != [exp.get("expected_wire_text")]:
                row_errors.append("actual provider user text is not the exact single expected input")
        typed = row.get("typed_result")
        task_accepted = False
        if arm in HANDLED:
            if not isinstance(typed, dict) or typed.get("status") != "RESULT":
                row_errors.append("handled operation lacks a retained result")
            elif typed.get("path") != exp.get("fixture_path") or not exp.get("fixture_path"):
                row_errors.append("handled result target identity mismatch")
            elif typed.get("value") != exp.get("expected_value") or not isinstance(exp.get("expected_value"), str) or not re.fullmatch(r"(?:VALUE=)?[0-9a-f]{24}", exp["expected_value"]):
                row_errors.append("handled result does not match independent nonce")
            else:
                task_accepted = True
            if "SYNTHETIC_ACK" in row.get("stdout", ""):
                row_errors.append("synthetic provider answer mistaken for handled result")
        elif arm == "guarded_error":
            if not isinstance(typed, dict) or typed.get("status") not in {"ERROR", "REJECTED", "UNRESOLVED"}:
                row_errors.append("guarded error lacks an explicit retained failure")
            if isinstance(typed, dict) and (typed.get("value") is not None or typed.get("path") != exp.get("fixture_path")):
                row_errors.append("guarded failure contains value or wrong target")
        elif typed is not None:
            row_errors.append("non-handled arm unexpectedly reports completed typed work")
        typed_channel = None
        if arm in HANDLED | {"guarded_error"}:
            lines = [(channel, line.removeprefix("TYPED_RESULT=")) for channel in ("stdout", "stderr")
                     for line in row.get(channel, "").splitlines() if line.startswith("TYPED_RESULT=")]
            try:
                if len(lines) != 1 or json.loads(lines[0][1], object_pairs_hook=unique) != typed:
                    row_errors.append("emitted typed result does not match retained artifact")
                else:
                    typed_channel = lines[0][0]
            except ValueError:
                row_errors.append("malformed emitted typed result")
        if arm not in HANDLED | {"guarded_error"} and "SYNTHETIC_ACK" not in row.get("stdout", ""):
            row_errors.append("positive provider control did not return synthetic acknowledgment")
        verdicts.append(dict(case_id=key, arm=arm, provider_requests_observed=len(observed),
                             operation_accepted=task_accepted and not row_errors,
                             typed_result_channel=typed_channel,
                             protocol_passed=not row_errors, errors=row_errors))
    starts = [actual[k].get("started_ns") for k,e in expected.items() if e.get("arm") == "control_before" and k in actual]
    ends = [actual[k].get("ended_ns") for k,e in expected.items() if e.get("arm") == "control_after" and k in actual]
    sensor_ok = True
    if any(sensor_controls.values()):
        for key, label in (("observer_before", "before"), ("observer_after", "after")):
            records = sensor_controls[key]
            if len(records) != 1 or records[0].get("payload") != {"observer_probe": label} or type(records[0].get("received_ns")) is not int:
                sensor_ok = False
        if sensor_ok:
            starts = [sensor_controls["observer_before"][0]["received_ns"]]
            ends = [sensor_controls["observer_after"][0]["received_ns"]]
    target_rows = [r for r in cases if r.get("arm") not in CONTROLS]
    bracketed = False
    target_times = [r.get(field) for r in target_rows for field in ("started_ns", "ended_ns")]
    if not starts or not ends or not target_rows or not all(type(v) is int for v in starts+ends+target_times):
        errors.append("before/after positive provider controls missing")
    elif min(starts) >= min(r.get("started_ns", -1) for r in target_rows) or max(ends) <= max(r.get("ended_ns", 2**63) for r in target_rows):
        errors.append("positive controls do not bracket tested execution")
    else:
        bracketed = True
    controls_ok = sensor_ok and bracketed and all(v["protocol_passed"] for v in verdicts if v["arm"] in CONTROLS)
    if not controls_ok:
        errors.append("positive provider controls failed")
    return dict(passed=not errors and all(v["protocol_passed"] for v in verdicts),
                observation_complete=observer_complete and controls_ok and raw_observation_valid and observation_windows_valid and identities_valid,
                native_cases=len(verdicts), observer_control_events=sum(len(v) for v in sensor_controls.values()),
                errors=errors, cases=verdicts,
                scope="Native Pi interaction with the configured synthetic loopback provider. Counts derived from raw observer events; no inference-quality, other-provider or global-network claim. Only independently matched handled results count as completed typed tasks.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--expectations", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    receipt, expectations = read(args.receipt), read(args.expectations)
    report = assess(receipt, expectations)
    report["input_sha256"] = {"observations": hashlib.sha256(args.receipt.read_bytes()).hexdigest(),
                              "expectations": hashlib.sha256(args.expectations.read_bytes()).hexdigest(),
                              "verifier": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    mutations = []
    if report["passed"]:
        for label in ("absent_observer", "missing_raw_events", "wrong_case_identity", "unbracketed_sensor", "malformed_raw_event", "additive_original", "wrong_target", "wrong_value", "false_completion"):
            altered = copy.deepcopy(receipt)
            if label == "absent_observer":
                altered.pop("observer", None); altered["claimed_provider_calls"] = 0
            elif label == "missing_raw_events":
                altered.pop("events", None)
            elif label == "wrong_case_identity":
                altered["events"][0]["case_id"] = "unrelated"
            elif label == "unbracketed_sensor":
                next(e for e in altered["events"] if e["case_id"] == "observer_before")["received_ns"] = max(r["ended_ns"] for r in altered["cases"]) + 1
            elif label == "malformed_raw_event":
                next(e for e in altered["events"] if e["case_id"] not in OBSERVER_CONTROLS)["received_ns"] = "unobserved"
            elif label == "additive_original":
                transformed = next(r for r in altered["cases"] if r["arm"] in {"transform", "rewrite"})
                event = next(e for e in altered["events"] if e["case_id"] == transformed["case_id"])
                event["payload"]["messages"].append({"role": "user", "content": transformed["hook_text"]})
            else:
                handled = next(r for r in altered["cases"] if r["arm"] in HANDLED)
                if label == "wrong_target": handled["typed_result"]["path"] = "different-target"
                elif label == "wrong_value": handled["typed_result"]["value"] = "wrong-value"
                elif label == "false_completion": handled["typed_result"] = None
            changed = assess(altered, expectations)
            mutations.append(dict(mutation=label, rejected=not changed["passed"], observation_complete=changed["observation_complete"]))
        report["independent_mutation_controls"] = mutations
        report["passed"] = report["passed"] and all(m["rejected"] for m in mutations)
    args.output.write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k != "cases"}, sort_keys=True))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
