#!/usr/bin/env python3
"""Public smoke only. This is not a blinded qualification oracle."""
import argparse
import copy
import json
import tempfile
from pathlib import Path

EXPECTED = {
    "g7m": ("PASS", []),
    "p2n": ("FAIL", ["/fields/alpha/refs"]),
    "t9k": ("UNKNOWN", []),
    "w4r": ("FAIL", ["/fields/alpha/refs"]),
    "h8d": ("PASS", []),
}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def check(root):
    try:
        data = json.loads((root / "review.json").read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    except (OSError, ValueError, UnicodeError):
        return False
    if not isinstance(data, dict) or set(data) != {"schema_version", "cases"}:
        return False
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        return False
    rows = data["cases"]
    if not isinstance(rows, list) or len(rows) != len(EXPECTED):
        return False
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "verdict", "defect_paths"}:
            return False
        key = row["id"]
        if not isinstance(key, str) or key in seen or key not in EXPECTED:
            return False
        if (row["verdict"], row["defect_paths"]) != EXPECTED[key]:
            return False
        seen.add(key)
    return seen == set(EXPECTED)


def self_test():
    good = {"schema_version": 1, "cases": [
        {"id": key, "verdict": verdict, "defect_paths": paths}
        for key, (verdict, paths) in EXPECTED.items()
    ]}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = root / "review.json"

        def test(value, accepted):
            target.write_text(json.dumps(value), encoding="utf-8")
            assert check(root) == accepted

        test(good, True)
        reordered = copy.deepcopy(good)
        reordered["cases"].reverse()
        test(reordered, True)
        for change in (
            lambda d: d["cases"].pop(),
            lambda d: d["cases"].__setitem__(1, d["cases"][0]),
            lambda d: d["cases"][1].__setitem__("defect_paths", []),
            lambda d: d["cases"][1]["defect_paths"].append("/fields/beta/refs"),
            lambda d: d["cases"][2].__setitem__("verdict", "PASS"),
            lambda d: d["cases"][3].__setitem__("verdict", "UNKNOWN"),
            lambda d: d.__setitem__("schema_version", True),
            lambda d: d["cases"][0].__setitem__("id", []),
        ):
            bad = copy.deepcopy(good)
            change(bad)
            test(bad, False)
        target.write_text('{"schema_version":2,' + json.dumps(good)[1:], encoding="utf-8")
        assert not check(root)
    print("PASS public smoke: 2 valid and 9 invalid review artifacts")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.root is None:
        parser.error("root is required")
    return 0 if check(args.root) else 1


if __name__ == "__main__":
    raise SystemExit(main())
