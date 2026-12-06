package guard

// Test-only loopback receiver for real Pi 1.6.0 outbound HTTP requests.
// Structural byte admission and synthetic backend terminal tracking; NOT
// production authorization, actual tokenizer, or a new inference scheduler.
import (
 "bytes"
 "context"
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "fmt"
 "io"
 "net/http"
 "net/http/httptest"
 "os"
 "os/exec"
 "path/filepath"
 "strings"
 "sync"
 "sync/atomic"
 "testing"
 "time"
)
const core="SYNTHETIC CORE: protect boundary."
const maxBody=65536
type receipt struct {Kind,Hash string; Length int}
type gate struct {
 credit chan struct{}
 done chan struct{}
 auto atomic.Bool
 active,peak,admitted,rejected,completed atomic.Int32
 mu sync.Mutex
 records []receipt
}
func newGate()*gate{g:=&gate{credit:make(chan struct{},1),done:make(chan struct{})};g.credit<-struct{}{};return g}
func(g *gate)record(r receipt){g.mu.Lock();defer g.mu.Unlock();g.records=append(g.records,r)}
func(g *gate)recorded(kind string)bool{g.mu.Lock();defer g.mu.Unlock();for _,r:=range g.records{if r.Kind==kind{return true}};return false}
func(g *gate)firstHash()string{g.mu.Lock();defer g.mu.Unlock();for _,r:=range g.records{if r.Kind=="admitted"{return r.Hash}};return ""}
func valid(body []byte)bool{
 var p struct{Model string `json:"model"`;Messages []struct{Role string `json:"role"`;Content json.RawMessage `json:"content"`} `json:"messages"`;Tools json.RawMessage `json:"tools"`}
 if json.Unmarshal(body,&p)!=nil||p.Model!="fixture"||len(p.Messages)==0{return false}
 if len(p.Tools)>0&&string(p.Tools)!="null"&&string(p.Tools)!="[]"{return false}
 for _,m:=range p.Messages{if(m.Role=="system"||m.Role=="developer")&&strings.Contains(string(m.Content),core){return true}}
 return false
}
func(g *gate)ServeHTTP(w http.ResponseWriter,r *http.Request){
 if r.Method!="POST"||r.URL.Path!="/v1/chat/completions"{http.NotFound(w,r);return}
 b,e:=io.ReadAll(io.LimitReader(r.Body,maxBody+1))
 if e!=nil||len(b)>maxBody{g.rejected.Add(1);g.record(receipt{Kind:"oversize"});http.Error(w,"oversize",413);return}
 h:=sha256.Sum256(b);hash:="sha256:"+hex.EncodeToString(h[:])
 if !valid(b){g.rejected.Add(1);g.record(receipt{Kind:"structure_denied",Hash:hash,Length:len(b)});http.Error(w,"invalid final body",422);return}
 select {case <-g.credit:default:
  g.rejected.Add(1);g.record(receipt{Kind:"capacity_denied",Hash:hash,Length:len(b)})
  w.Header().Set("Retry-After","1");http.Error(w,"busy",429);return
 }
 g.admitted.Add(1);g.record(receipt{Kind:"admitted",Hash:hash,Length:len(b)})
 n:=g.active.Add(1)
 for {p:=g.peak.Load();if n<=p||g.peak.CompareAndSwap(p,n){break}}
 // Worker owns the permit. HTTP client disconnect never releases it.
 terminal:=make(chan struct{})
 go func(){
  if g.auto.Load(){time.Sleep(15*time.Millisecond)}else{<-g.done}
  g.active.Add(-1);g.completed.Add(1);g.credit<-struct{}{};close(terminal)
  g.record(receipt{Kind:"backend_terminal"})
 }()
 select{
 case <-r.Context().Done():g.record(receipt{Kind:"client_disconnected"});return
 case <-terminal:
 }
 w.Header().Set("Content-Type","text/event-stream")
 for _,f:=range []string{
  `data: {"id":"fixture","object":"chat.completion.chunk","created":1,"model":"fixture","choices":[{"index":0,"delta":{"role":"assistant","content":"SYNTHETIC_ACK"},"finish_reason":null}]}

`,
  `data: {"id":"fixture","object":"chat.completion.chunk","created":1,"model":"fixture","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}

`,
  "data: [DONE]\n\n",
 }{_,_=io.WriteString(w,f)}
}
func bodyFor(model,sys string)[]byte{b,_:=json.Marshal(map[string]any{"model":model,"messages":[]map[string]string{{"role":"system","content":sys},{"role":"user","content":"synthetic"}}, "stream":true});return b}
func send(t *testing.T,url string,b []byte)int{t.Helper();resp,e:=http.Post(url+"/v1/chat/completions","application/json",bytes.NewReader(b));if e!=nil{t.Fatal(e)};defer resp.Body.Close();_,_=io.Copy(io.Discard,io.LimitReader(resp.Body,65536));return resp.StatusCode}
func wait(t *testing.T,what string,f func()bool){t.Helper();deadline:=time.Now().Add(5*time.Second);for time.Now().Before(deadline){if f(){return};time.Sleep(10*time.Millisecond)};t.Fatalf("timeout: %s",what)}
func TestRealPiPreDispatchAndBackendCredit(t *testing.T){
 pi:=os.Getenv("PI_NATIVE_BIN");if pi==""{t.Fatal("pinned Pi binary required; no synthetic-only pass")}
 exe,e:=filepath.Abs(pi);if e!=nil{t.Fatal(e)}
 g:=newGate();srv:=httptest.NewServer(g);defer srv.Close()
 root:=t.TempDir();home:=filepath.Join(root,"home");agent:=filepath.Join(root,"agent")
 if e=os.MkdirAll(home,0700);e!=nil{t.Fatal(e)}
 if e=os.MkdirAll(agent,0700);e!=nil{t.Fatal(e)}
 models:=map[string]any{"providers":map[string]any{"fixture":map[string]any{"baseUrl":srv.URL+"/v1","api":"openai-completions","apiKey":"synthetic-not-secret","models":[]map[string]any{{"id":"fixture","contextWindow":8192,"maxTokens":256}}}}}
 config,_:=json.Marshal(models)
 if e=os.WriteFile(filepath.Join(agent,"models.json"),config,0600);e!=nil{t.Fatal(e)}
 ctx,cancel:=context.WithTimeout(context.Background(),12*time.Second);defer cancel()
 cmd:=exec.CommandContext(ctx,exe,"-p","--no-session","--no-tools","--no-mcp","--no-extensions","--no-skills","--no-prompt-templates","--no-themes","--no-context-files","--offline","--provider","fixture","--model","fixture","--system-prompt",core,"--","R4 native synthetic message")
 cmd.Dir=root;cmd.Env=[]string{"PATH="+os.Getenv("PATH"),"HOME="+home,"PI_CODING_AGENT_DIR="+agent,"CI=true","NO_COLOR=1","PI_OFFLINE=1","PI_TELEMETRY=0","LANG=C.UTF-8"}
 var output bytes.Buffer;cmd.Stdout=&output;cmd.Stderr=&output
 if e=cmd.Start();e!=nil{t.Fatal(e)}
 wait(t,"real Pi final request",func()bool{return g.admitted.Load()==1&&g.active.Load()==1})
 if got:=send(t,srv.URL,[]byte("{bad"));got!=422{t.Fatalf("malformed reached backend: %d",got)}
 if got:=send(t,srv.URL,bodyFor("wrong",core));got!=422{t.Fatalf("wrong model reached backend: %d",got)}
 if got:=send(t,srv.URL,bodyFor("fixture","missing core"));got!=422{t.Fatalf("missing core reached backend: %d",got)}
 if got:=send(t,srv.URL,bytes.Repeat([]byte("X"),maxBody+1));got!=413{t.Fatalf("oversize reached backend: %d",got)}
 good:=bodyFor("fixture",core)
 if got:=send(t,srv.URL,good);got!=429{t.Fatalf("double admitted: %d",got)}
 _=cmd.Process.Kill();_=cmd.Wait()
 wait(t,"disconnect witness",func()bool{return g.recorded("client_disconnected")})
 if got:=send(t,srv.URL,good);got!=429{t.Fatalf("disconnect released backend slot: %d",got)}
 if g.active.Load()!=1||g.admitted.Load()!=1{t.Fatal("backend reservation was not preserved")}
 g.auto.Store(true);close(g.done)
 wait(t,"first terminal",func()bool{return g.completed.Load()==1&&g.active.Load()==0})
 if got:=send(t,srv.URL,good);got!=200{t.Fatalf("terminal did not release slot: %d",got)}
 wait(t,"second terminal",func()bool{return g.completed.Load()==2})
 if g.peak.Load()!=1||g.admitted.Load()!=2||g.rejected.Load()!=6{
  t.Fatalf("bad counters peak=%d admitted=%d denied=%d",g.peak.Load(),g.admitted.Load(),g.rejected.Load())
 }
 hash:=g.firstHash();if len(hash)!=71{t.Fatalf("missing actual Pi native provider-wire digest %q",hash)}
 t.Logf("R4_PI_NATIVE_GATE=PASS received_actual_native_request_sha=%s structurally_denied=4 capacity_denied=2 client_abort=HELD backend_terminal=RELEASED peak=1 native_tokenizer=UNKNOWN",hash)
}
func TestStandaloneGuardNegative(t *testing.T){
 g:=newGate();g.auto.Store(true);srv:=httptest.NewServer(g);defer srv.Close()
 if s:=send(t,srv.URL,bodyFor("fixture",core));s!=200{t.Fatalf("valid synthetic request: %d",s)}
 if s:=send(t,srv.URL,bodyFor("fixture","no core"));s!=422{t.Fatalf("invalid synthetic request: %d",s)}
 if g.admitted.Load()!=1||g.rejected.Load()!=1||g.peak.Load()!=1{t.Fatal("fixture counters")}
}
var _=fmt.Sprintf
