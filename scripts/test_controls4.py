import json, unittest
from pathlib import Path
from projection4 import render

class Controls(unittest.TestCase):
    def setUp(self):
        ref=(Path(__file__).resolve().parents[1]/'references'/'controls.md').read_text('utf8')
        self.n=json.loads(ref.split('```json')[1].split('```')[0])
        self.model={'schema':4,'package':'Example','nodes':self.n}
        self.r='Process.route.'
    def test_forward(self):
        r=self.r
        self.n[r+'resume']={'kind':'merge'}
        for key in ('allow','deny'):
            self.n[r+'after'+key]=dict(kind='succession',ends=[r+key,r+'resume'])
        _, expected=render(self.model)
        self.assertEqual(expected[r+'choice']['class'],'DecisionNode')
        self.assertEqual(expected[r+'resume']['class'],'MergeNode')
        self.assertEqual(expected[r+'checked']['class'],'SuccessionAsUsage')
        self.assertEqual(expected[r+'no']['expr'],['==','Process.valid',False])
        self.n[r+'another']=dict(kind='succession',ends=[r+'resume',r+'choice'])
        with self.assertRaisesRegex(ValueError,'split degree'):render(self.model)
    def test_overlap_gap_unreachable(self):
        r=self.r
        for expr in ['Process.valid',False,True]:
            self.n[r+'no']['expr']=expr
            with self.assertRaisesRegex(ValueError,'overlap or gap'):render(self.model)
        self.n[r+'yes']['expr']=True
        self.n[r+'no']['expr']=False
        with self.assertRaisesRegex(ValueError,'unreachable branch'):render(self.model)
    def test_parallel_obligations(self):
        r=self.r
        self.n[r+'choice']={'kind':'fork'}
        self.n[r+'sync']={'kind':'join'}
        for a,b in [('yes','allow'),('no','deny')]:
            self.n[r+a]=dict(kind='succession',ends=[r+'choice',r+b])
            self.n[r+'end'+a]=dict(kind='succession',ends=[r+b,r+'sync'])
        _,expected=render(self.model)
        self.assertEqual(expected[r+'choice']['class'],'ForkNode')
        self.assertEqual(expected[r+'sync']['class'],'JoinNode')
        for key,i in [('no',1),('endno',0)]:
            self.n[r+key]['ends'][i]=r+'allow'
            with self.assertRaisesRegex(ValueError,'duplicate'):render(self.model)
            self.n[r+key]['ends'][i]=r+'deny'
        self.n[r+'endno'].update(kind='guard',expr=False)
        with self.assertRaisesRegex(ValueError,'conditional obligation'):render(self.model)
    def test_ordinary_branches_unchanged(self):
        self.n[self.r+'choice']={'kind':'action'}
        self.assertEqual(render(self.model)[1][self.r+'choice']['class'],'ActionUsage')
    def test_wrong_owner(self):
        self.n['Process.other']=dict(kind='action')
        self.n['Process.other.extra']=dict(kind='succession',ends=[self.r+'choice',self.r+'deny'])
        with self.assertRaisesRegex(ValueError,'outside behavior'):render(self.model)
    def test_route_evidence(self):
        from semantic4 import coverage
        r=self.r
        self.n[r+'resume']={'kind':'merge'}
        for key in ('allow','deny'):
            self.n[r+'after'+key]=dict(kind='succession',ends=[r+key,r+'resume'])
        render(self.model)
        self.n['trace']=dict(kind='metadata',about=r+'choice',key='Rule')
        paths={k:[r+'inspect',r+'choice',r+k,r+'resume'] for k in ('allow','deny')}
        trials={r+'yes':{'good':True,'bad':False},r+'no':{'good':False,'bad':True}}
        g=dict(nodes=self.n,paths=paths,questions={'Q':dict(must=['Rule'],paths=list(paths))},
               claims={'Rule':dict(status='design',text='route selection',targets=[r+'choice'],refs=['ref'],cases=[])},
               losses=[],open=[],bindings={'Process.valid':['field','ok']},trials=trials,
               routes={'good':'allow','bad':'deny'})
        policy=dict(status={'Rule':'design'},trials=trials,losses={},gates={})
        oracle={'Rule':{'@policy':policy,'@routes':{'good':paths['allow'],'bad':paths['deny']}}}
        facts={'ref':dict(commit='fixture',sha256='fixture',linesSha256='fixture')}
        records={'good':{'ok':True},'bad':{'ok':False}}
        report=coverage(g,records,oracle,facts)
        self.assertEqual(report['routes']['bad']['steps'],paths['deny'])
        self.n[r+'yes']['ends'][1]=r+'deny'
        with self.assertRaisesRegex(ValueError,'wrong route'):coverage(g,records,oracle,facts)
