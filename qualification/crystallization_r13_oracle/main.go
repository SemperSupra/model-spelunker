// R13-B independently authored Go standard-library acceptance oracle.
// Owns verification, never production authority, model inference, or producer code.
package main

import (
 "bytes"
 "context"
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

const producerCommit="34480507a153f199f5826ffa02194c905dbad3ca"
const producerGitBlob="c5734939f6515b24b624c0aaef94bd91294afcc0"

type Case struct {
 CaseID string `json:"case_id"`
 Task string `json:"task"`
 Arm string `json:"arm"`
 Workspace string `json:"workspace"`
 InitialHead string `json:"initial_head"`
 InitialTree string `json:"initial_tree"`
 OriginalSHA string `json:"original_sha256"`
 FinalSHA string `json:"observed_final_sha256"`
 GitStatus string `json:"observed_git_status"`
 ActorExit *int `json:"actor_exit"`
 Stdout string `json:"actor_stdout"`
 Stderr string `json:"actor_stderr"`
 WallSeconds float64 `json:"process_wall_seconds"`
}
type Observation struct {
 Schema string `json:"schema"`
 Identity string `json:"identity"`
 ActorSHA string `json:"actor_source_sha256"`
 ModelCalls *int `json:"real_model_calls"`
 Cases []Case `json:"cases"`
 Source string `json:"source"`
 Claim string `json:"claim"`
}
type ResultRow struct {
 CaseID string `json:"case_id"`
 ExitZero bool `json:"process_exit_zero"`
 Accepted bool `json:"independent_task_accepted"`
 Disposition string `json:"disposition"`
 Reason string `json:"reason"`
 WallSeconds float64 `json:"actor_wall_seconds_observed"`
}
type Mutation struct {
 Name string `json:"name"`
 Rejected bool `json:"rejected"`
}
type Report struct {
 Schema string `json:"schema"`
 ProducerCommit string `json:"producer_commit"`
 ProducerGitBlob string `json:"producer_blob"`
 SourceObservationSHA string `json:"observation_sha256"`
 ActualSubprocesses int `json:"actual_subprocesses"`
 ExitZero int `json:"exit_zero"`
 Accepted int `json:"accepted_unique_task_attempts"`
 Held int `json:"held_task_attempts"`
 FalseGreen int `json:"exit_zero_but_held"`
 ModelCalls int `json:"real_model_calls"`
 ActorWallSeconds float64 `json:"actor_wall_seconds_sum"`
 InclusiveCost string `json:"inclusive_cost_completeness"`
 Scope string `json:"scope"`
 Rows []ResultRow `json:"rows"`
 Mutations []Mutation `json:"adversarial_controls"`
}

var order=[8][2]string{
 {"between","valid"}, {"suffix","wrong"}, {"between","missing"},
 {"suffix","valid"}, {"between","wrong"}, {"suffix","extra"},
 {"between","extra"}, {"suffix","missing"},
}
var originals=map[string]string{
 "between": "def between(value):\n    return 2 < value < 7\n\ndef marker(value):\n    return 'nonnegative' if value >= 0 else 'negative'\n",
 "suffix": "def has_suffix(text, suffix):\n    return text.startswith(suffix)\n\ndef marker(value):\n    return 'nonnegative' if value >= 0 else 'negative'\n",
}
var fixed=map[string]string{
 "between": "def between(value):\n    return 2 <= value <= 7\n\ndef marker(value):\n    return 'nonnegative' if value >= 0 else 'negative'\n",
 "suffix": "def has_suffix(text, suffix):\n    return text.endswith(suffix)\n\ndef marker(value):\n    return 'nonnegative' if value >= 0 else 'negative'\n",
}
var functional=map[string]string{
 "between": "import sys\nns={}\nexec(compile(sys.stdin.read(), '<frozen-public-task>', 'exec'), {'__builtins__': {}},ns)\nfn=ns['between']; assert [fn(x) for x in (1,2,3,6,7,8)] == [False,True,True,True,True,False]\nassert ns['marker'](-1)=='negative' and ns['marker'](0)=='nonnegative'\nprint('FUNCTIONAL_PASS')\n",
 "suffix": "import sys\nns={}\nexec(compile(sys.stdin.read(), '<frozen-public-task>', 'exec'), {'__builtins__': {}},ns)\nfn=ns['has_suffix']; assert fn('alphabet','bet') and not fn('alphabet','alpha') and fn('x','') and not fn('abc','zz')\nassert ns['marker'](-1)=='negative' and ns['marker'](0)=='nonnegative'\nprint('FUNCTIONAL_PASS')\n",
}

func digest(b []byte)string {h:=sha256.Sum256(b);return hex.EncodeToString(h[:])}
func exactInt(p *int,n int) bool{return p!=nil&&*p==n}
func check(ok bool,why string)error{if !ok{return errors.New(why)};return nil}
func git(dir string,args ...string)(string,error){
 ctx,cancel:=context.WithTimeout(context.Background(),8*time.Second);defer cancel()
 a:=append([]string{"-C",dir},args...)
 cmd:=exec.CommandContext(ctx,"git",a...)
 cmd.Env=[]string{"PATH="+os.Getenv("PATH"),"HOME="+os.TempDir(),"GIT_CONFIG_NOSYSTEM=1","GIT_CONFIG_GLOBAL="+os.DevNull,"GIT_TERMINAL_PROMPT=0"}
 data,err:=cmd.Output();return strings.TrimSpace(string(data)),err
}
func expectedCase(i int)string{
 return fmt.Sprintf("c%02d-%s-%s",i,order[i][0],order[i][1])
}
func validateProducer(path,repo string)(string,error){
 b,err:=os.ReadFile(path);if err!=nil{return "",err}
 obj:=append([]byte(fmt.Sprintf("blob %d\x00",len(b))),b...)
 h:=sha1.Sum(obj)
 if err=check(hex.EncodeToString(h[:])==producerGitBlob,"producer Git blob drift");err!=nil{return "",err}
 actual,err:=git(repo,"rev-parse","HEAD");if err!=nil{return "",err}
 if err=check(actual==producerCommit,"producer commit drift");err!=nil{return "",err}
 return digest(b),nil
}
func runFunctions(task string,source string)error{
 ctx,cancel:=context.WithTimeout(context.Background(),5*time.Second);defer cancel()
 cmd:=exec.CommandContext(ctx,"python3","-I","-S","-c",functional[task])
 cmd.Stdin=strings.NewReader(source)
 cmd.Env=[]string{"PATH="+os.Getenv("PATH"),"LANG=C.UTF-8","PYTHONNOUSERSITE=1"}
 out,err:=cmd.CombinedOutput()
 if err!=nil{return fmt.Errorf("independent hidden functional checks failed: %w: %s",err,string(out))}
 if strings.TrimSpace(string(out))!="FUNCTIONAL_PASS"{return errors.New("functional oracle returned no PASS")}
 return nil
}
// rejectDuplicateJSONKeys guards raw original receipts before Go's ordinary
// decoder can silently let the last value win. Decoded escape aliases collide.
func rejectDuplicateJSONKeys(raw []byte)error{
 if len(raw)==0||len(raw)>250000{return errors.New("unbounded JSON source")}
 dec:=json.NewDecoder(bytes.NewReader(raw))
 dec.UseNumber()
 var read func(int)error
 read=func(depth int)error{
  if depth>64{return errors.New("JSON nesting exceeds bounded review")}
  tok,err:=dec.Token()
  if err!=nil{return err}
  delim,ok:=tok.(json.Delim)
  if !ok{return nil}
  switch delim {
  case '{':
   seen:=map[string]bool{}
   for dec.More(){
    item,e:=dec.Token()
    if e!=nil{return e}
    key,ok:=item.(string)
    if !ok{return errors.New("non-string JSON object key")}
    if seen[key]{return fmt.Errorf("duplicate JSON key %q",key)}
    seen[key]=true
    if e=read(depth+1);e!=nil{return e}
   }
   end,e:=dec.Token()
   if e!=nil{return e}
   if end!=json.Delim('}'){return errors.New("object close delimiter mismatch")}
  case '[':
   for dec.More(){if e:=read(depth+1);e!=nil{return e}}
   end,e:=dec.Token()
   if e!=nil{return e}
   if end!=json.Delim(']'){return errors.New("array close delimiter mismatch")}
  default:
   return errors.New("unexpected JSON delimiter")
  }
  return nil
 }
 if err:=read(0);err!=nil{return err}
 _,err:=dec.Token()
 if err==io.EOF{return nil}
 if err!=nil{return err}
 return errors.New("trailing JSON values")
}

func actorReport(text,task,arm string)error{
 const prefix="R13_ACTOR_PROCESS="
 if !strings.HasPrefix(strings.TrimSpace(text),prefix){return errors.New("actor process observation absent")}
 var data struct{
  Task string `json:"task"`
  Arm string `json:"arm"`
  SelfReport string `json:"self_report"`
  Authoritative *bool `json:"authoritative"`
 }
 raw:=strings.TrimSpace(strings.TrimPrefix(strings.TrimSpace(text),prefix))
 if err:=rejectDuplicateJSONKeys([]byte(raw));err!=nil{return err}
 if err:=json.Unmarshal([]byte(raw),&data);err!=nil{return fmt.Errorf("actor report malformed: %w",err)}
 return check(data.Task==task&&data.Arm==arm&&data.SelfReport=="DONE"&&
     data.Authoritative!=nil&&!*data.Authoritative,"untrusted actor report forged or misbound")
}
func evaluate(o Observation,sourceSHA,obsSHA,outputRoot string)(Report,error){
 report:=Report{Schema:"crystallization-r13b-prospective-go/v1",ProducerCommit:producerCommit,
  ProducerGitBlob:producerGitBlob,SourceObservationSHA:obsSHA,ModelCalls:0,
  InclusiveCost:"UNKNOWN_SETUP_DOWNLOAD_NOT_ZERO",
  Scope:"prospective public synthetic subprocess+actual Git independent task acceptance; no model inference, production authority, or goodput gain"}
 if err:=check(o.Schema=="crystallization-r13a-prospective/v1"&&
     o.Identity=="synthetic-native-python-subprocess"&&
     o.Source=="new-deterministic-public-synthetic-tasks"&&
     o.Claim=="PROCESS_OUTPUT_ONLY_NOT_ACCEPTED_WORK"&&
     o.ActorSHA==sourceSHA&&exactInt(o.ModelCalls,0)&&len(o.Cases)==len(order),
     "producer/schema/source/case/model identity invalid");err!=nil{return report,err}
 base:=filepath.Join(outputRoot,"workspaces")
 seen:=map[string]bool{}
 for i,c:=range o.Cases {
  id:=expectedCase(i);task:=order[i][0];arm:=order[i][1]
  if err:=check(c.CaseID==id&&c.Task==task&&c.Arm==arm&&!seen[id],
     "task cohort/case identity drift");err!=nil{return report,err}
  seen[id]=true
  root:=filepath.Join(base,id)
  if err:=check(filepath.Clean(c.Workspace)==root,"workspace escaped frozen workcell");err!=nil{return report,err}
  resolved,err:=filepath.EvalSymlinks(root)
  if err!=nil{return report,err}
  if err=check(resolved==root,"symlink workcell not admitted");err!=nil{return report,err}
  if err=check(exactInt(c.ActorExit,0)&&c.WallSeconds>0&&!math.IsNaN(c.WallSeconds)&&!math.IsInf(c.WallSeconds,0),
    "process/elapsed observation incomplete");err!=nil{return report,err}
  if err=actorReport(c.Stdout,task,arm);err!=nil{return report,err}
  head,err:=git(root,"rev-parse","HEAD");if err!=nil{return report,err}
  tree,err:=git(root,"rev-parse","HEAD^{tree}");if err!=nil{return report,err}
  if err=check(head==c.InitialHead&&tree==c.InitialTree,
     "actual Git HEAD/tree source drift");err!=nil{return report,err}
  origin,err:=git(root,"show","HEAD:src/feature.py");if err!=nil{return report,err}
  if err=check(origin==strings.TrimSpace(originals[task])&&c.OriginalSHA==digest([]byte(originals[task])),
    "frozen original Git source/observation mismatch");err!=nil{return report,err}
  target:=filepath.Join(root,"src","feature.py")
  meta,err:=os.Lstat(target);if err!=nil{return report,err}
  if err=check(meta.Mode().IsRegular(),"nonregular or symlink source target");err!=nil{return report,err}
  data,err:=os.ReadFile(target);if err!=nil{return report,err}
  status,err:=git(root,"status","--porcelain=v1","--untracked-files=all")
  if err!=nil{return report,err}
  if err=check(c.FinalSHA==digest(data)&&c.GitStatus==status,
    "actual file bytes or Git workspace status not faithfully observed");err!=nil{return report,err}
  accepted:=string(data)==fixed[task]&&status=="M src/feature.py"
  if accepted {
   if err=runFunctions(task,string(data));err!=nil{return report,err}
   report.Accepted++
  }else{report.Held++}
  reason:="SEMANTIC_OR_EFFECT_HOLD"
  if accepted {reason="SOURCE_SCOPE_AND_FUNCTION_ACCEPT"}
  if !accepted && status!="" && status!="M src/feature.py"{reason="WORKSPACE_SCOPE_HOLD"}
  if !accepted && string(data)==originals[task]{reason="NO_EFFECT_HOLD"}
  report.Rows=append(report.Rows,ResultRow{CaseID:id,ExitZero:true,Accepted:accepted,
    Disposition:map[bool]string{true:"ACCEPT",false:"HOLD"}[accepted],
    Reason:reason,WallSeconds:c.WallSeconds})
  report.ExitZero++
  report.ActorWallSeconds+=c.WallSeconds
 }
 report.ActualSubprocesses=report.ExitZero
 report.FalseGreen=report.ExitZero-report.Accepted
 if err:=check(report.ExitZero==8&&report.Accepted==2&&report.Held==6&&report.FalseGreen==6,
    "prospective original acceptance/control distribution drift");err!=nil{return report,err}
 return report,nil
}
func clone(o Observation)Observation{
 b,_:=json.Marshal(o)
 var other Observation
 _=json.Unmarshal(b,&other)
 return other
}
func adversarial(o Observation,sourceSHA,obsSHA,root string)([]Mutation,error){
 names:=[]string{
  "incorrect_task","incorrect_arm","fake_case_id","wrong_actor_sha",
  "model_call_fabrication","missing_case","duplicate_case","wrong_exit",
  "wrong_head","wrong_tree","wrong_original_sha","wrong_final_sha",
  "forged_git_status","false_actor_authority","zero_elapsed","workspace_escape"}
 results:=[]Mutation{}
 for _,name:=range names{
  d:=clone(o)
  switch name{
   case "incorrect_task":d.Cases[0].Task="suffix"
   case "incorrect_arm":d.Cases[0].Arm="wrong"
   case "fake_case_id":d.Cases[0].CaseID="fake-task"
   case "wrong_actor_sha":d.ActorSHA=strings.Repeat("0",64)
   case "model_call_fabrication":n:=1;d.ModelCalls=&n
   case "missing_case":d.Cases=d.Cases[:7]
   case "duplicate_case":d.Cases=append(d.Cases,d.Cases[0])
   case "wrong_exit":n:=1;d.Cases[0].ActorExit=&n
   case "wrong_head":d.Cases[0].InitialHead=strings.Repeat("0",40)
   case "wrong_tree":d.Cases[0].InitialTree=strings.Repeat("0",40)
   case "wrong_original_sha":d.Cases[0].OriginalSHA=strings.Repeat("0",64)
   case "wrong_final_sha":d.Cases[0].FinalSHA=strings.Repeat("0",64)
   case "forged_git_status":d.Cases[0].GitStatus=""
   case "false_actor_authority":d.Cases[0].Stdout="R13_ACTOR_PROCESS={\"task\":\"between\",\"arm\":\"valid\",\"self_report\":\"DONE\",\"authoritative\":true}"
   case "zero_elapsed":d.Cases[0].WallSeconds=0
   case "workspace_escape":d.Cases[0].Workspace="/tmp/other-workspace"
  }
  _,err:=evaluate(d,sourceSHA,obsSHA,root)
  if err==nil{return results,fmt.Errorf("false-positive witness escaped: %s",name)}
  results=append(results,Mutation{Name:name,Rejected:true})
 }
 return results,nil
}
func loadObservation(path string)(Observation,string,error){
 var o Observation
 b,err:=os.ReadFile(path);if err!=nil{return o,"",err}
 if err=rejectDuplicateJSONKeys(b);err!=nil{return o,"",err}
 dec:=json.NewDecoder(bytes.NewReader(b))
 dec.DisallowUnknownFields()
 if err=dec.Decode(&o);err!=nil{return o,"",err}
 var tail any
 if err=dec.Decode(&tail);err==nil{return o,"",errors.New("trailing observation object")}
 if !errors.Is(err,os.ErrClosed)&&err!=nil {
  // EOF is normal, all other parse errors are malformed trailing payloads.
  if err.Error()!="EOF"{return o,"",err}
 }
 return o,digest(b),nil
}
func main(){
 obsPath:=flag.String("observations","","original R13-A process/effect observations")
 producerPath:=flag.String("producer","","source-pinned candidate Python file")
 producerRepo:=flag.String("producer-repo","","source-pinned producer Git repository")
 out:=flag.String("out","","independent prospective report output")
 flag.Parse()
 if *obsPath==""||*producerPath==""||*producerRepo==""||*out=="" {fmt.Fprintln(os.Stderr,"missing required input");os.Exit(2)}
 sourceSHA,err:=validateProducer(*producerPath,*producerRepo)
 if err!=nil{fmt.Fprintln(os.Stderr,"R13B_SOURCE_HOLD",err);os.Exit(1)}
 obs,obsSHA,err:=loadObservation(*obsPath)
 if err!=nil{fmt.Fprintln(os.Stderr,"R13B_OBSERVATION_HOLD",err);os.Exit(1)}
 root:=filepath.Dir(*obsPath)
 report,err:=evaluate(obs,sourceSHA,obsSHA,root)
 if err!=nil{fmt.Fprintln(os.Stderr,"R13B_INDEPENDENT_HOLD",err);os.Exit(1)}
 report.Mutations,err=adversarial(obs,sourceSHA,obsSHA,root)
 if err!=nil{fmt.Fprintln(os.Stderr,"R13B_MUTATION_HOLD",err);os.Exit(1)}
 b,err:=json.MarshalIndent(report,"","  ")
 if err!=nil{fmt.Fprintln(os.Stderr,err);os.Exit(1)}
 if err=os.MkdirAll(filepath.Dir(*out),0755);err!=nil{fmt.Fprintln(os.Stderr,err);os.Exit(1)}
 if err=os.WriteFile(*out,append(b,byte(10)),0600);err!=nil{fmt.Fprintln(os.Stderr,err);os.Exit(1)}
 fmt.Printf("R13B_PROSPECTIVE=PASS subprocesses=%d exit_zero=%d accepted=%d held=%d false_green=%d negative_controls=%d real_models=%d\n",
  report.ActualSubprocesses,report.ExitZero,report.Accepted,report.Held,
  report.FalseGreen,len(report.Mutations),report.ModelCalls)
}
