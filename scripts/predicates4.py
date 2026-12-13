"""Small typed predicates over JSON observations. Never execute supplied code."""
from sources import require,digest
MISSING=object()

def evaluate(tree,record):
    if type(tree)!=list:return tree
    op,*args=tree
    if op=='empty' and not args:return []
    if op=='field':
        value=record
        for k in args:
            if not isinstance(value,dict) or k not in value:return MISSING
            value=value[k]
        return value
    if op=='if':
        pred,yes,no=args
        flag=evaluate(pred,record)
        require(type(flag)==bool,'boolean decision')
        return evaluate(yes if flag else no,record)
    if op=='project':
        rows,names=args
        rows=evaluate(rows,record)
        require(isinstance(rows,list) and names and len(names)==len(set(names)),'projection types')
        return [{k:r[k] for k in names} for r in rows]
    if op=='filterIds':
        rows,key,ids=args
        rows=evaluate(rows,record)
        ids=evaluate(ids,record)
        require(isinstance(rows,list) and isinstance(ids,list),'selection types')
        return [r for r in rows if r[key] in ids]
    if op in ('and','or'):
        require(len(args)==2,'binary predicate')
        a=evaluate(args[0],record)
        require(type(a)==bool,'not boolean')
        if (op=='and' and not a) or (op=='or' and a):return a
        b=evaluate(args[1],record)
        require(type(b)==bool,'not boolean')
        return b
    values=[evaluate(x,record) for x in args]
    if op in ('present','notNull','truthy','isTrue'):
        x,=values
        if op=='present':return x is not MISSING
        if op=='notNull':return x is not None and x is not MISSING
        if op=='isTrue':return x is True
        return x is not MISSING and bool(x)
    a,b=values
    require(a is not MISSING and b is not MISSING,'missing operand')
    if op in ('==','!='):
        same=digest(a)==digest(b)
        return same if op=='==' else not same
    require(isinstance(b,list),'collection required')
    if op=='in':return a in b
    require(isinstance(a,list),'collection required')
    if op=='subset':return set(map(digest,a))<=set(map(digest,b))
    if op=='intersection':return [v for v in a if v in b]
    raise ValueError('unknown operator '+str(op))

def variables(t):
    if type(t)==list:return variables(t[1])|variables(t[2])
    return {t} if type(t)==str else set()

def substitute(t,mapping):
    if type(t)==list:return [t[0],substitute(t[1],mapping),substitute(t[2],mapping)]
    return mapping[t] if type(t)==str else t

def check(g,records):
    checks={}
    for p,v in g['nodes'].items():
        if 'expr' not in v:continue
        for var in variables(v['expr']):
            require(var in g['bindings'],'unbound '+var)
        if p in g.get('trials',{}):
            checks[p]={}
            for case,expected in g['trials'][p].items():
                result=evaluate(substitute(v['expr'],g['bindings']),records[case])
                require(type(result)==bool and result is expected,('predicate',p,case,expected,result))
                checks[p][case]=result
    require(set(checks)==set(g.get('trials',{})),'unknown predicate')
    return checks
