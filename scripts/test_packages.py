"""Package references must resolve to identities, even across same-named siblings."""
import unittest
from projection4 import render
from local4 import view_objects


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.g={'schema':4,'package':'Network','nodes':{
            'Domain':dict(kind='package'),
            'Domain.Left':dict(kind='package'),
            'Domain.Right':dict(kind='package'),
            'Domain.Left.Job':dict(kind='itemDef'),
            'Domain.Right.Job':dict(kind='itemDef'),
            'Domain.Left.stage':dict(kind='action'),
            'Domain.Left.stage.sent':dict(kind='item',direction='out',type='Domain.Left.Job'),
            'Domain.Right.stage':dict(kind='action'),
            'Domain.Right.stage.received':dict(kind='item',direction='in',type='Domain.Left.Job'),
            'Domain.transfer':dict(kind='flow',payload='Domain.Left.Job',
                       ends=['Domain.Left.stage.sent','Domain.Right.stage.received']),
            'Domain.Left.rule':dict(kind='requirement',doc='candidate'),
            'Domain.Right.checkIt':dict(kind='verify'),
            'Domain.Right.checkIt.resultGoal':dict(kind='objective',verifies='Domain.Left.rule'),
            'Domain.Right.范围':dict(kind='view',expose=['Domain.Left.stage','Domain.Right.stage']),
            'traceLink':dict(kind='dependency',ends=['Domain.Left.Job','Domain.Right.Job'])}}

    def test_cross_package_members(self):
        text,w=render(self.g)
        self.assertIn('of Domain::Left::Job from Left::stage.sent to Right::stage.received',text)
        self.assertIn("view '范围'",text)
        self.assertIn("verify Domain::Left::rule;",text)
        self.assertEqual(w['Domain.Right.stage.received']['type'],'Domain.Left.Job')
        self.assertEqual(w['Domain.Right']['class'],'Package')
        self.assertEqual(w['traceLink']['ends'],['Domain.Left.Job','Domain.Right.Job'])

    def test_wrong_definition(self):
        self.g['nodes']['Domain.Right.stage.received']['type']='Domain.Right.Job'
        with self.assertRaises(ValueError):render(self.g)

    def test_shadowed_package(self):
        self.g['nodes']['Domain.Right.Domain']=dict(kind='package')
        with self.assertRaisesRegex(ValueError,'shadowed'):render(self.g)

    def test_invalid_owner_or_name(self):
        for k in ['Domain.Left.stage.Bad','Domain.Missing.New','Domain.恶意;','Domain..Nested']:
            with self.subTest(k=k):
                g=dict(self.g,nodes={**self.g['nodes'],k:dict(kind='package')})
                with self.assertRaises(ValueError):render(g)

    def test_nested_view_binding(self):
        rows=[dict({'@type':kind,'@id':key},declaredName=name,owner={'@id':parent})
              for kind,key,name,parent in [
                  ('Package','n','Network',''),('Package','a','Left','n'),('Package','b','Right','n'),
                  ('ViewUsage','v1','Map','a'),('ViewUsage','v2','Map','b')]]
        self.assertEqual(view_objects(rows,'Network',['Left.Map','Right.Map']),
                         {'Left.Map':'v1','Right.Map':'v2'})
        with self.assertRaises(ValueError):view_objects(rows,'Network',['Map'])
