"""Public synthetic boundary adapter. No authentication or production admission."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mission_contract_screen"))
from screen import prepare, evaluate, fixtures, digest

UNKNOWN = {"state": "UNKNOWN"}
MAX_WIRE = 65536

def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out

def nonfinite(value):
    raise ValueError("nonfinite numeric literal")

MAX_DEPTH = 16

def enforce_depth(raw):
    # Scan only JSON structural characters, not braces or escapes inside strings.
    depth=0
    quoted=False
    escaped=False
    for byte in raw:
        if quoted:
            if escaped:
                escaped=False
            elif byte==92:
                escaped=True
            elif byte==34:
                quoted=False
        elif byte==34:
            quoted=True
        elif byte in (91,123):
            depth+=1
            if depth>MAX_DEPTH:
                raise ValueError("nesting limit")
        elif byte in (93,125):
            depth-=1
            if depth<0:
                raise ValueError("unbalanced delimiters")

def reject_float(value):
    # This fixture protocol has no floating-point fields.
    raise ValueError("floating point not supported")

def decode(raw):
    if type(raw) is not bytes or len(raw) > MAX_WIRE:
        raise ValueError("wire limit")
    enforce_depth(raw)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=nonfinite, parse_float=reject_float)

def shape(x, keys):
    return type(x) is dict and set(x) == set(keys.split())

def text(x, limit=256):
    if type(x) is not str:
        return False
    try:
        return 0 < len(x.encode("utf-8")) <= limit and "\x00" not in x
    except UnicodeError:
        return False

def identifier(x):
    return text(x, 96) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", x) is not None

def path(x):
    return identifier(x) and x not in (".", "..") and len(x) <= 64

def integer(x):
    return type(x) is int and 0 <= x <= 1000000

def flag(x):
    return type(x) is bool

def names(x, predicate):
    return type(x) is list and len(x) <= 32 and all(predicate(v) for v in x) and len(set(x)) == len(x)

def sha(x):
    return type(x) is str and re.fullmatch(r"[a-f0-9]{64}", x) is not None

def tree(x):
    return type(x) is dict and len(x) <= 8 and all(path(k) and (v == "" or text(v, 8192)) and type(v) is str for k,v in x.items())

def spec_valid(s):
    return (shape(s, "revision epoch grant scope needs budget objective input output")
            and identifier(s["revision"]) and integer(s["epoch"]) and identifier(s["grant"])
            and names(s["scope"], path) and names(s["needs"], identifier)
            and integer(s["budget"]) and text(s["objective"]) and text(s["input"],4096)
            and path(s["output"]) and s["output"] in s["scope"])

def observed_valid(o):
    return (shape(o, "revision epoch grant scope capabilities remaining active pending_effect")
            and identifier(o["revision"]) and integer(o["epoch"]) and identifier(o["grant"])
            and names(o["scope"], path) and names(o["capabilities"], identifier)
            and integer(o["remaining"]) and flag(o["active"]) and flag(o["pending_effect"]))

def expected_valid(e):
    return (shape(e, "contract epoch grant attempt tree") and sha(e["contract"])
            and integer(e["epoch"]) and identifier(e["grant"]) and identifier(e["attempt"]) and tree(e["tree"]))

def receipt_valid(r):
    return (shape(r, "contract epoch grant attempt current violations effects_settled provider_complete snapshot")
            and sha(r["contract"]) and integer(r["epoch"]) and identifier(r["grant"]) and identifier(r["attempt"])
            and all(flag(r[k]) for k in ("current","violations","effects_settled","provider_complete"))
            and sha(r["snapshot"]))

def prepare_checked(s,o):
    if not spec_valid(s) or not observed_valid(o):
        return dict(UNKNOWN)
    return prepare(s,o)

def evaluate_checked(e,r,c):
    if not expected_valid(e) or not receipt_valid(r) or not tree(c):
        return "UNKNOWN"
    return evaluate(e,r,c)

def prepare_wire(s,o):
    try:
        return prepare_checked(decode(s),decode(o))
    except (ValueError, UnicodeError, RecursionError):
        return dict(UNKNOWN)

def evaluate_wire(e,r,c):
    try:
        return evaluate_checked(decode(e),decode(r),decode(c))
    except (ValueError, UnicodeError, RecursionError):
        return "UNKNOWN"

def encoded(x):
    return json.dumps(x, separators=(",",":")).encode()

def screen_strict():
    s,o,e,r,c = fixtures()
    rows = []
    def add(name,want,actual):
        rows.append({"case":name,"expected":want,"actual":actual})
    for name,ss,oo,want in [
        ("valid",s,o,"READY"),
        ("null_spec",None,o,"UNKNOWN"),
        ("list_spec",[],o,"UNKNOWN"),
        ("missing_spec",{k:v for k,v in s.items() if k!="grant"},o,"UNKNOWN"),
        ("extra_spec",s|{"authority_override":True},o,"UNKNOWN"),
        ("negative_budget",s|{"budget":-1},o,"UNKNOWN"),
        ("bool_budget",s|{"budget":True},o,"UNKNOWN"),
        ("float_epoch",s|{"epoch":1.0},o,"UNKNOWN"),
        ("nested_scope",s|{"scope":[{}]},o,"UNKNOWN"),
        ("duplicate_scope",s|{"scope":["result.txt","result.txt"]},o,"UNKNOWN"),
        ("traversal",s|{"output":"../result.txt","scope":["../result.txt"]},o,"UNKNOWN"),
        ("absolute_path",s|{"output":"/result.txt","scope":["/result.txt"]},o,"UNKNOWN"),
        ("output_not_in_scope",s|{"output":"other.txt"},o,"UNKNOWN"),
        ("oversize_input",s|{"input":"x"*4097},o,"UNKNOWN"),
        ("surrogate_input",s|{"input":"\ud800"},o,"UNKNOWN"),
        ("null_observation",s,None,"UNKNOWN"),
        ("duplicate_capabilities",s,o|{"capabilities":["text","text"]},"UNKNOWN"),
        ("bool_observed_epoch",s,o|{"epoch":True},"UNKNOWN"),
        ("wrong_revision",s,o|{"revision":"r0"},"DENIED"),
        ("revoke",s,o|{"active":False},"DENIED"),
        ("unknown_effect",s,o|{"pending_effect":None},"UNKNOWN"),
        ("pending_effect",s,o|{"pending_effect":True},"UNKNOWN"),
        ("insufficient_scope",s,o|{"scope":[]},"DENIED"),
        ("insufficient_budget",s,o|{"remaining":0},"UNREADY")
    ]:
        add("prep_"+name,want,prepare_wire(encoded(ss),encoded(oo))["state"])
    for name,raw in [
        ("duplicate_json",b'{"epoch":0,"epoch":1}'),
        ("nested_duplicate",b'{"a":{"b":1,"b":2}}'),
        ("nonfinite",b'{"budget":NaN}'),
        ("numeric_overflow",b'{"budget":1e999}'),
        ("just_over_depth",b"["*17+b"]"*17),
        ("invalid_utf8",b"\xff"),
        ("over_limit",b" "*65537),
        ("deep_nesting",b"["*3000+b"]"*3000)
    ]:
        # Prove parser rejects the malformed wire, not merely later field checks.
        try:
            decode(raw)
            actual="PARSED"
        except (ValueError,UnicodeError,RecursionError):
            actual="REJECTED"
        add("parse_"+name,"REJECTED",actual)
        add("wire_"+name,"UNKNOWN",prepare_wire(raw,encoded(o))["state"])
    # Positive controls: structural bytes within quoted strings are not nesting,
    # including escaped quotes and a literal backslash.
    tricky={"x":"["*40+'"'+"{"*40+"\\"+"}"*40}
    add("quoted_structure_roundtrip",True,decode(encoded(tricky))==tricky)
    add("at_depth_limit_parses",True,decode(b"["*16+b"0"+b"]"*16) is not None)
    for name,ee,rr,cc,want in [
        ("valid",e,r,c,"PASS"),
        ("null_expected",None,r,c,"UNKNOWN"),
        ("expected_extra",e|{"override":True},r,c,"UNKNOWN"),
        ("expected_invalid_tree",e|{"tree":{"../a":"x"}},r,c,"UNKNOWN"),
        ("null_receipt",e,None,c,"UNKNOWN"),
        ("bool_epoch",e,r|{"epoch":True},c,"UNKNOWN"),
        ("bad_digest_type",e,r|{"snapshot":{}},c,"UNKNOWN"),
        ("missing_effects",e,{k:v for k,v in r.items() if k!="effects_settled"},c,"UNKNOWN"),
        ("unknown_effects",e,r|{"effects_settled":None},c,"UNKNOWN"),
        ("unsettled_effects",e,r|{"effects_settled":False},c,"UNKNOWN"),
        ("provider_only",e,r,None,"UNKNOWN"),
        ("invalid_candidate_type",e,r,[],"UNKNOWN"),
        ("invalid_candidate_value",e,r,{"result.txt":1},"UNKNOWN"),
        ("candidate_path_traversal",e,r,{"../a":"x"},"UNKNOWN"),
        ("wrong_grant",e,r|{"grant":"other"},c,"FAIL"),
        ("wrong_epoch",e,r|{"epoch":0},c,"FAIL"),
        ("revoked",e,r|{"current":False},c,"FAIL"),
        ("wrong_digest",e,r|{"snapshot":"0"*64},c,"FAIL"),
        ("extra_artifact",e,r|{"snapshot":digest(c|{"extra.txt":"x"})},c|{"extra.txt":"x"},"FAIL"),
        ("wrong_result",e,r|{"snapshot":digest({"result.txt":"wrong"})},{"result.txt":"wrong"},"FAIL"),
        ("missing_candidate",e,r|{"snapshot":digest({})},{},"FAIL")
    ]:
        add("eval_"+name,want,evaluate_wire(encoded(ee),encoded(rr),encoded(cc)))
    return rows

if __name__ == "__main__":
    rows=screen_strict()
    good=all(x["actual"]==x["expected"] for x in rows)
    print(json.dumps({"lane":"strict","rows":rows,"all_match":good},sort_keys=True))
    sys.exit(0 if good else 1)
