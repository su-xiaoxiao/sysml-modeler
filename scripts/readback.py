"""Normalize the SysON Systems Modeling API graph without relying on upload status."""
from sources import require
from collections import Counter

def normalize(rows,package):
    index={e["@id"]:e for e in rows}
    def get(ref):
        return index[ref["@id"]]
    def many(e,key):
        return [get(x) for x in e.get(key,[])]
    def children(e):
        return many(e,"ownedElement")
    def name(e):
        return e["declaredName"]
    def one(seq):
        require(len(seq)==1,"expected one relation, found "+str(len(seq)))
        return seq[0]
    def typ(e):
        t=one(many(e,"type"))
        if t["@type"]=="ConjugatedPortDefinition":
            return "~"+name(get(t["owner"]))
        return name(t)
    def walk(e,path):
        kind=e["@type"]
        value=dict(kind=kind)
        require(path not in out,"duplicate imported name "+path)
        out[path]=value
        docs=many(e,"documentation")
        if docs:
            value["doc"]=one(docs)["body"].strip()
        if kind in ("PortUsage","ItemUsage") or (kind=="PartUsage" and path!="assembly"):
            value["type"]=typ(e)
        if kind=="ItemUsage":
            value["direction"]=e["direction"]
        def endpoint(feature):
            chain=many(feature,"chainingFeature")
            require(len(chain)>=2 and name(get(chain[0]["owner"]))=="assembly","bad chain "+path)
            for instance,child in zip(chain,chain[1:]):
                require(typ(instance)==name(get(child["owner"])),"wrong feature owner "+path)
            return ".".join(map(name,chain))
        if kind=="ViewUsage":
            value["expose"]=[name(get(x["importedElement"])) for x in many(e,"ownedRelationship")
                             if x["@type"]=="MembershipExpose"]
        if kind=="ConnectionUsage":
            value["ends"]=[]
            for end in ("source","target"):
                value["ends"].append(endpoint(one(many(e,end))))
        if kind=="ActionUsage" and any(c["@type"]=="ActionUsage" for c in children(e)):
            value["sequence"]=[[name(one(many(c,key))) for key in ("source","target")]
                               for c in children(e) if c["@type"]=="SuccessionAsUsage"]
        if kind=="TransitionUsage" and path.startswith("assembly.routing."):
            src=one([x for x in children(e) if x.get("chainingFeature")])
            seq=one([x for x in children(e) if x["@type"]=="SuccessionAsUsage"])
            require(many(src,"chainingFeature")[-1]["@id"]==e["source"]["@id"],path)
            value["ends"]=[endpoint(src),endpoint(one(many(seq,"target")))]
        elif kind=="TransitionUsage":
            for key in ("source","target"):
                state=get(e[key])
                require(state["owner"]==e["owner"],"wrong machine "+path)
                value[key]=name(state)
            trigger=one(many(e,"triggerAction"))
            value["event"]=typ(one([c for c in children(trigger) if c.get("type")]))
        if kind=="TransitionUsage":
            guard=get(one(many(e,"guardExpression"))["referent"])
            require(guard["owner"]==e["owner"],"wrong guard owner")
            value["guard"]=name(guard)
        if kind=="VerificationCaseDefinition" and not path.startswith("path"):
            objective=one([x for x in children(e) if x["@type"]=="RequirementUsage"])
            require(any(x["@type"]=="RequirementVerificationMembership" for x in many(objective,"ownedRelationship")),path)
            relation=one([x for c in children(objective) for x in many(c,"ownedRelationship")
                          if x["@type"]=="ReferenceSubsetting"])
            value["verifies"]=name(get(relation["referencedFeature"]))
        for c in children(e):
            if name(c):
                walk(c,path+"."+name(c) if path else name(c))
    out={}
    root=one([x for x in rows if x["@type"]=="Package" and name(x)==package])
    walk(root,"")
    return out

def differences(expected,actual):
    return {k:dict(expected=expected.get(k),actual=actual.get(k))
            for k in sorted(expected.keys()|actual.keys()) if expected.get(k)!=actual.get(k)}

def classify(upload):
    require(upload.get("__typename")=="UploadDocumentSuccessPayload",upload)
    report=(upload.get("report") or "").strip()
    if not report:
        return "clean"
    import re
    if re.search(r"error|fatal|unresolved|failed|exception|错误|失败|未解析",report,re.I):
        return "error"
    if re.search(r"warn|警告",report,re.I):
        return "warning"
    return "review"
