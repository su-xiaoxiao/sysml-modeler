"""Read-only source inventory. No project imports, checkout, or archive extraction."""
import argparse, ast, hashlib, io, json, os, re, subprocess, tokenize
from pathlib import Path
import dependencies

IGNORE = set(".git .svn .hg .venv venv .local node_modules __pycache__ .mypy_cache .pytest_cache dist target build vendor .ssh .aws".split())
SECRET = re.compile(r"^\.env|credential|secret|\.pem$|\.key$|^id_rsa|^\.npmrc", re.I)
SIGNAL = re.compile(r"\b(import|require|export|class|interface|function|struct|service|rpc|route|router|listen|depends_on|image|ports|FROM|CREATE TABLE|publish|subscribe|fetch)\b", re.I)

def ignored(name):
    return name in IGNORE or SECRET.search(name)

def git(root, *args):
    return subprocess.check_output(["git","--no-lazy-fetch","-C",str(root),*args])

def snapshot(root, rev, limit, gaps):
    tree = git(root,"ls-tree","-rz","-l",rev)
    with subprocess.Popen(["git","--no-lazy-fetch","-C",str(root),"cat-file","--batch"],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        for row in tree.split(b"\0"):
            if not row:
                continue
            meta, raw = row.split(b"\t",1)
            mode, _, oid, size = meta.split()
            path = raw.decode("utf8","replace")
            if any(map(ignored,path.split("/"))):
                continue
            if not mode.startswith(b"100") or int(size)>limit:
                gaps[path]="link/submodule/size"
                continue
            proc.stdin.write(oid+b"\n")
            proc.stdin.flush()
            header=proc.stdout.readline().split()
            if len(header)!=3 or header[2]!=size:
                raise ValueError(path)
            data=proc.stdout.read(int(size))
            if proc.stdout.read(1)!=b"\n":
                raise IOError(path)
            yield path,data
        proc.stdin.close()

def local(root, limit, gaps):
    def fail(e):
        gaps[str(e.filename)]=type(e).__name__
    for base,dirs,files in os.walk(root,onerror=fail):
        for name in sorted(dirs+files):
            f=Path(base)/name
            path=f.relative_to(root).as_posix()
            try:
                if ignored(name):
                    if name in dirs:
                        dirs.remove(name)
                    continue
                if f.is_symlink() or getattr(f,"is_junction",lambda:False)() or not f.resolve().is_relative_to(root):
                    gaps[path]="link"
                    if name in dirs:
                        dirs.remove(name)
                elif name not in dirs:
                    if not f.is_file() or f.stat().st_size>limit:
                        gaps[path]="special/size"
                    else:
                        yield path,f.read_bytes()
            except OSError as e:
                fail(e)
                if name in dirs:
                    dirs.remove(name)
        dirs.sort()

def analyze(path,data):
    if b"\0" in data:
        raise ValueError("binary")
    py=path.endswith((".py",".pyi"))
    enc=tokenize.detect_encoding(io.BytesIO(data).readline)[0] if py else "utf-8-sig"
    src=data.decode(enc)
    lines=src.splitlines()
    info=dict(sha256=hashlib.sha256(data).hexdigest(),lines=len(lines),
              signals=[[i,m.group()] for i,x in enumerate(lines,1) if (m:=SIGNAL.search(x))])
    if py:
        facts=[]
        try:
            tree=ast.parse(src)
            info["python"]=dependencies.inspect(tree,path)
            for n in ast.walk(tree):
                if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                    facts.append([n.lineno,"def",n.name,n.end_lineno])
                elif isinstance(n,(ast.Import,ast.ImportFrom)):
                    prefix="."*n.level+(n.module or "") if isinstance(n,ast.ImportFrom) else ""
                    for a in n.names:
                        facts.append([n.lineno,"import",prefix,a.name,a.asname])
                elif isinstance(n,ast.Call):
                    parts=[]
                    t=n.func
                    while isinstance(t,ast.Attribute):
                        parts.append(t.attr)
                        t=t.value
                    if isinstance(t,ast.Name):
                        facts.append([n.lineno,"call",".".join([t.id]+parts[::-1])])
            info["ast"]=sorted(facts,key=lambda x:x[0])
        except (SyntaxError,RecursionError,ValueError) as e:
            info["ast_error"]=f"{type(e).__name__} line {getattr(e,'lineno',0)}"
    return info

def collect(root,rev,limit):
    gaps,files={},{}
    stream=snapshot(root,rev,limit,gaps) if rev else local(root,limit,gaps)
    for name,data in stream:
        try:
            files[name]=analyze(name,data)
        except (ValueError,LookupError,SyntaxError):
            gaps[name]="binary/encoding"
    return dict(root=str(root),commit=rev,files=files,gaps=gaps,max_bytes=limit)

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--root",action="append",required=True,metavar="ID=DIR")
    cli.add_argument("--rev",action="append",default=[],metavar="ID=REF")
    cli.add_argument("--out",required=True,type=Path)
    cli.add_argument("--max-bytes",type=int,default=4*1024**2)
    args=cli.parse_args()
    revs=dict(x.split("=",1) for x in args.rev)
    result={}
    for spec in args.root:
        key,path=spec.split("=",1)
        root=Path(path).resolve(strict=True)
        if not root.is_dir() or args.out.resolve().is_relative_to(root) or not re.fullmatch(r"\w+",key) or key in result:
            cli.error("Expected distinct IDs, directories and output outside inputs")
        ref=revs.pop(key,None)
        rev=git(root,"rev-parse","--verify","--end-of-options",ref+"^{commit}").decode().strip() if ref else None
        if rev and git(root,"rev-parse","--show-prefix").strip():
            cli.error("Snapshot requires repository root")
        result[key]=collect(root,rev,args.max_bytes)
        files,gaps=result[key]["files"],result[key]["gaps"]
        print(key,rev or "live",len(files),"files",len(gaps),"skipped",sum("ast_error" in f for f in files.values()),"AST errors")
    if revs or len(args.rev)!=len(set(x.split("=",1)[0] for x in args.rev)):
        cli.error("Unknown or duplicate revision ID")
    dependencies.connect(result)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,ensure_ascii=False,sort_keys=True),encoding="utf8")

if __name__=="__main__":
    main()
