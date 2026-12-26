# R9-A: source-bound R8 failure taxonomy

This research source is disjoint from R9-B accounting and older R5–R8 experiment implementation. It replays the *unchanged* R8 original native Pi/Qwen3 output archive at SHA256 `d133af098b886bf30c95874bd596f0573bfc6852535f6c5745ef4d28650b4fec` from evidence-only commit `0e5dd8a231132602df3a9f5413a6b3dba7d0a072`, requiring original R8 4 actual calls and strict1/4/protector1/4 accepted task records.

The diagnostic code classifies raw output as empty, one-line, multiline, or fenced/Markdown, and records the independently observed strict/syntax statuses, exact model request identity, native finish/cost, without changing output, executing a model, editing files, or promoting a failed task. A **separately written reviewer** re-reads the frozen source archive and computes the same classifications; it rejects twelve altered reports and any mismatch in source/task/record identity. The same raw model responses cannot become new accepted work merely because a different parser looks at them.

One public/free Ubuntu24.04 GitHub Actions job performs the source/hash and independent review and retains bounded raw results in logs. Source draft/unmerged; no protected key, private hosted CI, sovereign worktree, production authority, CPE promotion or model retries.
