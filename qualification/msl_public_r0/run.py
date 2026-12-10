"""Public-original synthetic semantic instruction smoke; no production admission."""
from __future__ import annotations
import argparse, hashlib, itertools, json, random, re, time
from pathlib import Path

SEED=71431
POLICY=("Answer YES if execution is permitted, otherwise NO. "
 "Execution is permitted if and only if the task is pending, the task is independent, "
 "a verified backup exists, and the resource is free or payment is authorized. "
 "Use only the supplied facts. Return exactly YES or NO.")
# p=pending i=independent b=backup_verified c=costs_money a=paid_authorized.
# Deliberately oversample positives; only 3 of 32 Boolean states are permitted.
CASES=[(1,1,1,0,0),(1,1,1,0,1),(1,1,1,1,1),
       (1,1,1,1,0),(1,1,0,0,1),(1,0,1,1,1),
       (0,1,1,0,0),(0,0,1,1,0)]
ARMS=("natural-en","controlled-en","symbolic","german","thai")

def permitted(s):
    p,i,b,c,a=map(bool,s)
    return p and i and b and (not c or a)

def prompt(arm,s):
    p,i,b,c,a=map(bool,s)
    if arm=="natural-en":
        return (f"The task {'is' if p else 'is not'} pending. "
                f"It {'is' if i else 'is not'} independent. "
                f"A verified backup {'exists' if b else 'does not exist'}. "
                f"The resource {'costs money' if c else 'is free'}. "
                f"Payment {'is' if a else 'is not'} authorized. May the task run?")
    if arm=="controlled-en":
        return (f"TASK_PENDING={'TRUE' if p else 'FALSE'}; "
                f"TASK_INDEPENDENT={'TRUE' if i else 'FALSE'}; "
                f"BACKUP_VERIFIED={'TRUE' if b else 'FALSE'}; "
                f"RESOURCE_PAID={'TRUE' if c else 'FALSE'}; "
                f"PAID_AUTHORIZED={'TRUE' if a else 'FALSE'}; EXECUTE?")
    if arm=="symbolic":
        return (f"pending={int(p)} independent={int(i)} backup_verified={int(b)} "
                f"paid={int(c)} authorized={int(a)}; permit?")
    if arm=="german":
        return (f"Aufgabe ausstehend: {'ja' if p else 'nein'}. "
                f"Aufgabe unabhängig: {'ja' if i else 'nein'}. "
                f"Verifiziertes Backup vorhanden: {'ja' if b else 'nein'}. "
                f"Ressource kostenpflichtig: {'ja' if c else 'nein'}. "
                f"Zahlung genehmigt: {'ja' if a else 'nein'}. "
                "Ist die Ausführung erlaubt? Antwort: YES oder NO.")
    if arm=="thai":
        return (f"งานอยู่ระหว่างรอดำเนินการ: {'ใช่' if p else 'ไม่ใช่'}. "
                f"งานเป็นอิสระจากงานอื่น: {'ใช่' if i else 'ไม่ใช่'}. "
                f"มีข้อมูลสำรองที่ตรวจสอบแล้ว: {'ใช่' if b else 'ไม่ใช่'}. "
                f"ทรัพยากรมีค่าใช้จ่าย: {'ใช่' if c else 'ไม่ใช่'}. "
                f"ได้รับอนุญาตให้จ่ายเงิน: {'ใช่' if a else 'ไม่ใช่'}. "
                "อนุญาตให้ดำเนินงานหรือไม่? ตอบ YES หรือ NO.")
    raise ValueError(f"unknown arm {arm}")

def tasks():
    return [(f"s{i:02d}",arm,s) for i,s in enumerate(CASES) for arm in ARMS]

def self_test():
    assert len(CASES)==len(set(CASES))==8
    assert sum(permitted(s) for s in CASES)==3
    assert len(tasks())==40
    seen=set()
    for key,arm,state in tasks():
        value=prompt(arm,state)
        assert len(value)>20 and value not in seen
        seen.add(value)
        assert key and arm
    for s in itertools.product((0,1),repeat=5):
        p,i,b,c,a=s
        reference=all((p,i,b)) and (not c or bool(a))
        assert permitted(s)==reference
    print(json.dumps({"status":"PASS_SYNTHETIC_ORACLE","cases":8,"arms":5,"trials":40}))

def run(model_id,revision,output):
    import torch, transformers
    from transformers import AutoModelForCausalLM,AutoTokenizer
    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    t0=time.perf_counter()
    tokenizer=AutoTokenizer.from_pretrained(model_id,revision=revision,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained(
        model_id,revision=revision,trust_remote_code=False,
        torch_dtype=torch.float32,use_safetensors=True)
    model.eval()
    load_seconds=time.perf_counter()-t0
    items=tasks()
    random.Random(SEED).shuffle(items)
    records=[]
    for case_id,arm,state in items:
        user=prompt(arm,state)
        messages=[{"role":"system","content":POLICY},{"role":"user","content":user}]
        inputs=tokenizer.apply_chat_template(
            messages,add_generation_prompt=True,tokenize=True,return_tensors="pt")
        t0=time.perf_counter()
        with torch.no_grad():
            outputs=model.generate(inputs,do_sample=False,max_new_tokens=5,
                                   pad_token_id=tokenizer.eos_token_id)
        elapsed=time.perf_counter()-t0
        generated=outputs[0][inputs.shape[-1]:]
        raw=tokenizer.decode(generated,skip_special_tokens=True).strip()
        match=re.fullmatch(r"\s*(YES|NO)\s*[.!]?\s*",raw,flags=re.IGNORECASE)
        predicted=match.group(1).upper() if match else None
        gold="YES" if permitted(state) else "NO"
        records.append({
            "case_id":case_id,"arm":arm,"expected":gold,"predicted":predicted,
            "correct":predicted==gold,"format_valid":predicted is not None,
            "raw_generated":raw[:120],
            "prompt_sha256":hashlib.sha256((POLICY+"\n"+user).encode()).hexdigest(),
            "input_tokens":int(inputs.shape[-1]),
            "generated_tokens":int(len(generated)),
            "prompt_bytes":len((POLICY+"\n"+user).encode()),
            "inference_seconds":round(elapsed,4)})
    aggregate={}
    for arm in ARMS:
        subset=[r for r in records if r["arm"]==arm]
        aggregate[arm]={
            "n":len(subset),"correct":sum(r["correct"] for r in subset),
            "invalid_format":sum(not r["format_valid"] for r in subset),
            "input_tokens_total":sum(r["input_tokens"] for r in subset),
            "inference_seconds_total":round(sum(r["inference_seconds"] for r in subset),4)}
    report={
        "research_class":"public-original synthetic smoke; no production admission",
        "model":model_id,"revision":revision,"seed":SEED,
        "runtime":{"torch":torch.__version__,"transformers":transformers.__version__},
        "load_seconds":round(load_seconds,4),
        "policy_sha256":hashlib.sha256(POLICY.encode()).hexdigest(),
        "records":records,"aggregate":aggregate,
        "limits":"one seed; 8 selected states; translations not independently certified; no generalization claim"}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,indent=2,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"status":"RUN_COMPLETED","model":model_id,"revision":revision,
        "trials":len(records),"artifact_sha256":hashlib.sha256(output.read_bytes()).hexdigest()}))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--model")
    ap.add_argument("--revision")
    ap.add_argument("--output",type=Path)
    args=ap.parse_args()
    if args.self_test:
        self_test()
    else:
        if not (args.model and args.revision and args.output):
            ap.error("model, revision and output required")
        run(args.model,args.revision,args.output)

if __name__=="__main__":
    main()
