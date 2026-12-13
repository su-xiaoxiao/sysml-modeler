"""Synthetic SysON REST shapes, with no network or project dependencies."""
import unittest

from model_review import review


def ref(key):
    return {'@id': key}


def obj(key, kind, owner=None, name=None, **values):
    if owner:
        values['owner'] = ref(owner)
    return {'@id': key, '@type': kind, 'declaredName': name, **values}


class ModelReview(unittest.TestCase):
    def setUp(self):
        self.base = [obj('p', 'Package', name='Plant'),
                     obj('west', 'Package', 'p', 'West'),
                     obj('east', 'Package', 'p', 'East')]

    def test_identity_and_ownership(self):
        rows = self.base + [obj('a', 'PartUsage', 'west', 'station'),
                            obj('b', 'PartUsage', 'east', 'station'),
                            obj('d', 'Dependency', 'p', 'uses', client=[ref('a')], supplier=[ref('b')])]
        result = review(rows, 'Plant')
        self.assertEqual(len(result['packages']), 3)
        self.assertEqual(result['crossPackageDependencyPairs'][0]['clientPackage'], 'west')
        self.assertEqual(review(rows, root_id='east')['crossPackageDependencyPairs'], [])
        with self.assertRaises(ValueError):
            review(rows + [obj('other', 'Package', name='Plant')], 'Plant')
        with self.assertRaises(ValueError):
            review(rows + [self.base[1]], 'Plant')
        with self.assertRaises(ValueError):
            review([obj('loop', 'Package', 'loop', 'Loop')], 'Loop')

    def test_check_role_paths_not_just_terminal_port(self):
        rows = self.base + [obj('type', 'PartDefinition', 'p', 'Station'),
                            obj('port', 'PortUsage', 'type', 'signal'),
                            obj('a', 'PartUsage', 'west', 'station'),
                            obj('b', 'PartUsage', 'east', 'station'),
                            obj('left', 'Feature', 'wire', chainingFeature=[ref('a'), ref('port')]),
                            obj('right', 'Feature', 'wire', chainingFeature=[ref('b'), ref('port')]),
                            obj('wire', 'InterfaceUsage', 'p', 'wire', relatedFeature=[ref('left'), ref('right')])]
        link = review(rows, 'Plant')['interfaces'][0]
        self.assertFalse(link['inspectEndpoints'])
        self.assertEqual([e['rolePath'][0]['id'] for e in link['ends']], ['a', 'b'])
        for path in (['unknown', 'port'], ['a', 'b']):
            rows[-2]['chainingFeature'] = list(map(ref, path))
            self.assertTrue(review(rows, 'Plant')['interfaces'][0]['inspectEndpoints'])

    def test_goals_and_duplicate_links_do_not_inflate_coverage(self):
        rows = self.base + [obj('req', 'RequirementUsage', 'west', 'Limit'),
                            obj('other', 'RequirementUsage', 'east', 'Limit'),
                            obj('test', 'VerificationCaseUsage', 'p', 'Check', objectiveRequirement=ref('goal')),
                            obj('goal', 'RequirementUsage', 'test', 'objective'),
                            obj('use', 'RequirementUsage', 'goal', ownedReferenceSubsetting=ref('sub')),
                            obj('sub', 'ReferenceSubsetting', referencedFeature=ref('req'))]
        for key in ('link1', 'link2'):
            rows.append(obj(key, 'RequirementVerificationMembership', owningRelatedElement=ref('goal'),
                            ownedRelatedElement=[ref('use')]))
        v = review(rows, 'Plant')['verification']
        self.assertEqual(v['namedRequirementsExcludingObjectives'], 2)
        self.assertEqual(len(v['distinctCaseRequirementPairs']), 1)
        self.assertEqual(v['requirementsWithoutLocalVerify'][0]['id'], 'other')
        rows[-3]['referencedFeature'] = ref('absent')
        v = review(rows, 'Plant')['verification']
        self.assertEqual(v['requirementsWithLocalVerify'], 0)
        self.assertEqual(v['unresolvedMembershipIds'], ['link1', 'link2'])

    def test_dependencies_do_not_count_as_allocations(self):
        rows = self.base + [obj('a', 'ActionUsage', 'p', 'Check'),
                            obj('b', 'PartUsage', 'p', 'Station'),
                            obj('r', 'Dependency', 'p', 'rel', source=[ref('a')], target=[ref('b')])]
        self.assertEqual(review(rows, 'Plant')['allocation']['withDirectPartAllocation'], 0)
        rows[-1]['@type'] = 'AllocationUsage'
        self.assertEqual(review(rows, 'Plant')['allocation']['withDirectPartAllocation'], 1)


if __name__ == '__main__':
    unittest.main()
