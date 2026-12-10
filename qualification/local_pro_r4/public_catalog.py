#!/usr/bin/env python3
"""Anonymous public OpenRouter catalog admission. Never calls a model."""
import argparse,datetime,json,sys,urllib.request
from pathlib import Path
from core import COHORT,Hold,select_model,read_provider_model_catalog
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    verdict={"schema":"local-pro-r4-public-catalog-v1","scope":"ANONYMOUS_CATALOG_METADATA_NOT_INFERENCE",
             "retrieved_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"models":[]}
    try:
        req=urllib.request.Request("https://openrouter.ai/api/v1/models",
           headers={"Accept":"application/json","User-Agent":"model-spelunker-r4-public-census"})
        with urllib.request.urlopen(req,timeout=22) as r:data=read_provider_model_catalog(r)
        for mid in COHORT:
            try:
                v=select_model(data,mid)
                verdict["models"].append({**v,"status":"CATALOG_ZERO_PRICE_TOOL_READY"})
            except Hold as exc:verdict["models"].append({"model_id":mid,"status":"HOLD","reason":str(exc)})
        verdict["catalog_available"]=True
    except Exception as exc:
        verdict["catalog_available"]=False
        verdict["reason"]=type(exc).__name__
        verdict["models"]=[{"model_id":mid,"status":"UNOBSERVED"} for mid in COHORT]
    verdict["all_admitted"]=all(m["status"]=="CATALOG_ZERO_PRICE_TOOL_READY" for m in verdict["models"])
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(verdict,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"catalog_available":verdict["catalog_available"],
        "models":[{"model_id":m["model_id"],"status":m["status"]} for m in verdict["models"]],
        "scope":verdict["scope"]},sort_keys=True))
    return 0 if verdict["all_admitted"] else 2
if __name__=="__main__":raise SystemExit(main())
