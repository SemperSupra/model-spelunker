package main
import (
 "strings"
 "testing"
)
func TestFrozenSourceTasksAreNewAndDistinct(t *testing.T){
 if len(order)!=8 || len(originals)!=2 || len(fixed)!=2 {
  t.Fatal("new task denominator drift")
 }
 if originals["between"]==fixed["between"]||originals["suffix"]==fixed["suffix"]{
  t.Fatal("no distinct objective repair")
 }
 if strings.Contains(originals["between"],"sum_positive") || strings.Contains(originals["suffix"],"sum_positive"){
  t.Fatal("R10 source reused instead of prospective tasks")
 }
 if len(producerCommit)!=40 || len(producerGitBlob)!=40{t.Fatal("producer not pinned")}
}
func TestIndependentHeldoutFunctionExpectations(t *testing.T){
 for _,task:=range []string{"between","suffix"}{
  if err:=runFunctions(task,fixed[task]);err!=nil{
   t.Fatalf("known good %s: %v",task,err)
  }
  if err:=runFunctions(task,originals[task]);err==nil{
   t.Fatalf("original defective %s unexpectedly passed hidden tests",task)
  }
 }
}
func TestNoEmptyEvidenceCanClaimSuccess(t *testing.T){
 _,err:=evaluate(Observation{},"","","/tmp/inert")
 if err==nil{t.Fatal("missing original process and source evidence accepted")}
}
func TestActorSelfReportIsNeverAuthority(t *testing.T){
 correct:="R13_ACTOR_PROCESS={\"task\":\"between\",\"arm\":\"valid\",\"self_report\":\"DONE\",\"authoritative\":false}"
 if e:=actorReport(correct,"between","valid");e!=nil{t.Fatal(e)}
 falseAuth:="R13_ACTOR_PROCESS={\"task\":\"between\",\"arm\":\"valid\",\"self_report\":\"DONE\",\"authoritative\":true}"
 if e:=actorReport(falseAuth,"between","valid");e==nil{t.Fatal("forged actor authority accepted")}
 if e:=actorReport(correct,"suffix","valid");e==nil{t.Fatal("wrong task source accepted")}
}
func TestWitnessControlsWithoutStorage(t *testing.T){
 obs:=Observation{Schema:"crystallization-r13a-prospective/v1"}
 mutated:=clone(obs)
 mutated.Schema="fabricated"
 if obs.Schema==mutated.Schema {t.Fatal("mutation aliased original")}
}


func TestRawDuplicateKeysFailClosed(t *testing.T){
 good:="{\"real_model_calls\":0,\"cases\":[{\"case_id\":\"ok\"}]}"
 if e:=rejectDuplicateJSONKeys([]byte(good));e!=nil{t.Fatalf("valid bounded JSON rejected: %v",e)}
 for _,bad:=range []string{"{\"real_model_calls\":17,\"real_model_calls\":0}",
 "{\"real_model_calls\":0,\"rea\\u006c_model_calls\":17}",
 "{\"cases\":[{\"actor_exit\":1,\"actor_exit\":0}]}",
 "{\"ok\":1}{\"ok\":2}" }{
  if e:=rejectDuplicateJSONKeys([]byte(bad));e==nil{t.Fatalf("duplicate/trailing JSON accepted: %s",bad)}
 }
 tooDeep:=strings.Repeat("[",70)+"0"+strings.Repeat("]",70)
 if e:=rejectDuplicateJSONKeys([]byte(tooDeep));e==nil{t.Fatal("unbounded nested witness accepted")}
 validReport:="R13_ACTOR_PROCESS={\"task\":\"between\",\"arm\":\"valid\",\"self_report\":\"DONE\",\"authoritative\":false}"
 if e:=actorReport(validReport,"between","valid");e!=nil{t.Fatalf("normal actor provenance rejected: %v",e)}
 forged:="R13_ACTOR_PROCESS={\"task\":\"between\",\"arm\":\"valid\",\"self_report\":\"DONE\",\"authoritative\":true,\"authoritative\":false}"
 if e:=actorReport(forged,"between","valid");e==nil{t.Fatal("duplicate forged actor authority accepted")}
}
