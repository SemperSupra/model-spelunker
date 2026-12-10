package main
import (
 "os/exec"
 "strings"
 "testing"
)
func TestFrozenTaskSourcesDistinct(t *testing.T){
 if betweenOriginal==betweenFixed||suffixOriginal==suffixFixed{
  t.Fatal("no independently distinguishable source fix")
 }
 if len(order)!=4||len(producerCommit)!=40||len(producerGitBlob)!=40{t.Fatal("unbound cohort")}
 if strings.Contains(betweenOriginal,"sum_positive") || strings.Contains(suffixOriginal,"ascending_pairs") {
  t.Fatal("prior development corpus reused")
 }
}
func knownFunction(task,source string)(bool,error){
 script:="import sys\nns={}\nexec(compile(sys.stdin.read(), '<public_source_known>', 'exec'), {'__builtins__': {}}, ns)\n"
 if task=="between" {
  script+="fn=ns['between']; assert [fn(v) for v in (1,2,3,6,7,8)] == [False,True,True,True,True,False]\n"
 }else{
  script+="fn=ns['has_suffix']; assert fn('alphabet','bet') and not fn('alphabet','alpha') and fn('x','') and not fn('abc','zz')\n"
 }
 script+="assert ns['marker'](-1)=='negative' and ns['marker'](0)=='nonnegative'\nprint('FUNCTIONAL_PASS')\n"
 cmd:=exec.Command("python3","-I","-S","-c",script)
 cmd.Stdin=strings.NewReader(source)
 out,err:=cmd.CombinedOutput()
 return strings.TrimSpace(string(out))=="FUNCTIONAL_PASS"&&err==nil,err
}
func TestIndependentKnownSourceFunctionalOracle(t *testing.T){
 for _,item:=range []struct{task,old,good string}{{"between",betweenOriginal,betweenFixed},{"suffix",suffixOriginal,suffixFixed}}{
  pass,e:=knownFunction(item.task,item.good)
  if e!=nil||!pass{t.Fatalf("expected source fails %s: %v",item.task,e)}
  pass,_=knownFunction(item.task,item.old)
  if pass{t.Fatalf("original defective source unexpectedly passed %s",item.task)}
 }
}
func TestRawDuplicateKeysFailClosed(t *testing.T){
 if err:=uniqueJSON([]byte(`{"a":1,"nested":{"a":1},"arr":[{"a":2}]}`));err!=nil{
  t.Fatalf("valid bounded document rejected: %v",err)
 }
 for _,raw:=range []string{
  `{"real_model_calls":4,"real_model_calls":0}`,
  `{"real_model_calls":4,"real_model_calls":0}`,
  `{"actor":{"exit":1,"exit":0}}`,
  `{"a":1}{"a":2}`,
 }{
  if err:=uniqueJSON([]byte(raw));err==nil{t.Fatalf("accepted forged JSON %s",raw)}
 }
}
func TestBlankModelCannotSelfCertify(t *testing.T){
 _,err:=evaluate(Receipt{},"","","/tmp/nowhere")
 if err==nil{t.Fatal("missing model, provenance and output cannot pass")}
}
func TestStructuredCohortScope(t *testing.T){
 for _,item:=range []struct{task,expected string}{{"between",betweenFixed},{"suffix",suffixFixed}}{
  _,fixed,ok:=originals(item.task)
  if !ok||fixed!=item.expected{t.Fatal("independent oracle task drift")}
 }
}
