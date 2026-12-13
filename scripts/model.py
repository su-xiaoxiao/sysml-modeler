"""Compile the evidence graph to SysML and a semantic readback contract."""
import argparse,re
from pathlib import Path
from sources import require,read,load,dump,elements,refs,lock,digest

def ident(s):
    require(re.fullmatch("[A-Z][A-Za-z0-9_]*",s),"invalid ID "+s)
    return s

def coverage(g,plan):
    table=elements(g)
    scenarios=g.get("paths",{})
    covered=set()
    used=set()
    outcomes=set()
    require(g.get("schema",2) in (2,3),"unsupported schema")
    require(plan and set(plan)==set(g["requirements"]),"missing or unexpected business question")
    result={}
    for k,q in plan.items():
        v=g["requirements"][k]
        require(q["question"].strip() and q["anchors"] and q["must"],k)
        targets=set(v["targets"])
        require(set(q["must"])<=targets<=table.keys(),"missing target "+k)
        require(all(not t.startswith("requirements/") for t in targets),k)
        evidence=set().union(*(refs(table[t]) for t in targets if table[t]["basis"]=="direct"))
        require(set(q["anchors"])<=evidence,"missing direct anchors "+k)
        require(v["verify"].strip() and v["result"] in ("observed","risk","open"),k)
        if v["result"]=="open":
            require(any(k in x for x in g["open"]),"untracked question "+k)
        for outcome,ids in q.get("requiredPaths",{}).items():
            require(outcome in ("success","failure","exception") and isinstance(ids,list) and ids,k)
            for pid in ids:
                require("paths/"+ident(pid) in targets,k+" missing path "+pid)
                scenario=scenarios[pid]
                require(scenario["outcome"]==outcome and scenario["via"] and scenario["basis"]=="direct",pid)
                cursor=scenario["start"]
                for edge in scenario["via"]:
                    t=g["transitions"][edge]
                    require(t["basis"]=="direct" and t["from"]==cursor,"disconnected path "+pid)
                    cursor=t["to"]
                    covered.add(edge)
                require(cursor==scenario["end"],"wrong final state "+pid)
                used.add(pid)
                outcomes.add(outcome)
        result[k]=dict(question=q["question"],answer=v["note"],verification=v["verify"],
                       result=v["result"],targets=sorted(targets),evidence=sorted(evidence))
        if q.get("requiredPaths"):
            result[k]["paths"]={pid:scenarios[pid] for ids in q["requiredPaths"].values() for pid in ids}
    require(used==set(scenarios),"orphan path")
    if g.get("schema")==3 and g["transitions"]:
        require(outcomes=={"success","failure","exception"},"missing outcome coverage")
        require(covered==set(g["transitions"]),"uncovered transitions "+str(set(g["transitions"])-covered))
    return result

def compile_graph(g,inv,plan):
    lock(g,inv,plan)
    report=coverage(g,plan)
    parts=g["parts"]
    require(parts and isinstance(g["open"],list),"parts/open")
    lines=[]
    expected={}
    def emit(level,line):
        lines.append("    "*level+line)
    def node(path,kind,**data):
        require(path not in expected,"duplicate "+path)
        expected[path]=dict(kind=kind,**data)
    def doc(path,v,extra=""):
        require(v["basis"] in ("direct","inferred") and v["refs"] and v["note"].strip(),path)
        body=" | ".join(filter(None,[extra,v["basis"],v["note"],v.get("policy"),*v["refs"]]))
        require("/*" not in body and "*/" not in body and "\n" not in body and "\r" not in body,path)
        expected[path]["doc"]=body
        return "doc /* "+body+" */"
    root=ident(g["name"])
    def instance(k):
        chain=[]
        while k is not None:
            require(k in parts and k not in chain,"invalid composition "+str(k))
            chain.append(k)
            k=parts[k].get("parent")
        return ".".join("i"+n for n in reversed(chain))
    def children(parent,level):
        for child,part in parts.items():
            if part.get("parent")==parent:
                node((parent or "assembly")+".i"+child,"PartUsage",type=child)
                emit(level,f"part i{child} : {child};")
    origin=" | ".join(k+"@"+(v["commit"] or "live") for k,v in inv.items())
    require(all(re.fullmatch(r"\w+",k) for k in inv),"source ID")
    node("", "Package",doc=origin)
    emit(0,f"package {root} {{")
    emit(1,"doc /* "+origin+" */")
    contracts={}
    ports={}
    items=set()
    endpoints=set()
    for k,v in g["links"].items():
        ident(k)
        pair=(v["from"],v["to"])
        require(len(set(pair))==2 and frozenset(pair) not in endpoints,k)
        endpoints.add(frozenset(pair))
        types=[]
        for end,incoming in zip(pair,[False,True]):
            a,p=end.split(".")
            require(a in parts and p in parts[a]["ports"],"unknown endpoint "+end)
            t=parts[a]["ports"][p]
            require(t in g["types"],"undefined port type "+t)
            require(ports.setdefault(end,incoming)==incoming,"direction conflict "+end)
            types.append(t)
        io=(ident(v["request"]),ident(v["response"]))
        require(types[0]==types[1] and contracts.setdefault(types[0],io)==io,k)
        items.update(io)
    require(sorted(contracts)==sorted(g["types"]),"unused or repeated port type")
    machines={}
    for k,v in g["states"].items():
        obj=ident(v["object"])
        require(machines.setdefault(obj,v["owner"])==v["owner"],"ambiguous machine "+obj)
    for k,v in g["transitions"].items():
        items.add(ident(v["event"]))
        for end in ("from","to"):
            state=g["states"][v[end]]
            require((state["owner"],state["object"])==(v["owner"],v["object"]),k)
    for group in ("actions","states","transitions"):
        for k,v in g[group].items():
            require(v["owner"] in parts,"missing owner "+k)
            ident(k)
    for item in sorted(items):
        node(item,"ItemDefinition")
        emit(1,f"item def {item};")
    for t,(req,res) in contracts.items():
        node(ident(t),"PortDefinition")
        emit(1,f"port def {t} {{")
        for direction,label,typ in [("out","requestValue",req),("in","responseValue",res)]:
            emit(2,f"{direction} item {label} : {typ};")
            node(t+"."+label,"ItemUsage",direction=direction,type=typ)
        emit(1,"}")
    for k,v in parts.items():
        instance(k)
        node(ident(k),"PartDefinition")
        emit(1,f"part def {k} {{")
        emit(2,doc(k,v,"layer="+ident(v["layer"])))
        children(k,2)
        for p,t in v["ports"].items():
            end=k+"."+p
            require(end in ports,"unconnected "+end)
            typ=("~" if ports[end] else "")+t
            node(k+".p"+ident(p),"PortUsage",type=typ)
            emit(2,f"port p{p} : {typ};")
        for a,x in g["actions"].items():
            if x["owner"]!=k:
                continue
            path=k+".a"+a
            steps=["step"+ident(s) for s in x["steps"]]
            require(steps,a)
            node(path,"ActionUsage",sequence=[list(pair) for pair in zip(steps,steps[1:])])
            emit(2,f"action a{a} {{")
            emit(3,doc(path,x))
            for step in steps:
                node(path+"."+step,"ActionUsage")
                emit(3,f"action {step};")
            for start,end in zip(steps,steps[1:]):
                emit(3,f"first {start} then {end};")
            emit(2,"}")
        for obj,owner in machines.items():
            if owner!=k:
                continue
            path=k+".life"+obj
            node(path,"StateUsage")
            emit(2,f"state life{obj} {{")
            for name,x in g["states"].items():
                if x["object"]==obj:
                    key=path+".s"+name
                    node(key,"StateUsage")
                    emit(3,"state s"+name+" { "+doc(key,x,"object="+obj)+" }")
            for name,x in g["transitions"].items():
                if x["object"]!=obj:
                    continue
                key=path+".t"+name
                guard="g"+ident(x["guard"])
                if path+"."+guard not in expected:
                    node(path+"."+guard,"AttributeUsage")
                    emit(3,f"attribute {guard} : ScalarValues::Boolean;")
                start,end="s"+x["from"],"s"+x["to"]
                node(key,"TransitionUsage",source=start,target=end,event=x["event"],guard=guard)
                emit(3,f"transition t{name} first {start} accept {x['event']} if {guard} then {end} {{")
                emit(4,doc(key,x))
                emit(3,"}")
            emit(2,"}")
        emit(1,"}")
    node("assembly","PartUsage")
    emit(1,"part assembly {")
    children(None,2)
    for k,v in g["links"].items():
        ends=[instance(v[e].split(".")[0])+".p"+v[e].split(".")[1] for e in ("from","to")]
        key="assembly.c"+k
        node(key,"ConnectionUsage",ends=ends)
        emit(2,f"connection c{k} connect {ends[0]} to {ends[1]} {{")
        emit(3,doc(key,v,v["request"]+" -> "+v["response"]))
        emit(2,"}")
    if g.get("flows"):
        node("assembly.routing","ActionUsage")
        emit(2,"action routing {")
        for k,v in g["flows"].items():
            start,end=(v[x] for x in ("from","to"))
            require(start in g["actions"] and end in g["actions"],"unknown action "+k)
            ends=[instance(g["actions"][x]["owner"])+".a"+x for x in (start,end)]
            guard="g"+ident(v["guard"])
            if "assembly.routing."+guard not in expected:
                node("assembly.routing."+guard,"AttributeUsage")
                emit(3,f"attribute {guard} : ScalarValues::Boolean;")
            path="assembly.routing.f"+ident(k)
            node(path,"TransitionUsage",ends=ends,guard=guard)
            emit(3,f"succession f{k} first {ends[0]} if {guard} then {ends[1]} {{")
            emit(4,doc(path,v))
            emit(3,"}")
        emit(2,"}")
    emit(1,"}")
    for k,v in g.get("paths",{}).items():
        key="path"+ident(k)
        node(key,"VerificationCaseDefinition")
        label=v["outcome"]+" "+v["start"]+" -> "+" -> ".join(v["via"])+" -> "+v["end"]
        emit(1,"verification def "+key+" { "+doc(key,v,label)+" }")
    for k,exposed in g.get("views",{}).items():
        require(isinstance(exposed,list) and exposed and len(set(exposed))==len(exposed)
                and set(exposed)<=parts.keys(),"invalid view "+k)
        node("view"+ident(k),"ViewUsage",expose=exposed)
        emit(1,f"view view{k} : StandardViewDefinitions::GeneralView {{")
        for part in exposed:
            emit(2,"expose "+part+";")
        emit(1,"}")
    for k,v in g["requirements"].items():
        req="req"+ident(k)
        check="Check"+k
        node(req,"RequirementUsage")
        emit(1,"requirement "+req+" { "+doc(req,v,plan[k]["question"]+" "+", ".join(v["targets"]))+" }")
        node(check,"VerificationCaseDefinition",verifies=req)
        emit(1,"verification def "+check+" {")
        emit(2,doc(check,{**v,"note":v["verify"]},v["result"]))
        emit(2,"objective { verify "+req+"; }")
        emit(1,"}")
    emit(0,"}")
    return "\n".join(lines)+"\n",expected,report

def run(d,bind=False,check=False,strict=False):
    g,inv,plan=load(d,False) if not bind else [read(d/(x+".json")) for x in ("evidence","inventory","questions")]
    text,expected,report=compile_graph(g,inv,plan)
    if bind:
        load(d,True)
    outputs={"model.sysml":text,"coverage.json":dump(report),"expected.json":dump(expected),
             "open.md":"# 未决项\n\n"+"".join("- "+q+"\n" for q in g["open"])}
    if not check or g.get("schema")==3 or (d/"projection.sha256").exists():
        outputs["projection.sha256"]=digest([g,plan])+"\n"
    for name,body in outputs.items():
        file=d/name
        if not check:
            file.write_text(body,encoding="utf8")
        require(file.read_text(encoding="utf8")==body,"stale "+name)
    unresolved=[k for k,v in report.items() if v["result"]=="open"]
    print(g["name"],len(expected),"nodes",len(report),"questions, unresolved",unresolved)
    require(not strict or not unresolved,"open questions")
    return g["name"],expected

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("directory",type=Path)
    options=cli.add_mutually_exclusive_group()
    options.add_argument("--bind",action="store_true")
    options.add_argument("--check",action="store_true")
    cli.add_argument("--strict",action="store_true")
    args=cli.parse_args()
    run(args.directory,args.bind,args.check,args.strict)
