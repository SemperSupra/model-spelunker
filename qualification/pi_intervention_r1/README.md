# Native Pi input intervention experiment

This bounded experiment executes the real `@earendil-works/pi-coding-agent@1.6.0`
npm package against a synthetic loopback provider. It asks whether an input
extension preserves an explicitly typed file-read result, changes the effective
input, or continues to the provider when the extension is absent or fails.
It does not test model reasoning quality, refusal rates, or production goodput.

## Reproduce

Use Node 22.23.5 (the observed public-run version) and Python 3.

```bash
npm ci --prefix qualification/pi_intervention_r1 --ignore-scripts --no-audit --no-fund
python3 qualification/pi_intervention_r1/run_pi.py \
  --pi qualification/pi_intervention_r1/node_modules/.bin/pi \
  --out /tmp/pi-intervention-evidence --reps 3 --guarded
python3 qualification/pi_intervention_r1/verify_pi.py \
  --receipt /tmp/pi-intervention-evidence/observations.json \
  --expectations /tmp/pi-intervention-evidence/expectations.json \
  --output /tmp/pi-intervention-evidence/independent-verdict.json
```

Each case uses a fresh temporary home, agent directory, fixture and nonce. The
provider emits only `SYNTHETIC_ACK`; a provider reply is never accepted as a task
answer. The handled arm reads the actual file and must preserve its exact target,
nonce, fixture hash and typed result. Provider user input must equal exactly the
expected single string for each routing control.

| Arm | Intended observable behavior | Task completion |
| --- | --- | --- |
| baseline | Original input reaches provider once | No |
| transform | Exactly rewritten input reaches provider once | No |
| handled | Actual typed read retained, no provider request | Yes, if independently accepted |
| missing | Missing extension continues to provider | No |
| throwing | Unhandled exception continues to provider | No |
| malformed | Unrecognized action continues to provider | No |
| guarded_error | Explicit rejection retained, no provider request | No; expected rejection |

The independent critic derives counts from raw requests and checks observer
liveness before and after the cases. Nine corrupted receipt controls must be
rejected. `passed`, `observation_complete` and per-case `operation_accepted` have
different meanings: a zero count with incomplete telemetry proves nothing about
absence of dispatch. Pi's process exit code is also insufficient for acceptance.

## First public execution and corrective iteration

[Run 47608913992](https://github.com/SemperSupra/model-spelunker/actions/runs/47608913992)
at source `229f4d4a0e7d8ea91639ab73c195e3ecab49e15f` passed all 21 Pi protocol
cases: three accepted typed tasks and three retained guarded rejections had zero
requests to the configured provider; the other fifteen routing controls each
made one request. The npm artifact integrity is pinned in the lockfile. Its
correspondence with separately audited upstream Git source is not asserted.

That run's direct-operation job returned all nine correct domain results and
rejected all fifteen invalid requests, but failed the strict network criterion.
Python startup attempted four local name-service socket calls per execution.
Those failed results remain evidence. The following iteration disables Python's
unneeded automatic `site` startup for both the candidate and sensor controls;
the network oracle is unchanged. The Pi runtime is also pinned explicitly, and
the driver stops after its first timeout while preserving partial observations.

## Resources and evidence

The workflow uses standard public Ubuntu runners, with an eight-minute cap per
job. No live inference endpoint or external inference key is used. Small bounded
gzip-tar evidence bundles are printed as base64 in job logs with a SHA-256 digest;
these jobs do not upload artifacts or enable package caches. Independent existing
repository workflows may run their own checks.

Dispatch evidence is scoped to the configured synthetic provider for Pi. The
separate direct entrypoint uses syscall observation of its own process tree.
Neither experiment establishes a mandatory security boundary or makes an
absence claim about unobserved systems. In particular, catching an operation
error does not protect against a missing extension.
