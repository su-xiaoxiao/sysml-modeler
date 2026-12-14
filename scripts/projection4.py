"""Controlled semantic projection. Normal form keys are stable qualified local IDs."""
import re
from sources import require
from model_rules import projection

from controls4 import CONTROLS, SEQUENCES, check_controls

KINDS={**CONTROLS,'succession':('succession','SuccessionAsUsage'),
'package':('package','Package'),'dependency':('dependency','Dependency'),
'requirement':('requirement','RequirementUsage'),
'state':('state','StateUsage'),'transition':('transition','TransitionUsage'),
'partDef':('part def','PartDefinition'),'part':('part','PartUsage'),
'itemDef':('item def','ItemDefinition'),'item':('item','ItemUsage'),
'attr':('attribute','AttributeUsage'),'portDef':('port def','PortDefinition'),
'port':('port','PortUsage'),'end':('end port','PortUsage'),
'interfaceDef':('interface def','InterfaceDefinition'),'interface':('interface','InterfaceUsage'),
'connection':('connection','ConnectionUsage'),'allocation':('allocation','AllocationUsage'),
'action':('action','ActionUsage'),'flow':('flow','FlowUsage'),'guard':('succession','TransitionUsage'),
'use':('use case','UseCaseUsage'),'actor':('actor','PartUsage'),'subject':('subject','ReferenceUsage'),
'objective':('objective','RequirementUsage'),'candidate':('requirement','RequirementUsage'),
'verify':('verification','VerificationCaseUsage'),'analysis':('analysis','AnalysisCaseUsage'),
'require':('require constraint','ConstraintUsage'),'view':('view','ViewUsage'),
'metadataDef':('metadata def','MetadataDefinition'),'metadata':('metadata','MetadataUsage')}
MEMBERS={'actor':'ActorMembership','subject':'SubjectMembership','objective':'ObjectiveMembership',
         'require':'RequirementConstraintMembership'}
SCALARS={'String','Boolean','Integer'}
def identifier(s):
    require(isinstance(s,str) and re.fullmatch('[a-zA-Z][a-zA-Z0-9_]*',s),'unsafe identifier '+str(s))
    return s

def spelling(token):
    """A quoted, single path component. Neither raw SysML nor a filesystem path."""
    if re.fullmatch('[a-zA-Z][a-zA-Z0-9_]*',token):
        return token
    require(token == token.strip() and re.fullmatch(r'[\w\u4e00-\u9fff][\w ·、，（）\u4e00-\u9fff-]*',token),
            'unsafe name '+repr(token))
    return "'"+token+"'"

def qualified(path):
    return '::'.join(spelling(p) for p in path.split('.'))

def type_text(token):
    return ('~' if token.startswith('~') else '')+qualified(token.removeprefix('~'))

def package_scope(nodes,k):
    return not k or nodes.get(k,{}).get('kind')=='package'

def targets(v):
    result=v['verifies']
    if isinstance(result,str):return [result]
    require(isinstance(result,list) and result and len(result)==len(set(result)), 'expected distinct verification targets')
    return result

def scope(k):
    return k.rpartition('.')[0]

def name(k):
    return k.split('.')[-1]

def check_type_scopes(nodes):
    """Do not emit an unqualified name that can bind to a nearer member."""
    errors=[]
    def check(use,field,token,library=False):
        require(isinstance(token,str) and token,('invalid type',use,field))
        symbol=token.removeprefix('~')
        require('::' not in symbol,('use a root-relative node path',use,field,token))
        if '.' in symbol:
            require(not library and symbol in nodes and package_scope(nodes,scope(symbol)),
                    ('expected package-owned definition',use,field,token))
            symbol=symbol.split('.')[0]
        owner=scope(use)
        while True:
            if not owner and not library:break
            local=owner+'.'+symbol if owner else symbol
            # Typed usages can also expose members inherited from their definitions.
            base=nodes.get(owner,{}).get('type','')
            candidates=[local]
            if isinstance(base,str) and base:
                candidates.append(base.removeprefix('~')+'.'+symbol)
            shadow=next((p for p in candidates if p in nodes),None)
            if shadow:
                errors.append(f'{use}.{field} references {token}, shadowed by {shadow} ({nodes[shadow]["kind"]})')
                break
            if not owner:break
            owner=scope(owner)
    if 'ScalarValues' in nodes:
        errors.append('ScalarValues shadows the imported standard library package')
    for path,v in nodes.items():
        if 'type' in v:check(path,'type',v['type'],v['kind']=='attr')
        if v['kind']=='flow':check(path,'payload',v['payload'])
        if v['kind']=='transition':check(path,'event',v['event'])
        if v['kind']=='view':check(path,'type','StandardViewDefinitions',True)
    require(not errors,'unsafe type resolution: rename the shadowing member or the definition and update references\n'+'\n'.join(errors))

def endpoint_path(nodes,use,kind,path):
    if kind=='transition':return name(path)
    if kind in SEQUENCES and scope(path)==scope(use):return name(path)
    home=scope(scope(use)) if kind in SEQUENCES else scope(use)
    if home and path.startswith(home+'.'):return path[len(home)+1:]
    require(package_scope(nodes,home),f'{use}: outside assembly {path}')
    return path

def endpoint_text(nodes,use,kind,path):
    short=endpoint_path(nodes,use,kind,path)
    if kind in ('connection','interface','flow'):
        return qualified(scope(short))+'.'+spelling(name(short))
    return qualified(short)

def member_candidates(nodes,owner,symbol):
    local=owner+'.'+symbol if owner else symbol
    paths=[local]
    base=nodes.get(owner,{}).get('type','')
    if base and nodes[owner]['kind']!='attr':
        paths.append(base.removeprefix('~')+'.'+symbol)
    return [k for k in dict.fromkeys(paths) if k in nodes]

def check_reference_scopes(nodes):
    """Resolve emitted short names from their use site, independent of declaration order."""
    errors=[]
    def validate(use,field,spelling,want,instance_path=None):
        # Look up only the first segment lexically. Further segments must be
        # members of the preceding object, never a fallback to an outer scope.
        owner=use
        tokens=spelling.split('.')
        expected=(instance_path or want).split('.')
        start=len(expected)-len(tokens)
        for i,token in enumerate(tokens):
            while True:
                matches=member_candidates(nodes,owner,token)
                if matches or i or not owner:break
                owner=scope(owner)
            if len(matches)!=1:
                actual='ambiguous '+str(matches) if matches else f'unresolved {token} in {owner or "package"}'
                break
            owner=matches[0]
            if i<len(tokens)-1:
                intended='.'.join(expected[:start+i+1])
                if owner!=intended:
                    actual=f'{owner} ({nodes[owner]["kind"]}) instead of qualifier {intended}'
                    break
        else:
            if owner==want:return
            actual=f'{owner} ({nodes[owner]["kind"]})'
        errors.append(f'{use}.{field}: {spelling} expected {want}, resolves to {actual}')
    def operands(use,expr,field):
        if isinstance(expr,str):
            validate(use,field,name(expr),expr)
        elif isinstance(expr,list):
            for i,sub in enumerate(expr[1:],1):
                operands(use,sub,f'{field}[{i}]')
    for use,v in nodes.items():
        kind=v['kind']
        if kind in ('succession','guard','transition','flow','connection','interface','allocation'):
            for i,target in enumerate(v['ends']):
                want=target
                if kind in ('connection','interface'):
                    # This endpoint denotes an instance port via its part definition.
                    part=nodes.get(scope(target),{})
                    require(part.get('kind')=='part',f'{use}.ends[{i}]: invalid instance {target}')
                    require('type' in part,'missing instance type '+target)
                    want=part['type']+'.'+name(target)
                validate(use,f'ends[{i}]',endpoint_path(nodes,use,kind,target),want,target)
        if 'expr' in v:operands(use,v['expr'],'expr')
        if 'initial' in v:validate(use,'initial',name(v['initial']),v['initial'])
        if 'verifies' in v:
            for target in targets(v):validate(use,'verifies',target,target)
        if kind=='dependency':
            for i,target in enumerate(v['ends']):validate(use,f'ends[{i}]',target,target)
        if kind=='metadata':
            validate(use,'about',v['about'],v['about'])
            validate(use,'key','key',v['type']+'.key')
        if kind=='view':
            for i,path in enumerate(v['expose']):
                validate(use,f'expose[{i}]',path,path)
    require(not errors,'unsafe reference resolution: rename conflicting members and update references\n'+'\n'.join(errors))

def render(g):
    require(g['schema']==4,'expected schema 4')
    nodes=g['nodes']
    for k,v in nodes.items():
        require(v['kind'] in KINDS,('unknown kind',k))
        spelling(name(k))
        require(not scope(k) or scope(k) in nodes,('missing owner',k))
        if v['kind']=='package':
            require(package_scope(nodes,scope(k)),('package requires package owner',k))
    check_type_scopes(nodes)
    check_reference_scopes(nodes)
    out=['package '+spelling(g['package'])+' {','  private import ScalarValues::*;']
    expected={}
    def check(path,*kinds):
        require(path in nodes and nodes[path]['kind'] in kinds,(path,kinds))
        return nodes[path]
    def children(k):
        return [x for x in nodes if scope(x)==k]
    def expr(t,parent):
        if type(t)==bool:return str(t).lower()
        if isinstance(t,str):
            cursor=parent
            if nodes.get(parent,{}).get('kind')=='state':
                while cursor and cursor+'.'+name(t) not in nodes:
                    cursor=scope(cursor)
            require(check(t,'attr')['type']=='Boolean' and cursor and scope(t)==cursor,'unbound or shadowed boolean '+t)
            return spelling(name(t))
        require(isinstance(t,list) and len(t)==3 and t[0] in ('and','or','==','!='),('predicate',t))
        return '('+expr(t[1],parent)+' '+t[0]+' '+expr(t[2],parent)+')'
    def ends(v,k,kind):
        left,right=v['ends']
        home=scope(k)
        if kind in SEQUENCES:home=scope(home)
        a,b=endpoint_text(nodes,k,kind,left),endpoint_text(nodes,k,kind,right)
        if kind in ('connection','interface'):
            types=[]
            for path in (left,right):
                typ=check(scope(path),'part')['type']
                require(scope(scope(path))==home or
                        (package_scope(nodes,home) and package_scope(nodes,scope(scope(path)))),'port instance')
                types.append(check(typ+'.'+name(path),'port')['type'])
            require(types[1]=='~'+types[0],'port conjugation '+k)
            if kind=='interface':
                roles=[nodes[x]['type'] for x in children(v['type']) if nodes[x]['kind']=='end']
                require(roles==types,'interface ends '+k)
            return ' connect '+a+' to '+b
        if kind=='allocation':
            check(left,'action');check(right,'part')
            return ' allocate '+a+' to '+b
        if kind=='flow':
            check(v['payload'],'itemDef')
            for path,direction in zip((left,right),('out','in')):
                check(scope(path),'action')
                slot=check(path,'item')
                require(slot.get('direction')==direction and slot['type']==v['payload'],'flow '+path)
            return ' of '+qualified(v['payload'])+' from '+a+' to '+b
        check(scope(k),'action')
        for end in (left,right):check(end,'action',*CONTROLS)
        if kind=='succession':return ' first '+a+' then '+b
        return ' first '+a+' if '+expr(v['expr'],home)+' then '+b
    def emit(k,level):
        v=nodes[k]
        kind=v['kind']
        prefix,metaclass=KINDS[kind]
        owner=scope(k)
        allowed={'kind','doc'}
        indent='  '*level
        line=prefix+' '+spelling(name(k))
        value={'class':metaclass}
        expected[k]=value
        if kind in MEMBERS:value['membership']=MEMBERS[kind]
        if kind=='end':value['end']=True
        if kind in ('subject','actor'):value['direction']='in'
        if kind=='item' and 'direction' in v:
            allowed.add('direction')
            require(v['direction'] in ('in','out'),k)
            value['direction']=v['direction']
            line=v['direction']+' '+line
        target={'port':'portDef','end':'portDef','part':'partDef','item':'itemDef','interface':'interfaceDef',
                'actor':'partDef','subject':'partDef','metadata':'metadataDef'}
        if kind=='part' and v.get('untyped') is True:
            allowed.add('untyped')
            require('type' not in v,'choose one typing mode '+k)
        elif kind in target or kind=='attr':
            t=v['type']
            allowed.add('type')
            if kind=='attr':require(t in SCALARS,k)
            else:
                check(t.removeprefix('~') if kind in ('end','port') else t,target[kind])
            line+=' : '+type_text(t)
            value['type']=t
        if kind in ('item','attr') and 'range' in v:
            allowed.add('range')
            require(v['range'] in ('0..1','0..*','1..*','1..1'),k)
            line+=' ['+v['range']+']'
            value['range']=v['range']
        if kind=='dependency':
            allowed.add('ends')
            a,b=v['ends']
            require(a in nodes and b in nodes and k not in (a,b),'dependency '+k)
            line+=' from '+qualified(a)+' to '+qualified(b)
            value['ends']=[a,b]
        if kind=='requirement':
            require(v.get('doc'),'describe the requirement and its status '+k)
        if kind=='end':check(owner,'interfaceDef')
        if kind=='port':check(owner,'partDef')
        if kind in ('interface','connection','allocation','flow','guard','succession'):
            allowed.add('ends')
            line+=ends(v,k,kind)
            value['ends']=v['ends']
            if kind=='flow':
                allowed.add('payload')
                value['payload']=v['payload']
        if kind=='transition':
            check(owner,'state')
            allowed.update(('ends','event'))
            start,end=v['ends']
            for target in (start,end):
                check(target,'state')
                require(scope(target)==owner,'transition outside machine '+k)
            event=v['event']
            check(event,'itemDef')
            value.update(ends=[start,end],event=event)
            line+=f' first {spelling(name(start))} accept {qualified(event)} if {expr(v["expr"],owner)} then {spelling(name(end))}'
        if kind in ('guard','require','transition'):
            allowed.add('expr')
            value['expr']=v['expr']
        body=[]
        if 'doc' in v:
            text=v['doc']
            require(text.strip()==text and text and '*/' not in text and '/*' not in text and '\n' not in text,k)
            body.append('doc /* '+text+' */')
            value['doc']=text
        if kind=='state':
            if owner:check(owner,'part','partDef','state','package')
            states=[x for x in children(k) if nodes[x]['kind']=='state']
            if states or 'initial' in v:
                allowed.add('initial')
                require(v.get('initial') in states,'initial must be a direct child of '+k)
                value['initial']=v['initial']
                body.append('entry; then '+spelling(name(v['initial']))+';')
        if kind in ('use','verify','analysis'):
            require(sum(nodes[x]['kind']=='objective' for x in children(k))==1,'objective '+k)
        if kind=='use':
            for role in ['actor','subject']:require(any(nodes[x]['kind']==role for x in children(k)),role)
        if kind=='objective':
            if check(owner,'use','analysis','verify')['kind']=='verify':
                allowed.add('verifies')
                verified=targets(v)
                for target in verified:
                    check(target,'candidate','requirement')
                    body.append('verify '+qualified(target)+';')
                value['verifies']=verified[0] if len(verified)==1 else sorted(verified)
        if kind=='candidate':
            require('candidate' in v.get('doc','').lower() or '待确认' in v.get('doc',''),'mark candidate '+k)
            for child in ('subject','require'):require(any(nodes[x]['kind']==child for x in children(k)),k)
        if kind=='require':
            check(owner,'candidate')
            body.append(expr(v['expr'],owner))
        if kind=='metadata':
            allowed.update(('about','key'))
            require(v['about'] in nodes and check(v['type']+'.key','attr')['type']=='String',k)
            value.update(about=v['about'],key=identifier(v['key']))
            line+=' about '+qualified(v['about'])
            body.append(':>> key = "'+v['key']+'";')
        if kind=='view':
            allowed.add('expose')
            value.update(type='StandardViewDefinitions::GeneralView',expose=sorted(v['expose']))
            line+=' : '+value['type']
            for x in v['expose']:
                require(x in nodes and x!=k,x)
                body.append('expose '+qualified(x)+';')
        require(not set(v)-allowed,('unprojected',k,set(v)-allowed))
        nested=children(k)
        out.append(indent+line+(' {' if body or nested else ';'))
        for b in body:out.append(indent+'  '+b)
        for x in nested:emit(x,level+1)
        if body or nested:out.append(indent+'}')
    for k in children(''):emit(k,1)
    check_controls(nodes)
    require(set(expected)==set(nodes),'unreachable owner')
    violations=projection(nodes,KINDS,MEMBERS)
    require(not violations,('SysML semantic constraints',violations))
    return '\n'.join(out+['}','']),expected

def main():
    """Structural projection only. Deliberately separate from semantic4's evidence workflow."""
    import argparse, json
    from pathlib import Path
    parser=argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument('projection',type=Path)
    parser.add_argument('--out',required=True,type=Path,help='fresh directory')
    args=parser.parse_args()
    data=json.loads(args.projection.read_text('utf-8-sig'))
    require(set(data)=={'schema','package','nodes'},'expected only schema, package, nodes. Use semantic4 for evidence.')
    text,expected=render(data)
    args.out.mkdir(parents=True,exist_ok=False)
    (args.out/'model.sysml').write_text(text,encoding='utf8')
    (args.out/'expected.json').write_text(json.dumps(expected,ensure_ascii=False,indent=2),encoding='utf8')
    print(len(expected),'named nodes. Structural projection only. No runtime verdict.')


if __name__=='__main__':
    main()
