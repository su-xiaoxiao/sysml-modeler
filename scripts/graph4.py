"""Read actual SysON relationships, including unnamed members and expression trees."""
from sources import require
from readback import differences

# Calibrated by importing standalone typed fields. Reject unfamiliar library IDs.
LIBRARY={'76028d3d-69a4-5e12-9002-ce403e0244bd':'String',
         'd1e9242d-b2e3-5270-bf69-4f4fb0447193':'Boolean',
         'f2350199-2ab1-5258-8514-58812ef25dc6':'Integer',
         '03904fdf-d6f2-57b1-92d5-95d36b8208dc':'StandardViewDefinitions::GeneralView'}

def one(seq):
    require(len(seq)==1,('expected exactly one relation',len(seq)))
    return seq[0]

def normalize(rows,package):
    idx={e['@id']:e for e in rows}
    require(len(idx)==len(rows),'duplicate API ID')
    root=one([e for e in rows if e.get('declaredName')==package and e['@type']=='Package'])
    def refs(e,k):
        r=e.get(k)
        return r if isinstance(r,list) else [r] if r else []
    def many(e,k):
        return [idx[x['@id']] for x in refs(e,k)]
    def get(e,k):
        return one(many(e,k))
    def rels(e,kind):
        return [x for x in many(e,'ownedRelationship') if x['@type']==kind]
    def rel(e,kind):
        return one(rels(e,kind))
    def children(e):
        return many(e,'ownedElement')
    paths={}
    def register(e,path):
        for child in children(e):
            n=child.get('declaredName')
            if n:
                p=(path+'.' if path else '')+n
                require(get(child,'owner') is e and child['@id'] not in paths,'wrong owner '+p)
                paths[child['@id']]=p
                register(child,p)
    register(root,'')
    def path(e):
        return paths[e['@id']]
    def typ(e):
        r=one([x for x in many(e,'ownedRelationship') if x['@type'] in ('FeatureTyping','ConjugatedPortTyping')])
        t=one(refs(r,'type'))['@id']
        if t in LIBRARY:return LIBRARY[t]
        require(get(e,'type') is idx[t],'inconsistent typing '+str(t))
        if idx[t]['@type']=='ConjugatedPortDefinition':
            return '~'+path(get(idx[t],'owner'))
        return path(idx[t])
    def expr(e,depth=0):
        require(depth<80,'recursive expression')
        if e['@type']=='LiteralBoolean':return e['value']
        if e['@type']=='FeatureReferenceExpression':
            target=get(e,'referent')
            return path(target) if target['@type']=='AttributeUsage' else expr(target,depth+1)
        require(e['@type']=='OperatorExpression',e['@type'])
        args=many(e,'argument')
        raw=[get(rel(get(p,'target'),'FeatureValue'),'value') for p in rels(e,'ParameterMembership')]
        require(args==raw,'inconsistent operands')
        return [e['operator']]+[expr(x,depth+1) for x in args]
    def endpoint(t):
        chain=many(t,'chainingFeature')
        if not chain:return path(t)
        require([get(x,'chainingFeature') for x in rels(t,'FeatureChaining')]==chain,'chain differs')
        a,b=chain
        require(get(a,'type') is get(b,'owner'),'wrong port owner')
        return path(a)+'.'+b['declaredName']
    result={}
    for oid,k in paths.items():
        e=idx[oid]
        c=e['@type']
        require(k not in result,'duplicate name '+k)
        v=result[k]={'class':c}
        if e.get('documentation'):v['doc']=get(e,'documentation')['body'].strip()
        if e.get('direction'):v['direction']=e['direction']
        if e.get('isEnd'):v['end']=True
        if rels(e,'FeatureTyping') or rels(e,'ConjugatedPortTyping'):v['type']=typ(e)
        if e.get('multiplicity'):
            r=get(e,'multiplicity')
            if r['@type']=='MultiplicityRange':
                lo,hi=get(r,'lowerBound'),get(r,'upperBound')
                v['range']=str(lo['value'])+'..'+('*' if hi['@type']=='LiteralInfinity' else str(hi['value']))
        member=get(e,'owningRelationship')
        if member['@type'] in ('ActorMembership','SubjectMembership','ObjectiveMembership','RequirementConstraintMembership'):
            v['membership']=member['@type']
            require(get(member,'source') is get(e,'owner') and get(member,'target') is e,k)
        if c=='Dependency':
            a,b=get(e,'client'),get(e,'supplier')
            require(get(e,'source') is a and get(e,'target') is b,'dependency direction '+k)
            v['ends']=[path(a),path(b)]
        if c in ('InterfaceUsage','ConnectionUsage','AllocationUsage','FlowUsage','SuccessionAsUsage'):
            ends=[get(e,s) for s in ('source','target')]
            members=[get(r,'target') for r in rels(e,'EndFeatureMembership')]
            require([get(rel(x,'ReferenceSubsetting'),'referencedFeature') for x in members]==ends,'inconsistent ends '+k)
            v['ends']=list(map(endpoint,ends))
            if c=='FlowUsage':
                payload=get(e,'payloadFeature')
                declared=many(payload,'type')
                actual=many(e,'payloadType')
                def describe(types):
                    return [(paths.get(t['@id'],t['@id']),t['@type']) for t in types]
                require(len(actual)==1 and len(declared)==1 and actual[0] is declared[0] and
                        actual[0]['@type']=='ItemDefinition',
                        f"{k}.payload: invalid SysON binding, payloadType={describe(actual)}, PayloadFeature.type={describe(declared)}")
                v['payload']=path(actual[0])
                require(typ(payload)==v['payload'] and many(e,'flowEnd')==members,k)
                for i,prop in enumerate(('sourceOutputFeature','targetInputFeature')):
                    ref=get(e,prop)
                    slot=get(rel(ref,'Redefinition'),'redefinedFeature')
                    require(get(ref,'owner') is members[i] and get(slot,'owner') is ends[i],k)
                    v['ends'][i]=path(slot)
        if c=='StateUsage':
            entries=rels(e,'StateSubactionMembership')
            seqs=[x for x in children(e) if x['@type']=='SuccessionAsUsage']
            if entries or seqs or e.get('entryAction'):
                entry=one(entries)
                action=get(e,'entryAction')
                seq=one(seqs)
                start=get(seq,'target')
                require(entry['kind']=='entry' and get(entry,'source') is e and get(entry,'target') is action
                        and action['@type']=='ActionUsage' and get(action,'owner') is e
                        and get(seq,'source') is action and get(seq,'owner') is e
                        and get(start,'owner') is e and start['@type']=='StateUsage','bad initial '+k)
                end=get(rels(seq,'EndFeatureMembership')[1],'target')
                require(get(rel(end,'ReferenceSubsetting'),'referencedFeature') is start,'bad initial target '+k)
                v['initial']=path(start)
        if c=='TransitionUsage':
            seq=one([x for x in children(e) if x['@type']=='SuccessionAsUsage'])
            v['ends']=[path(get(e,s)) for s in ('source','target')]
            require(v['ends']==[path(get(seq,s)) for s in ('source','target')],k)
            v['expr']=expr(get(e,'guardExpression'))
            if get(e,'owner')['@type']=='StateUsage':
                for side in ('source','target'):
                    state=get(e,side)
                    require(state['@type']=='StateUsage' and get(state,'owner') is get(e,'owner'),'cross-machine '+k)
                require(get(rel(e,'Membership'),'target') is get(e,'source'),'wrong transition source '+k)
                end=get(rels(seq,'EndFeatureMembership')[1],'target')
                require(get(rel(end,'ReferenceSubsetting'),'referencedFeature') is get(e,'target'),'wrong transition target '+k)
                trigger=get(e,'triggerAction')
                require(trigger['@type']=='AcceptActionUsage' and get(trigger,'owner') is e,'bad trigger '+k)
                members=rels(e,'TransitionFeatureMembership')
                require(len(members)==2,'expected trigger and guard '+k)
                for role,target in [('trigger',trigger),('guard',get(e,'guardExpression'))]:
                    m=one([x for x in members if x.get('kind')==role])
                    require(get(m,'source') is e and get(m,'target') is target,'bad '+role+' '+k)
                param=get(rel(trigger,'ParameterMembership'),'target')
                require(param['direction']=='in' and get(param,'owner') is trigger
                        and get(param,'type')['@type']=='ItemDefinition','bad event '+k)
                v['event']=typ(param)
            else:require(not e.get('triggerAction'),'unexpected trigger on conditional action '+k)
        if c=='ConstraintUsage':
            v['expr']=expr(get(rel(e,'ResultExpressionMembership'),'target'))
        if rels(e,'RequirementVerificationMembership'):
            targets=[]
            for r in rels(e,'RequirementVerificationMembership'):
                sub=get(r,'ownedRelatedElement')
                targets.append(path(get(rel(sub,'ReferenceSubsetting'),'referencedFeature')))
            v['verifies']=targets[0] if len(targets)==1 else sorted(targets)
        if c=='MetadataUsage':
            v['about']=path(get(e,'annotatedElement'))
            require(path(get(rel(e,'Annotation'),'target'))==v['about'],k)
            slot=one(children(e))
            require(path(get(rel(slot,'Redefinition'),'redefinedFeature'))==v['type']+'.key',k)
            v['key']=get(rel(slot,'FeatureValue'),'value')['value']
        if c=='ViewUsage':v['expose']=sorted(path(get(r,'importedElement')) for r in rels(e,'MembershipExpose'))
    return result

def assertions(actual,oracle):
    require(oracle,'missing independent assertions')
    for case,checks in oracle.items():
        require(checks,'empty assertion '+case)
        for k,want in checks.items():
            if k in ('@routes','@receipts','@policy'):continue
            if want is None:require(k not in actual,(case,k,'unexpected'))
            else:
                require(want and k in actual,(case,k,'missing'))
                for field,value in want.items():
                    require(actual[k].get(field)==value,(case,k,field,actual[k].get(field),value))

def verify(rows,package,expected,oracle):
    actual=normalize(rows,package)
    assertions(actual,oracle)
    delta=differences(expected,actual)
    require(not delta,list(delta.items())[:6])
    return actual
