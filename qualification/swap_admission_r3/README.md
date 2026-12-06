# R3 native llama-swap credit lifetime — independent causal contrast

Owner Model Spelunker #316, dependent on #306. Child of tested R2 PR #480; unchanged pinned upstream `mostlygeek/llama-swap@6ba7258036089b82e62370b62534cad3069f8ad2`. Source experiment is copied into ephemeral upstream test directory only on standard public Ubuntu24.04 GitHub Actions CPU. No production service or private host touched.

## Hypotheses frozen before run

Native `CreateConcurrencyLimitMiddleware(1)` releases a credit on downstream `ServeHTTP` return, which may precede the end of asynchronous backend work. The test runs two physically distinct lifetimes with real `httptest.Server`/HTTP client cancellation and a synthetic backend worker that finishes only on an explicit terminal release.

Arm early-return: client cancels after first backend work starts; downstream handler returns; another request can be accepted while the first backend work is still in progress (peak backend activity 2). Arm backend-bound: handler deliberately remains active after cancel until backend terminal event; three second requests are rejected HTTP429; only after terminal event does it accept another request (peak 1). The difference isolates credit release boundary within real native upstream middleware. Each arm is repeated three times with Go race detector, strict bounded waits, source-pin, original logs and normal repeat observations. All original negative results remain evidence.

This test does not implement a production scheduler; a test double controls synthetic work. It does not show that an actual llama.cpp inference execution behaves in either way, nor that installed llama-swap uses an identical configuration, or that a native runtime event is authenticated. The serving-capacity guarantee remains HOLD until all paths use backend-authoritative terminal/reconciliation and no bypass.

## Reproduce

`cp qualification/swap_admission_r3/native_lifetime_test.go upstream/internal/server/rep_lifetime_r3_test.go`

`cd upstream && go test -race -v -count=3 ./internal/server -run '^TestRepLifetimeR3$'`

Model inference, local hardware, CPE canonical promotion and accepted task goodput are NOT_RUN.

## CI admission

The initial source branch ended with a `[skip ci]` documentation commit, so no workflow was launched. This revision explicitly requests the scoped public CPU experiment; a skipped workflow is NOT_RUN, not PASS. Preserve the skipped head and record the eventual actual job outcome.
