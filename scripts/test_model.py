"""Standard-library regression tests. All source mutations use a temporary fixture."""
import os,sys,tempfile,unittest,subprocess,json
from pathlib import Path
from copy import deepcopy
sys.path.insert(0,str(Path(__file__).resolve().parent))
import scan,model,sources,readback,syson
from unittest.mock import patch

class Checks(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d=d=Path(temp.name)
        root=d/"app"
        root.mkdir()
        self.file=root/"api.py"
        self.file.write_text("from worker import save as put\ndef submit(data): put(data)\n")
        (root/"worker.py").write_text("def save(x): pass\n")
        other=d/"extra"
        other.mkdir()
        (other/"misc.py").write_text("def bad(\n")
        self.inv={"A":scan.collect(root,None,9999),"B":scan.collect(other,None,9999)}
        scan.dependencies.connect(self.inv)
        ref="A:api.py:1-2"
        fact=dict(note="submit",basis="direct",refs=[ref])
        self.g=dict(name="Sample",parts={"Api":dict(fact,layer="Interface",ports={"Send":"SavePort"}),
            "Store":dict(fact,layer="Storage",ports={"Receive":"SavePort"},refs=["A:worker.py:1"])},
            types=["SavePort"],links={"Save":dict(fact,**{"from":"Api.Send","to":"Store.Receive"},
            request="Data",response="Receipt")},actions={"Submit":dict(fact,owner="Api",steps=["Check","Write"])},
            states={x:dict(fact,owner="Store",object="Entry") for x in ("New","Saved")},
            transitions={"Commit":dict(fact,owner="Store",object="Entry",event="WriteEvent",guard="Valid",
                                     **{"from":"New","to":"Saved"})},
            requirements={"Write":dict(fact,targets=["actions/Submit","links/Save"],verify="inspect",result="observed")},
            open=[])
        self.plan={"Write":dict(question="How?",must=["actions/Submit","links/Save"],anchors=[ref])}
        for name,data in zip(("inventory","evidence","questions"),(self.inv,self.g,self.plan)):
            (d/(name+".json")).write_text(json.dumps(data))
        model.run(d,bind=True)

    def test_alias(self):
        f=self.inv["A"]["files"]
        self.assertEqual(f["api.py"]["python"]["calls"][0]["candidates"],["A:worker.py:1"])
        self.assertIn([1,"A","api.py",2,"submit","call"],f["worker.py"]["incoming"])
        self.assertIn("ast_error",self.inv["B"]["files"]["misc.py"])

    def test_reversed_roots(self):
        for rid in ("A","B"):
            root=Path(self.inv[rid]["root"])
            (root/"worker.py").write_text("def run(): pass\n")
            (root/"api.py").write_text("import worker\nworker.run()\n")
        def inventory(order):
            args=[sys.executable,scan.__file__]
            for rid in order:
                args+=["--root",rid+"="+self.inv[rid]["root"]]
            path=self.d/(order+".json")
            subprocess.run(args+["--out",str(path)],check=True)
            return sources.read(path)
        result=inventory("BA")
        self.assertEqual(result,inventory("AB"))
        self.assertEqual(result,sources.refresh(result))
        for rid,other in (("A","B"),("B","A")):
            files=result[rid]["files"]
            call=files["api.py"]["python"]["calls"][0]
            self.assertEqual(call["localCandidates"],[rid+":worker.py:1"])
            self.assertEqual(call["crossCandidates"],[other+":worker.py:1"])
            self.assertEqual(call["candidates"],call["localCandidates"]+call["crossCandidates"])
            self.assertEqual([v[1] for v in files["worker.py"]["incoming"] if v[-1]=="call"],["A","B"])

    def test_stale_diff(self):
        sources.baseline(self.d)
        self.g["parts"]["Api"]["note"]="new"
        (self.d/"evidence.json").write_text(json.dumps(self.g))
        with self.assertRaisesRegex(ValueError,"stale"):
            sources.baseline(self.d)
        model.run(self.d)
        sources.baseline(self.d)
        (self.d/"model.sysml").write_text("bad")
        with self.assertRaisesRegex(ValueError,"stale"):
            sources.baseline(self.d)

    def test_categories(self):
        changed=deepcopy(self.g)
        changed["parts"]["Api"].update(layer="Application",note="new",refs=["A:api.py:2"])
        changed["links"]["Save"]["response"]="Changed"
        changed["actions"]["Submit"]["steps"].append("Verify")
        changed["transitions"]["Commit"]["guard"]="Changed"
        diff=sources.compare(self.g,changed,self.inv,self.inv)["categories"]
        for category,key in [("structure","parts/Api"),("interface","links/Save"),("behavior","actions/Submit"),
                             ("policy","transitions/Commit"),("wording","parts/Api"),("evidence","parts/Api")]:
            self.assertIn(key,diff[category])

    def test_anchor_is_evidence_even_in_mixed_delta(self):
        old=self.plan
        new=deepcopy(old)
        key="questions/Write"
        new["Write"]["anchors"]=["A:api.py:2"]
        def compare():
            return sources.compare(self.g,self.g,self.inv,self.inv,(old,new))
        d=compare()
        self.assertEqual(d["semantic"],{})
        self.assertEqual(d["categories"]["behavior"],{})
        self.assertEqual(d["evidenceRelocated"],[key])
        self.assertEqual(d["categories"]["evidence"][key]["anchors"],[["A:api.py:1-2"],["A:api.py:2"]])
        new["Write"]["must"].append("parts/Api")
        new["Write"]["requiredPaths"]={"failure":["Failed"]}
        d=compare()
        self.assertEqual(set(d["semantic"][key]["fields"]),{"must","requiredPaths"})
        self.assertEqual(set(d["categories"]["behavior"][key]),{"must"})
        self.assertEqual(set(d["categories"]["policy"][key]),{"requiredPaths"})
        self.assertIn("anchors",d["categories"]["evidence"][key])

    def test_reference_sets_and_execution_order(self):
        g,q=self.g,self.plan
        g["views"]={"Overview":["Store","Api"]}
        g["parts"]["Api"]["refs"].append("A:worker.py:1")
        g["paths"]={"Happy":{"via":["Start","Commit"]}}
        q["Write"].update(anchors=["A:worker.py:1","A:api.py:1-2"],requiredPaths={"success":["Happy","Repeat"]})
        h,r=deepcopy(g),deepcopy(q)
        for items in (h["views"]["Overview"],h["requirements"]["Write"]["targets"],
                      h["parts"]["Api"]["refs"],r["Write"]["anchors"],r["Write"]["must"],
                      r["Write"]["requiredPaths"]["success"]):
            items.reverse()
        def compare():
            return sources.compare(g,h,self.inv,self.inv,(q,r))
        self.assertEqual(compare(),sources.compare(g,g,self.inv,self.inv,(q,q)))
        h["paths"]["Happy"]["via"].reverse()
        h["actions"]["Submit"]["steps"].reverse()
        d=compare()
        self.assertEqual(set(d["semantic"]),{"paths/Happy","actions/Submit"})
        self.assertIn("via",d["categories"]["behavior"]["paths/Happy"])
        self.assertIn("steps",d["categories"]["behavior"]["actions/Submit"])

    def test_question_impact_by_file_must_and_path(self):
        g=self.g
        g["paths"]={"Happy":{"via":["Commit"]}}
        plans={"Pinned":{"anchors":["A:worker.py:1"]},
               "Owner":{"must":["parts/Store"]},
               "Journey":{"requiredPaths":{"success":["Happy"]}},
               "Unrelated":{"must":["parts/Api"],"anchors":["A:api.py:1"]}}
        new=deepcopy(self.inv)
        new["A"]["files"]["worker.py"]["sha256"]="e"*64
        d=sources.compare(g,g,self.inv,new,(plans,plans))
        self.assertEqual(d["semantic"],{})
        self.assertEqual(d["evidenceRelocated"],[])
        self.assertEqual(set(d["direct"]),{"parts/Store","questions/Pinned"})
        for key,field in [("questions/Pinned","anchors"),("parts/Store","refs")]:
            ev=d["categories"]["evidence"][key]
            self.assertTrue(ev["fileContentChanged"])
            self.assertEqual(ev["changedFiles"],{field:["A:worker.py"]})
        self.assertTrue({"questions/Owner","states/New","transitions/Commit","paths/Happy",
                         "questions/Journey"}<=set(d["dependent"]))
        self.assertNotIn("questions/Unrelated",d["dependent"])
        moved=deepcopy(g)
        moved["parts"]["Store"]["refs"]=["A:api.py:2"]
        d=sources.compare(g,moved,self.inv,new,(plans,plans))
        self.assertEqual(d["evidenceRelocated"],["parts/Store"])
        self.assertIn("parts/Store",d["direct"])
        self.assertEqual(d["semantic"],{})

    def test_path_coverage(self):
        g=deepcopy(self.g)
        g.update(schema=3,paths={})
        plan=deepcopy(self.plan)
        plan["Write"]["requiredPaths"]={}
        for k,outcome in zip(("Commit","Reject","Timeout"),("success","failure","exception")):
            t=deepcopy(g["transitions"]["Commit"])
            if k!="Commit":
                t.update(guard=k,to="New")
            g["transitions"][k]=t
            g["paths"][k]=dict(start="New",via=[k],end=t["to"],outcome=outcome,basis="direct",note=k,refs=t["refs"])
            g["requirements"]["Write"]["targets"].append("paths/"+k)
            plan["Write"]["requiredPaths"][outcome]=[k]
        g["parts"]["Store"]["parent"]="Api"
        g["actions"]["Receive"]=dict(g["actions"]["Submit"],owner="Store")
        g["flows"]={"Send":dict(guard="Valid",basis="direct",note="pass",refs=["A:api.py:1"],
                                  **{"from":"Submit","to":"Receive"})}
        text,expected,_=model.compile_graph(g,self.inv,plan)
        self.assertIn("iApi.iStore.aReceive",expected["assembly.routing.fSend"]["ends"])
        for path,bad in [(("paths","Commit","via"),["Commit","Reject"]),
                         (("paths","Timeout","outcome"),"success"),(("paths","Reject","end"),"Saved"),
                         (("flows","Send","to"),"Bad"),(("parts","Api","parent"),"Store")]:
            h=deepcopy(g)
            h[path[0]][path[1]][path[2]]=bad
            with self.assertRaises(ValueError):
                model.compile_graph(h,self.inv,plan)
        del plan["Write"]["requiredPaths"]["failure"]
        with self.assertRaises(ValueError):
            model.compile_graph(g,self.inv,plan)

    def test_tamper(self):
        for repo in self.inv.values():
            for f in repo["files"].values():
                f["sha256"]="0"*64
        (self.d/"inventory.json").write_text(json.dumps(self.inv))
        with self.assertRaises(ValueError):
            model.run(self.d,check=True)
        (self.d/"sources.lock.json").unlink()
        with self.assertRaises(ValueError):
            model.run(self.d,bind=True)

    def test_live(self):
        self.file.write_text("from worker import save as put\ndef submit(data): put(None)\n")
        with self.assertRaises(ValueError):
            model.run(self.d,check=True)
        diff=sources.compare(self.g,self.g,self.inv,sources.refresh(self.inv))
        self.assertIn("actions/Submit",diff["direct"])
        self.assertNotIn("parts/Store",diff["direct"])

    def test_semantics(self):
        for group,k,field,new in [("parts","Api","layer","Gateway"),("parts","Api","note","changed"),
            ("actions","Submit","note","revised"),("actions","Submit","steps",["Write","Check"]),
            ("links","Save","request","Payload"),("transitions","Commit","guard","Approved")]:
            g=deepcopy(self.g)
            g[group][k][field]=new
            text=model.compile_graph(g,self.inv,self.plan)[0]
            self.assertNotEqual(text,(self.d/"model.sysml").read_text(encoding="utf8"))
            self.assertIn(group+"/"+k,sources.compare(self.g,g,self.inv,self.inv)["semantic"])

    def test_invalid(self):
        for path,value in [(("parts","Api","ports","Send"),"Missing"),(("links","Save","to"),"Store.Bad"),
            (("states","New","refs"),["A:api.py:3"]),(("transitions","Commit","owner"),"Api"),
            (("requirements",),{}),(("requirements","Write","targets"),["actions/Submit"])]:
            g=deepcopy(self.g)
            obj=g
            for key in path[:-1]:
                obj=obj[key]
            obj[path[-1]]=value
            with self.assertRaises(ValueError):
                model.compile_graph(g,self.inv,self.plan)
        self.plan["Write"]["anchors"].append("A:worker.py:1")
        with self.assertRaises(ValueError):
            model.compile_graph(self.g,self.inv,self.plan)

    def test_report(self):
        for report,status in [("ERROR unresolved reference","error"),("warning: partial","warning"),
                               ("unknown","review"),("","clean")]:
            upload={"__typename":"UploadDocumentSuccessPayload","report":report}
            self.assertEqual(readback.classify(upload),status)
            if status=="error":
                with patch.object(syson,"request",side_effect=[
                    {"project":{"id":"fixture","currentEditingContext":{"id":"ctx"}}},upload,{"__typename":"SuccessPayload"}]) as call:
                    with self.assertRaises(ValueError):
                        syson.test(self.d)
                    self.assertEqual(call.call_count,3)
        self.assertTrue(readback.differences({"A":{"type":"T"}},{"A":{"type":"U"}}))

    def test_uncommitted(self):
        root=self.file.parent
        def git(*args):
            return subprocess.check_output(["git","-C",str(root),*args])
        git("init","-q")
        git("add","api.py")
        tree=git("write-tree").strip()
        oid=git("-c","user.name=Fixture","-c","user.email=test@example.invalid","commit-tree",tree.decode(),"-m","fixture").decode().strip()
        self.file.write_text("def changed(): pass\n")
        snap=scan.collect(root,oid,9999)
        self.assertEqual(list(snap["files"]),["api.py"])
        self.assertNotEqual(snap["files"]["api.py"]["sha256"],scan.collect(root,None,9999)["files"]["api.py"]["sha256"])

if __name__=="__main__":
    unittest.main(verbosity=2)
