# Harness intervention cloud repetitions — 2026-12-06

Owner: [Spelunker #139](https://github.com/SemperSupra/model-spelunker/issues/139).
Candidate: [draft PR #472](https://github.com/SemperSupra/model-spelunker/pull/472).
The qualified source commit is `8c97012f779d137e3a45523f829bd75d118b15ce`.
This separate receipt branch retains evidence without changing that candidate head.

| Run | Direct operation | Native Pi | Disposition |
| --- | --- | --- | --- |
| [R1 / 47608913992](https://github.com/SemperSupra/model-spelunker/actions/runs/47608913992) | Nine correct values and fifteen correct rejections; all 24 cases failed the strict network criterion because Python startup attempted four local nscd socket calls | All 21 protocol cases passed; three accepted typed tasks and three retained guarded errors had zero configured-provider requests | Failed direct criterion retained |
| [R2 / 47609211954](https://github.com/SemperSupra/model-spelunker/actions/runs/47609211954) | Nine of nine operations, fifteen of fifteen invalid requests and fifteen of fifteen outer-result controls passed; all 24 candidate traces had zero network syscalls and only the initial Python exec | All 21 protocol cases passed again; nine tampered-receipt controls rejected | Both jobs and all three existing companion workflows passed |

R2 adds Python `-S` to measured children and liveness controls. It does not filter
out socket events or relax the network criterion. Pi uses the explicitly pinned
Node 22.23.5 version observed in R1. A separate timeout-path control established
that the driver retains partial evidence and stops after its first timeout.

For each Pi run, the missing, throwing and malformed handlers each continued to
the configured provider in all three repetitions. The transform arm delivered
exactly the expected user string, but the provider only returned a synthetic
acknowledgement; this is not a semantic-equivalence or refusal-quality result.
Explicitly guarded operation failures ended with a retained rejection, which is
not counted as task completion. Exit code alone is not the acceptance signal.

## Evidence custody

`run-manifest.json` binds each run and job to its source, counts, package identity
and compressed evidence SHA-256. The four `.tar.gz` files are byte-for-byte copies
decoded from the public job-log bundles and verified against their emitted digest,
byte count and file count. The direct bundles contain individual syscall traces,
stdout, stderr and the independent report. Pi bundles contain raw observations,
expectations, independent verdict and npm/runtime identity.

The workflow uses standard public Ubuntu runners, two jobs with eight-minute
limits, a synthetic provider and no live inference keys. These two new jobs
retain evidence in free job logs and do not upload Actions artifacts or enable
package caches. Existing repository checks ran independently. This record is
not an audit of account-wide billing.

## Scope

These are deterministic operation and native protocol screening repetitions.
They do not estimate reasoning quality, accepted outcomes per resource unit,
general refusal recovery, production reliability or a security boundary.
The direct no-network observation covers its measured process tree; Pi counts
cover its configured synthetic provider. Missing handlers remain a demonstrated
fallback path. No candidate merge or production activation follows from this
receipt.
