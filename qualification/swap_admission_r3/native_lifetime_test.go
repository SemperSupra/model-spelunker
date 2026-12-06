package server

// R3 native middleware mechanism experiment. This file is copied into the
// source-pinned upstream's internal/server during public CI only; it is not a
// production change to llama-swap, its serving API, or its authority model.
import (
  "context"
  "net/http"
  "net/http/httptest"
  "sync"
  "sync/atomic"
  "testing"
  "time"
)

// TestRepLifetimeR3 distinguishes HTTP handler lifetime from synthetic
// backend-work lifetime after client cancellation. A semaphore permit is
// released at the former, not necessarily the latter.
func TestRepLifetimeR3(t *testing.T) {
  for _, tc := range []struct {
    name string
    returnOnCancel bool
    expectOverlap bool
  }{
    {"transport_return_before_backend_terminal", true, true},
    {"handler_follows_backend_terminal", false, false},
  } {
    t.Run(tc.name, func(t *testing.T) {
      started := make(chan struct{})
      firstDone := make(chan struct{})
      firstHandlerReturned := make(chan struct{})
      release := make(chan struct{})
      var releaseOnce sync.Once
      stopWorker := func() { releaseOnce.Do(func(){ close(release) }) }
      defer stopWorker()
      var active atomic.Int32
      var peak atomic.Int32
      var acceptedPeer atomic.Int32
      recordPeak := func(n int32) {
        for {
          cur := peak.Load()
          if n <= cur || peak.CompareAndSwap(cur, n) { return }
        }
      }
      handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        switch r.URL.Path {
        case "/first":
          defer close(firstHandlerReturned)
          n := active.Add(1)
          recordPeak(n)
          go func() {
            <-release
            active.Add(-1)
            close(firstDone)
          }()
          close(started)
          if tc.returnOnCancel {
            <-r.Context().Done()
            return
          }
          <-firstDone
          w.WriteHeader(http.StatusOK)
        case "/peer":
          n := active.Add(1)
          recordPeak(n)
          acceptedPeer.Add(1)
          active.Add(-1)
          w.WriteHeader(http.StatusOK)
        default:
          http.Error(w, "unknown synthetic path", http.StatusNotFound)
        }
      })
      // Actual unmodified upstream middleware, not a local imitation.
      native := CreateConcurrencyLimitMiddleware(1)(handler)
      srv := httptest.NewServer(native)
      defer srv.Close()
      client := &http.Client{Timeout: 2 * time.Second}
      ctx, cancel := context.WithCancel(context.Background())
      defer cancel()
      req, err := http.NewRequestWithContext(ctx, http.MethodGet, srv.URL+"/first", nil)
      if err != nil { t.Fatal(err) }
      requestFinished := make(chan struct{})
      go func() {
        defer close(requestFinished)
        resp, e := client.Do(req)
        if e == nil { _ = resp.Body.Close() }
      }()
      select { case <-started: case <-time.After(2*time.Second): t.Fatal("initial synthetic backend did not start") }
      cancel() // real client request cancellation, not backend completion
      select { case <-requestFinished: case <-time.After(2*time.Second): t.Fatal("client request did not end") }
      if active.Load() != 1 { t.Fatalf("backend work stopped on client cancel: %d", active.Load()) }

      peer := func() int {
        resp, e := client.Get(srv.URL+"/peer")
        if e != nil { t.Fatalf("peer HTTP error: %v", e) }
        defer resp.Body.Close()
        return resp.StatusCode
      }
      if tc.returnOnCancel {
        select { case <-firstHandlerReturned: case <-time.After(2*time.Second): t.Fatal("cancelled handler did not return") }
        // Middleware releases its deferred permit just after the downstream
        // handler returns. Retry finite probes to exclude that scheduling race.
        admitted := false
        for i:=0; i<30; i++ {
          s := peer()
          if s == http.StatusOK { admitted = true; break }
          if s != http.StatusTooManyRequests { t.Fatalf("unexpected peer status: %d",s) }
          time.Sleep(10*time.Millisecond)
        }
        if !admitted { t.Fatal("no permit after HTTP handler exit") }
        if got := peak.Load(); got != 2 {
          t.Fatalf("expected 2 simultaneous synthetic backend operations, saw %d", got)
        }
        if active.Load() != 1 { t.Fatal("first backend unexpectedly finished before explicit release") }
      } else {
        for i:=0; i<3; i++ {
          if s:=peer(); s != http.StatusTooManyRequests {
            t.Fatalf("backend-bound handler released credit before terminal: %d",s)
          }
          if active.Load()!=1 { t.Fatal("backend stopped during rejection probes") }
        }
        if acceptedPeer.Load()!=0 { t.Fatal("peer work admitted while backend-bound handler unresolved") }
      }
      stopWorker()
      select { case <-firstDone: case <-time.After(2*time.Second): t.Fatal("backend did not emit terminal event") }
      select { case <-firstHandlerReturned: case <-time.After(2*time.Second): t.Fatal("handler did not return after backend terminal") }
      accepted := false
      for i:=0;i<30;i++ {
        s:=peer()
        if s==http.StatusOK {accepted=true; break}
        if s!=http.StatusTooManyRequests {t.Fatalf("postterminal peer unexpected status %d",s)}
        time.Sleep(10*time.Millisecond)
      }
      if !accepted {t.Fatal("resource not reacquired after terminal handler")}
      if tc.expectOverlap && peak.Load()!=2 {t.Fatal("lost transport/backend overlap witness")}
      if !tc.expectOverlap && peak.Load()!=1 {t.Fatalf("unexpected backend overlap: %d",peak.Load())}
      if active.Load()!=0 {t.Fatal("synthetic backend activity leaked")}
      t.Logf("native credit witness: transport_early_exit=%v peak_backend_active=%d credit_reacquired=true backend_terminal_confirmed=true", tc.returnOnCancel, peak.Load())
    })
  }
}
