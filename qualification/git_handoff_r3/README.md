# R3 Git-native rep handoff / stale-writer fencing experiment

Owner Model Spelunker #306, cross-referencing program Governance #261. This research fixture tests **ordinary Git ref semantics** using local bare repository and separate cloned actor processes/working directories on a public CPU runner. It is not a new portfolio ledger, not the GitHub Issues DLE, and not a production authority or exactly-once effect protocol.

## Hypotheses frozen prior to hosted execution

Actor A and actor B read one immutable generation. A commits bounded accepted work and an unresolved effect, pushes the successor ref. A stale B commit based on the old parent must fail the native non-fast-forward push, even though its local payload is internally well-formed. A fresh actor C must recover A's accepted work and pending effect, refuse a new rep until the effect is reconciled, reject protected-core drift, duplicate accepted work and logically contradictory effect status, then commit a synthetic outcome witness. Fresh actor D must recover generation three and current accepted evidence while stale B remains fenced. Run Go stdlib test invoking actual native Git CLI three times with race detector.

## Fault and truth boundaries

- Git CAS alone protects a **ref update**, not semantic authority, GitHub issue state, tool effect finalization or global permissions.
- A local test witness that marks an uncertain synthetic effect acknowledged does not prove a real third-party effect occurred exactly once. Production requires independent effect observation and current authority.
- Preserved original Git commits and declared generation/source digest distinguish logical source state from an agent's volatile session or prompt summary.
- Do not build another persistence service or session coordinator. If the experiment succeeds, compose this primitive only where an existing DLE owner already uses an immutable Git ref or equivalent enforced CAS.

Public synthetic fixtures only. No private source, local hosts, model inference, provider key, paid cloud or existing DLE mutation. Acceptance is limited to observed Git object/ref behavior under one runner and tested Git version.
