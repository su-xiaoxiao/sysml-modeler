"""Offline checks for the shared rule snapshot and both Skill consumers."""
import unittest
from model_rules import check, describe, projection
from projection4 import KINDS, MEMBERS, render
from model_review import review


class Rules(unittest.TestCase):
    def test_inheritance_and_ownership(self):
        self.assertIn('ActionDefinition', describe('StateDefinition')['bases'])
        self.assertTrue(check('DecisionNode', 'Package'))
        self.assertFalse(check('ForkNode', 'ForLoopActionUsage'))
        self.assertTrue(check('SubjectMembership', 'UseCaseUsage', {'SubjectMembership':1}))
        self.assertTrue(check('MergeNode', degree={'outgoing':2}))
        self.assertTrue(check('InterfaceUsage', pair=['PartUsage','PortUsage']))
        self.assertFalse(check('InterfaceUsage', pair=['PortUsage','PortUsage']))
        self.assertTrue(check('FeatureTyping', pair=['Package','PortDefinition']))
        with self.assertRaises(ValueError):
            describe('NotAClass')

    def test_one_subject(self):
        nodes={'dev':{'kind':'partDef'},'rule':{'kind':'requirement','doc':'needs a subject'},
               'rule.first':{'kind':'subject','type':'dev'},'rule.second':{'kind':'subject','type':'dev'}}
        self.assertEqual(len(projection(nodes,KINDS,MEMBERS)),1)
        with self.assertRaisesRegex(ValueError,'SubjectMembership'):
            render({'schema':4,'package':'Station','nodes':nodes})

    def test_unresolved_and_unnamed(self):
        rows=[{'@type':'Package','@id':'p','declaredName':'Plant'}]
        for key, kind, args in [('a','PartUsage',{}),('b','PortUsage',{}),('bad','DecisionNode',{}),
                                ('link','InterfaceUsage',{'relatedFeature':[{'@id':'a'},{'@id':'b'}]}),
                                ('r','RequirementUsage',{'subjectParameter':None}),
                                ('ext','Dependency',{'supplier':[{'@id':'unknown'}],'client':[]})]:
            rows.append({'@type':kind,'@id':key,'owner':{'@id':'p'},**args})
        report=review(rows,'Plant')
        self.assertTrue(report['interfaces'][0]['inspectEndpoints'])
        checks=report['ruleReview']
        self.assertEqual({m['id'] for m in checks['findings']},{'link','bad','ext'})
        self.assertEqual(checks['unresolved'],['unknown'])
        self.assertEqual(checks['unverifiedDerived'],{'RequirementUsage.subjectParameter':1})


if __name__ == '__main__':
    unittest.main()
