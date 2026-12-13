"""One fresh loopback project per import. Persistent mode never deletes."""
import json, gzip, hashlib, uuid, http.client, zipfile, io
from syson import request, get, uid, classify, require, dump, context_query

def project_url(project):
    return 'http://localhost:8080/projects/'+str(uuid.UUID(project))+'/edit'

def graph_url(project,rep):
    return project_url(project)+'/'+str(uuid.UUID(rep))

def projects():
    after=None
    seen=set()
    result={}
    while True:
        page=request('query {viewer{projects(first:100,after:'+json.dumps(after)+
                     '){pageInfo{hasNextPage endCursor} edges{node{id name}}}}}',{})['projects']
        for edge in page['edges']:
            node=edge['node']
            result[node['id']]=node['name']
        if not page['pageInfo']['hasNextPage']:return result
        after=page['pageInfo']['endCursor']
        require(after and after not in seen,'incomplete project list')
        seen.add(after)

def unique(name,existing):
    require(name.strip() and name==name.strip(),'empty or padded project name')
    require(all(n.strip().casefold()!=name.casefold() for n in existing.values()),'project name already exists: '+name)

def view_objects(rows,package,names):
    roots=[e['@id'] for e in rows if e['@type']=='Package' and e.get('declaredName')==package] if package else []
    if package:require(len(roots)==1,'ambiguous package')
    result={}
    for name in names:
        # Keep native names (which may contain dots) exact before resolving v4 paths.
        def find(kind,label,owners):
            return [e['@id'] for e in rows if e['@type']==kind and e.get('declaredName')==label
                    and (not owners or (e.get('owner') or {}).get('@id') in owners)]
        found=find('ViewUsage',name,roots)
        if roots and '.' in name:
            owners=roots
            for part in name.split('.')[:-1]:
                owners=find('Package',part,owners)
                if not owners:break
                require(len(owners)==1,'ambiguous view owner '+name)
            if owners:found+=find('ViewUsage',name.split('.')[-1],owners)
        require(len(found)==1,'missing or ambiguous view '+name)
        result[name]=found[0]
    return result

FIELDS='id label kind description{id label}'
def representations(ctx):
    page=context_query(ctx,'representations(first:500){pageInfo{hasNextPage} edges{node{'+FIELDS+'}}}')['representations']
    require(not page['pageInfo']['hasNextPage'],'incomplete representation list')
    nodes=[edge['node'] for edge in page['edges']]
    require(len({n['id'] for n in nodes})==len(nodes),'duplicate representation IDs')
    return {n['id']:n for n in nodes}

def create_diagram(result,name,view_id,save):
    ctx=result['editingContextId']
    view_id=str(uuid.UUID(view_id))
    record=result['views'][name]=dict(viewId=view_id)
    save()
    choices=context_query(ctx,'representationDescriptions(objectId:"'+view_id+'"){edges{node{id label}}}')
    matches=[e['node'] for e in choices['representationDescriptions']['edges'] if e['node']['label']=='General View']
    require(len(matches)==1,'General View unavailable for '+name)
    record['description']=desc=matches[0]
    record['input']=args=dict(editingContextId=ctx,objectId=view_id,representationDescriptionId=desc['id'],representationName=name)
    save()
    created=request("""mutation($input:CreateRepresentationInput!){createRepresentation(input:$input){
        __typename ... on CreateRepresentationSuccessPayload{representation{id label kind}}
        ... on ErrorPayload{messages{body}}}}""",args)
    record['creation']=created
    save()
    require(created['__typename']=='CreateRepresentationSuccessPayload',created)
    rep=created['representation']
    record['url']=graph_url(result['projectId'],rep['id'])
    save()
    require(rep['label']==name,'creation metadata '+name)

def export_project(project):
    conn=http.client.HTTPConnection('localhost',8080,timeout=1200)
    try:
        conn.request('GET','/api/projects/'+str(uuid.UUID(project)))
        response=conn.getresponse()
        require(response.status==200,('export',response.status))
        return response.read()
    finally:
        conn.close()

def exported_bindings(data,project,ids):
    # The diagram points at an EMF resource ID, not the SysML REST elementId.
    models={}
    diagrams={}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for file in z.namelist():
            if not file.endswith('.json'):continue
            if '/representations/' in file:
                r=json.loads(z.read(file))
                if r['id'] in ids:
                    require(r['id'] not in diagrams and r['projectId']==project,'wrong diagram project')
                    diagrams[r['id']]={k:r[k] for k in ('label','kind','targetObjectId','descriptionId')}
            elif '/documents/' in file:
                stack=[json.loads(z.read(file))]
                while stack:
                    x=stack.pop()
                    if isinstance(x,list):stack.extend(x)
                    if not isinstance(x,dict):continue
                    if x.get('eClass')=='sysml:ViewUsage':
                        require(x['id'] not in models,'duplicate view resource')
                        models[x['id']]=dict(viewId=x['data']['elementId'],name=x['data'].get('declaredName'))
                    stack.extend(x.values())
    require(set(diagrams)==set(ids),'export missing diagrams')
    return {k:dict(r,**models[r['targetObjectId']]) for k,r in diagrams.items()}

def verify_views(record,rows,package,names,archive=None):
    views=view_objects(rows,package,names)
    if 'format' not in record:
        require(len(names)<=1 and 'views' not in record and 'retained' not in record,'invalid legacy receipt')
        if names:
            name=names[0]
            r=record['representation']
            require(r['metadata']['label']==name and r['metadata']['id'] and r['viewId']==views[name],'legacy diagram')
        return
    require(record['format'] in (2,3) and record.get('stage')=='complete','incomplete import')
    require(set(record['views'])==set(names),'missing or unexpected diagram')
    project=record['projectId']
    ctx=record['editingContextId']
    require(record['projectUrl']==project_url(project) and record['observedProject']==
            dict(id=project,name=record['project'],currentEditingContext=dict(id=ctx)),'project mismatch')
    known=set()
    for name,obj in views.items():
        r=record['views'][name]
        meta=r['metadata']
        desc=r['description']
        require(r['viewId']==obj and desc['label']=='General View' and desc['id'] and
                r['input']==dict(editingContextId=ctx,objectId=obj,representationDescriptionId=desc['id'],representationName=name),
                'binding mismatch '+name)
        require(r['creation']['__typename']=='CreateRepresentationSuccessPayload' and
                r['creation']['representation']=={k:meta[k] for k in ('id','label','kind')} and
                meta['label']==name and meta['description']==desc and
                meta['kind'].endswith('Diagram') and meta['id'] not in known and
                r['url']==graph_url(project,meta['id']),'diagram mismatch '+name)
        known.add(meta['id'])
    require(set(record['observedDiagrams'])==known,'diagram inventory mismatch')
    for r in record['views'].values():
        require(record['observedDiagrams'][r['metadata']['id']]==r['metadata'],'diagram metadata drift')
    if record['format']==3 and names:
        require(archive and hashlib.sha256(archive).hexdigest()==record['exportSha256'],'export changed')
        bindings=exported_bindings(archive,project,known)
        require(bindings==record['bindings'],'export binding changed')
        for name,r in record['views'].items():
            meta=r['metadata']
            observed=bindings[meta['id']]
            require(observed['name']==observed['label']==name and observed['viewId']==r['viewId']
                    and observed['kind']==meta['kind'] and observed['descriptionId']==r['description']['id'],
                    'wrong diagram target '+name)

def upload(directory, verify=None, view=None, *, keep=None, package=None):
    data=(directory/'model.sysml').read_bytes()
    names=[view] if isinstance(view,str) else list(view or [])
    require(len(set(names))==len(names),'duplicate view name')
    result=dict(format=3,project=keep if keep is not None else 'V4-'+uid(),sha256=hashlib.sha256(data).hexdigest(),
                layout='untested',runtime='separate',retained=keep is not None,views={},stage='preflight')
    project=None
    path=directory/'syson.json'
    require(not (directory/'persistent.json').exists(),'existing persistent receipt')
    existing=projects() if keep is not None else {}
    unique(result['project'],existing)
    # Reserve this directory before any mutation. Preserve progress even on interruption.
    with path.open('x',encoding='utf8') as fp:fp.write(dump(result))
    def save():
        tmp=path.with_suffix('.tmp-'+uid())
        tmp.write_text(dump(result),encoding='utf8')
        tmp.replace(path)
    try:
        created=request("""mutation($input:CreateProjectInput!){createProject(input:$input){
          __typename ... on CreateProjectSuccessPayload{project{id name currentEditingContext{id}}}
          ... on ErrorPayload{messages{body level}}}}""",
          dict(name=result['project'],templateId='sysmlv2-template',libraryIds=[]))
        require(created.get('project'),created)
        project=result['projectId']=created['project']['id']
        result['projectUrl']=project_url(project)
        result['stage']='created'
        save()
        require(project not in existing and created['project']['name']==result['project'],'unexpected project')
        ctx=result['editingContextId']=created['project']['currentEditingContext']['id']
        if keep is not None:
            current=projects()
            require(current.pop(project,None)==keep,'created project not listed')
            unique(keep,current)
        result['stage']='upload'
        save()
        result['upload']=request("""mutation($input:UploadDocumentInput!){uploadDocument(input:$input){
          __typename ... on UploadDocumentSuccessPayload{id report}
          ... on ErrorPayload{messages{body level}}}}""",dict(editingContextId=ctx,file=None,readOnly=False),data)
        result['reportStatus']=classify(result['upload'])
        require(result['reportStatus']!='error',result['upload'])
        result['stage']='readback'
        save()
        branches=get(project+'/branches')
        require(len(branches)==1,'ambiguous branch')
        head=result['head']=branches[0]['head']['@id']
        rows=get(project+'/commits/'+head+'/elements')
        raw=json.dumps(rows,ensure_ascii=False).encode()
        result['elementsSha256']=hashlib.sha256(raw).hexdigest()
        (directory/'elements.json.gz').write_bytes(gzip.compress(raw))
        if verify:
            verify(rows)
            result['semantic']='matched'
        require(result['reportStatus']=='clean','review report')
        before=representations(ctx) if names else {}
        require(not set(names).intersection(x['label'] for x in before.values()),'representation name already exists')
        for name,obj in view_objects(rows,package,names).items():
            result['stage']='diagram '+name
            create_diagram(result,name,obj,save)
        result['stage']='validate diagrams'
        save()
        result['observedProject']=request('query {viewer{project(projectId:"'+str(uuid.UUID(project))+
            '"){id name currentEditingContext{id}}}}',{})['project']
        observed=representations(ctx) if names else {}
        result['observedDiagrams']={k:v for k,v in observed.items() if k not in before}
        for r in result['views'].values():
            r['metadata']=result['observedDiagrams'][r['creation']['representation']['id']]
        if len(names)==1:result['representation']=result['views'][names[0]]
        archive=None
        if names:
            result['stage']='verify exported targets'
            save()
            archive=export_project(project)
            (directory/'syson-export.zip').write_bytes(archive)
            result['exportSha256']=hashlib.sha256(archive).hexdigest()
            result['bindings']=exported_bindings(archive,project,result['observedDiagrams'])
        result['stage']='complete'
        verify_views(result,rows,package,names,archive)
    except Exception as e:
        result['failure']=str(e)
        raise
    finally:
        try:
            if project and keep is None:
                result['cleanup']=request("""mutation($input:DeleteProjectInput!){deleteProject(input:$input){__typename}}""",dict(projectId=project))
                require(result['cleanup']['__typename'] in ('SuccessPayload','DeleteProjectSuccessPayload'),'check cleanup')
        finally:
            save()
            if keep is not None and project:
                with (directory/'persistent.json').open('x',encoding='utf8') as fp:fp.write(dump(result))
    return result
