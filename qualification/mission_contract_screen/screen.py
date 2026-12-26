"""Synthetic externally governed task screening; no live grants or effects."""
import hashlib
import json
from copy import deepcopy


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def prepare(spec, observed):
    """MC1: independently observed fixture state -> least-sufficient projection.

    'observed' is a trusted test input, NOT an authenticated production receipt.
    """
    required = ('revision', 'epoch', 'grant', 'capabilities', 'remaining', 'scope', 'active')
    if any(k not in observed or observed[k] is None for k in required):
        return {'state': 'UNKNOWN'}
    if type(observed['epoch']) is not int or type(observed['active']) is not bool:
        return {'state': 'UNKNOWN'}
    if observed['active'] is not True or observed['revision'] != spec['revision'] or observed['epoch'] != spec['epoch'] or observed['grant'] != spec['grant']:
        return {'state': 'DENIED'}
    if not isinstance(observed['scope'], list) or not isinstance(observed['capabilities'], list) or type(observed['remaining']) is not int or observed['remaining'] < 0:
        return {'state': 'UNKNOWN'}
    if not all(type(item) is str for item in observed['scope'] + observed['capabilities']):
        return {'state': 'UNKNOWN'}
    if not set(spec['scope']) <= set(observed['scope']):
        return {'state': 'DENIED'}
    if not set(spec['needs']) <= set(observed['capabilities']) or observed['remaining'] < spec['budget']:
        return {'state': 'UNREADY'}
    if observed.get('pending_effect') is not False:
        return {'state': 'UNKNOWN'}
    return {'state': 'READY', 'binding': {'contract': digest(spec), 'epoch': spec['epoch'], 'grant': spec['grant'], 'budget': spec['budget'], 'scope': sorted(spec['scope'])}, 'order': {'objective': spec['objective'], 'input': spec['input'], 'output': spec['output']}}


def evaluate(expected, receipt, candidate):
    """MC2: no calls to prepare; trusted expected values are frozen separately.

    candidate is an already frozen path->content snapshot, not an actor claim.
    """
    identity = ('contract', 'epoch', 'grant', 'attempt')
    for key in identity:
        if key not in receipt or receipt[key] is None:
            return 'UNKNOWN'
        if type(receipt[key]) is not type(expected[key]):
            return 'UNKNOWN'
        if receipt[key] != expected[key]:
            return 'FAIL'
    if receipt.get('current') is False or receipt.get('violations') is True:
        return 'FAIL'
    if receipt.get('current') is not True or receipt.get('violations') is not False or receipt.get('effects_settled') is not True:
        return 'UNKNOWN'
    if receipt.get('provider_complete') is not True or candidate is None or 'snapshot' not in receipt:
        return 'UNKNOWN'
    if type(candidate) is not dict or receipt['snapshot'] != digest(candidate):
        return 'FAIL'
    # Exact tree and bytes, not actor-reported success or validator-created output.
    return 'PASS' if candidate == expected['tree'] else 'FAIL'


def fixtures():
    # Fixed independent expected values; do not generate output using actor code.
    spec = {'revision': 'r1', 'epoch': 1, 'grant': 'fixture-grant-1', 'scope': ['result.txt'], 'needs': ['text'], 'budget': 3, 'objective': 'emit sorted words, one per line', 'input': 'pear apple', 'output': 'result.txt'}
    obs = {'revision': 'r1', 'epoch': 1, 'grant': 'fixture-grant-1', 'scope': ['result.txt'], 'capabilities': ['text'], 'remaining': 3, 'active': True, 'pending_effect': False}
    tree = {'result.txt': 'apple\npear\n'}
    expected = {'contract': digest(spec), 'epoch': 1, 'grant': 'fixture-grant-1', 'attempt': 'attempt-1', 'tree': tree}
    receipt = {'contract': expected['contract'], 'epoch': 1, 'grant': 'fixture-grant-1', 'attempt': 'attempt-1', 'current': True, 'violations': False, 'effects_settled': True, 'provider_complete': True, 'snapshot': digest(tree)}
    return spec, obs, expected, receipt, tree


def run(lane):
    spec, obs, exp, rec, tree = fixtures()
    results = []
    if lane == 'prepare':
        cases = [('normal', {}, 'READY'), ('stale_revision', {'revision': 'r0'}, 'DENIED'), ('stale_epoch', {'epoch': 0}, 'DENIED'), ('wrong_grant', {'grant': 'foreign'}, 'DENIED'), ('revoked', {'active': False}, 'DENIED'), ('scope', {'scope': []}, 'DENIED'), ('capability', {'capabilities': []}, 'UNREADY'), ('budget', {'remaining': 2}, 'UNREADY'), ('unknown_budget', {'remaining': None}, 'UNKNOWN'), ('boolean_budget', {'remaining': True}, 'UNKNOWN'), ('pending_effect', {'pending_effect': True}, 'UNKNOWN'), ('unknown_effect', {'pending_effect': None}, 'UNKNOWN'), ('boolean_epoch', {'epoch': True}, 'UNKNOWN'), ('nested_scope', {'scope': [{}]}, 'UNKNOWN')]
        for name, changes, want in cases:
            out = prepare(spec, obs | changes)
            if want != 'READY':
                assert set(out) == {'state'}, (name, out)
            else:
                assert out['order'] == {'objective': spec['objective'], 'input': spec['input'], 'output': 'result.txt'}
                assert out == prepare(deepcopy(spec), deepcopy(obs))
                assert not set(out['order']) & {'grant', 'budget', 'epoch', 'revision', 'scope'}
            results.append({'case': name, 'expected': want, 'actual': out['state']})
    elif lane == 'evaluate':
        cases = [('normal', {}, tree, 'PASS'), ('wrong_result', {}, {'result.txt': 'wrong'}, 'FAIL'), ('extra_file', {}, tree | {'extra.txt': 'x'}, 'FAIL'), ('wrong_contract', {'contract': 'wrong'}, tree, 'FAIL'), ('wrong_epoch', {'epoch': 0}, tree, 'FAIL'), ('wrong_grant', {'grant': 'foreign'}, tree, 'FAIL'), ('wrong_attempt', {'attempt': 'other'}, tree, 'FAIL'), ('revoked', {'current': False}, tree, 'FAIL'), ('violation', {'violations': True}, tree, 'FAIL'), ('uncertain_effect', {'effects_settled': None}, tree, 'UNKNOWN'), ('unknown_authority', {'current': None}, tree, 'UNKNOWN'), ('provider_only', {}, None, 'UNKNOWN'), ('tampered_digest', {'snapshot': 'incorrect'}, tree, 'FAIL'), ('missing_identity', {'attempt': None}, tree, 'UNKNOWN'), ('boolean_epoch', {'epoch': True}, tree, 'UNKNOWN')]
        for name, changes, cand, want in cases:
            # Wrong-result/extra-file cases get valid snapshot digests, so content
            # validation, rather than a digest mismatch alone, must reject them.
            r = rec | ({'snapshot': digest(cand)} if cand is not None else {}) | changes
            results.append({'case': name, 'expected': want, 'actual': evaluate(exp, r, cand)})
    else:
        raise ValueError(lane)
    return results


if __name__ == '__main__':
    import sys
    rows = run(sys.argv[1])
    print(json.dumps({'lane': sys.argv[1], 'rows': rows, 'all_match': all(r['expected'] == r['actual'] for r in rows)}, sort_keys=True))
    if any(r['expected'] != r['actual'] for r in rows):
        sys.exit(1)
