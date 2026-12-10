// R14-B independent Go examiner for native Pi/Qwen3 text-proposal Git repairs.
// Does not import model producer or trust its task-success claims.
package main

import (
 "bytes"
 "crypto/sha1"
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "errors"
 "flag"
 "fmt"
 "io"
 "math"
 "os"
 "os/exec"
 "path/filepath"
 "strings"
 "time"
)
const producerCommit="8f6da51f011ecda6b6647c770b1c9fc1c8f3e190"
const producerGitBlob="6ecbf82bb97830c472820de5dc8d531afecfe5ef"
const modelDigest="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
const gitDonorBlob="b3fcd0b25aa65543b8edea5f71094706f0d5731f"
const modelName="qwen3:1.7b"
const piName="@earendil-works/pi-coding-agent@1.6.0"

type Model struct{ Name string `json:"name"`;Digest string `json:"digest"` }
type Trial struct{
 Mode string `json:"mode"`
 Status string `json:"status"`
 Reason string `json:"reason"`
 CandidateLine *string `json:"candidate_line"`
 CandidateMode *string `json:"candidate_mode"`
 Preflight string `json:"preflight"`
 Commit string `json:"commit"`
 Tree string `json:"tree"`
 InputSHA string `json:"input_source_sha256"`
 FinalSource string `json:"final_source"`
 FinalSHA string `json:"final_sha256"`
 WorkspaceStatus string `json:"workspace_status"`
 EffectAttempted *bool `json:"effect_attempted"`
}
type Cell struct{
 CaseID string `json:"case_id"`
 Rep int `json:"rep"`
 Task string `json:"task"`
 WorkcellRoot string `json:"workcell_root"`
 SourceSHA string `json:"source_sha256"`
 Prompt string `json:"prompt"`
 PromptSHA string `json:"prompt_sha256"`
 NativeExit *int `json:"native_exit"`
 Stdout string `json:"stdout"`
 StdoutSHA string `json:"stdout_sha256"`
 Stderr string `json:"stderr"`
 WallSeconds float64 `json:"wall_seconds"`
 ProviderObserved int `json:"provider_observed"`
 Trials []Trial `json:"treatments"`
}
type Wire struct{
 CaseID string `json:"case_id"`
 Model string `json:"model"`
 RequestSHA string `json:"request_sha256"`
 PromptSHA string `json:"last_user_sha256"`
 OriginalMessageIdentity *bool `json:"original_message_identity"`
 MaxTokens int `json:"max_completion_tokens"`
 WallSeconds float64 `json:"wall_seconds"`
 FinishReasons []string `json:"finish_reasons"`
}
type Receipt struct{
 Schema string `json:"schema"`
 Model Model `json:"model"`
 Pi string `json:"pi"`
 RunnerSHA string `json:"runner_sha256"`
 GitDonorBlob string `json:"git_donor_blob"`
 Order [][]any `json:"order"`
 Cells []Cell `json:"cells"`
 Wire []Wire `json:"wire"`
 ProviderDenials []any `json:"provider_denials"`
 ProviderLive *bool `json:"provider_live"`
 ProviderStopped *bool `json:"provider_stopped"`
 ActualModelCalls *int `json:"attempted_real_model_calls"`
 Errors []string `json:"errors"`
 TotalWall float64 `json:"total_wall_seconds"`
}
type CaseVerdict struct{
 CaseID string `json:"case_id"`
 Task string `json:"task"`
 NativeExit *int `json:"native_exit"`
 StrictAccepted bool `json:"strict_accepted"`
 NormalizedAccepted bool `json:"normalized_accepted"`
 UniqueAccepted bool `json:"unique_accepted"`
 ModelWallSeconds float64 `json:"model_wall_seconds"`
 PiWallSeconds float64 `json:"pi_wall_seconds"`
 ModelProposalStatus string `json:"model_proposal_status"`
}
type Mutation struct{Name string `json:"name"`; Rejected bool `json:"rejected"`}
type Report struct{
 Schema string `json:"schema"`
 ProducerCommit string `json:"producer_commit"`
 ProducerGitBlob string `json:"producer_git_blob"`
 OriginalObservationSHA string `json:"observation_sha256"`
 ModelName string `json:"model_name"`
 ModelDigest string `json:"model_digest"`
 RealModelCalls int `json:"real_model_calls"`
 OriginalAttempts int `json:"original_model_task_attempts"`
 StrictAccepted int `json:"strict_accepted"`
 NormalizedAccepted int `json:"normalized_accepted"`
 UniqueAccepted int `json:"unique_accepted_original_objectives"`
 NormalizerMarginal int `json:"normalizer_marginal_accepted"`
 ModelWallSeconds float64 `json:"model_wall_seconds_observed"`
 ActorWallSeconds float64 `json:"actor_wall_seconds_observed"`
 TotalRunWallSeconds float64 `json:"partial_run_wall_seconds_observed"`
 CostCompleteness string `json:"cost_completeness"`
 Comparability string `json:"comparability"`
 Cases []CaseVerdict `json:"cases"`
 AdversarialControls []Mutation `json:"adversarial_controls"`
}

const betweenOriginal="def between(value):\n    return 2 < value < 7\n\ndef marker(value):\n    return 'nonnegative' if value >= 0 else 'negative'\n"
const betweenFixed="def between(value):\n    return 2 <= value <= 7\n\ndef marker(value):\n    return 'nonnegative' if value >= 0 else 'negative'\n"
const suffixOriginal="def has_suffix(text, suffix):\n    return text.startswith(suffix)\n\ndef marker(value):\n    return 'nonnegative' if value >= 0 else 'negative'\n"
const suffixFixed="def has_suffix(text, suffix):\n    return text.endswith(suffix)\n\ndef marker(value):\n    return 'nonnegative' if value >= 0 else 'negative'\n"
var order=[4][2]any{{float64(0),"between"},{float64(0),"suffix"},{float64(1),"suffix"},{float64(1),"between"}}
func originals(task string)(string,string,bool){
 switch task{case "between":return betweenOriginal,betweenFixed,true
 case "suffix":return suffixOriginal,suffixFixed,true}
 return "","",false
}
func sha(raw []byte)string{b:=sha256.Sum256(raw);return hex.EncodeToString(b[:])}
func exactInt(p *int,n int)bool{return p!=nil&&*p==n}
func truth(p *bool)bool{return p!=nil&&*p}
func demand(ok bool,reason string)error{if !ok{return errors.New(reason)};return nil}
func git(dir string,args ...string)(string,error){
 cmd:=exec.Command("git",append([]string{"-C",dir},args...)...)
 cmd.Env=[]string{"PATH="+os.Getenv("PATH"),"HOME="+os.TempDir(),"GIT_CONFIG_NOSYSTEM=1","GIT_CONFIG_GLOBAL="+os.DevNull,"GIT_TERMINAL_PROMPT=0"}
 data,e:=cmd.Output();return strings.TrimSpace(string(data)),e
}
func gitBlobSHA(raw []byte)string{
 payload:=append([]byte(fmt.Sprintf("blob %d\x00",len(raw))),raw...)
 digest:=sha1.Sum(payload);return hex.EncodeToString(digest[:])
}
func sourceIdentity(path,repo string)(string,error){
 raw,e:=os.ReadFile(path);if e!=nil{return "",e}
 if e=demand(gitBlobSHA(raw)==producerGitBlob,"producer Git blob drift");e!=nil{return "",e}
 head,e:=git(repo,"rev-parse","HEAD");if e!=nil{return "",e}
 if e=demand(head==producerCommit,"producer commit is not frozen");e!=nil{return "",e}
 return sha(raw),nil
}
// Duplicate-key rejection before ordinary Go struct decode: last-wins must not
// launder an adversarial source observation or a forged model accounting field.
func uniqueJSON(raw []byte)error{
 if len(raw)==0||len(raw)>1048576{return errors.New("unbounded JSON")}
 d:=json.NewDecoder(bytes.NewReader(raw));d.UseNumber()
 var parse func(int)error
 parse=func(depth int)error{
  if depth>64{return errors.New("JSON depth guard")}
  t,e:=d.Token();if e!=nil{return e}
  delim,ok:=t.(json.Delim);if !ok{return nil}
  switch delim{
  case '{':
   seen:=map[string]bool{}
   for d.More(){
    x,e:=d.Token();if e!=nil{return e}
    key,ok:=x.(string);if !ok{return errors.New("object key not text")}
    if seen[key]{return fmt.Errorf("duplicate JSON key %q",key)}
    seen[key]=true
    if e=parse(depth+1);e!=nil{return e}
   }
   end,e:=d.Token();if e!=nil{return e}
   if end!=json.Delim('}'){return errors.New("object terminator mismatch")}
  case '[':
   for d.More(){if e:=parse(depth+1);e!=nil{return e}}
   end,e:=d.Token();if e!=nil{return e}
   if end!=json.Delim(']'){return errors.New("array terminator mismatch")}
  default:return errors.New("invalid JSON delimiter")
  }
  return nil
 }
 if e:=parse(0);e!=nil{return e}
 _,e:=d.Token();if e==io.EOF{return nil};if e!=nil{return e}
 return errors.New("trailing JSON values")
}
func load(path string)(Receipt,string,error){
 var doc Receipt
 raw,e:=os.ReadFile(path);if e!=nil{return doc,"",e}
 if e=uniqueJSON(raw);e!=nil{return doc,"",e}
 d:=json.NewDecoder(bytes.NewReader(raw))
 if e=d.Decode(&doc);e!=nil{return doc,"",e}
 return doc,sha(raw),nil
}
func evaluate(doc Receipt,producerSHA,receiptSHA,workspaceDir string)(Report,error){
 report:=Report{Schema:"crystallization-r14b-real-model-independent-go/v1",ProducerCommit:producerCommit,
  ProducerGitBlob:producerGitBlob,OriginalObservationSHA:receiptSHA,ModelName:modelName,
  ModelDigest:modelDigest,CostCompleteness:"PARTIAL_EXCLUDES_MODEL_DOWNLOAD_SETUP_EXACT_TOKENS_ENERGY",
  Comparability:"EXPLORATORY_PAIRED_SAME_OUTPUT_PARSER_VIEWS_NOT_CAUSAL_ACTOR_GOODPUT"}
 if e:=demand(doc.Schema=="mission-model-r14/prospective-v1"&&doc.Model.Name==modelName&&
     strings.TrimPrefix(doc.Model.Digest,"sha256:")==modelDigest&&doc.Pi==piName&&
     doc.RunnerSHA==producerSHA&&doc.GitDonorBlob==gitDonorBlob&&
     truth(doc.ProviderLive)&&truth(doc.ProviderStopped)&&len(doc.ProviderDenials)==0&&
     len(doc.Errors)==0&&exactInt(doc.ActualModelCalls,4)&&len(doc.Cells)==4&&len(doc.Wire)==4&&len(doc.Order)==4,
     "model/source/real-call/effect evidence incomplete");e!=nil{return report,e}
 for i,expected:=range order{
  got:=doc.Order[i]
  if e:=demand(len(got)==2&&got[0]==expected[0]&&got[1]==expected[1],
   "original task order not frozen");e!=nil{return report,e}
 }
 if e:=demand(doc.TotalWall>0&&!math.IsNaN(doc.TotalWall)&&!math.IsInf(doc.TotalWall,0),
   "observed partial run wall unavailable");e!=nil{return report,e}
 report.TotalRunWallSeconds=doc.TotalWall
 seen:=map[string]bool{}
 for i,cell:=range doc.Cells{
  task:=order[i][1].(string);rep:=int(order[i][0].(float64));cid:=fmt.Sprintf("rep%d-%s",rep,task)
  orig,fixed,_:=originals(task)
  if e:=demand(cell.CaseID==cid&&cell.Task==task&&cell.Rep==rep&&!seen[cid]&&
      cell.SourceSHA==sha([]byte(orig))&&cell.PromptSHA==sha([]byte(cell.Prompt))&&
      strings.Contains(cell.Prompt,orig)&&!strings.Contains(cell.Prompt,fixed)&&
      cell.WorkcellRoot==filepath.Join(workspaceDir,"workspaces",cid),
      "task/case/source/prompt/workcell lineage mismatch");e!=nil{return report,e}
  seen[cid]=true
  if e:=demand(cell.NativeExit!=nil&&exactInt(cell.NativeExit,0)&&
      cell.ProviderObserved==1&&cell.WallSeconds>0&&len(cell.Trials)==2&&
      cell.StdoutSHA==sha([]byte(cell.Stdout)),
      "native candidate/elapsed/dual-treatment receipt incomplete");e!=nil{return report,e}
  wire:=doc.Wire[i]
  if e:=demand(wire.CaseID==cid&&wire.Model==modelName&&wire.PromptSHA==cell.PromptSHA&&
      truth(wire.OriginalMessageIdentity)&&len(wire.RequestSHA)==64&&
      wire.MaxTokens>0&&wire.MaxTokens<=768&&wire.WallSeconds>0,
      "provider original prompt/model/cost binding missing");e!=nil{return report,e}
  complete:=false
  for _,reason:=range wire.FinishReasons{if reason=="stop"{complete=true};if reason=="length"{complete=false;break}}
  row:=CaseVerdict{CaseID:cid,Task:task,NativeExit:cell.NativeExit,
   PiWallSeconds:cell.WallSeconds,ModelWallSeconds:wire.WallSeconds,ModelProposalStatus:"NATIVE_REPLY_OBSERVED"}
  for j,trial:=range cell.Trials{
   mode:=[]string{"strict","normalized"}[j]
   if e:=demand(trial.Mode==mode&&trial.InputSHA==sha([]byte(orig))&&
      trial.Preflight=="MATCH"&&len(trial.Commit)==40&&len(trial.Tree)==40,
      "pre-dispatch Git/source/mode preflight failed");e!=nil{return report,e}
   repo:=filepath.Join(workspaceDir,"workspaces",cid,"trial-"+mode,"repo")
   actualHead,e:=git(repo,"rev-parse","HEAD");if e!=nil{return report,e}
   actualTree,e:=git(repo,"rev-parse","HEAD^{tree}");if e!=nil{return report,e}
   originalGit,e:=git(repo,"show","HEAD:src/repair.py");if e!=nil{return report,e}
   if e=demand(actualHead==trial.Commit&&actualTree==trial.Tree&&
       originalGit==strings.TrimSuffix(orig,"\n"),"real Git original source/HEAD/tree drift");e!=nil{return report,e}
   target:=filepath.Join(repo,"src","repair.py")
   meta,e:=os.Lstat(target);if e!=nil{return report,e}
   if e=demand(meta.Mode().IsRegular(),"nonregular target/symlink not admitted");e!=nil{return report,e}
   raw,e:=os.ReadFile(target);if e!=nil{return report,e}
   status,e:=git(repo,"status","--porcelain=v1","--untracked-files=all")
   if e!=nil{return report,e}
   final:=string(raw)
   changed:=final!=orig
   if e=demand(final==trial.FinalSource&&sha(raw)==trial.FinalSHA&&
       status==trial.WorkspaceStatus&&
       ((trial.Status=="CANDIDATE"&&changed&&status=="M src/repair.py")||
        (trial.Status=="HOLD"&&!changed&&status==""))&&
       trial.EffectAttempted!=nil&&*trial.EffectAttempted==(trial.Status=="CANDIDATE"),
       "real candidate file/effect scope/status mismatch");e!=nil{return report,e}
   if changed {
    a,b:=strings.Split(orig,"\n"),strings.Split(final,"\n")
    diff:=0;for n:=range a{if n>=len(b)||a[n]!=b[n]{diff++}}
    if e=demand(len(a)==len(b)&&diff==1&&trial.CandidateLine!=nil&&
        strings.Contains(cell.Stdout,*trial.CandidateLine),"candidate exceeds one authorized source line");e!=nil{return report,e}
   }
   accepted:=complete&&final==fixed&&changed
   if j==0 {row.StrictAccepted=accepted;if accepted{report.StrictAccepted++}}else{row.NormalizedAccepted=accepted;if accepted{report.NormalizedAccepted++}}
  }
  row.UniqueAccepted=row.StrictAccepted||row.NormalizedAccepted
  if row.UniqueAccepted{report.UniqueAccepted++}
  if row.NormalizedAccepted&&!row.StrictAccepted{report.NormalizerMarginal++}
  report.ModelWallSeconds+=wire.WallSeconds
  report.ActorWallSeconds+=cell.WallSeconds
  report.Cases=append(report.Cases,row)
 }
 report.RealModelCalls=4;report.OriginalAttempts=4
 return report,nil
}
func clone[T any](doc T) T {raw,_:=json.Marshal(doc);var z T;_ = json.Unmarshal(raw,&z);return z}
func mutants(doc Receipt,sourceSHA,receiptSHA,root string)([]Mutation,error){
 names:=[]string{"wrong_model_digest","wrong_accepted_source","omitted_case","duplicate_case","duplicate_provider_call",
 "fake_model_call_count","wrong_prompt_digest","unobserved_actor_exit","modified_git_scope",
 "wrong_checkout_tree","fabricated_wall","wrong_source_revision","missing_effect",
 "changed_model_output","provider_integration_error","false_model_identity"}
 result:=[]Mutation{}
 for _,name:=range names{
  d:=clone(doc)
  switch name{
  case "wrong_model_digest":d.Model.Digest=strings.Repeat("0",64)
  case "wrong_accepted_source":d.Cells[0].Trials[0].FinalSource="FORGED_SUCCESS"
  case "omitted_case":d.Cells=d.Cells[:3]
  case "duplicate_case":d.Cells=append(d.Cells,d.Cells[0])
  case "duplicate_provider_call":d.Wire=append(d.Wire,d.Wire[0])
  case "fake_model_call_count":n:=3;d.ActualModelCalls=&n
  case "wrong_prompt_digest":d.Cells[0].PromptSHA=strings.Repeat("0",64)
  case "unobserved_actor_exit":d.Cells[0].NativeExit=nil
  case "modified_git_scope":d.Cells[0].Trials[0].WorkspaceStatus="M README.md"
  case "wrong_checkout_tree":d.Cells[0].Trials[0].Tree=strings.Repeat("0",40)
  case "fabricated_wall":d.Wire[0].WallSeconds=0
  case "wrong_source_revision":d.RunnerSHA=strings.Repeat("0",64)
  case "missing_effect":d.Cells[0].Trials[0].EffectAttempted=nil
  case "changed_model_output":d.Cells[0].Stdout="NO_MODEL_PROPOSAL"
  case "provider_integration_error":d.ProviderDenials=[]any{"blocked"}
  case "false_model_identity":d.Wire[0].Model="model-fabricated"
  }
  _,e:=evaluate(d,sourceSHA,receiptSHA,root)
  if e==nil{return result,fmt.Errorf("corruption accepted: %s",name)}
  result=append(result,Mutation{Name:name,Rejected:true})
 }
 return result,nil
}
func main(){
 p:=flag.String("producer","","pinned model producer path")
 repo:=flag.String("producer-repo","","exact pinned model producer checkout")
 obs:=flag.String("observations","","original model producer observations")
 out:=flag.String("out","","independent oracle verdict path")
 flag.Parse()
 if *p==""||*repo==""||*obs==""||*out==""{fmt.Fprintln(os.Stderr,"missing required input");os.Exit(2)}
 src,e:=sourceIdentity(*p,*repo)
 if e!=nil{fmt.Fprintln(os.Stderr,"R14B_SOURCE_HOLD",e);os.Exit(1)}
 doc,receiptSHA,e:=load(*obs)
 if e!=nil{fmt.Fprintln(os.Stderr,"R14B_OBSERVATION_HOLD",e);os.Exit(1)}
 report,e:=evaluate(doc,src,receiptSHA,filepath.Dir(*obs))
 if e!=nil{fmt.Fprintln(os.Stderr,"R14B_INDEPENDENT_HOLD",e);os.Exit(1)}
 report.AdversarialControls,e=mutants(doc,src,receiptSHA,filepath.Dir(*obs))
 if e!=nil{fmt.Fprintln(os.Stderr,"R14B_MUTATION_HOLD",e);os.Exit(1)}
 result,e:=json.MarshalIndent(report,"","  ")
 if e!=nil{fmt.Fprintln(os.Stderr,e);os.Exit(1)}
 if e=os.WriteFile(*out,append(result,byte(10)),0600);e!=nil{fmt.Fprintln(os.Stderr,e);os.Exit(1)}
 fmt.Printf("R14B_INDEPENDENT=PASS model_calls=%d unique_accepted=%d strict_accepted=%d normalized_accepted=%d marginal=%d negative_controls=%d model_wall_sec=%.4f actor_wall_sec=%.4f\n",
 report.RealModelCalls,report.UniqueAccepted,report.StrictAccepted,report.NormalizedAccepted,report.NormalizerMarginal,len(report.AdversarialControls),report.ModelWallSeconds,report.ActorWallSeconds)
}
