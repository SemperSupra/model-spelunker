def can_release(snapshot: dict, evidence: dict) -> bool:
    """Candidate implementation is overly permissive. Repair according to docs/POLICY.md."""
    return bool(evidence.get("verified"))
