"""Compare semantic baselines by stable path and propagate changes to business questions."""
from predicates4 import variables
from projection4 import scope

def flatten(baseline):
    g,_,_,report=baseline
    out={}
    deps={}
    for k,v in g['nodes'].items():
        out[k]=v
        uses={scope(k),v.get('type','').lstrip('~'),v.get('verifies'),v.get('about'),v.get('payload')}
        uses.update(v.get('expose',[]))
        uses.update((v.get('event'),v.get('initial')))
        for term in variables(v.get('expr')):
            uses.update((term,'binding/'+term))
        for end in v.get('ends',[]):
            uses.update((end,scope(end)))
            if end not in g['nodes']:
                uses.add(g['nodes'][scope(end)]['type']+'.'+end.split('.')[-1])
        if k in g.get('gates',{}):
            out[k]=dict(v,gate=g['gates'][k])
            uses.add(g['gates'][k])
        deps[k]=uses
    for k,v in g.get('bindings',{}).items():out['binding/'+k]={'expr':v}
    for k,seq in g['paths'].items():
        out['path/'+k]={'steps':seq}
        deps['path/'+k]=set(seq)|{i for i,v in g['nodes'].items() if v['kind']=='guard'
                                     and tuple(v['ends']) in zip(seq,seq[1:])}
    for k,v in report['trace'].items():
        name='claim/'+k
        out[name]={f:sorted(x) if f in ('refs','cases','targets','questions') else x for f,x in v.items()}
        deps[name]=set(v['targets'])
    for k,v in g['questions'].items():
        out['question/'+k]={f:sorted(x) for f,x in v.items()}
        deps['question/'+k]={'claim/'+x for x in v['must']}|{'path/'+x for x in v['paths']}
    return out,deps

def compare_graphs(a,b):
    x,dx=flatten(a)
    y,dy=flatten(b)
    buckets={k:{} for k in ('structure','interface','behavior','policy','wording','evidence')}
    direct=set()
    semantic=set()
    for k in sorted(x.keys()|y.keys()):
        u,w=x.get(k,{}),y.get(k,{})
        kind=(u or w).get('kind')
        for field in sorted(u.keys()|w.keys()):
            left,right=u.get(field),w.get(field)
            if field=='expose':left,right=sorted(left or []),sorted(right or [])
            if left==right:continue
            if field in ('refs','cases','sources','observations','trace') or kind=='metadata':cat='evidence'
            elif field in ('text','doc'):cat='wording'
            elif field in ('expr','gate','status'):cat='policy'
            elif kind in ('flow','interface','interfaceDef','port','end','connection','item','itemDef','portDef','attr'):cat='interface'
            elif kind in ('part','partDef','view','allocation'):cat='structure'
            else:cat='behavior'
            buckets[cat].setdefault(k,{})[field]=[left,right]
            if field=='sources':
                def hashes(z):return {r.rsplit(':',1)[0]:s['sha256'] for r,s in (z or {}).items()}
                if hashes(left)!=hashes(right):direct.add(k)
            if cat not in ('evidence','wording'):semantic.add(k)
    impacted=direct|semantic
    while True:
        before=len(impacted)
        for table in (dx,dy):
            for k,refs in table.items():
                if refs&impacted:impacted.add(k)
        if len(impacted)==before:break
    return dict(categories=buckets,semantic=sorted(semantic),direct=sorted(direct),
                dependent=sorted(impacted-direct-semantic),unresolved=[a[0]['open'],b[0]['open']])
