"""Standalone offline v4 contract example. Only writes to a new temporary directory."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest,sys,subprocess
from sources import dump
from semantic4 import baseline
from predicates4 import evaluate

def fixture():
    g=dict(schema=4,package='Intake',nodes={
        'Station':dict(kind='partDef'),
        'Trace':dict(kind='metadataDef'),
        'Trace.key':dict(kind='attr',type='String'),
        'desk':dict(kind='part',type='Station'),
        'desk.receive':dict(kind='action'),
        'desk.accepted':dict(kind='action'),
        'desk.valid':dict(kind='attr',type='Boolean'),
        'desk.routing':dict(kind='action'),
        'desk.routing.passCheck':dict(kind='guard',ends=['desk.receive','desk.accepted'],expr=['==','desk.valid',True]),
        'traceIntake':dict(kind='metadata',type='Trace',key='Intake',about='desk.receive')},
        claims={'Intake':dict(status='fact',text='Valid input returns success',refs=['Local:service.py:1-3'],
            targets=['desk.receive'],cases=['ok','bad'])},
        questions={'WhenAccepted':dict(must=['Intake'],paths=['normal'])},
        paths={'normal':['desk.receive','desk.accepted']},routes={'ok':'normal'},
        bindings={'desk.valid':['isTrue',['field','valid']]},
        trials={'desk.routing.passCheck':{'ok':True,'bad':False}},open=['Operator identity unknown'],losses=[])
    oracle={'Intake':{'desk.receive':{'class':'ActionUsage'},
        'desk.routing.passCheck':{'ends':['desk.receive','desk.accepted']},
        '@policy':dict(status={'Intake':'fact'},gates={},losses={},trials={'desk.routing.passCheck':{'ok':True,'bad':False}}),
        '@routes':{'ok':['desk.receive','desk.accepted']},
        '@receipts':{'bad':{'rejected':['==',['field','valid'],False]}}}}
    return g,oracle,{'ok':{'valid':True},'bad':{'valid':False}}

class Offline(unittest.TestCase):
    def test_nearer_member_blocks_payload_and_slots(self):
        from projection4 import render
        g,_,_=fixture()
        n=g['nodes']
        n['Message']=dict(kind='itemDef')
        n['Envelope']=dict(kind='itemDef')
        for flow,typ in [('forwardData','Message'),('Message','Envelope')]:
            ends=['desk.receive.send'+flow,'desk.accepted.get'+flow]
            n['desk.'+flow]=dict(kind='flow',payload=typ,ends=ends)
            for end,direction in zip(ends,('out','in')):
                n[end]=dict(kind='item',type=typ,direction=direction)
        with self.assertRaises(ValueError) as error:render(g)
        for path in ['desk.forwardData.payload','desk.receive.sendforwardData.type','desk.accepted.getforwardData.type']:
            self.assertIn(path+' references Message, shadowed by desk.Message (flow)',str(error.exception))
        n['desk.returnData']=n.pop('desk.Message')
        # The same spelling under an unrelated owner does not shadow these slots.
        n['Station.other']=dict(kind='state')
        n['Station.other.Message']=dict(kind='attr',type='String')
        self.assertIn('flow forwardData of Message',render(g)[0])

    def test_type_scopes(self):
        from projection4 import check_type_scopes
        for kind in ('part','port','item','end','interface','actor','subject','metadata','transition','attr'):
            field='event' if kind=='transition' else 'type'
            symbol='Boolean' if kind=='attr' else 'Token'
            value='~Token' if kind in ('end','port') else symbol
            items={'app.'+symbol:dict(kind='action'),'app.inner.ref':{'kind':kind,field:value}}
            with self.subTest(kind=kind),self.assertRaisesRegex(ValueError,'app.inner.ref.'+field):
                check_type_scopes(items)
        inherited={'app':dict(kind='part',type='Controller'),'Controller.Token':dict(kind='port',type='PortType'),
                   'app.ref':dict(kind='item',type='Token')}
        with self.assertRaisesRegex(ValueError,'Controller.Token'):check_type_scopes(inherited)
        with self.assertRaisesRegex(ValueError,'Boolean'):
            check_type_scopes({'Boolean':dict(kind='partDef'),'ok':dict(kind='attr',type='Boolean')})

    def test_guard_uses_route_scope(self):
        from projection4 import render
        g,_,_=fixture()
        n=g['nodes']
        # Forward references to other successions must not replace outer actions.
        for symbol in ('receive','accepted','valid'):
            n['desk.routing.'+symbol]=dict(kind='guard',ends=['desk.receive','desk.accepted'],expr=True)
        with self.assertRaises(ValueError) as caught:render(g)
        for field,symbol in [('ends[0]','receive'),('ends[1]','accepted'),('expr[1]','valid')]:
            self.assertIn(f'desk.routing.passCheck.{field}: {symbol} expected desk.{symbol}, resolves to desk.routing.{symbol}',str(caught.exception))
            n['desk.routing.between'+symbol]=n.pop('desk.routing.'+symbol)
        # Unrelated siblings remain valid.
        n['desk.other']=dict(kind='action')
        n['desk.other.receive']=dict(kind='action')
        self.assertIn('first receive if (valid == true) then accepted',render(g)[0])

    def test_member_and_qualified_references(self):
        from projection4 import check_reference_scopes
        from copy import deepcopy
        nodes={'app':dict(kind='part',type='Desk'),'Desk':dict(kind='partDef'),
            'app.a':dict(kind='action'),'app.a.outbox':dict(kind='item',type='Data'),
            'app.b':dict(kind='action'),'app.b.inbox':dict(kind='item',type='Data'),
            'app.transfer':dict(kind='flow',ends=['app.a.outbox','app.b.inbox']),
            'app.assign':dict(kind='allocation',ends=['app.a','app.left']),
            'app.left':dict(kind='part',type='A'),'app.right':dict(kind='part',type='B'),
            'A.send':dict(kind='port',type='Port'),'B.recv':dict(kind='port',type='~Port'),
            'app.link':dict(kind='connection',ends=['app.left.send','app.right.recv']),
            'app.api':dict(kind='interface',type='Api',ends=['app.left.send','app.right.recv']),
            'app.ok':dict(kind='attr',type='Boolean'),
            'app.life':dict(kind='state',initial='app.life.waiting'),
            'app.life.waiting':dict(kind='state'),'app.life.done':dict(kind='state'),
            'app.life.go':dict(kind='transition',ends=['app.life.waiting','app.life.done'],expr='app.ok'),
            'Tag.key':dict(kind='attr',type='String'),
            'mark':dict(kind='metadata',type='Tag',about='app.a'),
            'diagram':dict(kind='view',expose=['app.life.done']),
            'policy':dict(kind='candidate'),'policy.valid':dict(kind='attr',type='Boolean'),
            'policy.safe':dict(kind='require',expr='policy.valid'),
            'test':dict(kind='verify'),'test.goal':dict(kind='objective',verifies='policy')}
        check_reference_scopes(nodes)
        for change,field in [('app.transfer.a','app.transfer.ends[0]'),('app.assign.left','app.assign.ends[1]'),
            ('app.left.send','app.link.ends[0]'),('Api.left','app.api.ends[0]'),
            ('app.life.go.done','app.life.go.ends[1]'),('app.life.ok','app.life.go.expr'),
            ('mark.app','mark.about'),('mark.key','mark.key'),('diagram.app','diagram.expose[0]'),
            ('test.policy','test.goal.verifies'),('policy.safe.valid','policy.safe.expr')]:
            with self.subTest(change=change):
                x=deepcopy(nodes)
                x[change]=dict(kind='action')
                with self.assertRaises(ValueError) as exc:check_reference_scopes(x)
                self.assertIn(field,str(exc.exception))
                self.assertIn(change,str(exc.exception))
        # Same port definition, different instance. Checking only the leaf would miss this.
        other=deepcopy(nodes)
        other['app.link.left']=dict(kind='part',type='A')
        with self.assertRaisesRegex(ValueError,'app.link.left'):check_reference_scopes(other)
        bad=deepcopy(nodes)
        bad['app.other.waiting']=dict(kind='state')
        bad['app.life']['initial']='app.other.waiting'
        with self.assertRaisesRegex(ValueError,'app.life.initial'):check_reference_scopes(bad)
        bad=deepcopy(nodes)
        bad['outbox']=bad.pop('app.a.outbox')
        with self.assertRaisesRegex(ValueError,'unresolved outbox'):check_reference_scopes(bad)

    def test_predicates(self):
        self.assertFalse(evaluate(['isTrue',['field','x']],{'x':1}))
        self.assertTrue(evaluate(['notNull',['field','x']],{'x':[]}))
        self.assertFalse(evaluate(['present',['field','x']],{}))
        self.assertTrue(evaluate(['present',['field','x']],{'x':None}))
        self.assertFalse(evaluate(['subset',['field','x'],['field','y']],{'x':[1],'y':[True]}))
        self.assertFalse(evaluate(['and',False,['invalid']],{}))
    def test_baseline(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'src'
            root.mkdir()
            path=root/'service.py'
            path.write_text('def run(valid):\n    if valid:\n        return True\n')
            d=Path(tmp)/'output'
            subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('scan.py')),'--root','Local='+str(root),
                '--out',str(d/'inventory.json')],check=True)
            g,o,r=fixture()
            for n,value in [('semantic',g),('oracle',o),('runtime',r)]:
                (d/(n+'.json')).write_text(dump(value),encoding='utf8')
            baseline(d,True)
            baseline(d,source=True)
            path.write_text('def run(valid):\n    if valid:\n        return None\n')
            with self.assertRaisesRegex(ValueError,'source inventory'):baseline(d,source=True)
            baseline(d)
            r['ok']['valid']=False
            (d/'runtime.json').write_text(dump(r),encoding='utf8')
            with self.assertRaises(ValueError):baseline(d)
            (d/'runtime.json').write_text(dump(fixture()[2]),encoding='utf8')
            (d/'model.sysml').write_text('package Invalid {}')
            with self.assertRaisesRegex(ValueError,'stale'):baseline(d)

if __name__=='__main__':unittest.main()
