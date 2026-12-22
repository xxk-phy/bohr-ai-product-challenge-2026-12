#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end regression tests for kg_tool.py (stdlib only, no network).

Run from anywhere:
    python scripts/selftest.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().with_name("kg_tool.py")


def run(*args, expect=0):
    cmd = [sys.executable, str(TOOL)] + [str(a) for a in args]
    p = subprocess.run(cmd, text=True, capture_output=True, encoding="utf-8", errors="replace")
    if expect is not None and p.returncode != expect:
        raise AssertionError("command failed (%d != %d): %s\nSTDOUT:\n%s\nSTDERR:\n%s" %
                             (p.returncode, expect, " ".join(cmd), p.stdout, p.stderr))
    return p


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def test_json_case(root):
    inp = Path(root) / "case_json"
    work = Path(root) / "work_json"
    out = Path(root) / "out_json"
    write_json(inp / "case.json", {
        "case_id": "selftest-002",
        "output_contract": {"required": ["case_id", "status", "graph", "queries", "evidence", "uncertainties", "report"]},
    })
    (inp / "task.md").write_text("# synthetic test only\nTwo independent papers.\n", encoding="utf-8")
    write_json(inp / "corpus-manifest.json", {"sources": [
        {"source_id": "S1", "file": "primary-material.json", "title": "Primary Paper", "doi": "10.1000/primary", "authors": ["A. One"]},
        {"source_id": "S2", "file": "secondary-material.json", "title": "Secondary Paper", "doi": "10.1000/secondary", "authors": ["B. Two"]},
    ]})
    write_json(inp / "primary-material.json", {
        "title": "Primary Paper", "doi": "10.1000/primary", "authors": ["A. One"],
        "paragraphs": [
            {"paragraph_id": "p-1", "section": "Methods",
             "text": "We applied GraphProbe (GP) to the TCGA-LUAD cohort and compared it with PathNet."},
            {"paragraph_id": "p-2", "section": "Results",
             "text": "GraphProbe outperformed PathNet on the TCGA-LUAD cohort (accuracy 0.91 vs 0.84)."},
            {"paragraph_id": "p-3", "section": "Methods",
             "text": "GraphProbe uses constrained optimization to rank candidate genes in the TCGA-LUAD cohort."},
            {"paragraph_id": "p-4", "section": "Background",
             "text": "The Cancer Genome Atlas (TCGA) provides public cohort data for this analysis."},
            {"paragraph_id": "p-5", "section": "Methods",
             "text": "GraphProbe is a graph-based ranking method for gene prioritization."},
        ],
    })
    write_json(inp / "secondary-material.json", {
        "title": "Secondary Paper", "doi": "10.1000/secondary", "authors": ["B. Two"],
        "paragraphs": [
            {"paragraph_id": "q-1", "section": "Methods",
             "text": "Gradient Projection (GP) was evaluated on the Recon3D model."},
            {"paragraph_id": "q-2", "section": "Results",
             "text": "Gradient Projection outperformed Flux Balance Analysis (FBA) on the Recon3D model."},
            {"paragraph_id": "q-3", "section": "Methods",
             "text": "Flux Balance Analysis is a linear constraint optimization method."},
        ],
    })
    run("index", "--input", inp, "--out", work)
    idx = json.loads((work / "paragraph_index.json").read_text(encoding="utf-8"))
    assert idx["stats"]["sources"] == 2, idx["stats"]
    assert idx["stats"]["paragraphs"] == 8, idx["stats"]
    assert len(idx["sources"]) == 2

    run("build", "--index", work / "paragraph_index.json", "--out", work / "graph_seed.json")
    graph = json.loads((work / "graph_seed.json").read_text(encoding="utf-8"))
    assert graph["nodes"] and graph["edges"], "seed extraction failed"
    assert any(c.get("type") == "same_acronym_different_expansion" for c in graph["conflicts"]), "GP conflict should be detected"

    run("validate", "--graph", work / "graph_seed.json", "--index", work / "paragraph_index.json",
        "--out", out / "validation.json")
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    assert val["pass"] is True, val

    # text query + depth
    run("query", "--graph", work / "graph_seed.json", "--text", "GraphProbe", "--depth", "1", "--out", work / "q_text.json")
    qtext = json.loads((work / "q_text.json").read_text(encoding="utf-8"))
    assert qtext["count"]["nodes"] >= 1 and qtext["count"]["edges"] >= 1, qtext["count"]

    # shortest path query
    run("query", "--graph", work / "graph_seed.json", "--path", "GraphProbe", "PathNet", "--out", work / "q_path.json")
    qpath = json.loads((work / "q_path.json").read_text(encoding="utf-8"))
    assert qpath["path_found"] is True and len(qpath["edges"]) >= 1, qpath

    run("result", "--case", inp / "case.json", "--graph", work / "graph_seed.json",
        "--validation", out / "validation.json", "--out", out)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["case_id"] == "selftest-002"
    assert result["status"] == "ok", result["status"]
    for key in ("graph", "queries", "evidence", "report"):
        assert key in result and result[key], key
    assert isinstance(result.get("uncertainties"), list), "uncertainties must be a list"
    assert (out / "report.md").exists() and (out / "evidence.jsonl").exists()

    # incremental update: add a third source, preserve old IDs, validate and export
    idx_ext = json.loads(json.dumps(idx))
    idx_ext["sources"].append({"source_id": "S3", "title": "Incremental Paper", "doi": "10.1000/incremental",
                               "authors": ["C. Three"], "license": "test", "file": "incremental.json"})
    idx_ext["paragraphs"].append({
        "source_id": "S3", "paragraph_id": "r-1", "section": "Results",
        "text": "Flux Balance Analysis was evaluated on the Recon3D model and uses the Recon3D model.",
        "extraction": "json", "record_id": "S3::r-1", "char_len": 86,
    })
    write_json(work / "paragraph_index_ext.json", idx_ext)
    old_node_ids = [n["id"] for n in graph["nodes"]]
    old_edge_ids = [e["id"] for e in graph["edges"]]
    run("update", "--graph", work / "graph_seed.json", "--index", work / "paragraph_index_ext.json",
        "--out", work / "graph_updated.json")
    updated = json.loads((work / "graph_updated.json").read_text(encoding="utf-8"))
    assert all(i in [n["id"] for n in updated["nodes"]] for i in old_node_ids), "old node IDs must be preserved"
    assert all(i in [e["id"] for e in updated["edges"]] for i in old_edge_ids), "old edge IDs must be preserved"
    assert updated.get("update_log") and updated["update_log"][0]["new_source_ids"] == ["S3"], updated.get("update_log")
    run("validate", "--graph", work / "graph_updated.json", "--index", work / "paragraph_index_ext.json",
        "--out", out / "validation_updated.json")
    val2 = json.loads((out / "validation_updated.json").read_text(encoding="utf-8"))
    assert val2["pass"] is True, val2
    run("export", "--graph", work / "graph_updated.json", "--out", work / "export")
    for fn in ("graph.mmd", "graph.dot", "nodes.tsv", "edges.tsv", "graph_summary.md"):
        fp = work / "export" / fn
        assert fp.exists() and fp.stat().st_size > 20, fn
    # exact multiword full name merge is opt-in; old ID must survive
    run("update", "--graph", work / "graph_seed.json", "--index", work / "paragraph_index_ext.json",
        "--out", work / "graph_merged.json", "--merge-exact")
    gmerged = json.loads((work / "graph_merged.json").read_text(encoding="utf-8"))
    recs = gmerged["update_log"][0]["merged_nodes"]
    assert recs and all(r["into"] in old_node_ids for r in recs), recs
    merged_target = next(n for n in gmerged["nodes"] if n["id"] == recs[0]["into"])
    assert "S3" in merged_target.get("source_ids", []), merged_target

    # tamper detection: an altered quote must fail validation
    bad = json.loads(json.dumps(graph))
    bad["nodes"][0]["evidence"][0]["quote"] = "This sentence is not in the source paragraph."
    write_json(work / "bad_graph.json", bad)
    p = run("validate", "--graph", work / "bad_graph.json", "--index", work / "paragraph_index.json", expect=1)
    assert "quote" in (p.stdout + p.stderr).lower()
    if graph.get("aliases"):
        bad2 = json.loads(json.dumps(graph))
        bad2["aliases"][0]["quote"] = "fabricated alias evidence"
        write_json(work / "bad_alias.json", bad2)
        p2 = run("validate", "--graph", work / "bad_alias.json", "--index", work / "paragraph_index.json", expect=1)
        assert "alias" in (p2.stdout + p2.stderr).lower() or "quote" in (p2.stdout + p2.stderr).lower()
    return {"nodes": len(graph["nodes"]), "edges": len(graph["edges"]),
            "aliases": len(graph["aliases"]), "conflicts": len(graph["conflicts"]),
            "validation_errors": val.get("error_count"), "validation_warnings": val.get("warning_count"),
            "warning_sample": (val.get("warnings") or [])[:3]}


def test_wrapper_and_merge(root):
    """JSON wrapper with embedded JATS XML + cross-source exact-name merge."""
    inp = Path(root) / "case_wrap"
    work = Path(root) / "work_wrap"
    out = Path(root) / "out_wrap"
    write_json(inp / "case.json", {"case_id": "selftest-wrap",
        "output_contract": {"fields": [
            {"name": "graph", "type": "object", "description": "knowledge graph"},
            {"name": "queries", "type": "array"},
        ]}})
    write_json(inp / "corpus-manifest.json", {"papers": [
        {"sourceId": "S1", "local_path": "primary-material.json", "title": "Wrapper One", "doi": "10.1000/wrap-one"},
        {"sourceId": "S2", "filename": "secondary-material.json", "title": "Wrapper Two", "doi": "10.1000/wrap-two"},
    ]})
    xml = """<article xmlns="http://jats.nlm.nih.gov/ns/1.3"><front><article-meta>
<title-group><article-title>Wrapper One</article-title></title-group>
<article-id pub-id-type="doi">10.1000/wrap-one</article-id></article-meta></front>
<body><sec><title>Methods</title>
<p id="wp-1">We applied GraphGlow (GG) to the TCGA-LUAD cohort for validation.</p>
<p id="wp-2">GraphGlow outperformed PathNet on the TCGA-LUAD cohort.</p>
</sec></body></article>"""
    write_json(inp / "primary-material.json", {"title": "Wrapper One", "doi": "10.1000/wrap-one", "xml": xml})
    write_json(inp / "secondary-material.json", {"title": "Wrapper Two", "doi": "10.1000/wrap-two", "paragraphs": [
        {"paragraph_id": "sp-1", "section": "Methods", "text": "GraphGlow was evaluated on the MET cohort."},
        {"paragraph_id": "sp-2", "section": "Results", "text": "GraphGlow outperformed PathNet on the MET cohort."},
    ]})
    run("index", "--input", inp, "--out", work)
    idx = json.loads((work / "paragraph_index.json").read_text(encoding="utf-8"))
    assert [p["paragraph_id"] for p in idx["paragraphs"] if p["source_id"] == "S1"] == ["wp-1", "wp-2"], idx["paragraphs"]
    assert len(idx["sources"]) == 2 and idx["sources"][0]["doi"] == "10.1000/wrap-one"
    run("build", "--index", work / "paragraph_index.json", "--out", work / "graph.json")
    graph = json.loads((work / "graph.json").read_text(encoding="utf-8"))
    glow = [n for n in graph["nodes"] if n["name"] == "GraphGlow"]
    assert len(glow) == 1 and set(glow[0]["source_ids"]) == {"S1", "S2"}, glow
    assert any(a.get("decision") == "merge" and a.get("canonical_id") == glow[0]["id"] for a in graph["aliases"])
    # autoquery rewrites queries from the current graph
    run("autoquery", "--graph", work / "graph.json", "--out", work / "queries.json")
    g2 = json.loads((work / "graph.json").read_text(encoding="utf-8"))
    assert len(g2["queries"]) >= 3 and (work / "queries.json").exists()
    run("validate", "--graph", work / "graph.json", "--index", work / "paragraph_index.json",
        "--out", out / "validation.json")
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    assert val["pass"] is True, val
    # result must auto-load validation.json and never invent type words as fields
    run("result", "--case", inp / "case.json", "--graph", work / "graph.json", "--out", out)
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert res["status"] in ("ok", "partial") and res["validation"].get("pass") is True, res.get("validation")
    assert "string" not in res and "object" not in res and "array" not in res, "contract parser leaked type words"
    assert res["graph"]["queries"] == res["queries"]
    return {"merged_node": glow[0]["name"], "source_ids": glow[0]["source_ids"], "nodes": len(graph["nodes"])}


def test_jats(root):
    inp = Path(root) / "case_jats"
    work = Path(root) / "work_jats"
    write_json(inp / "case.json", {"case_id": "selftest-jats"})
    write_json(inp / "corpus-manifest.json", {"sources": [
        {"source_id": "S1", "file": "paper.xml", "title": "", "doi": "", "authors": []},
    ]})
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<article xmlns="http://jats.nlm.nih.gov/ns/1.3" xmlns:xlink="http://www.w3.org/1999/xlink">
  <front>
    <journal-meta><journal-title>Test Journal</journal-title></journal-meta>
    <article-meta>
      <article-id pub-id-type="doi">10.1000/jats-test</article-id>
      <title-group><article-title>JATS Test Paper</article-title></title-group>
      <contrib-group><contrib contrib-type="author"><name><surname>Zhang</surname><given-names>San</given-names></name></contrib></contrib-group>
    </article-meta>
  </front>
  <body>
    <sec id="sec1"><title>Methods</title>
      <p id="p-1">We applied GraphProbe (GP) to the TCGA-LUAD cohort for validation.</p>
      <p id="p-2">GraphProbe outperformed PathNet on the TCGA-LUAD cohort.</p>
    </sec>
  </body>
</article>"""
    (inp / "paper.xml").write_text(xml, encoding="utf-8")
    run("index", "--input", inp, "--out", work)
    idx = json.loads((work / "paragraph_index.json").read_text(encoding="utf-8"))
    assert idx["stats"]["paragraphs"] == 2, idx["stats"]
    assert [p["paragraph_id"] for p in idx["paragraphs"]] == ["p-1", "p-2"]
    assert idx["paragraphs"][0]["section"] == "Methods", idx["paragraphs"][0]
    src = idx["sources"][0]
    assert src.get("doi") == "10.1000/jats-test", src
    assert src.get("title") == "JATS Test Paper", src
    assert src.get("authors") == ["San Zhang"], src
    return {"paragraphs": 2, "source_title": src.get("title")}


def main():
    with tempfile.TemporaryDirectory(prefix="kg_selftest_") as td:
        a = test_json_case(td)
        c = test_wrapper_and_merge(td)
        b = test_jats(td)
    print("SELFTEST OK:", json.dumps({"json_case": a, "wrapper_merge_case": c, "jats_case": b}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())