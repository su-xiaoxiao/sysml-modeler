"""Checks for explicit control nodes in the deterministic, closed projection subset."""
from itertools import product
from collections import defaultdict
from predicates4 import variables, substitute, evaluate
from sources import require

CONTROLS = {'decision': ('decide', 'DecisionNode'), 'merge': ('merge', 'MergeNode'),
            'fork': ('fork', 'ForkNode'), 'join': ('join', 'JoinNode')}
SEQUENCES = ('guard', 'succession')

def check_controls(nodes):
    """Profile constraints, not a general SysML validator or a concurrency simulator."""
    incoming, outgoing = defaultdict(list), defaultdict(list)
    owner = lambda key: key.rpartition('.')[0]
    for key, v in nodes.items():
        if v['kind'] not in SEQUENCES:
            continue
        a, b = v['ends']
        for endpoint in (a,b):
            if nodes[endpoint]['kind'] in CONTROLS:
                require(owner(endpoint) == owner(key), ('control outside behavior',key,endpoint))
        outgoing[a].append(v)
        incoming[b].append(v)
    for key, v in nodes.items():
        kind = v['kind']
        if kind not in CONTROLS:
            continue
        require(nodes.get(owner(key),{}).get('kind') == 'action', ('control owner',key))
        before, after = incoming[key], outgoing[key]
        if kind in ('decision','fork'):
            require(len(before)<=1 and len(after)>=2, ('split degree',key))
        else:
            require(len(after)<=1 and len(before)>=2, ('convergence degree',key))
        if kind in ('fork','join'):
            obligations, side = (after,1) if kind=='fork' else (before,0)
            require(all(e['kind']=='succession' for e in obligations), ('conditional obligation',key))
            peers = [e['ends'][side] for e in obligations]
            require(key not in peers and len(set(peers))==len(peers), ('duplicate or self obligation',key))
        if kind!='decision':
            continue
        require(all(e['kind']=='guard' for e in after), ('unguarded decision',key))
        names = sorted(set().union(*(variables(e['expr']) for e in after)))
        require(len(names)<=12, ('decision truth table exceeds 12 inputs',key))
        hit=set()
        for flags in product((False,True),repeat=len(names)):
            env=dict(zip(names,flags))
            active=[i for i,e in enumerate(after) if evaluate(substitute(e['expr'],env),{}) is True]
            require(len(active)==1, ('overlap or gap',key,env,active))
            hit.update(active)
        require(len(hit)==len(after), ('unreachable branch',key))
