"""Independent event-conservation oracle; imports no experiment driver code."""
import argparse
import copy
import hashlib
import json
import pathlib

ARMS = {"client_abort_off": (True, 1), "client_abort_on": (False, 3),
        "upstream_timeout_on": (True, 1)}

def verify(receipt):
    assert receipt["schema"] == "rep-capacity-native-ingress-r1"
    assert receipt["kind"] == "native-nginx-synthetic-backend"
    assert receipt["model_inference"] is False
    assert receipt["nginx_version"] and len(receipt["nginx_sha256"]) == 64
    rows = receipt["cases"]
    assert len(rows) == 9
    assert {(r["rep"], r["arm"]) for r in rows} == {
        (rep, arm) for rep in (1, 2, 3) for arm in ARMS}
    verdicts = []
    for row in rows:
        expected_overlap, probes = ARMS[row["arm"]]
        expected_offsets = [250_000_000, 1_000_000_000, 2_000_000_000] if row["arm"] == "client_abort_on" else [0]
        assert row["planned_probe_offsets_ns"] == expected_offsets
        assert row["error"] is None, row["error"]
        assert row["preflight_statuses"] == [200, 200]
        assert row["backend_running_before_release"] is True
        assert row["after_terminal_status"] == 200
        assert hashlib.sha256(row["config"].encode()).hexdigest() == row["config_sha256"]
        assert "limit_conn one 1;" in row["config"]
        assert "limit_conn_status 429;" in row["config"]
        assert "proxy_ignore_client_abort " + row["ignore_client_abort"] + ";" in row["config"]
        assert "proxy_read_timeout " + row["proxy_read_timeout"] + ";" in row["config"]
        assert len(row["probe_statuses"]) == probes
        assert row["ignore_client_abort"] == ("off" if row["arm"] == "client_abort_off" else "on")
        events = row["events"]
        assert all(type(e["ns"]) is int for e in events)
        assert [e["ns"] for e in events] == sorted(e["ns"] for e in events)
        allowed = {"begin", "end", "first_observed_running", "client_closed",
                   "proxy_request_terminal_observed", "proxy_timeout_observed",
                   "peer_send", "peer_response_observed", "release_first", "after_response_observed"}
        assert all(e["kind"] in allowed for e in events)
        active = set()
        began, ended = {}, {}
        maximum = 0
        for event in events:
            kind, request_id = event["kind"], event["request_id"]
            assert kind != "fixture_deadline", "synthetic backend hit its safety deadline"
            if kind == "begin":
                assert request_id not in began and request_id not in ended
                began[request_id] = event["ns"]
                active.add(request_id)
                maximum = max(maximum, len(active))
            elif kind == "end":
                assert request_id in active and request_id not in ended
                active.remove(request_id)
                ended[request_id] = event["ns"]
        assert not active and began.keys() == ended.keys()
        release = [e["ns"] for e in events if e["kind"] == "release_first"]
        assert len(release) == 1
        assert began["first"] < release[0] <= ended["first"]
        assert began["after"] >= ended["first"]
        status = 200 if expected_overlap else 429
        assert [p["id"] for p in row["probe_statuses"]] == [f"peer{i}" for i in range(probes)]
        assert all(p["status"] == status for p in row["probe_statuses"])
        for p in row["probe_statuses"]:
            if expected_overlap:
                assert began["first"] < began[p["id"]] < ended[p["id"]] < release[0]
            else:
                assert p["id"] not in began
        expected_ids = {"first", "after"} | ({p["id"] for p in row["probe_statuses"]} if expected_overlap else set())
        assert set(began) == expected_ids
        assert maximum == (2 if expected_overlap else 1)
        def one(kind, request_id="driver"):
            found = [e["ns"] for e in events if e["kind"] == kind and e["request_id"] == request_id]
            assert len(found) == 1, (kind, request_id, found)
            return found[0]
        running = one("first_observed_running")
        assert began["first"] < running < release[0]
        if row["arm"] == "upstream_timeout_on":
            trigger = one("proxy_timeout_observed")
            assert not any(e["kind"] in {"client_closed", "proxy_request_terminal_observed"} for e in events)
        else:
            trigger = one("client_closed")
            assert not any(e["kind"] == "proxy_timeout_observed" for e in events)
            if row["arm"] == "client_abort_off":
                terminal = one("proxy_request_terminal_observed")
                assert trigger < terminal
                trigger = terminal
            else:
                assert not any(e["kind"] == "proxy_request_terminal_observed" for e in events)
        assert running < trigger
        observed_offsets = []
        response_offsets = []
        for index, p in enumerate(row["probe_statuses"]):
            send = one("peer_send", p["id"])
            response = one("peer_response_observed", p["id"])
            assert trigger < send < response < release[0]
            assert p["send_ns"] == send and p["response_ns"] == response
            assert p["planned_offset_ns"] == expected_offsets[index]
            if expected_overlap:
                assert send <= began[p["id"]] < ended[p["id"]] <= response
            if row["arm"] == "client_abort_on":
                closed = one("client_closed")
                assert send - closed >= expected_offsets[index]
                observed_offsets.append(send - closed)
                response_offsets.append(response - closed)
        if row["arm"] == "client_abort_on":
            assert row["proxy_read_timeout"] == "6s"
            # One-second margin keeps all observed probes/release clearly inside
            # the six-second upstream timeout, even with scheduling variation.
            assert release[0] - began["first"] < 5_000_000_000
        assert len([e for e in events if e["kind"] == "peer_send"]) == probes
        assert len([e for e in events if e["kind"] == "peer_response_observed"]) == probes
        assert ended["after"] <= one("after_response_observed")
        if row["arm"] == "client_abort_off":
            assert any(e["kind"] == "proxy_request_terminal_observed" for e in events)
            assert " 499 " in row["access_log"]
        if row["arm"] == "upstream_timeout_on":
            assert row["first_transport_status"] == 504
            assert row["proxy_read_timeout"] == "1s"
            assert any(e["kind"] == "proxy_timeout_observed" for e in events)
        verdicts.append({"rep": row["rep"], "arm": row["arm"],
                         "max_backend_active": maximum,
                         "backend_oversubscription_observed": expected_overlap,
                         "observed_probe_offsets_ns": observed_offsets,
                         "observed_response_offsets_ns": response_offsets})
    return {"scope": "native-nginx-synthetic-backend-only", "cases": verdicts,
            "native_ingress_alone_guarantees_backend_capacity": False,
            "disposition": "HOLD_FOR_GENERAL_BACKEND_CAPACITY_GUARANTEE",
            "model_goodput": "NOT_RUN"}

def mutation_checks(receipt):
    mutations = []
    bad = copy.deepcopy(receipt); bad["cases"][0]["probe_statuses"][0]["status"] = 777
    mutations.append(("wrong-native-status", bad))
    bad = copy.deepcopy(receipt); bad["cases"][0]["events"] = [
        e for e in bad["cases"][0]["events"] if not (e["kind"] == "end" and e["request_id"] == "first")]
    mutations.append(("missing-backend-terminal", bad))
    bad = copy.deepcopy(receipt); bad["cases"][1] = copy.deepcopy(bad["cases"][0])
    mutations.append(("duplicate-rep-replacing-arm", bad))
    bad = copy.deepcopy(receipt); bad["model_inference"] = True
    mutations.append(("false-inference-claim", bad))
    bad = copy.deepcopy(receipt); bad["cases"][0]["backend_running_before_release"] = False
    mutations.append(("contradictory-running-witness", bad))
    bad = copy.deepcopy(receipt); bad["cases"][0]["events"].insert(1, copy.deepcopy(bad["cases"][0]["events"][0]))
    mutations.append(("duplicate-start", bad))
    bad = copy.deepcopy(receipt); bad["cases"][0]["config"] += "\n# altered after capture\n"
    mutations.append(("altered-native-config", bad))
    bad = copy.deepcopy(receipt)
    events = bad["cases"][0]["events"]
    terminal = next(e for e in events if e["kind"] == "proxy_request_terminal_observed")
    peer = next(e for e in events if e["kind"] == "begin" and e["request_id"] == "peer0")
    terminal["ns"], peer["ns"] = peer["ns"], terminal["ns"]
    events.sort(key=lambda e: e["ns"])
    mutations.append(("peer-before-proxy-terminal", bad))
    bad = copy.deepcopy(receipt)
    events = bad["cases"][0]["events"]
    last = max(e["ns"] for e in events)
    events.extend([{"kind": "begin", "request_id": "unexpected", "ns": last+1},
                   {"kind": "end", "request_id": "unexpected", "ns": last+2}])
    mutations.append(("unaccounted-backend-work", bad))
    bad = copy.deepcopy(receipt)
    row = next(r for r in bad["cases"] if r["arm"] == "client_abort_on")
    closed = next(e["ns"] for e in row["events"] if e["kind"] == "client_closed")
    event = next(e for e in row["events"] if e["kind"] == "peer_send" and e["request_id"] == "peer0")
    event["ns"] = closed + 1
    row["probe_statuses"][0]["send_ns"] = event["ns"]
    row["events"].sort(key=lambda e: e["ns"])
    mutations.append(("early-disconnect-probe", bad))
    bad = copy.deepcopy(receipt)
    row = next(r for r in bad["cases"] if r["arm"] == "client_abort_on")
    row["planned_probe_offsets_ns"] = [0, 0, 0]
    for probe in row["probe_statuses"]:
        probe["planned_offset_ns"] = 0
    mutations.append(("altered-prospective-timing", bad))
    rejected = []
    for name, bad in mutations:
        try:
            verify(bad)
        except (AssertionError, KeyError, TypeError):
            rejected.append(name)
        else:
            raise AssertionError("oracle accepted mutation: " + name)
    return rejected

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("receipt", type=pathlib.Path)
    parser.add_argument("--out", required=True, type=pathlib.Path)
    args = parser.parse_args()
    raw = args.receipt.read_bytes()
    receipt = json.loads(raw)
    result = verify(receipt)
    result["rejected_mutations"] = mutation_checks(receipt)
    result["source_receipt_sha256"] = hashlib.sha256(raw).hexdigest()
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, sort_keys=True))

if __name__ == "__main__":
    main()

