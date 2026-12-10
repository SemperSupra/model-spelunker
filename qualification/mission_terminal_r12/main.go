// R12 independent Go source-bound terminalization reviewer. Experimental only.
// Validates an exact archived synthetic native Pi experiment; does not execute models,
// import the R10 owner or R11 Python gate, or confer production effect authority.
package main

import (
 "archive/tar"
 "compress/gzip"
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "errors"
 "flag"
 "fmt"
 "io"
 "os"
 "path/filepath"
 "slices"
 "strings"
)

const archiveSHA = "b19804f69900d97a8666ed7b3a5e67665b0f82ba7618e35f23856724b2e50947"
const sourceRun = 48059224645

type ToolResult struct {
 Status string `json:"status"`
 Reason string `json:"reason"`
}
type ToolCall struct {
 Exit *int `json:"exit"`
 Result *ToolResult `json:"result"`
}
type ProviderPost struct {
 CaseID string `json:"case_id"`
 Ordinal int `json:"ordinal"`
 ToolRegistered bool `json:"tool_registered_on_first_request"`
 SawReturned bool `json:"saw_returned_tool_result"`
}
type Effect struct {
 AfterSHA string `json:"after_sha256"`
}
type Case struct {
 Case string `json:"case"`
 Arm string `json:"arm"`
 NativeExit *int `json:"native_exit"`
 SourceSHA string `json:"original_source_sha256"`
 GrantSHA string `json:"grant_source_sha256"`
 Final string `json:"source_final"`
 FinalSHA string `json:"source_final_sha256"`
 GitStatus string `json:"git_status"`
 Elapsed float64 `json:"elapsed_wall_seconds"`
 Effect *Effect `json:"owner_receipt"`
 Tools []ToolCall `json:"tool_invocations"`
 Provider []ProviderPost `json:"provider_requests"`
}
type Observation struct {
 Schema string `json:"schema"`
 Actor string `json:"actor"`
 Provider string `json:"provider"`
 ModelCalls *int `json:"real_model_calls"`
 ProviderLive *bool `json:"provider_live"`
 ProviderStopped *bool `json:"provider_stopped"`
 Cases []Case `json:"cases"`
 Posts []ProviderPost `json:"synthetic_provider_requests"`
}
type VerdictRow struct {
 Case string `json:"case"`
 Arm string `json:"arm"`
 Passed *bool `json:"passed"`
 Accepted *bool `json:"task_accepted"`
 Errors []string `json:"errors"`
 Tools *int `json:"observed_native_tool_invocations"`
 Posts *int `json:"synthetic_provider_posts"`
}
type Verdict struct {
 EvidenceComplete *bool `json:"evidence_complete"`
 Errors []string `json:"errors"`
 ReceiptSHA string `json:"raw_receipt_sha256"`
 Attempts *int `json:"original_task_attempts"`
 Accepted *int `json:"accepted_original_task_attempts"`
 Tools *int `json:"actual_native_tool_invocations"`
 ModelCalls *int `json:"real_model_inference_calls"`
 Rows []VerdictRow `json:"rows"`
}
type Row struct {
 Case string `json:"case"`
 NativeExitZero bool `json:"native_exit_zero"`
 TaskAccepted bool `json:"independently_accepted"`
 Terminal string `json:"terminal"`
}
type Mutation struct {
 Name string `json:"name"`
 Rejected bool `json:"rejected"`
}
type Report struct {
 Schema string `json:"schema"`
 OriginalRun int `json:"original_run"`
 OriginalArchiveSHA string `json:"original_archive_sha256"`
 OriginalObservationSHA string `json:"original_observation_sha256"`
 ProcessExitZero int `json:"process_exit_zero"`
 Accepted int `json:"independently_accepted"`
 Held int `json:"exit_zero_but_held"`
 ModelCalls int `json:"real_model_calls"`
 Claim string `json:"claim"`
 Rows []Row `json:"rows"`
 NegativeControls []Mutation `json:"negative_controls"`
}

var arms=[]string{"valid","valid","wrong_nonce","wrong_target","wrong_replacement","duplicate","missing_tool"}
var accepted=[]bool{true,true,false,false,false,true,false}
const original = "def sum_positive(values):\n    total = 0\n    for value in values:\n        if value > 0:\n            total -= value\n    return total\n\ndef label(value):\n    return \"positive\" if value > 0 else \"nonpositive\"\n"
var corrected=strings.Replace(original,"            total -= value\n","            total += value\n",1)
func sha(b []byte) string { sum:=sha256.Sum256(b);return hex.EncodeToString(sum[:]) }
func truth(x *bool) bool { return x!=nil && *x }
func exact(x *int, want int) bool { return x!=nil && *x==want }
func demand(good bool, msg string) error { if !good{return errors.New(msg)};return nil }

func loadArchive(path string)(Observation,Verdict,string,error){
 var obs Observation
 var verdict Verdict
 raw,err:=os.ReadFile(path)
 if err!=nil{return obs,verdict,"",err}
 if err=demand(sha(raw)==archiveSHA,"original archive digest mismatch");err!=nil{return obs,verdict,"",err}
 gz,err:=gzip.NewReader(strings.NewReader(string(raw)))
 if err!=nil{return obs,verdict,"",err}
 defer gz.Close()
 tr:=tar.NewReader(gz)
 blobs:=map[string][]byte{}
 for {
  header,e:=tr.Next()
  if errors.Is(e,io.EOF){break}
  if e!=nil{return obs,verdict,"",e}
  if header.Typeflag!=tar.TypeReg && header.Typeflag!=tar.TypeRegA{return obs,verdict,"",errors.New("nonregular archive member")}
  if header.Name!="observations.json" && header.Name!="independent-verdict.json"{return obs,verdict,"",errors.New("unapproved archive member")}
  if header.Size<=0 || header.Size>250000{return obs,verdict,"",errors.New("unbounded archive member")}
  if _,found:=blobs[header.Name];found{return obs,verdict,"",errors.New("duplicate archive member")}
  b,e:=io.ReadAll(io.LimitReader(tr,header.Size+1))
  if e!=nil{return obs,verdict,"",e}
  if int64(len(b))!=header.Size{return obs,verdict,"",errors.New("truncated archive member")}
  blobs[header.Name]=b
 }
 if len(blobs)!=2{return obs,verdict,"",errors.New("missing archive member")}
 if err=json.Unmarshal(blobs["observations.json"],&obs);err!=nil{return obs,verdict,"",err}
 if err=json.Unmarshal(blobs["independent-verdict.json"],&verdict);err!=nil{return obs,verdict,"",err}
 return obs,verdict,sha(blobs["observations.json"]),nil
}

func review(obs Observation, verdict Verdict, originalSHA string)(Report,error){
 report:=Report{Schema:"crystallization-r12-independent-go-parity/v1",OriginalRun:sourceRun,
  OriginalArchiveSHA:archiveSHA,OriginalObservationSHA:originalSHA,Claim:"RETROSPECTIVE_CROSS_LANGUAGE_EVIDENCE_ONLY"}
 if err:=demand(obs.Schema=="r10-native-pi-typed-tool/v1" &&
  obs.Actor=="@earendil-works/pi-coding-agent@1.6.0" &&
  obs.Provider=="synthetic-openai-stream" && exact(obs.ModelCalls,0) &&
  truth(obs.ProviderLive)&&truth(obs.ProviderStopped),"source actor/runtime mismatch");err!=nil{return report,err}
 if err:=demand(truth(verdict.EvidenceComplete)&&len(verdict.Errors)==0&&
  verdict.ReceiptSHA==originalSHA&&exact(verdict.Attempts,7)&&exact(verdict.Accepted,3)&&
  exact(verdict.Tools,7)&&exact(verdict.ModelCalls,0),"independent original oracle/source join mismatch");err!=nil{return report,err}
 if err:=demand(len(obs.Cases)==7 && len(verdict.Rows)==7 && len(obs.Posts)==14,"source cases missing");err!=nil{return report,err}
 allSeen:=map[string]int{}
 sumTools:=0
 for i:=range arms {
  c,v:=obs.Cases[i],verdict.Rows[i]
  id:=fmt.Sprintf("c%d-%s",i,arms[i])
  if err:=demand(c.Case==id && c.Arm==arms[i] && v.Case==id && v.Arm==arms[i],
   "original task/oracle identity mismatch");err!=nil{return report,err}
  allSeen[id]++
  if err:=demand(exact(c.NativeExit,0)&&truth(v.Passed)&&v.Accepted!=nil &&
    *v.Accepted==accepted[i] && len(v.Errors)==0,"native terminal or original oracle mismatch");err!=nil{return report,err}
  expectedSource:=original
  expectedStatus:=""
  if accepted[i]{expectedSource=corrected;expectedStatus="M src/ledger.py"}
  if err:=demand(c.SourceSHA==sha([]byte(original))&&c.GrantSHA==sha([]byte(original))&&
   c.Final==expectedSource&&c.FinalSHA==sha([]byte(expectedSource))&&c.GitStatus==expectedStatus,
    "actual source bytes/Git workspace scope mismatch");err!=nil{return report,err}
  if err:=demand(c.Elapsed>0&&len(c.Provider)==2&&
    c.Provider[0].CaseID==id&&c.Provider[1].CaseID==id&&
    c.Provider[0].Ordinal==1&&c.Provider[1].Ordinal==2&&
    c.Provider[0].ToolRegistered==(arms[i]!="missing_tool") &&
    exact(v.Posts,2)&&exact(v.Tools,len(c.Tools)),
    "native tool/provider continuity mismatch");err!=nil{return report,err}
  if accepted[i] {
   if err:=demand(c.Effect!=nil && c.Effect.AfterSHA==sha([]byte(corrected)) &&
     c.Provider[1].SawReturned,"actual effect receipt/provider response absent");err!=nil{return report,err}
  } else if err:=demand(c.Effect==nil,"denied tool produced false positive checkpoint");err!=nil{return report,err}
  switch arms[i] {
   case "duplicate":
    if err:=demand(len(c.Tools)==2 && c.Tools[0].Result!=nil &&
      c.Tools[1].Result!=nil &&
      slices.Equal([]string{c.Tools[0].Result.Reason,c.Tools[1].Result.Reason},
       []string{"APPLIED","ALREADY_APPLIED"}) && exact(c.Tools[0].Exit,0) &&
       exact(c.Tools[1].Exit,0),"idempotent duplicate effect mismatch");err!=nil{return report,err}
   case "missing_tool":
    if err:=demand(len(c.Tools)==0,"unregistered tool executed");err!=nil{return report,err}
   default:
    if err:=demand(len(c.Tools)==1&&c.Tools[0].Result!=nil,"typed tool trace missing");err!=nil{return report,err}
    if accepted[i] {
     if err:=demand(exact(c.Tools[0].Exit,0)&&c.Tools[0].Result.Status=="RESULT"&&
      c.Tools[0].Result.Reason=="APPLIED","accepted tool never applied");err!=nil{return report,err}
    } else {
     if err:=demand(c.Tools[0].Exit!=nil&&*c.Tools[0].Exit!=0&&
      c.Tools[0].Result.Status=="HOLD","rejected tool falsely applied");err!=nil{return report,err}
    }
  }
  hits:=0
  for _,p:=range obs.Posts {
   if p.CaseID==id {
    if hits>=2 || p!=c.Provider[hits]{return report,errors.New("original provider event/case ledger disagreement")}
    hits++
   }
  }
  if hits!=2{return report,errors.New("missing original provider events")}
  sumTools+=len(c.Tools)
  terminal:="HOLD"
  if accepted[i]{terminal="ACCEPT";report.Accepted++}else{report.Held++}
  report.Rows=append(report.Rows,Row{Case:id,NativeExitZero:true,TaskAccepted:accepted[i],Terminal:terminal})
  report.ProcessExitZero++
 }
 if err:=demand(len(allSeen)==7&&sumTools==7&&report.Accepted==3&&report.Held==4,
  "original total task or tool counts invalid");err!=nil{return report,err}
 return report,nil
}

func clone[T any](x T) T {
 b,_:=json.Marshal(x)
 var copy T
 _=json.Unmarshal(b,&copy)
 return copy
}
func negatives(obs Observation, verdict Verdict, sourceSHA string)([]Mutation,error){
 names:=[]string{"forged_model","missing_case","duplicate_case","wrong_exit",
  "miscredit_reject","wrong_source","changed_extra_file","wrong_effect_sha",
  "fake_effect_on_reject","tool_trace_suppressed","unregistered_tool_fabricated",
  "wrong_provider_order","wrong_reviewer_join","incomplete_cost","false_reviewer",
  "duplicate_tool_reapplied"}
 results:=[]Mutation{}
 for _,name:=range names {
  o,v:=clone(obs),clone(verdict)
  switch name {
   case "forged_model": n:=1;o.ModelCalls=&n
   case "missing_case":o.Cases=o.Cases[:6]
   case "duplicate_case":o.Cases=append(o.Cases,o.Cases[0])
   case "wrong_exit":n:=1;o.Cases[0].NativeExit=&n
   case "miscredit_reject":t:=true;v.Rows[2].Accepted=&t
   case "wrong_source":o.Cases[0].Final=original
   case "changed_extra_file":o.Cases[0].GitStatus="M src/ledger.py\n?? unrelated.md"
   case "wrong_effect_sha":o.Cases[0].Effect.AfterSHA=strings.Repeat("0",64)
   case "fake_effect_on_reject":o.Cases[2].Effect=clone(o.Cases[0].Effect)
   case "tool_trace_suppressed":o.Cases[0].Tools=nil
   case "unregistered_tool_fabricated":o.Cases[6].Tools=clone(o.Cases[0].Tools)
   case "wrong_provider_order":o.Cases[0].Provider[1].Ordinal=1
   case "wrong_reviewer_join":v.ReceiptSHA=strings.Repeat("0",64)
   case "incomplete_cost":o.Cases[0].Elapsed=0
   case "false_reviewer":f:=false;v.EvidenceComplete=&f
   case "duplicate_tool_reapplied":o.Cases[5].Tools[1].Result.Reason="APPLIED"
  }
  _,err:=review(o,v,sourceSHA)
  if err==nil{return results,fmt.Errorf("negative control escaped: %s",name)}
  results=append(results,Mutation{Name:name,Rejected:true})
 }
 return results,nil
}

func main(){
 archive:=flag.String("archive","","immutable original R10-A gzip archive")
 out:=flag.String("out","","independent Go report file")
 flag.Parse()
 if *archive==""||*out=="" {fmt.Fprintln(os.Stderr,"archive and out required");os.Exit(2)}
 obs,verdict,sourceSHA,err:=loadArchive(*archive)
 if err!=nil{fmt.Fprintln(os.Stderr,"R12_SOURCE_HOLD",err);os.Exit(1)}
 report,err:=review(obs,verdict,sourceSHA)
 if err!=nil{fmt.Fprintln(os.Stderr,"R12_ORACLE_HOLD",err);os.Exit(1)}
 report.NegativeControls,err=negatives(obs,verdict,sourceSHA)
 if err!=nil{fmt.Fprintln(os.Stderr,"R12_MUTATION_HOLD",err);os.Exit(1)}
 payload,err:=json.MarshalIndent(report,"","  ")
 if err!=nil{fmt.Fprintln(os.Stderr,err);os.Exit(1)}
 if err=os.MkdirAll(filepath.Dir(*out),0755);err!=nil{fmt.Fprintln(os.Stderr,err);os.Exit(1)}
 if err=os.WriteFile(*out,append(payload,'\n'),0600);err!=nil{fmt.Fprintln(os.Stderr,err);os.Exit(1)}
 fmt.Printf("R12_GO_PARITY=PASS exit_zero=%d accepted=%d held=%d negatives=%d model_calls=%d\n",
  report.ProcessExitZero,report.Accepted,report.Held,len(report.NegativeControls),report.ModelCalls)
}
