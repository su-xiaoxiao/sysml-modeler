"""Compare a SysON project's named overview to a separately authored graph.
Use unique labels only. Endpoints on a port map to the owning top-level node.
The semantic readback must still check the port identity, types and guards.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from zipfile import ZipFile


def check(project, expected, title):
    keys = expected["nodes"]
    labels = {v["label"]: k for k, v in keys.items()}
    if len(labels) != len(keys):
        raise ValueError("ambiguous node labels, use an identity-based review")
    def signature(e):
        return (e["kind"], e["label"], e["a"], e["b"])
    want = Counter(signature(e) for e in expected["edges"])
    if any(a not in keys or b not in keys for _, _, a, b in want):
        raise ValueError("unresolved expected endpoint")
    with ZipFile(project) as z:
        matches = [o for path in z.namelist() if "/representations/" in path
                   and path.endswith(".json") and (o := json.loads(z.read(path)))["label"] == title]
    if len(matches) != 1:
        raise ValueError("missing or ambiguous overview")
    graph = matches[0]["representation"]
    node_ids, seen, hidden, unknown = {}, [], [], []
    identity = {}
    def visible(o):
        return o.get("state") in ("Normal", None) and not set(o.get("modifiers", [])) & {"Hidden", "Faded"}
    for node in graph["nodes"]:
        label = node["targetObjectLabel"]
        key = labels.get(label)
        if key is None:
            unknown.append(label)
            continue
        seen.append(key)
        identity[key] = node["targetObjectId"]
        if not visible(node):
            hidden.append(key)
        node_ids[node["id"]] = key
        for port in node.get("borderNodes", []):
            node_ids[port["id"]] = key
            if not visible(port):
                hidden.append([key, port.get("targetObjectLabel")])
    got = Counter()
    ids = []
    for e in graph["edges"]:
        k = (e["targetObjectKind"].split("=")[-1], e["targetObjectLabel"],
             node_ids.get(e["sourceId"], "?"), node_ids.get(e["targetId"], "?"))
        got[k] += 1
        ids.append(e["targetObjectId"])
        if not visible(e):
            hidden.append(k)
    issues = dict(missingNodes=sorted(set(keys)-set(seen)), extraNodes=unknown,
                  duplicateNodes=[k for k, v in Counter(seen).items() if v > 1],
                  reusedIdentities=[k for k, v in Counter(ids + list(identity.values())).items() if v > 1],
                  hidden=hidden, missingEdges=list((want-got).elements()),
                  extraEdges=list((got-want).elements()))
    degrees = {}
    for kind in sorted({e[0] for e in want}):
        outs, ins = defaultdict(set), defaultdict(set)
        for t, _, a, b in want:
            if t == kind:
                outs[a].add(b)
                ins[b].add(a)
        degrees[kind] = {k: {"out": sorted(outs[k]), "in": sorted(ins[k])} for k in keys}
    return dict(ok=not any(issues.values()), title=title, nodeCount=len(seen),
                edgeCount=sum(got.values()), issues=issues, expectedNeighbors=degrees)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    cli.add_argument("expected", type=Path)
    cli.add_argument("--view", required=True)
    cli.add_argument("--out", type=Path, required=True)
    opt = cli.parse_args()
    result = check(opt.project, json.loads(opt.expected.read_text("utf-8-sig")), opt.view)
    with opt.out.open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(result["ok"], result["nodeCount"], result["edgeCount"])
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
