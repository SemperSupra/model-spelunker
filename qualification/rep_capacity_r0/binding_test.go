package capacity

import (
 "context"
 "errors"
 "net/http"
 "net/http/httptest"
 "path/filepath"
 "reflect"
 "testing"
 "time"

 hmrc "example.com/sempersupra/hmrc-r0"
 evidence "example.com/sempersupra/hmrc-evidence-r2"
 intent "example.com/sempersupra/hmrc-intent-r7"
 rebuild "example.com/sempersupra/hmrc-rebuild-r8"
 telemetry "example.com/sempersupra/hmrc-telemetry-r0"
)

const owner = "R0 synthetic controlling source: preserve current scope"
const transcript = "R0 synthetic tool observation; no external effect"

func fixture() (hmrc.Snapshot,evidence.Catalog,[]byte,Identity,CountEvidence) {
 c:=evidence.Catalog{Records:[]evidence.Source{
  {ID:"OWNER",Scope:"synthetic-atlas",Status:"accepted",Bytes:[]byte(owner)},
  {ID:"H1",Scope:"synthetic-atlas",Status:"accepted",Bytes:[]byte("historical one")},
  {ID:"H2",Scope:"synthetic-atlas",Status:"advisory",Bytes:[]byte("historical two")},
  {ID:"H3",Scope:"synthetic-atlas",Status:"accepted",Bytes:[]byte("historical three")},
 }}
 s:=hmrc.Snapshot{Schema:"hmrc-r0",Generation:1,Scope:"synthetic-atlas",EffectiveCapacity:1000,Units:[]hmrc.Unit{
  {ID:"owner",Scope:"synthetic-atlas",Kind:"protected",Tokens:150,SourceID:"OWNER",SourceDigest:Digest([]byte(owner)),Verified:true,Sequence:1},
  {ID:"active",Scope:"synthetic-atlas",Kind:"active",Tokens:210,SourceID:"SYN_ONLY",SourceDigest:Digest([]byte(transcript)),Verified:true,Sequence:2},
  {ID:"h1",Scope:"synthetic-atlas",Kind:"historical",Tokens:180,SourceID:"H1",SourceDigest:Digest([]byte("historical one")),Verified:true,Sequence:3},
  {ID:"h2",Scope:"synthetic-atlas",Kind:"historical",Tokens:160,SourceID:"H2",SourceDigest:Digest([]byte("historical two")),Verified:true,Sequence:4},
  {ID:"h3",Scope:"synthetic-atlas",Kind:"historical",Tokens:140,SourceID:"H3",SourceDigest:Digest([]byte("historical three")),Verified:true,Sequence:5},
 }}
 payload:=[]byte("{\"messages\":[\"synthetic finalized envelope\"],\"tools\":[]}")
 id:=Identity{Model:"synthetic-model",Tokenizer:"synthetic-count-fixture",Template:"fixture-v1",EngineGeneration:"fixture-process-1"}
 count:=CountEvidence{Identity:id,ContextGeneration:1,PayloadDigest:Digest(payload),Tokens:840,Provenance:"authored-synthetic-count-not-native-tokenization"}
 return s,c,payload,id,count
}

func observe(t *testing.T, body string) CapacityEvidence {
 t.Helper()
 srv:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  if r.Method!="GET"||r.URL.Path!="/props"{t.Errorf("unexpected telemetry request");http.Error(w,"bad",400);return}
  w.Header().Set("Content-Type","application/json")
  _,_=w.Write([]byte(body))
 }))
 defer srv.Close()
 o,e:=telemetry.Probe(context.Background(),srv.Client(),telemetry.Config{Engine:"llama.cpp",BaseURL:srv.URL})
 if e!=nil {t.Fatal(e)}
 if o.KVCachePressure!=nil || o.PromptCacheHitRate!=nil {t.Fatal("fabricated native metric")}
 return CapacityEvidence{Observation:o,EngineGeneration:"fixture-process-1",ObservedAt:time.Now()}
}

func TestFinalRequestBindingRejectsLateMutation(t *testing.T) {
 s,_,payload,id,count:=fixture()
 cap:=observe(t,`{"total_slots":1,"default_generation_settings":{"n_ctx":1000}}`)
 now:=cap.ObservedAt
 f:=hmrc.Forecast{NextTurnTokens:80,ReserveTokens:60}
 d,e:=Evaluate(s,payload,id,count,cap,f,now,time.Second)
 if e!=nil || !d.Compact || d.AfterProjectedTokens!=640 {t.Fatalf("joined policy: %+v %v",d,e)}
 cases:=[]struct{name string; change func(*hmrc.Snapshot,*[]byte,*Identity,*CountEvidence)}{
  {"late-payload-change",func(_ *hmrc.Snapshot,p *[]byte,_ *Identity,_ *CountEvidence){*p=append(*p,' ')}},
  {"new-template",func(_ *hmrc.Snapshot,_ *[]byte,i *Identity,_ *CountEvidence){i.Template="fixture-v2"}},
  {"new-model",func(_ *hmrc.Snapshot,_ *[]byte,i *Identity,_ *CountEvidence){i.Model="different"}},
  {"stale-context-generation",func(s *hmrc.Snapshot,_ *[]byte,_ *Identity,_ *CountEvidence){s.Generation++}},
  {"wrong-total",func(_ *hmrc.Snapshot,_ *[]byte,_ *Identity,c *CountEvidence){c.Tokens++}},
  {"absent-count-witness",func(_ *hmrc.Snapshot,_ *[]byte,_ *Identity,c *CountEvidence){c.Provenance=""}},
 }
 for _,tc:=range cases {t.Run(tc.name,func(t *testing.T){
  ss,_,p,ii,cc:=fixture();tc.change(&ss,&p,&ii,&cc)
  if _,e:=Evaluate(ss,p,ii,cc,cap,f,now,time.Second);!errors.Is(e,ErrBinding){t.Fatalf("accepted stale count: %v",e)}
 })}
}

func TestUnknownStaleAndRestartedCapacityHold(t *testing.T){
 s,_,payload,id,count:=fixture();f:=hmrc.Forecast{NextTurnTokens:80,ReserveTokens:60}
 cap:=observe(t,`{"total_slots":7,"default_generation_settings":{"n_ctx":1000}}`)
 if _,e:=Evaluate(s,payload,id,count,cap,f,cap.ObservedAt.Add(2*time.Second),time.Second);!errors.Is(e,ErrCapacity){t.Fatalf("stale capacity: %v",e)}
 cap.EngineGeneration="fixture-process-2"
 if _,e:=Evaluate(s,payload,id,count,cap,f,cap.ObservedAt,time.Second);!errors.Is(e,ErrCapacity){t.Fatalf("restarted capacity: %v",e)}
 cap=observe(t,`{"total_slots":7}`)
 if _,e:=Evaluate(s,payload,id,count,cap,f,cap.ObservedAt,time.Second);!errors.Is(e,ErrCapacity){t.Fatalf("unknown context treated as free: %v",e)}
}

func TestRealCloseoutReopenAndSourceBoundSuccessor(t *testing.T){
 s,c,payload,id,count:=fixture()
 cap:=observe(t,`{"total_slots":1,"default_generation_settings":{"n_ctx":1000}}`)
 f:=hmrc.Forecast{NextTurnTokens:80,ReserveTokens:60}
 root:=t.TempDir();j,e:=intent.Open(filepath.Join(root,"intent"));if e!=nil{t.Fatal(e)};defer j.Close()
 if e=j.Prepare([]byte(owner),[]byte("synthetic bounded operation"));e!=nil{t.Fatal(e)}
 if e=j.Begin();e!=nil{t.Fatal(e)}
 s.OpenToolTransactions=1
 if _,e=Evaluate(s,payload,id,count,cap,f,cap.ObservedAt,time.Second);!errors.Is(e,hmrc.ErrBoundary){t.Fatalf("compacted open effect: %v",e)}
 if _,e=rebuild.Build(s,c,j,[]byte(transcript));!errors.Is(e,rebuild.ErrHold){t.Fatalf("rebuilt open effect: %v",e)}
 // An unchanged snapshot flag cannot erase an actually unresolved journal.
 s.OpenToolTransactions=0
 if _,e=rebuild.Build(s,c,j,[]byte(transcript));!errors.Is(e,rebuild.ErrHold){t.Fatalf("unknown effect lost: %v",e)}
 if e=j.WriteSyntheticWitness();e!=nil{t.Fatal(e)}
 if e=j.Acknowledge(true);e!=nil{t.Fatal(e)}
 before,e:=rebuild.Build(s,c,j,[]byte(transcript));if e!=nil{t.Fatal(e)}
 path:=filepath.Join(root,"context.json")
 session,e:=evidence.Open(path,c,&s);if e!=nil{t.Fatal(e)}
 if _,e=evidence.Open(path,c,nil);!errors.Is(e,evidence.ErrBusy){t.Fatalf("second writer: %v",e)}
 plan,e:=Evaluate(s,payload,id,count,cap,f,cap.ObservedAt,time.Second);if e!=nil{t.Fatal(e)}
 next,e:=session.Apply(plan);if e!=nil||next.Generation!=2{t.Fatalf("checkpoint: %v %+v",e,next)}
 if _,e=session.Apply(plan);!errors.Is(e,hmrc.ErrStale){t.Fatalf("stale plan: %v",e)}
 if e=session.Close();e!=nil{t.Fatal(e)}
 successor,e:=evidence.Open(path,c,nil);if e!=nil{t.Fatal(e)};defer successor.Close()
 if _,e=session.Apply(plan);!errors.Is(e,evidence.ErrClosed){t.Fatalf("retired writer: %v",e)}
 recovered,e:=successor.Read();if e!=nil{t.Fatal(e)}
 after,e:=rebuild.Build(recovered,c,j,[]byte(transcript));if e!=nil{t.Fatal(e)}
 if !reflect.DeepEqual(before.ProtectedData,after.ProtectedData)||!reflect.DeepEqual(before.ActiveToolData,after.ActiveToolData)||
  len(after.EvictedSourceRefs)!=2||len(after.AdvisoryData)!=1||after.SystemMessageFromMemory||
  after.EngineKVAdvice!="engine-owns-physical-kv"{t.Fatalf("successor changed protected meaning: %+v",after)}
 // A source still present by ID but superseded cannot prepare a successor.
 c.Records[0].Status="superseded"
 if _,e=rebuild.Build(recovered,c,j,[]byte(transcript));!errors.Is(e,rebuild.ErrInvalid){t.Fatalf("superseded source reused: %v",e)}
 t.Log("REAL_HMRC_COUNT_BINDING_CHECKPOINT_REOPEN=PASS; synthetic counts; native tokenizer=NOT_RUN; serving admission=NOT_GRANTED")
}

