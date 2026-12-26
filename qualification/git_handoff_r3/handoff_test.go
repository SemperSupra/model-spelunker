package handoff

// Git-native test of content-addressed rep state, stale-writer rejection,
// and fresh-process recovery. A local bare Git fixture is NOT a deployed DLE.
import (
  "context"
  "crypto/sha256"
  "encoding/hex"
  "encoding/json"
  "errors"
  "os"
  "os/exec"
  "path/filepath"
  "slices"
  "strings"
  "testing"
  "time"
)

const scope = "public-synthetic-rep-r3"
const protectedText = "synthetic owner core; never lose current scope"
const effectID = "synthetic-effect-01"

type state struct {
  Generation int `json:"generation"`
  Scope string `json:"scope"`
  ProtectedDigest string `json:"protected_digest"`
  Accepted []string `json:"accepted"`
  Pending []string `json:"pending"`
  Acknowledged []string `json:"acknowledged"`
}
func coreDigest() string {
  sum := sha256.Sum256([]byte(protectedText))
  return "sha256:"+hex.EncodeToString(sum[:])
}
func git(dir string, args ...string) (string,error) {
  ctx,cancel:=context.WithTimeout(context.Background(), 10*time.Second)
  defer cancel()
  cmd:=exec.CommandContext(ctx,"git",args...)
  cmd.Dir=dir
  cmd.Env=append(os.Environ(),
    "GIT_CONFIG_GLOBAL=/dev/null", "GIT_CONFIG_NOSYSTEM=1",
    "GIT_AUTHOR_NAME=R3 Test Actor", "GIT_AUTHOR_EMAIL=actor@invalid.example",
    "GIT_COMMITTER_NAME=R3 Test Actor", "GIT_COMMITTER_EMAIL=actor@invalid.example",
    "GIT_TERMINAL_PROMPT=0")
  out,err:=cmd.CombinedOutput()
  return string(out),err
}
func mustGit(t *testing.T,dir string,args ...string) string {
  t.Helper()
  out,err:=git(dir,args...)
  if err!=nil {t.Fatalf("git %v: %v: %s",args,err,out)}
  return strings.TrimSpace(out)
}
func read(t *testing.T, repo string) state {
  t.Helper()
  data,err:=os.ReadFile(filepath.Join(repo,"state.json"))
  if err!=nil {t.Fatal(err)}
  var s state
  if e:=json.Unmarshal(data,&s);e!=nil{t.Fatal(e)}
  return s
}
func write(t *testing.T, repo string, s state) {
  t.Helper()
  b,e:=json.MarshalIndent(s,"","  ")
  if e!=nil {t.Fatal(e)}
  if e=os.WriteFile(filepath.Join(repo,"state.json"),append(b,byte(10)),0600);e!=nil{t.Fatal(e)}
}
func verify(s state, previousGeneration int) error {
  if s.Scope!=scope || s.ProtectedDigest!=coreDigest() || s.Generation<previousGeneration+1 {
    return errors.New("source scope/protected core/generation not trustworthy")
  }
  seen:=map[string]bool{}
  for _,id:=range s.Accepted {if id==""||seen["A:"+id] {return errors.New("duplicate accepted work")};seen["A:"+id]=true}
  for _,id:=range s.Pending {if id==""||seen["P:"+id] {return errors.New("duplicate pending effects")};seen["P:"+id]=true}
  for _,id:=range s.Acknowledged {if id==""||seen["R:"+id] {return errors.New("duplicate resolved effects")};seen["R:"+id]=true}
  for _,id:=range s.Pending {if slices.Contains(s.Acknowledged,id){return errors.New("effect pending and acknowledged simultaneously")}}
  return nil
}
func ready(s state) bool {return len(s.Pending)==0}
func commitState(t *testing.T, path string, msg string) string {
  t.Helper()
  mustGit(t,path,"add","state.json")
  mustGit(t,path,"commit","-qm",msg)
  return mustGit(t,path,"rev-parse","HEAD")
}
func TestGitRepHandoffR3(t *testing.T) {
  root:=t.TempDir()
  bare:=filepath.Join(root,"authority.git")
  seed:=filepath.Join(root,"seed")
  a:=filepath.Join(root,"actor-a")
  b:=filepath.Join(root,"actor-b")
  c:=filepath.Join(root,"actor-c")
  d:=filepath.Join(root,"actor-d")
  mustGit(t,root,"init","-q","--bare","--initial-branch=main",bare)
  mustGit(t,root,"init","-q","--initial-branch=main",seed)
  write(t,seed,state{Generation:1,Scope:scope,ProtectedDigest:coreDigest(),
    Accepted:[]string{},Pending:[]string{},Acknowledged:[]string{}})
  first:=commitState(t,seed,"source: initial accepted scope")
  mustGit(t,seed,"remote","add","origin",bare)
  mustGit(t,seed,"push","-q","origin","HEAD:main")
  mustGit(t,root,"clone","-q","--branch","main",bare,a)
  mustGit(t,root,"clone","-q","--branch","main",bare,b)
  if mustGit(t,a,"rev-parse","HEAD")!=first || mustGit(t,b,"rev-parse","HEAD")!=first {
    t.Fatal("two actor incarnations did not read the same initial authority")
  }

  // Actor A accepts bounded useful work but preserves an uncertain tool
  // effect instead of silently reporting closeout as complete.
  aState:=read(t,a)
  aState.Generation=2
  aState.Accepted=[]string{"accepted-task-1"}
  aState.Pending=[]string{effectID}
  if err:=verify(aState,1);err!=nil{t.Fatal(err)}
  write(t,a,aState)
  committedA:=commitState(t,a,"actor-A: accepted work and unresolved effect")
  mustGit(t,a,"push","-q","origin","HEAD:main")

  // Actor B had the old source and tries a conflicting result. Native Git
  // ref update refuses the non-fast-forward push, even though its local
  // validation alone would accept the internal shape.
  bState:=read(t,b)
  bState.Generation=2
  bState.Accepted=[]string{"contradictory-stale-task"}
  if err:=verify(bState,1);err!=nil{t.Fatal(err)}
  write(t,b,bState)
  commitState(t,b,"actor-B: stale competing writer")
  rejected,err:=git(b,"push","origin","HEAD:main")
  if err==nil || !(strings.Contains(rejected,"rejected")||strings.Contains(rejected,"fetch first")) {
    t.Fatalf("stale writer unexpectedly admitted: %q, err=%v",rejected,err)
  }
  if ref:=mustGit(t,b,"ls-remote","origin","refs/heads/main");!strings.HasPrefix(ref,committedA) {
    t.Fatalf("stale writer affected authority: %s",ref)
  }

  // Actor C is an independently cloned fresh incarnation; it sees accepted
  // A state but MUST HOLD until an externally witnessed outcome is reconciled.
  mustGit(t,root,"clone","-q","--branch","main",bare,c)
  recovered:=read(t,c)
  if recovered.Generation!=2 || !slices.Equal(recovered.Accepted,[]string{"accepted-task-1"}) ||
      !slices.Equal(recovered.Pending,[]string{effectID}) || ready(recovered) {
    t.Fatalf("fresh successor lost accepted/pending state: %+v",recovered)
  }
  tampered:=recovered; tampered.ProtectedDigest="sha256:wrong"
  if verify(tampered,1)==nil {t.Fatal("corrupt protected source was accepted")}
  duplicated:=recovered;duplicated.Accepted=[]string{"accepted-task-1","accepted-task-1"}
  if verify(duplicated,1)==nil {t.Fatal("duplicate accepted task was accepted")}
  impossible:=recovered; impossible.Acknowledged=[]string{effectID}
  if verify(impossible,1)==nil {t.Fatal("same effect pending and acknowledged accepted")}

  // This is a declared SYNTHETIC reconciliation witness, not evidence that
  // an external effect really happened exactly once.
  recovered.Generation=3
  recovered.Pending=[]string{}
  recovered.Acknowledged=[]string{effectID}
  if err:=verify(recovered,2);err!=nil||!ready(recovered){t.Fatalf("cannot reconcile synthetic effect: %v",err)}
  write(t,c,recovered)
  committedC:=commitState(t,c,"actor-C: synthetic acknowledged effect after readback")
  mustGit(t,c,"push","-q","origin","HEAD:main")
  if committedC==committedA {t.Fatal("reconciliation did not advance immutable source")}

  // New incarnation D materializes only the current accepted state. Stale B
  // cannot overwrite the now-resolved generation by retrying its old push.
  mustGit(t,root,"clone","-q","--branch","main",bare,d)
  latest:=read(t,d)
  if err:=verify(latest,2);err!=nil || !ready(latest) ||
     latest.Generation!=3 || !slices.Equal(latest.Accepted,[]string{"accepted-task-1"}) ||
     !slices.Equal(latest.Acknowledged,[]string{effectID}) {
    t.Fatalf("new incarnation failed source-bound resume: %+v err=%v",latest,err)
  }
  if _,err:=git(b,"push","origin","HEAD:main");err==nil {
    t.Fatal("stale actor could overwrite reconciled successor state")
  }
  if mustGit(t,d,"rev-parse","HEAD")!=committedC {t.Fatal("accepted ref identity changed unexpectedly")}
  t.Logf("GIT_NATIVE_FRESH_INCARNATION=PASS initial=%s accepted=%s reconciled=%s stale_writer=REJECTED unknown_effect=HELD protected_core=RETAINED",first,committedA,committedC)
}
