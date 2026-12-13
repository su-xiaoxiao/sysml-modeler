"""Focused evidence extension, independent of the legacy inventory format."""
import ast, hashlib
from pathlib import Path
from scan import git
from sources import require

def collect(inv,refs):
    cache={}
    facts={}
    for ref in sorted(set(refs)):
        rid,path,span=ref.split(':')
        source=inv[rid]
        file=source['files'][path]
        bounds=list(map(int,span.split('-')))
        require(len(bounds)<=2 and 1<=bounds[0]<=bounds[-1]<=file['lines'],ref)
        if (rid,path) not in cache:
            root=Path(source['root']).resolve()
            rev=source['commit']
            require(not Path(path).is_absolute() and '..' not in Path(path).parts,ref)
            if rev:
                data=git(root,'show',rev+':'+path)
            else:
                p=(root/path).resolve(strict=True)
                require(p.is_relative_to(root),path)
                data=p.read_bytes()
            require(hashlib.sha256(data).hexdigest()==file['sha256'],ref)
            tree=ast.parse(data) if path.endswith('.py') and 'ast_error' not in file else None
            cache[rid,path]=data,tree
        data,tree=cache[rid,path]
        facts[ref]=dict(commit=source['commit'],sha256=file['sha256'],
            linesSha256=hashlib.sha256(b''.join(data.splitlines(True)[bounds[0]-1:bounds[-1]])).hexdigest(),
            observations=slice_tree(tree,*[bounds[0],bounds[-1]]) if tree else [])
    return facts

def slice_tree(tree,start,end):
    out=[]
    def text(n):
        return ast.unparse(n)[:380] if n else None
    def walk(n,owner,context):
        if getattr(n,'end_lineno',end)<start or getattr(n,'lineno',start)>end:return
        if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
            owner=owner+[n.name]
        if isinstance(n,ast.If):
            walk(n.test,owner,context)
            for branch,items in [(True,n.body),(False,n.orelse)]:
                for x in items:walk(x,owner,context+[[text(n.test),branch]])
            return
        if start<=getattr(n,'lineno',0)<=end:
            def record(kind,**kw):
                out.append(dict(line=n.lineno,symbol='.'.join(owner),conditions=context,kind=kind,**kw))
            if isinstance(n,(ast.Assign,ast.AnnAssign,ast.NamedExpr)):
                for t in (n.targets if isinstance(n,ast.Assign) else [n.target]):
                    record('write',target=text(t),value=text(n.value))
            elif isinstance(n,ast.Call):
                record('call',callee=text(n.func),args=[text(x) for x in n.args],
                       keywords=[[x.arg,text(x.value)] for x in n.keywords],binding='candidate')
            elif isinstance(n,(ast.Delete,ast.Return,ast.IfExp,ast.Compare,ast.DictComp,ast.Raise,ast.Subscript)):
                record(type(n).__name__,expression=text(n))
        for x in ast.iter_child_nodes(n):walk(x,owner,context)
    walk(tree,[],[])
    return out


def main():
    """Inspect selected source spans before any model or oracle exists."""
    import argparse
    import json
    import re
    from sources import read

    cli = argparse.ArgumentParser(description=main.__doc__)
    cli.add_argument("inventory", type=Path, help="local scan.py inventory")
    cli.add_argument("--ref", action="append", required=True, metavar="ID:PATH:START-END")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    inventory = read(args.inventory)
    dest = args.out.resolve()
    if dest.exists() or args.out.is_symlink() or any(
        dest.is_relative_to(Path(v["root"]).resolve()) for v in inventory.values()
    ):
        cli.error("choose a new output file outside all input directories")
    coverage = {}
    for ref in args.ref:
        if not re.fullmatch(r"\w+:[^:]+:[1-9]\d*(?:-[1-9]\d*)?", ref):
            cli.error("invalid --ref " + ref)
        rid, path, span = ref.split(":")
        meta = inventory.get(rid, {}).get("files", {}).get(path)
        if meta is None:
            cli.error("not in inventory: " + ref)
        coverage[ref] = (meta.get("ast_error") or
                         ("python-ast" if path.endswith(".py") else "hash-only"))
    result = {"coverage": coverage, "facts": collect(inventory, args.ref)}
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="utf8") as out:
        json.dump(result, out, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
