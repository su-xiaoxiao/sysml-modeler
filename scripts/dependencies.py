"""Syntactic candidates only. No imports of user code."""
import ast
from collections import defaultdict
from pathlib import PurePosixPath

def module(path):
    parts=list(PurePosixPath(path).with_suffix('').parts)
    if parts[-1]=='__init__':
        parts.pop()
    return ".".join(parts)

def inspect(tree,path):
    scope=[]
    bindings={}
    calls=[]
    definitions=[]
    imports=[]
    package=module(path).split(".")
    if not path.endswith("__init__.py"):
        package=package[:-1]

    class Visitor(ast.NodeVisitor):
        def bind(self,key,value,n):
            bindings[tuple(scope)+(key,)]=value
            imports.append(dict(line=n.lineno,scope=".".join(scope),alias=key,target=value))
        def visit_Import(self,n):
            for a in n.names:
                self.bind(a.asname or a.name.split('.')[0],a.name if a.asname else a.name.split('.')[0],n)
        def visit_ImportFrom(self,n):
            prefix=package[:len(package)-n.level+1] if n.level else []
            for a in n.names:
                self.bind(a.asname or a.name,'.'.join(filter(None,[*prefix,n.module,a.name])),n)
        def visit_FunctionDef(self,n):
            scope.append(n.name)
            args=getattr(n,'args',None)
            definitions.append(dict(name=".".join(scope),line=n.lineno,end=n.end_lineno,
                params=[a.arg for a in args.posonlyargs+args.args+args.kwonlyargs] if args else [],
                decorators=[x.id if isinstance(x,ast.Name) else x.attr
                            for d in n.decorator_list for x in [d.func if isinstance(d,ast.Call) else d]
                            if isinstance(x,(ast.Name,ast.Attribute))]))
            self.generic_visit(n)
            scope.pop()
        visit_ClassDef=visit_AsyncFunctionDef=visit_FunctionDef
        def visit_Call(self,n):
            names=[]
            f=n.func
            while isinstance(f,ast.Attribute):
                names.append(f.attr)
                f=f.value
            if isinstance(f,ast.Name):
                names.append(f.id)
            calls.append(dict(line=n.lineno,caller=".".join(scope),expr=".".join(reversed(names)) or "?",
                kwargs=[k.arg for k in n.keywords if k.arg],dynamic=not isinstance(f,ast.Name)))
            self.generic_visit(n)
    Visitor().visit(tree)
    for c in calls:
        s=c["caller"].split(".") if c["caller"] else []
        head,*tail=c["expr"].split(".")
        for i in reversed(range(len(s)+1)):
            value=bindings.get(tuple(s[:i])+(head,))
            if value:
                c["target"]=".".join([value,*tail])
                break
        else:
            if tail or c["dynamic"]:
                c["dynamic"]=True
            else:
                c["target"]=module(path)+"."+head
    return dict(imports=imports,definitions=definitions,calls=calls)

def connect(inv):
    symbols=defaultdict(list)
    for rid,repo in sorted(inv.items()):
        for path,f in sorted(repo["files"].items()):
            f.pop("incoming",None)
            if "python" not in f:
                continue
            mod=module(path)
            for d in [{"name":"","line":1}]+f["python"]["definitions"]:
                key=".".join(filter(None,[mod,d["name"]]))
                for i in range(max(1,len(mod.split(".")))):
                    symbols[".".join(key.split(".")[i:])].append(f"{rid}:{path}:{d['line']}")
    for rid,repo in sorted(inv.items()):
        for path,f in sorted(repo["files"].items()):
            info=f.get("python",{})
            for c in info.get("imports",[])+info.get("calls",[]):
                candidates=sorted(symbols.get(c.get("target"),[]),
                                  key=lambda ref:ref.split(":",1)[0]!=rid)
                if candidates:
                    c["candidates"]=candidates
                    if len(inv)>1:
                        c["localCandidates"]=[r for r in candidates if r.startswith(rid+":")]
                        c["crossCandidates"]=[r for r in candidates if not r.startswith(rid+":")]
                    for ref in candidates:
                        r,p,line=ref.split(":")
                        inv[r]["files"][p].setdefault("incoming",[]).append(
                            [int(line),rid,path,c["line"],c.get("caller",c.get("scope")),"call" if "caller" in c else "import"])
