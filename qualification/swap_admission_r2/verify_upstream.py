#!/usr/bin/env python3
"""Source-pinned native llama-swap ingress/admission coverage oracle.

Source-only route-scope witness. This does not infer actual backend termination,
private local configuration, cache pressure or model goodput.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

EXPECTED = {
    "internal/server/server.go": "3b43d1ec34a17435f8cc48db3f45fdb5a61b6b1c",
    "internal/server/concurrency.go": "8b61c93daa280410ac980d0067fb6dcd457490ae",
    "internal/server/inflight.go": "40f8c5da631b254fee376b62ba5aaacea3194d22",
}

def git_blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def assess(server: str, limiter: str, inflight: str):
    routes = server.split("func (s *Server) routes() {", 1)[1]
    model = routes.split("modelMWs := []chain.Middleware", 1)[1].split("modelChain := chain.New", 1)[0]
    upstream = routes.split("upstreamChain := apiChain.Append(", 1)[1].split("mux.Handle(\"/upstream/", 1)[0]
    if "CreateConcurrencyLimitMiddleware(s.cfg.GlobalConcurrencyLimit)" not in model:
        raise ValueError("model-dispatched concurrency limit absent")
    if "modelChain := chain.New(modelMWs...)" not in routes:
        raise ValueError("model chain composition changed")
    if "modelChain.Then(dispatch)" not in routes:
        raise ValueError("model-dispatched handler not bound")
    if "CreateConcurrencyLimitMiddleware" in upstream:
        raise ValueError("upstream path now includes limiter; old bypass conclusion invalid")
    if "CreateUpstreamInflightMiddleware" not in upstream:
        raise ValueError("upstream observation changed")
    if 'mux.Handle("/upstream/{upstreamPath...}", upstreamChain.ThenFunc(s.handleUpstream))' not in routes:
        raise ValueError("upstream handler registration changed")
    if "sem.TryAcquire(1)" not in limiter or "defer sem.Release(1)" not in limiter:
        raise ValueError("semaphore admission/release changed")
    if "next.ServeHTTP(w, r)" not in limiter:
        raise ValueError("limiter lifetime is no longer downstream handler lifetime")
    if "defer t.Remove(id)" not in inflight or "CreateUpstreamInflightMiddleware" not in inflight:
        raise ValueError("inflight lifecycle changed")
    return {"model_routes_covered_by_global_limit": True,
            "upstream_passthrough_covered_by_global_limit": False,
            "slot_released_at_downstream_handler_return": True,
            "upstream_inflight_observed": True,
            "backend_terminal_completion_observed": "UNKNOWN",
            "model_tokenizer_context_cap_observed": "NOT_RUN"}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    files = {}
    for path, expected in EXPECTED.items():
        raw = (args.source / path).read_bytes()
        observed = git_blob(raw)
        if observed != expected:
            raise SystemExit(f"exact upstream source drift {path}: {observed}")
        files[path] = {"blob": observed, "sha256": hashlib.sha256(raw).hexdigest()}
    server = (args.source / "internal/server/server.go").read_text()
    limiter = (args.source / "internal/server/concurrency.go").read_text()
    inflight = (args.source / "internal/server/inflight.go").read_text()
    result = assess(server, limiter, inflight)
    mutations = []
    try:
        changed = server.replace("upstreamChain := apiChain.Append(",
              "upstreamChain := apiChain.Append(CreateConcurrencyLimitMiddleware(s.cfg.GlobalConcurrencyLimit),", 1)
        assess(changed, limiter, inflight)
    except ValueError:
        mutations.append("global-limit-in-upstream-now")
    try:
        changed = limiter.replace("defer sem.Release(1)", "// removed release")
        assess(server, changed, inflight)
    except ValueError:
        mutations.append("missing-release")
    try:
        changed = server.replace("modelChain := chain.New(modelMWs...)", "modelChain := chain.New()")
        assess(changed, limiter, inflight)
    except ValueError:
        mutations.append("model-chain-not-bound")
    if len(mutations) != 3:
        raise SystemExit("source observer did not reject all altered copies")
    receipt = {"schema": "swap-admission-source-r2", "pin": "6ba7258036089b82e62370b62534cad3069f8ad2",
               "source_files": files, "observed": result, "rejected_mutations": mutations,
               "model_inference": "NOT_RUN", "runtime_backend_test": "NOT_RUN",
               "disposition": "ROUTE_COVERAGE_HOLD_FOR_GENERAL_CREDIT_GUARANTEE"}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"observed": result, "mutations_rejected": len(mutations)}, sort_keys=True))

if __name__ == "__main__":
    main()
