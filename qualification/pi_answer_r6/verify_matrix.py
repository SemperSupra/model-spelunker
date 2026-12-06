#!/usr/bin/env python3
"""Independent R6 evidence critic. Does not import the driver."""
from __future__ import annotations
import argparse
import base64
import copy
import hashlib
import json
from pathlib import Path

ARMS={"synthetic","real"}
MODES={"print","rpc"}
MARKER="SYNTHETIC_ANSWER_42"
GGUF_SHA="6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653"

def assess(root):
    errors=[]
    if root.get("schema")!="pi-answer-r6/v1" or root.get("model_sha256")!=GGUF_SHA:
        errors.append("scope or GGUF identity drift")
    cases=root.get("cases")
    events=root.get("observations")
    if not isinstance(cases,list) or len(cases)!=12:
        errors.append("12 native cases missing")
        cases=cases if isinstance(cases,list) else []
    if not isinstance(events,list) or len(events)!=12:
        errors.append("12 provider observations missing")
        events=events if isinstance(events,list) else []
    expected={(rep,arm,mode) for rep in (1,2,3) for arm in ARMS for mode in MODES}
    seen=set()
    by_id={}
    for c in cases:
        k=(c.get("rep"),c.get("provider"),c.get("mode"))
        if k not in expected or k in seen:errors.append("duplicate or unknown condition")
        seen.add(k)
        if c.get("case_id")!=f"r{k[0]}-{k[1]}-{k[2]}":
            errors.append("case label mismatch")
        if c.get("provider_requests")!=1:
            errors.append("native request missing or duplicated")
        if c.get("exit")!=0:
            errors.append("native Pi process nonzero or unsettled")
        if k[2]=="rpc":
            if c.get("agent_end") is not True:
                errors.append("RPC agent_end absent")
            state=c.get("state_after") or {}
            if state.get("isStreaming") is not False:
                errors.append("native RPC still running/unknown")
            if not isinstance(c.get("messages"),list):
                errors.append("RPC get_messages unavailable")
            if not isinstance(c.get("event_type_counts"),dict):
                errors.append("RPC lifecycle events unavailable")
        by_id[c.get("case_id")]=c
    if seen!=expected:errors.append("matrix missing exact pairs")
    provider_per_id={}
    for rec in events:
        case=rec.get("case_id")
        if case in provider_per_id:errors.append("duplicate provider stream")
        provider_per_id[case]=rec
        if case not in by_id:
            errors.append("unrelated provider event")
            continue
        if rec.get("arm")!=by_id[case].get("provider") or rec.get("request_model")!="fixture":
            errors.append("provider identity drift")
        if rec.get("requested_stream") is not True:
            errors.append("provider request did not stream")
        # Validate ORIGINAL native Pi JSON and the exact one-field intervention.
        try:
            original_bytes=base64.b64decode(rec.get("request_original_b64"),validate=True)
            effective_bytes=base64.b64decode(rec.get("request_effective_b64"),validate=True)
            original_obj=json.loads(original_bytes)
            effective_obj=json.loads(effective_bytes)
            if hashlib.sha256(original_bytes).hexdigest()!=rec.get("request_sha256"):
                errors.append("original request digest mismatch")
            if hashlib.sha256(effective_bytes).hexdigest()!=rec.get("request_effective_sha256"):
                errors.append("effective request digest mismatch")
            budget=root.get("real_budget_treatment")
            if budget is not None and (type(budget)!=int or not 8<=budget<=128):
                errors.append("invalid experimental budget")
            if rec.get("arm")=="real" and budget is not None:
                key=rec.get("real_budget_field")
                if key not in ("max_tokens","max_completion_tokens"):
                    errors.append("invalid controlled generation-budget field")
                else:
                    if key not in effective_obj or effective_obj[key]!=budget:
                        errors.append("generation budget not applied")
                    control=dict(effective_obj)
                    if key in original_obj:control[key]=original_obj[key]
                    else:control.pop(key,None)
                    if control!=original_obj:
                        errors.append("request mutation modified more than one field")
                    if original_obj==effective_obj:
                        errors.append("budget treatment had no actual effect")
            elif original_obj!=effective_obj or rec.get("real_budget_field") is not None:
                errors.append("untreated native request mutated")
            if (rec.get("original_generation_fields") or {})!={k:v for k,v in original_obj.items()
                if k in ("max_tokens","max_completion_tokens","n_predict")}:
                errors.append("original generation controls not reported")
            if (rec.get("effective_generation_fields") or {})!={k:v for k,v in effective_obj.items()
                if k in ("max_tokens","max_completion_tokens","n_predict")}:
                errors.append("forwarded generation controls not reported")
        except Exception:
            errors.append("native request provenance unavailable")
        response=rec.get("response") or {}
        try:
            raw=base64.b64decode(response.get("raw_sse_b64"),validate=True)
            if hashlib.sha256(raw).hexdigest()!=response.get("raw_sha256") or len(raw)!=response.get("bytes"):
                errors.append("original SSE payload digest mismatch")
            if not raw or len(raw)>65536:errors.append("provider raw size unknown")
        except Exception:
            errors.append("raw SSE unavailable/invalid")
            continue
        if response.get("done") is not True or response.get("event_count",0)<2:
            errors.append("missing SSE terminal marker")
        rawtext=(response.get("generated_text") or "")
        if not isinstance(rawtext,str) or response.get("generated_chars")!=len(rawtext):
            errors.append("SSE generated-text mismatch")
        if rec.get("arm")=="synthetic" and rawtext!=MARKER:
            errors.append("synthetic known-good stream changed")
        if by_id[case].get("upstream_text")!=rawtext:
            errors.append("native case and raw stream disagree")
    if set(provider_per_id)!=set(by_id):errors.append("missing provider observations")
    if not isinstance(root.get("provider_errors"),list) or root.get("provider_errors"):
        errors.append("provider failed or observer unavailable")
    synthetic=[]
    real=[]
    for c in cases:
        if c.get("provider")=="synthetic":synthetic.append(c)
        else:real.append(c)
    synthetic_ok=(
        len(synthetic)==6 and
        all(c.get("positive_control") is True and c.get("exit")==0 for c in synthetic))
    real_backend_text={c.get("case_id"):len((c.get("upstream_text") or "").strip()) for c in real}
    real_visible_text={
      c.get("case_id"):len((c.get("stdout","") if c.get("mode")=="print"
          else c.get("retained_assistant_text","")).strip()) for c in real}
    answer_ok=(len(real)==6 and all(v>0 for v in real_visible_text.values()))
    status="EVIDENCE_REJECTED" if errors else ("ANSWER_PATH_PASS" if synthetic_ok and answer_ok else
        "DIAGNOSTIC_COMPLETE_OUTPUT_HOLD" if synthetic_ok else "POSITIVE_CONTROL_FAILED")
    return {"status":status,"errors":errors,"cases":len(cases),"provider_events":len(events),
            "synthetic_positive_control":synthetic_ok,
            "real_model_text_chars":real_backend_text,
            "real_harness_text_chars":real_visible_text,
            "usable_real_answer_qualified":bool(answer_ok and synthetic_ok and not errors),
            "claim":"native Pi exact package and one pinned real model; no task oracle, local HIL, or goodput"}

def test_corruptions(root):
    found=[]
    def reject(name,change):
        c=copy.deepcopy(root);change(c)
        report=assess(c)
        if report["status"]!="EVIDENCE_REJECTED":
            raise AssertionError("independent oracle failed to reject corruption "+name)
        found.append(name)
    reject("missing-provider-event",lambda c:c["observations"].pop())
    reject("duplicate-case",lambda c:c["cases"][1].update(case_id=c["cases"][0]["case_id"],
                                                      rep=c["cases"][0]["rep"],
                                                      provider=c["cases"][0]["provider"],
                                                      mode=c["cases"][0]["mode"]))
    reject("source-identity-drift",lambda c:c.update(model_sha256="tampered"))
    reject("false-request-count",lambda c:c["cases"][0].update(provider_requests=0))
    reject("raw-SSE-corrupted",lambda c:c["observations"][0]["response"].update(raw_sse_b64="AAAA"))
    reject("event-missing-done",lambda c:c["observations"][0]["response"].update(done=False))
    reject("wrong-provider-model",lambda c:c["observations"][0].update(request_model="different"))
    reject("rpc-unsettled",lambda c:next(x for x in c["cases"] if x["mode"]=="rpc").update(agent_end=False))
    reject("forged-forwarded-request-hash",lambda c:c["observations"][0].update(request_effective_sha256="wrong"))
    reject("silent-generation-parameter-removal",lambda c:next(x for x in c["observations"] if x["arm"]=="real").update(effective_generation_fields={}))
    return found

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--receipt",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    raw=args.receipt.read_bytes()
    obj=json.loads(raw)
    report=assess(obj)
    report["input_sha256"]=hashlib.sha256(raw).hexdigest()
    if report["status"]!="EVIDENCE_REJECTED":
        report["mutations_rejected"]=test_corruptions(obj)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps({key:value for key,value in report.items()
           if key not in ("real_model_text_chars","real_harness_text_chars")},sort_keys=True))
    raise SystemExit(1 if report["status"] in ("EVIDENCE_REJECTED","POSITIVE_CONTROL_FAILED") else 0)

if __name__=="__main__":
    main()
