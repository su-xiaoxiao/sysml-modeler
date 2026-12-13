"""Fresh localhost project per revision. Previous projects are read-only."""
import argparse,hashlib,http.client,json,uuid
from pathlib import Path
from model import run,require,dump
from readback import normalize,differences,classify,Counter
import gzip
from sources import read,digest,baseline,compare

def uid():
    return str(uuid.uuid4())

def request(op,params,file=None):
    payload=dict(query=op,variables=dict(input=dict(id=uid(),**params)))
    data=json.dumps(payload).encode()
    mime="application/json"
    if file:
        boundary=uid()
        mime="multipart/form-data; boundary="+boundary
        body=bytearray()
        for name,value in [('operations',data),('map',b'{"0":"variables.file"}'),('0',file)]:
            attr='; filename="model.sysml"\r\nContent-Type: application/octet-stream' if name=='0' else ''
            body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"{attr}\r\n\r\n'.encode()+value+b'\r\n')
        data=bytes(body)+f'--{boundary}--\r\n'.encode()
    conn=http.client.HTTPConnection("localhost",8080,timeout=1200 if file else 600)
    try:
        conn.request("POST","/api/graphql/upload" if file else "/api/graphql",data,{"Content-Type":mime})
        response=conn.getresponse()
        raw=response.read()
        require(response.status in (200,201),(response.status,raw[:500]))
        result=json.loads(raw)
        require(not result.get("errors"),result.get("errors"))
        return next(iter(result["data"].values()))
    finally:
        conn.close()

def get(path):
    conn=http.client.HTTPConnection("localhost",8080,timeout=1200)
    try:
        conn.request("GET","/api/rest/projects/"+path)
        response=conn.getresponse()
        require(response.status==200,response.status)
        return json.loads(response.read())
    finally:
        conn.close()

def context_query(ctx,fields):
    ctx=str(uuid.UUID(ctx))
    query='query {viewer{editingContext(editingContextId:"'+ctx+'"){'+fields+'}}}'
    return request(query,{})["editingContext"]

def representations(ctx):
    page=context_query(ctx,"representations(first:500){pageInfo{hasNextPage} edges{node{id label kind}}}")["representations"]
    require(not page["pageInfo"]["hasNextPage"],"representation inventory incomplete")
    return sorted([e["node"] for e in page["edges"]],key=lambda x:x["id"])

def diagram(ctx,object_id,label):
    object_id=str(uuid.UUID(object_id))
    descriptions=context_query(ctx,'representationDescriptions(objectId:"'+object_id+'"){edges{node{id label}}}')
    match=[x["node"] for x in descriptions["representationDescriptions"]["edges"] if x["node"]["label"]=="General View"]
    require(len(match)==1,"General View not available")
    created=request("""mutation($input:CreateRepresentationInput!){createRepresentation(input:$input){
        __typename ... on CreateRepresentationSuccessPayload{representation{id}}
        ... on ErrorPayload{messages{body}}}}""",dict(editingContextId=ctx,objectId=object_id,
        representationDescriptionId=match[0]["id"],representationName=label))
    require(created["__typename"]=="CreateRepresentationSuccessPayload",created)
    rep=created["representation"]["id"]
    observed=[r for r in representations(ctx) if r["id"]==rep and r["label"]==label]
    require(len(observed)==1,"diagram not found after creation")
    return dict(viewId=object_id,description=match[0],metadata=observed[0])

def observe(record):
    project=str(uuid.UUID(record["projectId"]))
    head=get(project+"/branches")[0]["head"]["@id"]
    rows=get(project+"/commits/"+head+"/elements")
    return dict(elements=digest(sorted(rows,key=lambda x:x["@id"])),
                diagrams=representations(record["editingContextId"]))

def previous_check(previous,d):
    require(previous.resolve()!=d.resolve(),"choose a new revision directory")
    g,old,q=baseline(previous)
    h,new,r=baseline(d)
    record=read(previous/"persistent.json")
    require(record["readback"]=="matched" and record.get("retained"),"previous project not retained")
    require(record["sha256"]==hashlib.sha256((previous/"model.sysml").read_bytes()).hexdigest(),"stale previous project")
    before=observe(record)
    impact=compare(g,h,old,new,(q,r))
    (d/"impact.json").write_text(dump(impact),encoding="utf8")
    return record,dict(projectId=record["projectId"],drift=before!=record["snapshot"],before=before,
                       strategy="side-by-side; no updates to earlier project")

def test(d,keep=None,previous=None):
    require(not previous or keep,"--previous requires --keep NAME")
    require(not keep or keep.strip(),"empty project name")
    require(not (d/"persistent.json").exists(),"persistent baseline: choose a new directory")
    package,expected=run(d,check=True,strict=bool(keep))
    file=(d/"model.sysml").read_bytes()
    result={"sha256":hashlib.sha256(file).hexdigest(),"project":keep or "SkillTest-"+uid()}
    if previous:
        prior,result["previous"]=previous_check(previous,d)
    project=None
    try:
        created=request("""mutation($input:CreateProjectInput!){createProject(input:$input){
          __typename ... on CreateProjectSuccessPayload{project{id currentEditingContext{id}}}
          ... on ErrorPayload{messages{body level}}}}""",
          dict(name=result["project"],templateId="sysmlv2-template",libraryIds=[]))
        require(created.get("project"),created)
        project=created["project"]["id"]
        result["projectId"]=project
        result["editingContextId"]=ctx=created["project"]["currentEditingContext"]["id"]
        result["upload"]=request("""mutation($input:UploadDocumentInput!){uploadDocument(input:$input){
          __typename ... on UploadDocumentSuccessPayload{id report}
          ... on ErrorPayload{messages{body level}}}}""",
          dict(editingContextId=created["project"]["currentEditingContext"]["id"],file=None,readOnly=False),file)
        result["reportStatus"]=classify(result["upload"])
        require(result["reportStatus"]!="error",result["upload"])
        branch=get(project+"/branches")[0]
        head=branch["head"]["@id"]
        result["head"]=head
        rows=get(project+"/commits/"+head+"/elements")
        raw=json.dumps(rows,ensure_ascii=False).encode()
        result["elementsSha256"]=hashlib.sha256(raw).hexdigest()
        (d/"elements.json.gz").write_bytes(gzip.compress(raw))
        actual=normalize(rows,package)
        (d/"readback.json").write_text(dump(actual),encoding="utf8")
        diff=differences(expected,actual)
        result.update(counts=Counter(v["kind"] for v in actual.values()),mismatch=diff,
                      readback="failed" if diff else "matched",diagram="untested",runtime="untested")
        require(not diff,"readback mismatch "+str(list(diff)[:10]))
        require(result["reportStatus"]=="clean","review upload report")
        result["views"]={}
        for key,value in expected.items():
            if value["kind"]=="ViewUsage":
                objects=[x for x in rows if x["@type"]=="ViewUsage" and x.get("declaredName")==key]
                require(len(objects)==1,"ambiguous view "+key)
                result["views"][key]=diagram(ctx,objects[0]["@id"],key)
        if result["views"]:
            result["diagram"]="created; representation metadata verified, layout untested"
        if previous:
            result["previous"]["unchanged"]=observe(prior)==result["previous"]["before"]
            require(result["previous"]["unchanged"],"prior project changed during import; review separately")
        if keep:
            result["snapshot"]=observe(result)
            result["retained"]=True
            with (d/"persistent.json").open("x",encoding="utf8") as output:
                output.write(dump(result))
        return result
    except Exception as error:
        result["error"]=str(error)
        raise
    finally:
        try:
            if project and not keep:
                result["cleanup"]=request("""mutation($input:DeleteProjectInput!){deleteProject(input:$input){__typename}}""",dict(projectId=project))
                require(result["cleanup"]["__typename"] in ("SuccessPayload","DeleteProjectSuccessPayload"),"check cleanup")
        finally:
            (d/"syson.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
            print(str(result)[:1200])

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    parser.add_argument("--keep",metavar="NAME")
    parser.add_argument("--previous",type=Path)
    args=parser.parse_args()
    test(args.directory,args.keep,args.previous)
