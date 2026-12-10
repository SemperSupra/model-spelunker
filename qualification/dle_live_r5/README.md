# R5-B authenticated GitHub remote CAS / synthetic rep handoff

Owner Model Spelunker #306 and governance #261. This folder contains a PUBLIC SYNTHETIC-only source fixture in a segregated draft branch, not the live authoritative DLE state or any credential. All mutations used the already-connected GitHub API and the branch's exact content SHA.

## Exact observed remote sequence

1. Source branch `rdte/github-cas-r5-20261206` starts from public main `077bf8f4d8ba66a77b73b74b6f10741df7531dc1`. Initial `state.json` generation 1 created at GitHub commit `38023dd47cbe2292727177b1d38f3bac386999f6`, blob `6fa5933099191fe016730f81187247055b83e7db`. Protected core hash `96c548e7319222a5ed40f41f4a6514468e4cffc16a34305149c2cead6ec1264b`.
2. A read the blob and committed generation 2 at `d6e24994bb201fd56a3d6e23b3d89f4dfdb47773`, blob `efb17e6506db0f3fbbe0848a840ac96a4bd62d77`; accepted `task-A-test-only`, recorded effect `effect-X-unknown` as PENDING rather than falsely completed.
3. Competing B sent `update_file` with stale generation-1 GitHub content SHA `6fa5933099191fe016730f81187247055b83e7db` and conflicting task. GitHub rejected it with native 409 CONFLICT: content path does not match expected blob SHA. No competing content was written.
4. Fresh source readback confirmed generation-2 accepted item and pending effect. C synthesized an explicit test-only effect outcome and advanced generation 3 at `350cebbf85e074fb5b44ac5331107732c37894ce`, blob `593902d4e15c1ffc28c29fa8f2b9f790c3bca23b`.
5. Fresh follow-up readback verified unchanged protected hash, accepted work, no pending effect and one synthetic acknowledged effect. The stale generation-2 SHA `efb17e6506db0f3fbbe0848a840ac96a4bd62d77` was retried against generation 3: again GitHub native 409 CONFLICT. There is no model-driven speculation of a success from an HTTP conflict.

## What this does and does not qualify

PASS_BOUNDED: actual authenticated GitHub connection's file-contents API rejects stale content-SHA writes, preserves source history across revisions, and supports current-state readback. This is stronger external evidence than the local bare-Git R3 simulated origin. The test did NOT perform a concurrent race (calls deliberately ordered), test GitHub Issues optimistic locking, provide cryptographically distinct per-actor principals, validate current mission authorization, or prove that any third-party tool effect happened exactly once. GitHub's accepted write does not establish semantic approval or accepted task competence.

Next: compose the existing authoritative DLE's source-appropriate read/write and effect observations with the actual Pi session renewal and real backend completion; preserve independent accepted-result verification and scoped authorization. No new portfolio state service, private assets, production issue-body edits, paid cloud, physical local host, promotion or merge.
