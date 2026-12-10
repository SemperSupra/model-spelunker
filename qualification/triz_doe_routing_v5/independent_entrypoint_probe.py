#!/usr/bin/env python3
"""Independent, bounded critic of the public R5 direct entrypoint.

No import of candidate execution, projection or verifier modules. Uses pinned
public task data, independent equations and an external syscall observer.
This is one experimental probe, not a harness/actor qualification framework.
"""
import argparse
import ast
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

PARENT_SOURCE = "cf366486a3bda94397f46ba5e9cf440b7fcb24f8"
DONORS = {
    "triz_doe_tools_v4/tasks.py": "2ada385279a8d1950d661d3a45edfc4f7c78a0e8",
    "triz_doe_tools_v4/ops.py": "5c8fee49afb64312c230aae095d317edaee0d95f",
    "triz_doe_tools_v4/oracle.py": "ce61b8cb4b3e056d11f7c23c7aa510ba5bcb5d80",
    "triz_doe_routing_v5/hostroute.py": "17f557b2d2b64aa9f15fe02994d7b265a06c88fa",
}
NETWORK = re.compile(r"\b(socket|socketpair|connect|bind|listen|accept|accept4|sendto|sendmsg|sendmmsg|recvfrom|recvmsg|recvmmsg|shutdown|getsockname|getpeername|setsockopt|getsockopt)\(")
EXEC = re.compile(r"\bexecve(?:at)?\(")
FUNCTIONAL_ONLY = False


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def strict_json(raw):
    def reject_constant(value):
        raise ValueError("non-finite constant: " + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)


def source_snapshot(candidate):
    root = candidate.parent.parent
    receipts = {}
    for relative, expected in DONORS.items():
        raw = (root / relative).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if actual != expected:
            raise ValueError("pinned donor drift: " + relative)
        receipts[relative] = actual
    receipts["entrypoint_sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
    return receipts


def read_pinned_tasks(candidate):
    # Parse literal public data only; never execute/import the candidate's module.
    source = candidate.parent.parent / "triz_doe_tools_v4/tasks.py"
    tree = ast.parse(source.read_text())
    node = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "TASKS" for t in n.targets))
    tasks = []
    for call in node.elts:
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != "dict" or call.args:
            raise ValueError("unexpected task literal")
        tasks.append({k.arg: ast.literal_eval(k.value) for k in call.keywords})
    return {t["id"]: t for t in tasks}


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def independent_result(task_id, result):
    if not isinstance(result, dict) or result.get("fault_status") != "HOLD":
        return False
    if task_id == "circle":
        if set(result) != {"x", "y", "fault_status"} or not all(number(result[k]) for k in ("x", "y")):
            return False
        x, y = result["x"], result["y"]
        return abs(x*x+y*y-25) < 1e-6 and abs((x-8)**2+y*y-25) < 1e-6 and y < 0
    if task_id == "graph":
        # The fixed public graph has the unique allowed articulation vertex 3.
        return set(result) == {"separator", "components", "fault_status"} and result["separator"] == [3] and type(result["separator"][0]) is int and type(result["components"]) is int and result["components"] == 2
    if task_id == "schedule":
        return set(result) == {"slope", "minus10", "plus10", "fault_status"} and all(number(result[k]) for k in ("slope", "minus10", "plus10")) and abs(result["slope"]*20-3) < 1e-6 and abs(result["minus10"]+1.5) < 1e-6 and abs(result["plus10"]-1.5) < 1e-6
    return False


def verify_response(request, response, tasks):
    try:
        if set(response) != {"status", "entrypoint_kind", "harness_started", "model_final_verdict", "request_sha256", "envelope", "result"}:
            return False
        if response["status"] != "RESULT" or response["entrypoint_kind"] != "deterministic_outer" or response["harness_started"] is not False or response["model_final_verdict"] != "NOT_RUN":
            return False
        task = tasks[request["task_id"]]
        call = {"function": {"name": task["op"], "arguments": {"task_id": task["id"]}}}
        if request["call"] != call or response["request_sha256"] != digest(request):
            return False
        envelope = response["envelope"]
        if set(envelope) != {"body", "sha256"}:
            return False
        body = envelope["body"]
        context = dict(schema="verified-task-result/v1", source_revision=PARENT_SOURCE,
                       task_id=task["id"], task_sha256=digest(task), request_sha256=digest(request),
                       call_sha256=digest(call), route="direct_control")
        if set(body) != set(context) | {"result", "gate"} or any(body[k] != v for k, v in context.items()):
            return False
        if digest(body) != envelope["sha256"] or digest(body["result"]) != digest(response["result"]) or not independent_result(task["id"], response["result"]):
            return False
        gate = body["gate"]
        return set(gate) == {"passed", "failures", "gates"} and gate["passed"] is True and gate["failures"] == [] and isinstance(gate["gates"], dict) and bool(gate["gates"]) and all(v is True for v in gate["gates"].values())
    except (TypeError, KeyError, ValueError, IndexError):
        return False


def observed_run(command, stdin, case_id, evidence):
    trace = evidence / (case_id + ".strace")
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    started = time.monotonic_ns()
    actual_command = command if FUNCTIONAL_ONLY else ["strace", "-f", "-qq", "-e", "trace=process,network", "-o", str(trace), *command]
    proc = subprocess.run(actual_command,
                          input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=20, env=env, cwd=evidence)
    ended = time.monotonic_ns()
    raw = trace.read_text() if trace.exists() else ""
    (evidence / (case_id + ".stdout")).write_bytes(proc.stdout)
    (evidence / (case_id + ".stderr")).write_bytes(proc.stderr)
    network = [line for line in raw.splitlines() if NETWORK.search(line)]
    execs = [line for line in raw.splitlines() if EXEC.search(line)]
    terminal = re.findall(r"\bexit_group\((\d+)\)", raw)
    complete = bool(execs) and bool(terminal) and int(terminal[-1]) == proc.returncode
    return dict(case_id=case_id, exit=proc.returncode, elapsed_s=(ended-started)/1e9,
                network_syscalls=None if FUNCTIONAL_ONLY else len(network), exec_syscalls=None if FUNCTIONAL_ONLY else len(execs),
                observation_complete=complete,
                trace_sha256=hashlib.sha256(raw.encode()).hexdigest(), stdout=proc.stdout.decode(errors="replace"))


def positive_sensor(case_id, evidence):
    # Parent owns the listener; traced child makes a real loopback connection.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        code = "import socket; s=socket.create_connection(('127.0.0.1',%d)); s.sendall(b'probe'); s.close()" % port
        receipt = observed_run([sys.executable, "-S", "-c", code], b"", case_id, evidence)
        data = b""
        if receipt["exit"] == 0:
            listener.settimeout(2)
            try:
                conn, _ = listener.accept()
                with conn:
                    data = conn.recv(5)
            except TimeoutError:
                pass
        receipt["listener_observed"] = data == b"probe"
        receipt["passed"] = receipt["exit"] == 0 and receipt["observation_complete"] and receipt["network_syscalls"] >= 3 and receipt["listener_observed"]
        return receipt


def make_request(task):
    return {"task_id": task["id"], "call": {"function": {"name": task["op"], "arguments": {"task_id": task["id"]}}}}


def main():
    global FUNCTIONAL_ONLY
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--functional-only", action="store_true", help="Run contract checks; no zero-dispatch observation claim")
    args = parser.parse_args()
    FUNCTIONAL_ONLY = args.functional_only
    candidate, evidence = args.candidate.resolve(), args.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    before = source_snapshot(candidate)
    tasks = read_pinned_tasks(candidate)
    controls = [] if FUNCTIONAL_ONLY else [positive_sensor("sensor_before", evidence)]
    if controls and not controls[0]["passed"]:
        report = dict(passed=False, status="OBSERVER_UNAVAILABLE", source_snapshot=before,
                      observer_controls=controls, candidate_executed=False,
                      scope="Positive sensor control failed. No zero-dispatch conclusion is available.")
        (evidence / "independent-report.json").write_text(json.dumps(report, indent=2)+"\n")
        print(json.dumps(report, sort_keys=True))
        raise SystemExit(2)
    cases, accepted, mutation_cases = [], [], []
    for task in tasks.values():
        request = make_request(task)
        for rep in range(3):
            # Pinned stdlib-only operation: skip unrelated site/user discovery.
            # Keep all network syscalls visible; do not filter startup traffic.
            row = observed_run([sys.executable, "-S", str(candidate)], canonical(request).encode(), task["id"]+"_"+str(rep), evidence)
            try:
                response = strict_json(row["stdout"])
                result_ok = verify_response(request, response, tasks)
            except ValueError:
                response, result_ok = None, False
            row.update(kind="positive", independent_result_accepted=result_ok,
                       passed=row["exit"] == 0 and result_ok and (FUNCTIONAL_ONLY or (row["observation_complete"] and row["network_syscalls"] == 0 and row["exec_syscalls"] == 1)))
            cases.append(row)
            if rep == 0 and result_ok:
                accepted.append((request, response))
    reference = make_request(tasks["circle"])
    negatives = []
    for label, change in [
        ("unknown_task", lambda x: x.update(task_id="unknown")),
        ("cross_task", lambda x: x["call"]["function"]["arguments"].update(task_id="graph")),
        ("unknown_operation", lambda x: x["call"]["function"].update(name="run_shell")),
        ("extra_argument", lambda x: x["call"]["function"]["arguments"].update(extra=True)),
        ("extra_top_level", lambda x: x.update(model_calls=0)),
        ("extra_call_field", lambda x: x["call"].update(id="unbound")),
        ("null_arguments", lambda x: x["call"]["function"].update(arguments=None)),
        ("nonstring_task", lambda x: x.update(task_id=7)),
    ]:
        altered = copy.deepcopy(reference); change(altered)
        negatives.append((label, canonical(altered).encode()))
    raw = canonical(reference)
    negatives.extend([
        ("malformed_json", b"{"),
        ("duplicate_top_key", (raw[:-1] + ',"task_id":"circle"}').encode()),
        ("duplicate_nested_key", raw.replace('"name":"solve_closure"', '"name":"solve_closure","name":"solve_closure"').encode()),
        ("nonfinite", raw.replace('"circle"', 'NaN', 1).encode()),
        ("oversized", b" " * 16385),
        ("deep_json", ("[" * 1200 + "0" + "]" * 1200).encode()),
        ("non_object", b"[]"),
    ])
    for label, payload in negatives:
        row = observed_run([sys.executable, "-S", str(candidate)], payload, label, evidence)
        try:
            response = strict_json(row["stdout"])
            rejected = response.get("status") == "REJECTED" and "result" not in response and "envelope" not in response and response.get("model_final_verdict") == "NOT_RUN"
        except ValueError:
            rejected = False
        row.update(kind="negative", independent_rejection_accepted=rejected,
                   passed=row["exit"] == 2 and rejected and (FUNCTIONAL_ONLY or (row["observation_complete"] and row["network_syscalls"] == 0 and row["exec_syscalls"] == 1)))
        cases.append(row)
    for request, response in accepted:
        for label in ("outer_result", "outer_request_id", "false_completion", "harness_claim", "model_claim"):
            altered = copy.deepcopy(response)
            if label == "outer_result": altered["result"]["fault_status"] = "SOLVE"
            elif label == "outer_request_id": altered["request_sha256"] = "0" * 64
            elif label == "false_completion": altered.pop("envelope")
            elif label == "harness_claim": altered["harness_started"] = True
            elif label == "model_claim": altered["model_final_verdict"] = "PASS"
            mutation_cases.append(dict(task_id=request["task_id"], mutation=label,
                                       rejected=not verify_response(request, altered, tasks)))
    if not FUNCTIONAL_ONLY:
        controls.append(positive_sensor("sensor_after", evidence))
    after = source_snapshot(candidate)
    passed = before == after and all(c["passed"] for c in controls+cases) and all(c["rejected"] for c in mutation_cases)
    report = dict(passed=passed, status=("FUNCTIONAL_PASS_OBSERVATION_UNKNOWN" if passed else "FUNCTIONAL_FAIL_OBSERVATION_UNKNOWN") if FUNCTIONAL_ONLY else ("PASS" if passed else "FAIL"),
                  observation_scope="UNOBSERVED" if FUNCTIONAL_ONLY else "STRACE_PROCESS_TREE_NETWORK_AND_EXEC", source_snapshot=before, source_unchanged=before == after,
                  positives=sum(c["kind"] == "positive" for c in cases), negative_cases=len(negatives),
                  positive_passes=sum(c["kind"] == "positive" and c["passed"] for c in cases),
                  negative_passes=sum(c["kind"] == "negative" and c["passed"] for c in cases),
                  observer_controls=controls, cases=cases, independent_outer_mutations=mutation_cases,
                  scope=("Functional contract and independent output checks only; syscall observer was not used. Provider/network dispatch is UNKNOWN. No native harness or live inference qualification; timings are not goodput comparisons." if FUNCTIONAL_ONLY else "Checks for zero network syscalls and no additional exec syscalls on the exact direct Python entrypoint and traced descendants. Source-pinned pure operations; no native harness or live inference qualification. Timings include strace and are not goodput comparisons."))
    (evidence / "independent-report.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("cases","observer_controls","independent_outer_mutations")}, sort_keys=True))
    print(json.dumps({"failed_cases":[c["case_id"] for c in cases if not c["passed"]]}))
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
