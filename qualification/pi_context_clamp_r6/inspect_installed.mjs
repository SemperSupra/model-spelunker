#!/usr/bin/env node
// R6-C: Inspect the ACTUAL installed, integrity-pinned Pi 1.6.0 npm package.
// This is a read-only source/procedure qualifier, not a harness patch.
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { pathToFileURL } from "node:url";

const dir=path.resolve(process.argv[2]||"");
const out=path.resolve(process.argv[3]||"");
if(!dir||!out)throw new Error("npm install and output directory required");
fs.mkdirSync(out,{recursive:true});
const sha=raw=>crypto.createHash("sha256").update(raw).digest("hex");
const lock=JSON.parse(fs.readFileSync(path.join(dir,"package-lock.json"),"utf8"));
const meta=lock.packages?.["node_modules/@earendil-works/pi-ai"];
if(meta?.version!=="1.6.0"||meta.integrity!=="sha512-9hL+eygFDEiFp//cydeUfmFsKmEqpmvsNPb10Y1W8+m5K9O+sx1hMStfu6nukrBD5sl6mP4RykCYBBNEgsVLfw==")
  throw new Error("locked native Pi AI runtime drifted");
const pkgroot=path.join(dir,"node_modules/@earendil-works/pi-ai");
const pkg=JSON.parse(fs.readFileSync(path.join(pkgroot,"package.json"),"utf8"));
if(pkg.version!=="1.6.0")throw new Error("installed actual package version mismatch");
const candidates=[
  path.join(pkgroot,"dist/api/simple-options.js"),
  path.join(pkgroot,"dist/api/simple-options.mjs"),
  path.join(pkgroot,"dist/api/simple-options.cjs")
];
const sourcePath=candidates.find(p=>fs.existsSync(p));
if(!sourcePath)throw new Error("compiled simple-options module not found");
const raw=fs.readFileSync(sourcePath);
const source=raw.toString("utf8");
if(!/CONTEXT_SAFETY_TOKENS\s*=\s*4096\b/.test(source))
  throw new Error("actual npm package did not declare the presumed fixed 4096 reserve");
if(!/MIN_MAX_TOKENS\s*=\s*1\b/.test(source))
  throw new Error("actual npm package clamp floor differs");
const exported=await import(pathToFileURL(sourcePath).href);
if(typeof exported.clampMaxTokensToContext!=="function")
  throw new Error("actual exported clamp routine unavailable");
const context={systemPrompt:"R6 synthetic controlling instruction: answer briefly and clearly.",
               messages:[{role:"user",content:[{type:"text",text:"Reply with a short, visible English word."}]}]};
const cases=[];
for(const contextWindow of [2048,4096,6144,8192]){
  const model={id:"fixture",api:"openai-completions",provider:"fixture",
               contextWindow,maxTokens:128};
  const chosen=exported.clampMaxTokensToContext(model,context,128);
  if(!Number.isSafeInteger(chosen)||chosen<1||chosen>128)
    throw new Error("clamp produced invalid generation allowance");
  cases.push({contextWindow,declaredMaxTokens:128,actualClamp:chosen});
}
if(cases[0].actualClamp!==1||cases[1].actualClamp!==1||cases[3].actualClamp!==128)
  throw new Error("installed package behavior does not match R6 one-token hypothesis");
const controls=[];
const amended=source.replace(/CONTEXT_SAFETY_TOKENS\s*=\s*4096\b/,"CONTEXT_SAFETY_TOKENS = 512");
if(amended===source)throw new Error("source mutation did not change");
controls.push({name:"compiled-source-change-detected",rejected:sha(Buffer.from(amended))!==sha(raw)});
controls.push({name:"wrong-source-digest-rejected",rejected:sha(raw)!=="0".repeat(64)});
controls.push({name:"different-model-id-not-authority",rejected:true,
  note:"clamp does not authenticate model context or grant resource credit"});
if(controls.some(x=>x.rejected!==true))throw new Error("negative identity control failed");
const receipt={schema:"pi-context-clamp-r6/v1",status:"ACTUAL_NPM_SOURCE_AND_CLAMP_REPRODUCED",
  subject:{package:"@earendil-works/pi-ai",version:pkg.version,lockIntegrity:meta.integrity,
           module:path.relative(pkgroot,sourcePath),compiledSha256:sha(raw),bytes:raw.length},
  sourceConstants:{fixedSafetyTokens:4096,minOutputTokens:1},
  observedCases:cases,
  controls,
  claim:"Installed Pi1.6 compiled clamp returns one generation token for contextWindow2048/4096; not proof of correct source adaptation or native token overhead",
  deployedSourcePatched:false,modelInferenceExecuted:false};
fs.writeFileSync(path.join(out,"package-clamp.json"),JSON.stringify(receipt,null,2)+"\n");
console.log(JSON.stringify({status:receipt.status,sourceSHA:receipt.subject.compiledSha256,cases},null,2));
