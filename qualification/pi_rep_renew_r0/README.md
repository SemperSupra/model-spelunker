# Pi rep-renew R2 — actual RPC session replacement with synthetic provider

Owner: Model Spelunker #306/#139; source stacked on native Pi experimental PR #472 at `8c97012f779d137e3a45523f829bd75d118b15ce`. No source files owned by PR #472 or the model-server workcell are modified.

## Frozen questions and outcome

Can a **real Pi RPC process** keep the selected model configured while replacing only the session history, then send a second provider request with a source-bound prepared brief, unlike the continuing-session control?

Three paired repetitions each of `continue` and `renew`; rotate arm order. Both arms use the **same pinned package and configured mock model**, two synthetic OpenAI-compatible provider exchanges per case, and the same prepared second-rep user message. The first message includes a unique old-history marker. The second includes a unique protected-core marker and accepted-result marker, restored from a written/read-back synthetic checkpoint, but deliberately does **not** contain the old-history marker.

Prospectively require exactly two actual provider requests per case, two native `agent_end` observations, complete in-order RPC confirmations, stable first-session identity, and a distinct second-session identity only in `renew`. On the **actual second provider wire request**, `continue` must retain the old-history marker, while `renew` must omit it; both must retain the governing core and accepted result. Missing native state, missing provider observation or an unsettled agent is an explicit failure, not a zero-work success. An independent verifier imports no experiment-driver code and rejects eight altered-copy controls. Preserve failures and raw observations.

## Resource envelope

Use existing public `@earendil-works/pi-coding-agent@1.6.0` lockfile and package integrity from PR #472; Node 22.23.5, standard public Ubuntu24.04 runner, eight-minute job timeout, zero remote model/API billing. Isolated temporary HOME/agent directory, offline mode, no native tools, MCP, extensions, skills or external credentials. Only a loopback mock OpenAI-compatible provider is served. Keep one Pi process per case and never move private DLE/CPE contents to public CI.

## Qualification limits

This is real **harness session behavior**, not a model-backed task quality or end-to-end goodput measurement. It does not show KV reuse, prompt tokenization, physical server cache release, authority grants, durable DLE writeback or distributed fencing. Pi RPC success/agent_end is not independently accepted task work. The synthetic accepted marker and checkpoint are not a production source-of-truth implementation. Exact package-to-upstream-source correspondence is not established by this experiment. A real operating candidate still requires validated provider and backend terminal observations, actual admission and independent outcome oracles.

## Reproduce

```bash
npm ci --prefix qualification/pi_intervention_r1 --ignore-scripts --no-audit --no-fund
python3 qualification/pi_rep_renew_r0/run_native.py --pi qualification/pi_intervention_r1/node_modules/.bin/pi --out /tmp/rep-renew-observed.json --reps 3
python3 qualification/pi_rep_renew_r0/verify_native.py --receipt /tmp/rep-renew-observed.json --out /tmp/rep-renew-verdict.json
```
