"""Source locks and stable-ID comparison."""
import hashlib,json,re,argparse
from pathlib import Path
import scan

def require(ok,reason):
    if not ok:
        raise ValueError(reason)

def read(path):
    def unique(pairs):
        obj=dict(pairs)
        require(len(obj)==len(pairs),"duplicate JSON key")
        return obj
    return json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=unique)

def dump(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+"\n"

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True).encode()).hexdigest()

def files(inv):
    return {r+":"+p:f["sha256"] for r,x in inv.items() for p,f in x["files"].items()}

def refresh(inv):
    result={}
    for rid,x in inv.items():
        root=Path(x["root"]).resolve(strict=True)
        rev=x["commit"]
        if rev is not None:
            require(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}",rev),"invalid commit")
            require(scan.git(root,"rev-parse","--verify",rev+"^{commit}").decode().strip()==rev,"commit mismatch")
        result[rid]=scan.collect(root,rev,x["max_bytes"])
    scan.dependencies.connect(result)
    return result

GROUPS=("parts","links","actions","states","transitions","requirements","flows","paths")
def elements(g):
    return {group+"/"+k:v for group in GROUPS for k,v in g.get(group,{}).items()}

def refs(v):
    return set(v.get("refs",[]))

def lock(g,inv,plan):
    bound={}
    for key,v in elements(g).items():
        bound[key]={}
        for ref in sorted(refs(v)):
            rid,path,span=ref.split(":")
            f=inv[rid]["files"][path]
            bounds=list(map(int,span.split("-")))
            require(len(bounds)<=2 and 1<=bounds[0]<=bounds[-1]<=f["lines"],ref)
            bound[key][ref]=f["sha256"]
    return dict(roots={k:[x["root"],x["commit"]] for k,x in inv.items()},
                inventory=digest(inv),plan=digest(plan),bindings=bound)

def load(d,bind=False):
    g,inv,plan=[read(d/(x+".json")) for x in ("evidence","inventory","questions")]
    signature=lock(g,inv,plan)
    path=d/"sources.lock.json"
    if not bind:
        require(read(path)==signature,"source/plan/refs changed, review impact before rebinding")
    current=refresh(inv)
    require(digest(current)==signature["inventory"],"inventory differs from source, run sources.py and rescan")
    if bind:
        require(not path.exists(),"use a new output directory for revised sources")
        path.write_text(dump(signature),encoding="utf8")
    return g,inv,plan

EVIDENCE_LISTS=("refs","anchors")

def comparison_value(field,value):
    # Only reference collections are unordered. via and steps describe execution.
    if field in ("must","targets","expose") and isinstance(value,list):
        return sorted(set(value))
    if field=="requiredPaths" and isinstance(value,dict):
        return {outcome:sorted(set(ids)) for outcome,ids in value.items()}
    return value

def category(key,field):
    group=key.split("/")[0]
    if field=="basis" or field in EVIDENCE_LISTS:
        return "evidence"
    if field in ("note","verify","question"):
        return "wording"
    if field in ("policy","guard","result","outcome","requiredPaths"):
        return "policy"
    if group=="links" or field in ("ports","types"):
        return "interface"
    return "structure" if group in ("parts","views","model") else "behavior"

def compare(g,h,old,new,plans=None):
    a,b=elements(g),elements(h)
    def extend(t,obj,plan):
        if obj.get("views"):
            t.update({"views/"+k:{"expose":v} for k,v in obj["views"].items()})
        if plan:
            for k,q in plan.items():
                t["questions/"+k]=q
    extend(a,g,plans[0] if plans else None)
    extend(b,h,plans[1] if plans else None)
    changes={}
    relocated=set()
    left,right=files(old),files(new)
    changed={k for k in left.keys()|right.keys() if left.get(k)!=right.get(k)}
    direct=set()
    groups={k:{} for k in ("structure","interface","behavior","policy","wording","evidence")}
    for key in sorted(a.keys()|b.keys()):
        l,r=a.get(key,{}),b.get(key,{})
        delta={}
        for field in sorted(l.keys()|r.keys()):
            if field in EVIDENCE_LISTS:
                before,after=(set(side.get(field,[])) for side in (l,r))
                if before!=after:
                    groups["evidence"].setdefault(key,{})[field]=[sorted(before),sorted(after)]
                    if key in a and key in b:
                        relocated.add(key)
                touched=changed.intersection(ref.rsplit(":",1)[0] for ref in before|after)
                if touched:
                    direct.add(key)
                    detail=groups["evidence"].setdefault(key,{})
                    detail["fileContentChanged"]=True
                    detail.setdefault("changedFiles",{})[field]=sorted(touched)
            elif comparison_value(field,l.get(field))!=comparison_value(field,r.get(field)):
                delta[field]=[l.get(field),r.get(field)]
        if delta:
            changes[key]=dict(status="added" if not l else "removed" if not r else "changed",fields=delta)
        for field,values in delta.items():
            groups[category(key,field)].setdefault(key,{})[field]=values
    affected=direct|set(changes)
    while True:
        before=len(affected)
        for table in (a,b):
            for k,v in table.items():
                deps=set(v.get("targets",[]))
                if k.startswith("questions/"):
                    deps.update(v.get("must",[]))
                    deps.update("paths/"+pid for ids in v.get("requiredPaths",{}).values() for pid in ids)
                if "owner" in v:
                    deps.add("parts/"+v["owner"])
                if k.startswith("links/"):
                    deps.update("parts/"+v[x].split(".")[0] for x in ("from","to"))
                if k.startswith("transitions/"):
                    deps.update("states/"+v[x] for x in ("from","to"))
                if k.startswith("flows/"):
                    deps.update("actions/"+v[x] for x in ("from","to"))
                deps.update("transitions/"+x for x in v.get("via",[]))
                deps.update("parts/"+x for x in v.get("expose",[]))
                if v.get("parent"):
                    deps.add("parts/"+v["parent"])
                if deps & affected:
                    affected.add(k)
        if len(affected)==before:
            break
    return dict(semantic=changes,categories=groups,changedFiles=sorted(changed),direct=sorted(direct),
                dependent=sorted(affected-direct-set(changes)),
                evidenceRelocated=sorted(relocated),
                unresolved=[g["open"],h["open"]])

def baseline(d):
    from model import compile_graph
    g,inv,plan=[read(d/(x+".json")) for x in ("evidence","inventory","questions")]
    require(read(d/"sources.lock.json")==lock(g,inv,plan),"broken baseline")
    text,expected,report=compile_graph(g,inv,plan)
    require((d/"model.sysml").read_text(encoding="utf8")==text and
            read(d/"expected.json")==expected and read(d/"coverage.json")==report and
            (d/"open.md").read_text(encoding="utf8")=="# 未决项\n\n"+"".join("- "+q+"\n" for q in g["open"]),
            "stale projection: regenerate model.py before comparing")
    if g.get("schema")==3 or (d/"projection.sha256").exists():
        require((d/"projection.sha256").read_text().strip()==digest([g,plan]),"stale evidence")
    return g,inv,plan

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("before",type=Path)
    p.add_argument("after",type=Path,nargs="?")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    g,old,q=baseline(args.before)
    h,new,r=baseline(args.after) if args.after else (g,refresh(old),q)
    output=dump(compare(g,h,old,new,(q,r)))
    if args.out:
        args.out.write_text(output,encoding="utf8")
    else:
        print(output)
