"""Read-only review inventory for a SysON REST element array. No pass/fail inference."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import sys
from model_rules import review_rules


def ids(obj, key):
    value = obj.get(key)
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    if any(not isinstance(v, dict) or not v.get('@id') for v in values):
        raise ValueError(f"invalid {key} reference on {obj.get('@id')}")
    return [v['@id'] for v in values]


def review(rows, root=None, root_id=None):
    if not isinstance(rows, list) or not rows:
        raise ValueError('expected a nonempty REST element array')
    index = {}
    children = defaultdict(list)
    for obj in rows:
        if not isinstance(obj, dict) or not obj.get('@id') or not obj.get('@type'):
            raise ValueError('missing element identity or type')
        key = obj['@id']
        if key in index:
            raise ValueError('duplicate @id: ' + key)
        index[key] = obj
        owners = ids(obj, 'owner')
        if len(owners) > 1:
            raise ValueError('multiple owners: ' + key)
        if owners:
            children[owners[0]].append(key)
    roots = [k for k, obj in index.items() if obj['@type'] == 'Package'
             and (root_id == k if root_id else root and obj.get('declaredName') == root)]
    if len(roots) != 1:
        raise ValueError('select exactly one package by --root or --root-id')
    top = roots[0]
    paths, home = {}, {}
    stack = [(top, [], top)]
    while stack:
        k, prefix, package = stack.pop()
        if k in paths:
            raise ValueError('ownership cycle: ' + k)
        obj = index[k]
        if obj['@type'] == 'Package':
            package = k
        home[k] = package
        paths[k] = prefix + [obj.get('declaredName') or '<' + obj['@type'] + '>']
        stack.extend((c, paths[k], package) for c in children[k])

    def ref(k):
        if k not in paths:
            return {'id': k, 'outsideScope': True}
        return {'id': k, 'path': paths[k], 'kind': index[k]['@type']}

    def named(kind):
        return [k for k in sorted(paths) if index[k]['@type'] == kind and index[k].get('declaredName')]

    def refs(keys):
        return [ref(k) for k in sorted(keys)]

    def links(k, field):
        return ids(index.get(k, {}), field)

    def chain(k):
        return links(k, 'chainingFeature') or [k]

    packages = []
    for k in sorted(paths):
        if index[k]['@type'] != 'Package':
            continue
        counts = Counter(index[c]['@type'] for c in children[k] if index[c].get('declaredName'))
        packages.append(dict(ref(k), directNamed=dict(sorted(counts.items()))))

    crosses = []
    for k in named('Dependency'):
        for a in links(k, 'client'):
            for b in links(k, 'supplier'):
                if a in home and b in home and home[a] != home[b]:
                    crosses.append({'dependency': k, 'clientPackage': home[a], 'supplierPackage': home[b],
                                    'client': a, 'supplier': b})

    interfaces = []
    for k in sorted(k for k in paths if index[k]['@type']=='InterfaceUsage'):
        endpoints = links(k, 'relatedFeature')
        ends = []
        for endpoint in endpoints:
            path = chain(endpoint)
            resolved = all(p in paths for p in path) and index[path[-1]]['@type'] == 'PortUsage'
            ends.append({'rolePath': [ref(p) for p in path], 'localPort': resolved})
        interfaces.append(dict(ref(k), ends=ends, inspectEndpoints=len(ends) < 2 or
                               not all(e['localPort'] for e in ends)))

    actions = set(named('ActionUsage'))
    assigned, other_allocations = set(), set()
    for k in named('AllocationUsage'):
        source, target = links(k, 'source'), links(k, 'target')
        if (len(source) == len(target) == 1 and source[0] in actions and target[0] in paths
                and index[target[0]]['@type'] == 'PartUsage'):
            assigned.add(source[0])
        else:
            other_allocations.add(k)

    objectives = {o for k in paths for o in links(k, 'objectiveRequirement')}
    requirements = set(named('RequirementUsage')) - objectives
    cases = set(named('VerificationCaseUsage'))
    case_for_goal = defaultdict(set)
    for case in cases:
        for goal in links(case, 'objectiveRequirement'):
            case_for_goal[goal].add(case)

    targets, unresolved = set(), set()
    for k, obj in index.items():
        if obj['@type'] != 'RequirementVerificationMembership':
            continue
        goals = links(k, 'owningRelatedElement') or links(k, 'membershipOwningNamespace')
        if not any(g in paths for g in goals):
            continue
        owners = {case for g in goals for case in case_for_goal.get(g, ())}
        referenced = [r for usage in links(k, 'ownedRelatedElement')
                      for sub in links(usage, 'ownedReferenceSubsetting')
                      for r in links(sub, 'referencedFeature')]
        if len(owners) != 1 or len(referenced) != 1 or referenced[0] not in requirements:
            unresolved.add(k)
            continue
        targets.add((next(iter(owners)), referenced[0]))
    covered = {r for _, r in targets}
    linked = {c for c, _ in targets}
    controls = {k for k in paths if index[k]['@type'] in ('DecisionNode','MergeNode','ForkNode','JoinNode')}
    before, after = defaultdict(list), defaultdict(list)
    for k in paths:
        if index[k]['@type'] not in ('Succession','SuccessionAsUsage','TransitionUsage'):
            continue
        if any(index.get(x,{}).get('@type')=='TransitionUsage' for x in links(k,'owner')):
            continue
        for x in links(k,'source'):after[x].append(k)
        for x in links(k,'target'):before[x].append(k)
    return {
        'ruleReview': review_rules(index, paths, children, links),
        'controlNodes': [dict(ref(k), incoming=refs(before[k]), outgoing=refs(after[k])) for k in sorted(controls)],
        'reviewActionBranches': refs({k for k in actions if len(before[k])>1 or len(after[k])>1}),
        'scope': ref(top),
        'basis': 'Local named usages and explicit REST links only. No execution or conformance verdict.',
        'packages': packages,
        'crossPackageDependencyPairs': crosses,
        'interfaces': interfaces,
        'allocation': {'namedActions': len(actions), 'withDirectPartAllocation': len(assigned),
                       'withoutDirectPartAllocation': refs(actions - assigned),
                       'otherOrUnresolvedAllocations': refs(other_allocations)},
        'verification': {'namedRequirementsExcludingObjectives': len(requirements),
                         'namedCases': len(cases), 'requirementsWithLocalVerify': len(covered),
                         'distinctCaseRequirementPairs': [{'case': ref(c), 'requirement': ref(r)}
                                                          for c, r in sorted(targets)],
                         'requirementsWithoutLocalVerify': refs(requirements - covered),
                         'casesWithoutLocalTarget': refs(cases - linked),
                         'unresolvedMembershipIds': sorted(unresolved)}
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('elements', type=Path)
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument('--root')
    choice.add_argument('--root-id')
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    try:
        opener = gzip.open if args.elements.suffix == '.gz' else open
        with opener(args.elements, 'rt', encoding='utf-8-sig') as stream:
            result = review(json.load(stream), args.root, args.root_id)
        payload = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
        if args.out:
            with args.out.open('x', encoding='utf-8') as stream:
                stream.write(payload)
        else:
            sys.stdout.buffer.write(payload.encode('utf-8'))
    except (OSError, ValueError, TypeError, EOFError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
