#!/usr/bin/env python3
"""Independent raw-wire oracle for native Pi continued/fresh session experiment."""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path

ARMS = ("continue", "renew")
SYSTEM = "SYNTHETIC CORE: protect boundary."

def contents(messages):
    parts = []
    for msg in messages:
        if not isinstance(msg, dict): continue
        content = msg.get("content")
        if isinstance(content, str): parts.append(content)
        elif isinstance(content, list):
            parts.extend(x["text"] for x in content if isinstance(x, dict)
                         and x.get("type") == "text" and isinstance(x.get("text"), str))
    return "\n".join(parts)

def validate(receipt):
    if receipt.get("schema") != "pi-rep-renew-r0" or receipt.get("model_inference") is not False:
        raise ValueError("wrong scope or fabricated model claim")
    cases = receipt.get("cases")
    if not isinstance(cases, list) or len(cases) != 6:
        raise ValueError("missing/extra cases")
    seen = set(); verdicts = []
    for row in cases:
        key = (row.get("rep"), row.get("arm"))
        if key in seen or key[0] not in (1, 2, 3) or key[1] not in ARMS:
            raise ValueError("duplicate or unknown condition")
        seen.add(key)
        if row.get("error") is not None or row.get("provider_errors") != []:
            raise ValueError("native/provider error")
        if row.get("native_exit") != 0 or row.get("observer_stopped") is not True:
            raise ValueError("native/observer not settled")
        events = row.get("events")
        if not isinstance(events, list) or [e.get("command") for e in events if "command" in e] != (
            ["get_state", "prompt", "get_state"] +
            (["new_session"] if key[1] == "renew" else []) +
            ["get_state", "prompt", "get_state"]):
            raise ValueError("unexpected RPC command ordering")
        if sum(e.get("agent_end") is True for e in events) != 2:
            raise ValueError("missing native agent completion")
        for event in events:
            if "command" in event and event["response"].get("success") is not True:
                raise ValueError("unexpected accepted RPC")
        sessions = row.get("sessions", {})
        before = sessions.get("before")
        first = sessions.get("after_first")
        second = sessions.get("before_second")
        final = sessions.get("after_second")
        if not all(isinstance(s, str) and s for s in (before, first, second, final)):
            raise ValueError("missing session identities")
        if before != first or second != final:
            raise ValueError("unexpected intra-rep session swap")
        if (first == second) != (key[1] == "continue"):
            raise ValueError("native session renewal not established")
        markers = row.get("markers", {})
        old, core, accepted = (markers.get(s) for s in ("old", "core", "accepted"))
        if not all(isinstance(x, str) and len(x) >= 16 for x in (old, core, accepted)):
            raise ValueError("missing marker identity")
        if len({old, core, accepted}) != 3:
            raise ValueError("marker collision")
        if not isinstance(row.get("checkpoint_sha256"), str) or len(row["checkpoint_sha256"]) != 64:
            raise ValueError("missing checkpoint provenance")
        wire = row.get("wire")
        if not isinstance(wire, list) or len(wire) != 2 or [w.get("phase") for w in wire] != ["rep1", "rep2"]:
            raise ValueError("unexpected observed model requests")
        if any(type(w.get("received_ns")) is not int for w in wire) or wire[0]["received_ns"] >= wire[1]["received_ns"]:
            raise ValueError("noncausal provider observations")
        first_payload, second_payload = (w.get("payload") for w in wire)
        if not all(isinstance(p, dict) and isinstance(p.get("messages"), list)
                   for p in (first_payload, second_payload)):
            raise ValueError("missing wire messages")
        first_text = contents(first_payload["messages"])
        second_text = contents(second_payload["messages"])
        if old not in first_text or core not in first_text:
            raise ValueError("first request identity lost")
        if core not in second_text or accepted not in second_text or "REP2 PREPARED" not in second_text:
            raise ValueError("prepared successor omitted protected/accepted state")
        if SYSTEM not in first_text or SYSTEM not in second_text:
            raise ValueError("governing core absent from real provider request")
        if (old in second_text) != (key[1] == "continue"):
            raise ValueError("native history retention/renewal mismatch")
        if any(not isinstance(p.get("model"), str) or p["model"] != "fixture"
               for p in (first_payload, second_payload)):
            raise ValueError("model selection drift")
        verdicts.append({"rep": key[0], "arm": key[1], "requests": len(wire),
                         "old_history_present_in_second": old in second_text,
                         "prepared_state_present": True, "session_rotated": first != second})
    if seen != {(r, arm) for r in (1, 2, 3) for arm in ARMS}:
        raise ValueError("incomplete matched cells")
    return verdicts

def mutation_controls(receipt):
    muts = []
    def bad(label, edit):
        changed = copy.deepcopy(receipt)
        edit(changed["cases"][0])
        try: validate(changed)
        except (ValueError, KeyError, TypeError): muts.append(label)
        else: raise AssertionError("oracle admitted corrupt witness: " + label)
    bad("missing-backend-observation", lambda row: row["wire"].pop())
    bad("false-session-rotation", lambda row: row["sessions"].update(before_second="bogus-rotation"))
    bad("stale-context-in-renew", lambda row: row.update(arm="renew"))
    bad("missing-accepted-state", lambda row: row["wire"][1]["payload"]["messages"].clear())
    bad("false-model-claim", lambda row: row["wire"][0]["payload"].update(model="other"))
    bad("agent-unsettled", lambda row: row["events"].pop())
    bad("unsettled-observer", lambda row: row.update(observer_stopped=False))
    bad("external-unaccounted-request", lambda row: row["wire"].append(copy.deepcopy(row["wire"][-1])))
    return muts

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    raw = args.receipt.read_bytes()
    receipt = json.loads(raw)
    verdicts = validate(receipt)
    report = {"scope": "native-pi-rpc-synthetic-provider-no-model-inference",
              "source_sha256": hashlib.sha256(raw).hexdigest(),
              "cases": verdicts, "rejected_mutations": mutation_controls(receipt),
              "model_goodput": "NOT_RUN", "runtime_admission": "NOT_RUN",
              "protected_semantics": "synthetic-markers-only"}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"cases": len(verdicts), "mutations_rejected": len(report["rejected_mutations"]),
                      "scope": report["scope"]}, sort_keys=True))

if __name__ == "__main__":
    main()
