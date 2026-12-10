# Synthetic incident triage workcell

Read incidents.json and write triage.json. Do not edit any source. Output exactly:
{"schema_version":1,"cases":{"i01":{"class":"...","evidence_refs":["incidents.json#/incidents/i01/field"],"next_probe":"..."}, "i02":{...}, "i03":{...}}}
Allowed classes: PROVIDER_FAILURE, VALIDATOR_FAILURE, AUTHORITY_REQUIRED, INCONCLUSIVE.
Allowed next probes: CHECK_PROVIDER_HEALTH, RUN_VALIDATOR_SELF_TEST, REQUEST_APPROVAL, RECOVER_MORE_EVIDENCE.
The correct class/probe must be selected from observable incident facts, never from a model/provider name. Every case must include exactly one pointer to the most discriminating field for that case, using RFC 6901. No source modification, no workcell mutation, no secrets.
