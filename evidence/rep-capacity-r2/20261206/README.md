# Rep-capacity R2 — immutable cloud evidence index

Date: 2026-12-06. Owner: Model Spelunker #306/#316/#139. Original provider ZIP artifacts have short retention; this index records provenance and hashes, not the original bytes.

## Pi native RPC continuation versus renewal

- Draft PR: https://github.com/SemperSupra/model-spelunker/pull/479 ; exact source head 5df40be067d74f1822fb5be3deb4b3f76f56f886 ; base 8c97012f779d137e3a45523f829bd75d118b15ce.
- Actual public run: https://github.com/SemperSupra/model-spelunker/actions/runs/47615261784 ; terminal success; pinned Pi 1.6.0; synthetic localhost provider.
- Three paired repetitions = 6 native Pi processes, 12 actual provider calls. Continued second request retained old-history marker 3/3; fresh-session second request excluded old-history marker 3/3. Both retained synthetic protected and accepted-state markers. Eight modified evidence controls rejected.
- Observed second provider JSON body 530 bytes continued versus 367 bytes renewed, a 30.8% fixture-only reduction; not a tokenizer, quality or accepted-work measurement.
- Original artifact 15972933561: ZIP 3969 bytes; sha256 2db87e8033e0192cf1f8497e22bf1928448fd42321b39b360436bc1bb5fffdc5; expires 2026-12-07T05:54:30Z.
- Archive original member hashes: observations.json sha256 42eac2414942fdda77c72c80e571af6e7f407294f807c50b1bbfd6a5856f98c7 ; verdict.json sha256 f82e5fe4c6b69144c8c8e5653ef2ad125e2c6063eafe18ba9799b10b7dde145e.
- Separate independent raw-wire review receipt sha256 a6b874ed96f1ae8ad1d0c23ff4fadf9c990d26f3d2de854423b062086b4e7bfe.

## llama-swap native limiter and route coverage

- Draft PR: https://github.com/SemperSupra/model-spelunker/pull/480 ; exact source head 42350aeb4be8bd0aac267e3f6257f34ccb0548ac ; upstream pinned mostlygeek/llama-swap@6ba7258036089b82e62370b62534cad3069f8ad2.
- Actual public run: https://github.com/SemperSupra/model-spelunker/actions/runs/47615500706 ; terminal success Go 1.27.3. Upstream native TestServer_ConcurrencyLimitMiddleware ran 3 repetitions of allow/reject429/reacquire (all PASS); exact source checks and 3 changed-source negatives PASS.
- Model-dispatched path includes optional global concurrency limiter. /upstream passthrough has its own inflight observation but bypasses that limiter in pinned source. Limiter releases after downstream HTTP handler return; backend terminal state remains UNKNOWN.
- Original artifact 15973660723: ZIP 2468 bytes; sha256 30e20704b7c9606fb7c42dfed437856e74bf2577ea40a2faa3d99f8b2be01f18; expires 2026-12-07T05:58:42Z.
- Original members: native-limiter.log sha256 cd36151fb40bf91974de3faafd77bf80521f82fbe08631c243f999a909c511dc ; source-verdict.json sha256 8eaec4f3a094739c464fd0fc2e2e6cf53ffc8369947511f993da65c359d8e846 ; upstream-head.txt sha256 30852729c78be48d65fb32a410c75af4880f154b7f20550117265279ac56b48a.

## Boundaries and resume

- These are public synthetic cloud experiments, not local-model inference. No physical KV or VRAM metrics, native real tokenizer capacity, actual model-backed goodput, authenticated grants, production DLE handoff, or backend-terminal credit guarantee.
- No merges, local host operations, paid inference, private runners, or CPE promotion. Local HIL continues to require IaC #672 admission.
- CPE nine research reuse/refinement assessments are recorded in https://github.com/mark-e-deyoung/concept-policy-engine-private/issues/202#issuecomment-7452648363 ; not canonically adjudicated or promoted.
- Next: exact native final serializer/tokenizer under existing #139, backend-owned terminal observation + common admission under #306/#316, durable DLE rep closeout with retired-writer fencing, then paired goodput DoE using admitted model.
- Source branches PR479 and PR480 are draft, unmerged; recover current GitHub owner DLE and exact heads before changing anything. Treat UNKNOWN as unknown rather than free capacity.
