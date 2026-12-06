package bridge

// Posthoc composition of ACTUAL native Pi HTTP request bytes with the existing
// HMRC count/payload/capacity consistency checker. No tokenizer, pre-send gate,
// server permit or model inference is implemented or claimed by this package.
import (
  "bytes"
  "context"
  "encoding/base64"
  "encoding/json"
  "errors"
  "net/http"
  "net/http/httptest"
  "os"
  "reflect"
  "testing"
  "time"

  hmrc "example.com/sempersupra/hmrc-r0"
  capacity "example.com/sempersupra/rep-capacity-r0"
  telemetry "example.com/sempersupra/hmrc-telemetry-r0"
)
type requestEvidence struct {
  Phase string `json:"phase"`
  Payload json.RawMessage `json:"payload"`
  RawB64 string `json:"raw_body_b64"`
  RawSHA string `json:"raw_body_sha256"`
}
type caseEvidence struct {
  Rep int `json:"rep"`
  Arm string `json:"arm"`
  Error *string `json:"error"`
  Wire []requestEvidence `json:"wire"`
}
type campaign struct {
  Schema string `json:"schema"`
  Cases []caseEvidence `json:"cases"`
}
func snapshot() hmrc.Snapshot {
  source := func(s string) string { return capacity.Digest([]byte(s)) }
  return hmrc.Snapshot{Schema:"hmrc-r0",Generation:1,Scope:"synthetic-native-pi-r3",EffectiveCapacity:1000,Units:[]hmrc.Unit{
    {ID:"core",Scope:"synthetic-native-pi-r3",Kind:"protected",Tokens:150,SourceID:"protected-synthetic",SourceDigest:source("synthetic core"),Verified:true,Sequence:1},
    {ID:"active",Scope:"synthetic-native-pi-r3",Kind:"active",Tokens:210,SourceID:"active-synthetic",SourceDigest:source("synthetic active"),Verified:true,Sequence:2},
    {ID:"history1",Scope:"synthetic-native-pi-r3",Kind:"historical",Tokens:180,SourceID:"history-synthetic-1",SourceDigest:source("history1"),Verified:true,Sequence:3},
    {ID:"history2",Scope:"synthetic-native-pi-r3",Kind:"historical",Tokens:160,SourceID:"history-synthetic-2",SourceDigest:source("history2"),Verified:true,Sequence:4},
    {ID:"history3",Scope:"synthetic-native-pi-r3",Kind:"historical",Tokens:140,SourceID:"history-synthetic-3",SourceDigest:source("history3"),Verified:true,Sequence:5},
  }}
}
func capacityFixture(t *testing.T) capacity.CapacityEvidence {
  t.Helper()
  server:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
    if r.Method!=http.MethodGet || r.URL.Path!="/props" {http.Error(w,"bad",400);return}
    w.Header().Set("Content-Type","application/json")
    _,_=w.Write([]byte(`{"total_slots":1,"default_generation_settings":{"n_ctx":1000}}`))
  }))
  defer server.Close()
  got,err:=telemetry.Probe(context.Background(),server.Client(),telemetry.Config{Engine:"llama.cpp",BaseURL:server.URL})
  if err!=nil {t.Fatal(err)}
  if got.KVCachePressure!=nil || got.PromptCacheHitRate!=nil {t.Fatal("unobserved physical KV/cache metric was fabricated")}
  return capacity.CapacityEvidence{Observation:got,EngineGeneration:"synthetic-generation-1",ObservedAt:time.Now()}
}
func TestNativePiFinalWireBinding(t *testing.T) {
  path:=os.Getenv("PI_R3_WIRE_RECEIPT")
  if path=="" {t.Fatal("actual native Pi observer path required; cannot pass with authored-only data")}
  raw,err:=os.ReadFile(path)
  if err!=nil {t.Fatal(err)}
  var data campaign
  if err=json.Unmarshal(raw,&data);err!=nil {t.Fatal(err)}
  if data.Schema!="pi-rep-renew-r0" || len(data.Cases)!=6 {t.Fatalf("unexpected native Pi campaign: %s cases=%d",data.Schema,len(data.Cases))}
  obs:=capacityFixture(t)
  now:=obs.ObservedAt
  seen:=map[string]bool{}
  examined:=0
  mutated:=0
  for _,row:=range data.Cases {
    key:=string(rune('0'+row.Rep))+"-"+row.Arm
    if row.Rep<1||row.Rep>3||(row.Arm!="continue"&&row.Arm!="renew")||seen[key]||row.Error!=nil||len(row.Wire)!=2{
      t.Fatalf("incomplete or duplicated real native Pi case %s",key)
    }
    seen[key]=true
    for j,w:=range row.Wire {
      wantPhase:="rep1"; if j==1 {wantPhase="rep2"}
      if w.Phase!=wantPhase||len(w.Payload)==0 {t.Fatal("native request evidence missing")}
      transmitted,err:=base64.StdEncoding.DecodeString(w.RawB64)
      if err!=nil||len(transmitted)==0 {t.Fatal("missing real HTTP request bytes")}
      if capacity.Digest(transmitted)!="sha256:"+w.RawSHA {t.Fatal("raw original network bytes changed")}
      var original, parsed any
      if err=json.Unmarshal(transmitted,&original);err!=nil {t.Fatal(err)}
      if err=json.Unmarshal(w.Payload,&parsed);err!=nil||!reflect.DeepEqual(original,parsed) {
        t.Fatal("native HTTP bytes mismatch observer parsed event")
      }
      // This TEST fixture count is intentionally authored; it is not Pi's
      // native tokenizer output or proof of a context-capacity guarantee.
      s:=snapshot()
      identity:=capacity.Identity{Model:"fixture",Tokenizer:"AUTHORED_SYNTHETIC_NOT_NATIVE",Template:"native-pi-1.6.0",EngineGeneration:"synthetic-generation-1"}
      count:=capacity.CountEvidence{Identity:identity,ContextGeneration:s.Generation,PayloadDigest:capacity.Digest(transmitted),Tokens:840,Provenance:"authored-only-not-native-tokenization"}
      forecast:=hmrc.Forecast{NextTurnTokens:80,ReserveTokens:60}
      eval:=func(s hmrc.Snapshot, b []byte, id capacity.Identity, c capacity.CountEvidence, o capacity.CapacityEvidence, at time.Time) error {
        d,e:=capacity.Evaluate(s,b,id,c,o,forecast,at,time.Second)
        if e==nil && (!d.Compact||d.AfterProjectedTokens!=640) {t.Fatalf("HMRC decision mismatch: %+v",d)}
        return e
      }
      if e:=eval(s,transmitted,identity,count,obs,now);e!=nil{t.Fatalf("real Pi wire HMRC consistency rejected: %v",e)}
      examined++
      assertError:=func(name string,expected error,s hmrc.Snapshot,b []byte,id capacity.Identity,c capacity.CountEvidence,o capacity.CapacityEvidence,at time.Time){
        t.Helper()
        if e:=eval(s,b,id,c,o,at);!errors.Is(e,expected){t.Fatalf("%s accepted incorrect witness: %v",name,e)}
        mutated++
      }
      assertError("late-body",capacity.ErrBinding,s,append(bytes.Clone(transmitted),' '),identity,count,obs,now)
      wrongID:=identity;wrongID.Template="post-count-template"
      assertError("template-drift",capacity.ErrBinding,s,transmitted,wrongID,count,obs,now)
      wrongCount:=count;wrongCount.Tokens++
      assertError("count-mismatch",capacity.ErrBinding,s,transmitted,identity,wrongCount,obs,now)
      wrongCount=count;wrongCount.ContextGeneration++
      assertError("stale-context-generation",capacity.ErrBinding,s,transmitted,identity,wrongCount,obs,now)
      wrongObs:=obs;wrongObs.EngineGeneration="different-process"
      assertError("restarted-capacity",capacity.ErrCapacity,s,transmitted,identity,count,wrongObs,now)
      wrongObs=obs;wrongObs.ObservedAt=now.Add(-3*time.Second)
      assertError("stale-capacity",capacity.ErrCapacity,s,transmitted,identity,count,wrongObs,now)
      wrongObs=obs;wrongObs.Observation.ReportedDefaultSlotContextTokens=nil
      assertError("unknown-capacity",capacity.ErrCapacity,s,transmitted,identity,count,wrongObs,now)
      s.OpenToolTransactions=1
      assertError("unsettled-effect",hmrc.ErrBoundary,s,transmitted,identity,count,obs,now)
    }
  }
  if len(seen)!=6||examined!=12||mutated!=96 {t.Fatalf("incomplete actual native protocol evidence: cases=%d requests=%d mutants=%d",len(seen),examined,mutated)}
  t.Logf("ACTUAL_PI_WIRE_HMRC_CONSISTENCY=PASS cases=%d actual_requests=%d mutated_negative_checks=%d token_count=AUTHORED_NOT_NATIVE admission=NOT_GRANTED",len(seen),examined,mutated)
}
