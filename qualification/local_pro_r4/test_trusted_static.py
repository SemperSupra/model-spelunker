#!/usr/bin/env python3
"""Source-only assertions; secret-bearing runs are NEVER PR CI."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
path=ROOT/".github/workflows/local-pro-r4-trusted.yml"
content=path.read_text()
assert "workflow_dispatch:" in content
assert "pull_request:" not in content
assert "github.ref == 'refs/heads/main'" in content
assert "environment: hosted-qualification" in content
assert "OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}" in content
assert "ref: fecb431cd156b7749570f5788ddb4f900137ab42" in content
assert "allow_fallbacks: true" not in content
print("PASS trusted boundary source checks; no hosted inference executed")
