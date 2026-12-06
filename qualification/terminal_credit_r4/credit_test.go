package credit

// Reference test state machine only. Production serving must reuse the actual
// engine/ingress authority rather than deploy this fixture as a second scheduler.
import (
 "errors"
 "fmt"
 "sync"
 "testing"
)
var ErrBusy=errors.New("backend credit unavailable")
var ErrStale=errors.New("unmatched or stale completion")
var ErrUnknown=errors.New("backend outcome unresolved")
type ref struct {ID string; Epoch uint64; Generation uint64; Scope string}
type work struct {Ref ref; Unknown bool; ClientGone bool}
type gate struct {mu sync.Mutex; Epoch,Next uint64; Capacity int; Slots map[string]*work; Completed map[string]ref}
func newGate()*gate{return &gate{Epoch:1,Capacity:1,Slots:make(map[string]*work),Completed:make(map[string]ref)}}
func(g *gate)Acquire(scope string,gen uint64)(ref,error){
 g.mu.Lock();defer g.mu.Unlock()
 if scope!="synthetic-r4"||gen!=g.Epoch{return ref{},ErrStale}
 if len(g.Slots)>=g.Capacity{return ref{},ErrBusy}
 g.Next++;r:=ref{ID:fmt.Sprintf("op-%d",g.Next),Epoch:g.Epoch,Generation:gen,Scope:scope}
 g.Slots[r.ID]=&work{Ref:r};return r,nil
}
func(g *gate)Disconnect(r ref)error{g.mu.Lock();defer g.mu.Unlock();w,ok:=g.Slots[r.ID];if !ok||w.Ref!=r{return ErrStale};w.ClientGone=true;return nil}
func(g *gate)Timeout(r ref)error{g.mu.Lock();defer g.mu.Unlock();w,ok:=g.Slots[r.ID];if !ok||w.Ref!=r{return ErrStale};w.Unknown=true;return nil}
// confirmed is an authored synthetic terminal witness, not authentication.
func(g *gate)Terminal(r ref,confirmed bool)error{
 g.mu.Lock();defer g.mu.Unlock()
 if !confirmed{return ErrUnknown}
 w,ok:=g.Slots[r.ID]
 if !ok{if last,done:=g.Completed[r.ID];done&&last==r{return nil};return ErrStale}
 if w.Ref!=r||r.Epoch!=g.Epoch{return ErrStale}
 delete(g.Slots,r.ID);g.Completed[r.ID]=r;return nil
}
func(g *gate)Restart(){g.mu.Lock();defer g.mu.Unlock();g.Epoch++;for _,w:=range g.Slots{w.Unknown=true}}
// ReconcileOld requires a separate terminal witness after an epoch change.
func(g *gate)ReconcileOld(r ref,confirmed bool)error{
 g.mu.Lock();defer g.mu.Unlock()
 if !confirmed{return ErrUnknown}
 w,ok:=g.Slots[r.ID];if !ok||w.Ref!=r||r.Epoch>=g.Epoch||!w.Unknown{return ErrStale}
 delete(g.Slots,r.ID);g.Completed[r.ID]=r;return nil
}
func(g *gate)Active()int{g.mu.Lock();defer g.mu.Unlock();return len(g.Slots)}
func TestBackendOwnedTerminalCredit(t *testing.T){
 g:=newGate()
 a,e:=g.Acquire("synthetic-r4",1);if e!=nil{t.Fatal(e)}
 if _,e=g.Acquire("synthetic-r4",1);!errors.Is(e,ErrBusy){t.Fatal("two actors took the same observed free credit")}
 if e=g.Disconnect(a);e!=nil{t.Fatal(e)}
 if e=g.Timeout(a);e!=nil{t.Fatal(e)}
 if _,e=g.Acquire("synthetic-r4",1);!errors.Is(e,ErrBusy){t.Fatal("client timeout returned a backend credit")}
 if e=g.Terminal(a,false);!errors.Is(e,ErrUnknown){t.Fatal("unknown terminal released credit")}
 forged:=a;forged.Scope="other"
 if e=g.Terminal(forged,true);!errors.Is(e,ErrStale){t.Fatal("wrong scope released work")}
 forged=a;forged.Epoch++
 if e=g.Terminal(forged,true);!errors.Is(e,ErrStale){t.Fatal("wrong epoch released work")}
 if g.Active()!=1{t.Fatal("unwitnessed worker finished")}
 if e=g.Terminal(a,true);e!=nil{t.Fatal(e)}
 if e=g.Terminal(a,true);e!=nil{t.Fatal("idempotent duplicate terminal failed")}
 if g.Active()!=0{t.Fatal("credit not returned on terminal")}
 b,e:=g.Acquire("synthetic-r4",1);if e!=nil{t.Fatal(e)}
 if b.ID==a.ID{t.Fatal("operation identity reused")}
 g.Restart()
 if _,e=g.Acquire("synthetic-r4",2);!errors.Is(e,ErrBusy){t.Fatal("restart freed unresolved backend slot")}
 if e=g.Terminal(b,true);!errors.Is(e,ErrStale){t.Fatal("stale worker completed across generation without reconciliation")}
 if e=g.ReconcileOld(b,false);!errors.Is(e,ErrUnknown){t.Fatal("unconfirmed recovery reported terminal")}
 if e=g.ReconcileOld(b,true);e!=nil{t.Fatal(e)}
 if _,e=g.Acquire("synthetic-r4",1);!errors.Is(e,ErrStale){t.Fatal("old epoch re-admitted")}
 c,e:=g.Acquire("synthetic-r4",2);if e!=nil{t.Fatal(e)}
 if e=g.Terminal(c,true);e!=nil{t.Fatal(e)}
 if g.Active()!=0{t.Fatal("backend slot leaked")}
 t.Log("R4_TERMINAL_CREDIT=PASS early_client_close=HELD unknown=HELD stale_epoch=REJECTED duplicate_terminal=IDEMPOTENT reconciled_restart=PASS")
}
func TestAtomicThirtyTwoObservers(t *testing.T){
 g:=newGate()
 const count=32
 var wg sync.WaitGroup
 wins:=make(chan ref,count);fails:=make(chan error,count)
 for i:=0;i<count;i++{wg.Add(1);go func(){defer wg.Done();r,e:=g.Acquire("synthetic-r4",1);if e==nil{wins<-r}else{fails<-e}}()}
 wg.Wait();close(wins);close(fails)
 got:=[]ref{};for r:=range wins{got=append(got,r)}
 if len(got)!=1||g.Active()!=1{t.Fatalf("double admission among %d claimants: %d",count,len(got))}
 n:=0;for e:=range fails{if !errors.Is(e,ErrBusy){t.Fatalf("unexpected failure: %v",e)};n++}
 if n!=count-1{t.Fatalf("rejected=%d",n)}
 if e:=g.Terminal(got[0],true);e!=nil{t.Fatal(e)}
 t.Logf("R4_ATOMIC_ADMISSION=PASS bidders=%d admitted=1 denied=%d",count,n)
}
