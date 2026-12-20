"""platform_io.py — 平台运行协议（Harbor）通用层。

平台约定：
  输入：/input/case.json（+ /input/task.md 与 /input 下的材料文件，或 /input/materials/）
  输出：/app/output/result.json —— 必须含 case_id 与 case.json 原 output_contract 声明的字段，
        并带 status / evidence（来源与定位）/ uncertainties（不确定项）/ changes（变更记录）。

本模块负责：读 case.json → 找 case_id、output_contract、材料路径；按 contract 填字段；写 result.json。
"""
import json
import os

TEXT_EXTS = (".md", ".txt", ".csv", ".tsv", ".json", ".tex", ".py", ".html", ".svg")
BIN_EXTS = (".pdf", ".docx")
EXCLUDE_NAMES = {"case.json", "task.json", "task.md", "task-instruction.txt", "output-contract.md",
                 "output_requirements.md", "output-requirements.md", "resources.yaml", "resources.yml",
                 "readme.md", "submission.md", "skill.md", "package.json"}


def load_case(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def find_case_id(case, fallback="case"):
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "caseID", "id", "case", "name"):
            v = case.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                return str(v)
        for v in case.values():
            if isinstance(v, dict):
                r = find_case_id(v, "")
                if r:
                    return r
    return fallback


def find_contract(case):
    if isinstance(case, dict):
        c = case.get("output_contract")
        if isinstance(c, (dict, list)) and c:
            return c
        for v in case.values():
            if isinstance(v, dict):
                r = find_contract(v)
                if r:
                    return r
    return None


PATHKEYS = ("path", "file", "filepath", "filename", "file_path", "source_path", "local_path", "location", "uri")


def iter_paths(node, base, depth=0):
    if depth > 7:
        return
    if isinstance(node, str):
        low = node.lower()
        if len(node) < 400 and low.endswith(TEXT_EXTS + BIN_EXTS):
            p = node if os.path.isabs(node) else os.path.join(base, node)
            yield p
    elif isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, str) and k.lower() in PATHKEYS:
                p = v if os.path.isabs(v) else os.path.join(base, v)
                yield p
            else:
                yield from iter_paths(v, base, depth + 1)
    elif isinstance(node, (list, tuple)):
        for v in node:
            yield from iter_paths(v, base, depth + 1)


def is_excluded(path):
    return os.path.basename(path).lower() in EXCLUDE_NAMES


def scan_dir(root, exts):
    out = []
    if not root or not os.path.isdir(root):
        return out
    for r, d, fs in os.walk(root):
        d[:] = [x for x in d if x.lower() not in ("skills", "__pycache__", ".git", ".venv", "submission")]
        for f in fs:
            fp = os.path.join(r, f)
            if f.lower().endswith(tuple(exts)) and not is_excluded(fp):
                out.append(fp)
    return sorted(out)


def case_paths(case, case_file, exts=None):
    if case is None:
        return []
    base = os.path.dirname(os.path.abspath(case_file)) if case_file else "/input"
    exts = tuple(exts or (TEXT_EXTS + BIN_EXTS))
    out = []
    for p in iter_paths(case, base):
        if os.path.isfile(p) and p.lower().endswith(exts) and p not in out and not is_excluded(p):
            out.append(p)
    return out


def guess_field(result, key, spec=None):
    low = str(key).lower()
    if low in ("case_id", "caseid", "case"):
        return result.get("case_id")
    if low in ("result", "result_text", "resulttext"):
        return {"text": result.get("text"), "summary": result.get("summary") or result.get("stats")}
    for k in ("text", "evidence", "status", "uncertainties", "changes", "decisions", "rows",
              "stats", "validation", "report", "structure", "tables"):
        if low == k:
            return result.get(k)
    if any(w in low for w in ("manuscript", "revised", "draft", "answer", "response", "final",
                              "正文", "修订稿", "revised_text")):
        return result.get("text")
    if any(w in low for w in ("text", "content", "body")):
        return result.get("text")
    if any(w in low for w in ("change", "edit", "modif", "diff", "改动", "changelog", "log")):
        return result.get("changes")
    if any(w in low for w in ("evidence", "source", "cite", "locator", "provenance", "quote", "定位", "依据")):
        return result.get("evidence")
    if any(w in low for w in ("uncertain", "pending", "limit", "unknown", "unresolved", "boundary", "边界")):
        return result.get("uncertainties")
    if any(w in low for w in ("status", "state")):
        return result.get("status")
    if any(w in low for w in ("decision", "judg", "verdict", "label", "classif", "anchor", "candidate")):
        return result.get("decisions")
    if any(w in low for w in ("row", "table", "clean", "record", "data", "dataset")):
        return result.get("rows")
    if any(w in low for w in ("struct", "block", "section", "parse", "outline", "layout")):
        return result.get("structure")
    if any(w in low for w in ("summary", "stat", "count", "metric", "overview")):
        return result.get("stats")
    if any(w in low for w in ("valid", "check", "self", "verify")):
        return result.get("validation")
    if any(w in low for w in ("report", "markdown", "narrative")):
        return result.get("report")
    s = str(spec).lower() if spec is not None else ""
    if s in ("list", "array", "[]", "array[object]"):
        return result.get("evidence") or []
    if s in ("dict", "object", "map", "{}"):
        return result.get("stats") or {}
    if s in ("int", "integer", "number", "float"):
        return 0
    if s in ("bool", "boolean"):
        return False
    return result.get("text") or result.get("stats")


def finalize(result, case, out_dir, write=True):
    """并入 case_id 与 output_contract 字段，写 result.json。"""
    out = dict(result)
    out.setdefault("case_id", find_case_id(case))
    contract = find_contract(case)
    if isinstance(contract, dict):
        for k, spec in contract.items():
            if k not in out or out.get(k) in (None, "", [], {}):
                out[k] = guess_field(out, k, spec)
    elif isinstance(contract, list):
        for item in contract:
            k = item if isinstance(item, str) else (item.get("name") or item.get("field") or item.get("key"))
            if k and (k not in out or out.get(k) in (None, "", [], {})):
                out[k] = guess_field(out, k, item if isinstance(item, dict) else None)
    if write:
        with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    return out