"""Offline tests for relation preservation across layout changes."""
import io
import json
import unittest
from zipfile import ZipFile

from diagram_audit import check


class DiagramAuditTests(unittest.TestCase):
    def setUp(self):
        self.expected = {
            "nodes": {k: {"label": k} for k in "ABCDE"},
            "edges": [dict(kind="Dependency", label=name, a=a, b=b)
                      for name, a, b in [("one", "A", "B"), ("two", "A", "C"),
                                         ("three", "D", "C"), ("four", "A", "B")]],
        }
        self.nodes = [dict(id=k, targetObjectLabel=k, targetObjectId="id"+k) for k in "ABCDE"]
        self.nodes[0]["borderNodes"] = [dict(id="port")]
        self.edges = [dict(sourceId="port" if e["a"] == "A" else e["a"], targetId=e["b"],
                           targetObjectKind="type=Dependency", targetObjectLabel=e["label"],
                           targetObjectId=e["label"]) for e in self.expected["edges"]]

    def audit(self):
        data = io.BytesIO()
        view = dict(label="Overview", representation=dict(nodes=self.nodes, edges=self.edges))
        with ZipFile(data, "w") as z:
            z.writestr("project/representations/view.json", json.dumps(view))
        return check(data, self.expected, "Overview")

    def test_shared_parallel_and_unlinked(self):
        result = self.audit()
        self.assertTrue(result["ok"])
        self.assertEqual(result["edgeCount"], 4)
        neighbors = result["expectedNeighbors"]["Dependency"]
        self.assertEqual(neighbors["A"]["out"], ["B", "C"])
        self.assertEqual(neighbors["C"]["in"], ["A", "D"])
        self.assertEqual(neighbors["E"], {"in": [], "out": []})

    def test_wrong_direction_and_removed_relation(self):
        self.edges[0].update(sourceId="B", targetId="port")
        self.edges.pop()
        issues = self.audit()["issues"]
        self.assertEqual(len(issues["missingEdges"]), 2)
        self.assertEqual(len(issues["extraEdges"]), 1)

    def test_hidden_port_node_and_relation(self):
        self.nodes[0]["borderNodes"][0]["state"] = "Hidden"
        self.nodes[1]["modifiers"] = ["Faded"]
        self.edges[0]["modifiers"] = ["Hidden"]
        self.assertEqual(len(self.audit()["issues"]["hidden"]), 3)

    def test_reused_id(self):
        self.edges[0]["targetObjectId"] = self.edges[1]["targetObjectId"]
        self.assertEqual(self.audit()["issues"]["reusedIdentities"], ["two"])

    def test_ambiguous_label(self):
        self.expected["nodes"]["B"]["label"] = "A"
        with self.assertRaises(ValueError):
            self.audit()
