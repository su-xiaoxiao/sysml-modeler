"""Explicit v4 entry. Immutable evidence, strict semantic replay, optional loopback import."""
import argparse, gzip, hashlib, json
from pathlib import Path
from sources import require, read, digest, dump, refresh
from projection4 import render
from controls4 import SEQUENCES
from facts4 import collect
from predicates4 import check, evaluate, substitute
from graph4 import assertions, verify
from readback import classify
from local4 import upload,verify_views

def sha(data):
    return hashlib.sha256(data).hexdigest()

def coverage(g,records,oracle,facts):
    nodes,claims=g['nodes'],g['claims']
    require(g['questions'] and claims and set(oracle)==set(claims),'claim/oracle coverage')
    require(set(claims)=={k for q in g['questions'].values() for k in q['must']},'questions must cover claims')
    index={}
    for k,c in claims.items():
        require(c['status'] in ('fact','candidate','inference','design','runtime') and c['text'].strip(),k)
        require(c['refs'] and c['targets'] and set(c['targets'])<=nodes.keys(),k)
        require(set(c['cases'])<=records.keys() and (c['cases'] or c['status']!='runtime'),k)
        if c['status']=='candidate':require(any(nodes[x]['kind']=='candidate' for x in c['targets']),k)
        links=[n for n,v in nodes.items() if v['kind']=='metadata' and v['key']==k]
        require(len(links)==1 and nodes[links[0]]['about'] in c['targets'],'trace '+k)
        for kind,target,value in c.get('observations',[]):
            require(any(ob['kind']==kind and ob.get('target')==target and (ob.get('value') or '').startswith(value)
                        for r in c['refs'] for ob in facts[r]['observations']),('missing observation',k,kind,target,value))
        index[k]=dict(**c,trace=links[0],questions=[q for q,v in g['questions'].items() if k in v['must']],
                      sources={r:{f:facts[r][f] for f in ('commit','sha256','linesSha256')} for r in c['refs']})
    for q in g['questions'].values():
        require(q['must'] and q['paths'] and set(q['paths'])<=g['paths'].keys(),q)
    for item in g['losses']:
        require(item['id'] in claims and all(item[k] for k in ('stage','severity','expected','actual','alternative')),item)
    for v in g['paths'].values():
        require(len(v)>=2 and all(nodes[x]['kind'] in ('action','decision','merge') for x in v),v)
    planned={}
    receiptChecks={}
    policies=[item['@policy'] for item in oracle.values() if '@policy' in item]
    require(len(policies)==1,'supply one independently reviewed @policy')
    policy=policies[0]
    require(policy['status']=={k:v['status'] for k,v in claims.items()},'claim status differs from oracle')
    for k,(stage,severity) in policy['losses'].items():
        require(any(x['id']==k and x['stage']==stage and x['severity']==severity for x in g['losses']),'missing loss '+k)
    for k,v in policy['gates'].items():
        require(g.get('gates',{}).get(k)==v,'required gate '+k)
    required={k for k,v in nodes.items() if v['kind'] in ('guard','require','transition')}
    require(required==set(g['trials']) and all(g['trials'].values()),'every guard and constraint requires trials')
    for k,tests in policy['trials'].items():
        require(tests and all(g['trials'][k].get(x) is expected for x,expected in tests.items()),'missing independent trial '+k)
    for item in oracle.values():
        for case,steps in item.get('@routes',{}).items():
            require(case not in planned or planned[case]==steps,'inconsistent route '+case)
            planned[case]=steps
        for case,tests in item.get('@receipts',{}).items():
            require(case in records and tests,'no receipt '+case)
            for rule,expr in tests.items():
                require(evaluate(expr,records[case]) is True,('receipt',case,rule))
                receiptChecks.setdefault(case,[]).append(rule)
    require(set(planned)==set(g.get('routes',{})),'missing or unreviewed route')
    require(set(g['paths'])==set(g.get('routes',{}).values()),'untested path')
    predicates=check(g,records)
    guards={k:v for k,v in nodes.items() if v['kind'] in SEQUENCES}
    for flow,gate in g.get('gates',{}).items():
        require(guards[gate]['kind']=='guard' and nodes[flow]['kind']=='flow' and [x.rpartition('.')[0] for x in nodes[flow]['ends']]==guards[gate]['ends'],flow)
    for k,v in nodes.items():
        if v['kind']=='flow' and any(nodes[x].get('range')=='0..1' for x in v['ends']):
            require(k in g.get('gates',{}),'optional flow needs guard '+k)
    routes={}
    for case,path in g.get('routes',{}).items():
        seq=g['paths'][path]
        require(seq==planned[case],('entry, steps or terminal mismatch',case))
        matched=[]
        for a,b in zip(seq,seq[1:]):
            options={k:v for k,v in guards.items() if v['ends'][0]==a}
            require(options,('missing control edge',case,a,b))
            active=[k for k,v in options.items() if v['kind']=='succession' or evaluate(substitute(v['expr'],g['bindings']),records[case])]
            require(len(active)==1 and guards[active[0]]['ends'][1]==b,('ambiguous or wrong route',case,a,b,active))
            matched+=active
        routes[case]=dict(path=path,steps=seq,guards=matched,
                          conditionalFlows=[f for f,k in g.get('gates',{}).items() if k in matched])
    return dict(trace=index,predicates=predicates,routes=routes,receiptChecks=receiptChecks,open=g['open'],losses=g['losses'])

def baseline(d,build=False,source=False):
    lock=d/'v4.lock.json'
    if build:require(not any((d/n).exists() for n in ('v4.lock.json','model.sysml','syson.json','persistent.json','evidence.json')),'choose a new directory')
    g,inv,oracle,records=[read(d/(x+'.json')) for x in ('semantic','inventory','oracle','runtime')]
    if source or build:require(digest(refresh(inv))==digest(inv),'source inventory changed')
    facts=collect(inv,[r for c in g['claims'].values() for r in c['refs']]) if source or build else read(d/'facts.json')
    model,want=render(g)
    assertions(want,oracle)
    report=coverage(g,records,oracle,facts)
    outputs={'model.sysml':model,'expected.json':dump(want),'facts.json':dump(facts),'coverage.json':dump(report)}
    inputs=['semantic.json','inventory.json','oracle.json','runtime.json']
    signature={n:sha((d/n).read_bytes()) for n in inputs}
    for k,v in outputs.items():
        if build:(d/k).write_bytes(v.encode())
        else:require((d/k).read_bytes()==v.encode(),'stale '+k)
        signature[k]=sha(v.encode())
    if build:lock.write_text(dump(signature),encoding='utf8')
    else:require(read(lock)==signature,'changed evidence or projection')
    return g,want,oracle,report

def run(d,mode,keep=None):
    require(keep is None or mode=='import','--keep only applies to import')
    g,want,oracle,report=baseline(d,mode=='build',mode=='check')
    def inspect(rows):
        actual=verify(rows,g['package'],want,oracle)
        path=d/'readback.json'
        if mode=='import':path.write_text(dump(actual),encoding='utf8')
        else:require(read(path)==actual,'stale readback')
    views=[k for k,v in want.items() if v['class']=='ViewUsage']
    if mode=='import':
        require(not any((d/n).exists() for n in ('syson.json','elements.json.gz','persistent.json','syson-export.zip')),'use a new revision')
        record=upload(d,inspect,views,keep=keep,package=g['package'])
        if keep is not None:
            print(record['project'],record['projectUrl'])
            for name,v in record['views'].items():print(name,v['url'])
    if mode in ('replay','import'):
        record=read(d/'syson.json')
        require(classify(record['upload'])=='clean' and record['semantic']=='matched' and not record.get('failure'),'import')
        require(record['sha256']==sha((d/'model.sysml').read_bytes()),'stale import')
        if record.get('retained') is True:
            require('cleanup' not in record and read(d/'persistent.json')==record,'persistent receipt mismatch')
        else:
            require(not (d/'persistent.json').exists() and
                    record['cleanup']['__typename'] in ('SuccessPayload','DeleteProjectSuccessPayload'),'cleanup')
        raw=gzip.decompress((d/'elements.json.gz').read_bytes())
        require(sha(raw)==record['elementsSha256'],'changed API archive')
        rows=json.loads(raw)
        inspect(rows)
        archive=(d/'syson-export.zip').read_bytes() if views and record.get('format')==3 else None
        verify_views(record,rows,g['package'],views,archive)
    print(mode,g['package'],len(want),'nodes',len(oracle),'claims',sum(map(len,report['predicates'].values())),
          'predicate checks',len(report['routes']),'routes',len(report['losses']),'losses',len(g['open']),'open')

def compare(a,b):
    from delta4 import compare_graphs
    return compare_graphs(*(baseline(d) for d in (a,b)))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['build','check','import','replay','compare'])
    parser.add_argument('directory',type=Path)
    parser.add_argument('after',nargs='?',type=Path)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--keep',metavar='NAME')
    args=parser.parse_args()
    if args.keep is not None and args.mode!='import':parser.error('--keep only applies to import')
    if args.mode=='compare':
        require(args.after and args.out,'supply AFTER and --out')
        args.out.write_text(dump(compare(args.directory,args.after)),encoding='utf8')
    else:run(args.directory,args.mode,args.keep)
