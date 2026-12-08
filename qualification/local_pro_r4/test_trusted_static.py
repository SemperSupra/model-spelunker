#!/usr/bin/env python3
"""Public source qualification must never expose an alternate hosted secret path."""
from pathlib import Path

root=Path(__file__).resolve().parents[2]
legacy=root/".github/workflows/local-pro-r4-trusted.yml"
assert not legacy.exists(), "SECONDARY_HOSTED_SECRET_WORKFLOW_PROHIBITED"

public=root/".github/workflows/local-pro-r4-public.yml"
workflow=public.read_text(encoding="utf-8")
assert "pull_request:" in workflow
assert "workflow_dispatch:" not in workflow
assert "runs-on: ubuntu-24.04" in workflow
assert "ref: 3cce7a3bec6df884b5856cd81e046ef594fcff02" in workflow
assert "OPENROUTER_API_KEY: "+"$"+"{{ secrets." not in workflow
assert "OPENROUTER_MANAGEMENT_KEY: "+"$"+"{{ secrets." not in workflow
print("PASS R4 public source-only CI with no alternate credential workflow")
