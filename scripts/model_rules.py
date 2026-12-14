"""Offline queries and necessary checks shared with Studio. Unknown is not valid."""
import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path

RULES = json.loads((Path(__file__).resolve().parents[1] / 'references/model-rules.json').read_text('utf-8'))
BASES = RULES['bases']


@lru_cache(None)
def lineage(kind):
    if kind not in BASES:
        return ()
    return tuple(dict.fromkeys([kind] + [b for k in BASES[kind] for b in lineage(k)]))


def describe(kind):
    if kind not in BASES:
        raise ValueError('unknown metaclass: '+kind)
    ancestors = lineage(kind)
    result = {'class': kind, 'bases': list(ancestors[1:])}
    for key in ('owners', 'pairs', 'limits', 'degrees'):
        result[key] = {t: RULES[key][t] for t in ancestors if t in RULES[key]}
    result['references'] = {name: spec for t in reversed(ancestors)
                            for name, spec in RULES['fields'].get(t, {}).items()}
    return result


def check(kind, owner=None, counts=None, pair=None, degree=None):
    errors = []
    counts = counts or {}
    for t in lineage(kind):
        owners = RULES['owners'].get(t)
        if owner and owners and lineage(owner) and not set(owners).intersection(lineage(owner)):
            errors.append(f'{kind} cannot belong to {owner}, requires {owners}')
        maximum = RULES['limits'].get(t)
        if maximum is not None and counts.get(t, 0) >= maximum:
            errors.append(f'{owner} allows at most {maximum} {t}')
        ends = RULES['pairs'].get(t)
        if pair and ends:
            for side, actual, expected in zip(('source','target'), pair, ends):
                if lineage(actual) and expected not in lineage(actual):
                    errors.append(f'{kind} {side} expects {expected}, got {actual}')
        for side, limit in RULES['degrees'].get(t, {}).items():
            if (degree or {}).get(side, 0) > limit:
                errors.append(f'{kind} has more than {limit} {side} succession')
    return errors


def projection(nodes, kinds, memberships):
    """Evaluate resolved projection types. Do not infer missing port instances."""
    counts, degrees = {}, {}
    errors = []
    def typ(key):
        return kinds[nodes[key]['kind']][1]
    for key, value in nodes.items():
        parent = key.rpartition('.')[0]
        owner = typ(parent) if parent else 'Package'
        role = memberships.get(value['kind'], typ(key))
        used = counts.setdefault(parent, Counter())
        ends = value.get('ends', ())
        pair = None
        if len(ends) == 2 and all(k in nodes for k in ends):
            pair = [typ(k) for k in ends]
            if value['kind'] in ('guard','succession'):
                for endpoint, side in zip(ends, ('outgoing','incoming')):
                    degrees.setdefault(endpoint, Counter())[side] += 1
        if value['kind'] in ('interface','connection'):
            # projection4 resolves each qualified path to the actual port declaration first.
            pair = ['PortUsage','PortUsage']
        errors.extend((key, message) for message in check(role, owner, used, pair))
        used[role] += 1
    for key, degree in degrees.items():
        errors.extend((key, message) for message in check(typ(key), degree=degree))
    return errors


def review_rules(index, scope, children, links):
    """Inspect available SysON REST facts. Missing fields stay unknown."""
    findings, unknown, unverified = [], set(), Counter()
    def typ(key):
        value = index.get(key, {}).get('@type')
        if value not in BASES:
            unknown.add(key)
        return value
    degrees = {}
    seen = set()
    def note(key, problems):
        findings.extend({'id': key, 'issue': msg} for msg in problems)
    for key in sorted(scope):
        kind = typ(key)
        if not lineage(kind):
            continue
        owner = links(key, 'owningType') or links(key, 'owner')
        if owner and owner[0] in scope:
            note(key, check(kind, typ(owner[0])))
        members = set(children[key]) | set(links(key,'featureMembership')) | set(links(key,'ownedRelationship'))
        counts = Counter(typ(k) for k in members)
        for name, limit in RULES['limits'].items():
            if counts[name] > limit:
                note(key, [f'{name} count {counts[name]} exceeds {limit}'])
        if kind == 'InterfaceUsage':
            for end in links(key, 'relatedFeature'):
                path = links(end, 'chainingFeature') or [end]
                actual = typ(path[-1])
                if lineage(actual) and 'PortUsage' not in lineage(actual):
                    note(key, [f'interface endpoint {end} expects PortUsage, got {actual}'])
        # Only use semantic fields present in the export. Do not substitute a
        # diagram endpoint or check the arity of a truncated external record.
        derived = {f for t in lineage(kind) for f in RULES['derived'].get(t, [])}
        for name, (target, low, high) in describe(kind)['references'].items():
            if name not in index[key]:
                continue
            raw = index[key][name]
            values = raw if isinstance(raw, list) else ([] if raw is None else [raw])
            if len(values) < low and name in derived:
                # The REST exporter often omits computed values. A null result
                # is not evidence that the underlying model has no result.
                unverified[kind+'.'+name] += 1
                continue
            if len(values) < low or high != -1 and len(values) > high:
                note(key, [f'{name} count {len(values)} outside {low}..{high if high!=-1 else "*"}'])
            for value in values:
                if not isinstance(value, dict) or not value.get('@id'):
                    unknown.add(key)
                    continue
                t = typ(value['@id'])
                if lineage(t) and target not in lineage(t):
                    note(key, [f'{name} expects {target}, got {t}'])
        if kind in ('Succession','SuccessionAsUsage','TransitionUsage'):
            source, target = links(key, 'source'), links(key, 'target')
            if len(source)==len(target)==1:
                identity = (links(key,'succession') or [key])[0]
                if identity in seen:
                    continue
                seen.add(identity)
                for eid, side in ((source[0],'outgoing'),(target[0],'incoming')):
                    if eid in scope:
                        degrees.setdefault(eid, Counter())[side] += 1
    for key, degree in degrees.items():
        note(key, check(typ(key), degree=degree))
    return {'version': RULES['version'], 'findings': findings, 'unresolved': sorted(unknown),
            'unverifiedDerived': dict(sorted(unverified.items())),
            'coverage': 'Supplied references and selected ownership and count conditions only. Missing fields are not evaluated.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=sorted(BASES))
    parser.add_argument('--owner', choices=sorted(BASES))
    parser.add_argument('--ends', nargs=2, choices=sorted(BASES))
    args = parser.parse_args()
    result = describe(args.kind)
    result['findings'] = check(args.kind, args.owner, pair=args.ends)
    result['coverage'] = 'Necessary conditions only. Reference tuples are [type, lower, upper], -1 means unbounded.'
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result['findings']))


if __name__ == '__main__':
    raise SystemExit(main())
