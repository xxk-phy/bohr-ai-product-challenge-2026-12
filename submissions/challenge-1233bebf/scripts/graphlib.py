# -*- coding: utf-8 -*-
"""Parsing, layout, routing, rendering and auditing for G02 relation diagrams."""
from __future__ import annotations

import glob
import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")

NODE_FILLS = [
    ((232, 241, 251), (47, 111, 176)),   # blue
    ((232, 246, 236), (47, 143, 78)),    # green
    ((255, 243, 224), (199, 119, 26)),   # orange
    ((242, 235, 250), (122, 75, 179)),   # purple
    ((254, 232, 232), (190, 58, 58)),    # red
    ((226, 246, 246), (26, 132, 138)),   # teal
    ((245, 240, 220), (145, 118, 20)),   # olive/gold
    ((241, 243, 247), (86, 98, 115)),    # slate
]

NAMED_COLORS = {
    "white": (255, 255, 255), "black": (0, 0, 0), "red": (200, 50, 50), "green": (45, 140, 70),
    "blue": (40, 100, 190), "orange": (220, 130, 30), "purple": (125, 75, 175), "gray": (110, 110, 110),
    "grey": (110, 110, 110), "yellow": (230, 190, 40), "teal": (25, 135, 140), "brown": (130, 85, 50),
    "粉": (235, 130, 175), "红": (200, 50, 50), "绿色": (45, 140, 70), "绿": (45, 140, 70),
    "蓝色": (40, 100, 190), "蓝": (40, 100, 190), "橙色": (220, 130, 30), "紫": (125, 75, 175),
}


def clean_text(v: Any) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    # Common LaTeX arrows / formatting cleanup
    repl = {
        r"\rightarrow": "→", r"\to": "→", r"\longrightarrow": "→", r"\leftarrow": "←",
        r"\leftrightarrow": "↔", r"\Rightarrow": "⇒", r"\uparrow": "↑", r"\downarrow": "↓",
        r"\longrightarrow": "→", r"\longrightarrow": "→",
    }
    for k, val in repl.items():
        s = s.replace(k, val)
    s = s.replace("$", "").replace("\\,", " ").replace("\\ ", " ")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def parse_color(v: Any) -> Optional[Tuple[int, int, int]]:
    if v is None:
        return None
    if isinstance(v, (list, tuple)) and len(v) >= 3:
        try:
            vals = [float(x) for x in v[:3]]
            if max(vals) <= 1.0:
                return tuple(int(round(max(0, min(1, x)) * 255)) for x in vals)  # type: ignore
            return tuple(int(max(0, min(255, round(x)))) for x in vals)  # type: ignore
        except Exception:
            return None
    s = str(v).strip().lower()
    m = re.search(r"#[0-9a-f]{6}", s)
    if m:
        h = m.group(0)[1:]
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore
    m = re.search(r"#[0-9a-f]{3}\b", s)
    if m:
        h = m.group(0)[1:]
        return tuple(int(c * 2, 16) for c in h)  # type: ignore
    m = re.search(r"rgba?\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", s)
    if m:
        return tuple(int(max(0, min(255, int(x)))) for x in m.groups())  # type: ignore
    for k, v2 in NAMED_COLORS.items():
        if len(k) >= 2 and k in s:
            return v2
    return None


def darken(c: Tuple[int, int, int], factor: float = 0.72) -> Tuple[int, int, int]:
    return tuple(int(max(0, min(255, round(x * factor)))) for x in c)  # type: ignore


def lighten(c: Tuple[int, int, int], mix: float = 0.82) -> Tuple[int, int, int]:
    return tuple(int(max(0, min(255, round(x * (1 - mix) + 255 * mix)))) for x in c)  # type: ignore


def find_font_path(bold: bool = False) -> Optional[str]:
    roots = ["/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts", "/System/Library/Fonts",
             r"C:\Windows\Fonts", os.path.join(os.path.expanduser("~"), ".fonts")]
    try:
        import matplotlib
        roots.append(os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf"))
    except Exception:
        pass
    cjk_names = ["NotoSansCJKsc", "NotoSansSC", "NotoSansCJK", "SourceHanSansSC", "SourceHanSansCN",
                 "wqy-zenhei", "wqy-microhei", "msyh", "simhei", "simsun", "DroidSansFallback"]
    latin_bold = ["DejaVuSans-Bold", "Arial Bold", "LiberationSans-Bold", "arialbd"]
    latin_reg = ["DejaVuSans", "Arial", "LiberationSans", "arial"]
    found = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for ext in ("ttf", "ttc", "otf"):
            for p in glob.glob(os.path.join(root, "**", "*." + ext), recursive=True):
                found.append(p)
    if not found:
        return None
    def score(p: str) -> int:
        stem = os.path.splitext(os.path.basename(p))[0].lower()
        s = 0
        for i, name in enumerate(cjk_names):
            if name.lower() in stem:
                s += 1000 - i * 10
        if bold and ("bold" in stem or "bd" in stem or "heavy" in stem):
            s += 60
        for i, name in enumerate(latin_bold if bold else latin_reg):
            if name.lower() in stem:
                s += 400 - i * 5
        return s
    found.sort(key=score, reverse=True)
    return found[0]


class FontBook:
    def __init__(self):
        self.path = find_font_path(False)
        self.bold_path = find_font_path(True) or self.path
        self._cache: Dict[Tuple[int, bool], ImageFont.FreeTypeFont] = {}

    def get(self, size: int, bold: bool = False):
        key = (max(8, int(size)), bool(bold))
        if key not in self._cache:
            path = self.bold_path if bold else self.path
            try:
                self._cache[key] = ImageFont.truetype(path, key[0]) if path else ImageFont.load_default()
            except Exception:
                self._cache[key] = ImageFont.load_default()
        return self._cache[key]


def wrap_text(text: str, font, max_width: float, max_lines: int = 5) -> List[str]:
    text = clean_text(text)
    if not text:
        return [""]
    explicit = text.split("\n")
    lines: List[str] = []
    for para in explicit:
        if not para:
            lines.append("")
            continue
        # Tokenize keeping CJK chars separable and Latin words together.
        tokens = re.findall(r"[A-Za-z0-9_+\-./]+(?:\s+)?|\s+|[^\sA-Za-z0-9_+\-./]", para)
        cur = ""
        for tok in tokens:
            cand = cur + tok
            if font.getlength(cand) <= max_width or not cur:
                # Hard split a single very long token
                if font.getlength(cand) > max_width and not cur and len(tok) > 1:
                    piece = ""
                    for ch in tok:
                        if piece and font.getlength(piece + ch) > max_width:
                            lines.append(piece); piece = ch
                        else:
                            piece += ch
                    cur = piece
                else:
                    cur = cand
            else:
                lines.append(cur.rstrip())
                cur = tok.lstrip()
        if cur.strip() or not lines:
            lines.append(cur.rstrip())
    if len(lines) > max_lines:
        # merge overflow into last line with ellipsis only if truly huge; prefer shrinking font upstream
        rest = "".join(lines[max_lines - 1:])
        lines = lines[:max_lines - 1] + [rest]
    return [ln for ln in lines] if lines else [""]


def text_width(text: str, font) -> float:
    try:
        return float(font.getlength(text))
    except Exception:
        b = font.getbbox(text)
        return float(b[2] - b[0])


# ---------------------------------------------------------------------------
# Case parsing
# ---------------------------------------------------------------------------

@dataclass
class Node:
    id: str
    label: str
    shape: str = "rounded_rect"
    group: Optional[str] = None
    fill: Optional[Tuple[int, int, int]] = None
    border: Optional[Tuple[int, int, int]] = None
    index: int = 0
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    lines: List[str] = field(default_factory=list)
    font_size: int = 20
    layer: int = 0


@dataclass
class Edge:
    source: str
    target: str
    label: str = ""
    bidirectional: bool = False
    kind: str = "directed"
    points: List[Tuple[float, float]] = field(default_factory=list)
    label_pos: Optional[Tuple[float, float]] = None
    route: str = "straight"
    original_index: int = 0


def _find_key(d: Dict[str, Any], names: Sequence[str]) -> Any:
    if not isinstance(d, dict):
        return None
    low = {str(k).lower(): v for k, v in d.items()}
    for n in names:
        if n.lower() in low and low[n.lower()] is not None:
            return low[n.lower()]
    return None


def _has_key(d: Dict[str, Any], names: Sequence[str]) -> bool:
    low = {str(k).lower() for k in d}
    return any(n.lower() in low for n in names)


def _split_pair_string(s: str) -> Tuple[str, str, str, bool]:
    """Parse 'A -> B: label' style; return (src, dst, label, bidirectional)."""
    s = clean_text(s)
    for sep in ("<->", "↔", "⇄", "⟷"):
        if sep in s:
            left, _, rest = s.partition(sep)
            right, _, lab = rest.partition(":")
            return left.strip(), right.strip(), lab.strip(), True
    for sep in ("->", "→", "⇒", "-->", "=>"):
        if sep in s:
            left, _, rest = s.partition(sep)
            right, _, lab = rest.partition(":")
            # free label might be in parentheses / brackets
            m = re.match(r"^(.*?)[（(]([^（）()]*)[）)]\s*$", right)
            if m and not lab:
                right, lab = m.group(1), m.group(2)
            return left.strip(), right.strip(), lab.strip(), False
    for sep in ("<-", "←"):
        if sep in s:
            left, _, rest = s.partition(sep)
            right, _, lab = rest.partition(":")
            return right.strip(), left.strip(), lab.strip(), False
    # no arrow: split on colon or hyphen
    if ":" in s:
        pair, lab = s.split(":", 1)
        parts = re.split(r"\s*(?:--|-|—|–|,|，|、)\s*", pair, maxsplit=1)
        if len(parts) == 2:
            return parts[0].strip(), parts[1].strip(), lab.strip(), False
    return "", "", "", False


def parse_nodes(raw: Any) -> List[Node]:
    nodes: List[Node] = []
    if raw is None:
        return nodes
    items: List[Any] = []
    if isinstance(raw, dict):
        # {"A": "Node A", "B": {"label": ...}}
        for k, v in raw.items():
            if isinstance(v, dict):
                vv = dict(v); vv.setdefault("id", k); items.append(vv)
            else:
                items.append({"id": k, "label": v if isinstance(v, str) else k})
    elif isinstance(raw, list):
        items = raw
    for i, it in enumerate(items):
        if isinstance(it, str):
            label = clean_text(it)
            nodes.append(Node(id=label, label=label, index=i))
        elif isinstance(it, dict):
            nid = _find_key(it, ["id", "node_id", "key", "uid", "code", "identifier"])
            label = _find_key(it, ["label", "text", "display_label", "title", "display_name", "name",
                                   "content", "meaning", "caption", "description", "value"])
            if nid is None and label is None:
                continue
            nid = str(nid) if nid is not None else clean_text(label)
            if label is None:
                label = nid
            label = clean_text(label)
            nid = str(nid).strip()
            shape = str(_find_key(it, ["shape", "kind", "node_type", "style", "symbol"]) or "rounded_rect").lower()
            st = str(_find_key(it, ["type", "role", "category"]) or "").lower()
            if any(k in shape for k in ("circle", "dot", "圆")):
                shape = "circle"
            elif any(k in shape for k in ("diamond", "decision", "判断", "菱形", "条件")) or any(k in st for k in ("decision", "condition")):
                shape = "diamond"
            elif any(k in shape for k in ("pill", "stadium", "capsule", "terminal", "start", "end")):
                shape = "pill"
            elif any(k in shape for k in ("rect", "box", "矩形", "方形")):
                shape = "rounded_rect"
            elif any(k in shape for k in ("hexagon", "六边形")):
                shape = "hexagon"
            else:
                shape = "rounded_rect"
            group = _find_key(it, ["group", "cluster", "category", "layer_group", "class", "module", "stage"])
            group = clean_text(group) if group is not None and str(group).strip() else None
            fill = parse_color(_find_key(it, ["fill", "fill_color", "background", "bg_color", "color"]))
            border = parse_color(_find_key(it, ["border", "border_color", "stroke", "outline", "edge_color"]))
            nodes.append(Node(id=nid, label=label, shape=shape, group=group, fill=fill, border=border, index=i))
    # dedupe by id preserving first
    seen = set(); out = []
    for n in nodes:
        if n.id in seen:
            continue
        seen.add(n.id); n.index = len(out); out.append(n)
    return out


def build_node_aliases(nodes: List[Node]) -> Dict[str, str]:
    aliases: Dict[str, str] = {}
    for n in nodes:
        for a in (n.id, n.label):
            if a is None: continue
            key = str(a).strip().lower()
            aliases[key] = n.id
            aliases[re.sub(r"\s+", "", key)] = n.id
    return aliases


def _resolve_node_ref(ref: Any, aliases: Dict[str, str], nodes: List[Node], auto_nodes: List[str],
                      create_missing: bool = True) -> Optional[str]:
    if ref is None:
        return None
    s = clean_text(ref)
    if not s:
        return None
    low = s.strip().lower()
    if low in aliases:
        return aliases[low]
    compact = re.sub(r"\s+", "", low)
    if compact in aliases:
        return aliases[compact]
    # numeric 0-based index?
    if re.fullmatch(r"\d+", low):
        idx = int(low)
        if 0 <= idx < len(nodes):
            return nodes[idx].id
    if not create_missing:
        return s
    # create node to avoid dropping content
    nodes.append(Node(id=s, label=s, index=len(nodes)))
    aliases[low] = s; aliases[compact] = s
    auto_nodes.append(s)
    return s


def parse_relations(raw: Any, nodes: List[Node], auto_nodes: List[str], create_missing: bool = True) -> List[Edge]:
    aliases = build_node_aliases(nodes)
    edges: List[Edge] = []
    if raw is None:
        return edges
    items: List[Any] = []
    if isinstance(raw, dict):
        # forms: {"A->B": "label"} or {"A": {"B": "label"}} or {"A": ["B", "C"]}
        for k, v in raw.items():
            ks = str(k)
            if any(sep in ks for sep in ("->", "→", "->", "↔", "<->", "=>", "--")):
                if isinstance(v, dict):
                    lab = _find_key(v, ["label", "relation", "meaning", "text", "name", "type", "description"]) or ""
                else:
                    lab = v
                items.append({"raw": ks, "label": lab})
            elif isinstance(v, dict):
                # maybe {"source": ..., "target": ...}
                if _has_key(v, ["target", "to", "dst", "end"]):
                    vv = {"source": k, **v}; items.append(vv)
                else:
                    for tgt, lab2 in v.items():
                        items.append({"source": k, "target": tgt, "label": lab2 if isinstance(lab2, str) else ""})
            elif isinstance(v, list):
                for tgt in v:
                    if isinstance(tgt, dict):
                        items.append({"source": k, **tgt})
                    else:
                        items.append({"source": k, "target": tgt})
    elif isinstance(raw, list):
        items = raw
    for i, it in enumerate(items):
        if isinstance(it, str):
            src, dst, lab, both = _split_pair_string(it)
            if not src or not dst:
                continue
            s = _resolve_node_ref(src, aliases, nodes, auto_nodes, create_missing)
            t = _resolve_node_ref(dst, aliases, nodes, auto_nodes, create_missing)
            if s and t:
                edges.append(Edge(source=s, target=t, label=lab, bidirectional=both, original_index=i))
        elif isinstance(it, dict):
            if "raw" in it and isinstance(it["raw"], str):
                src, dst, lab, both = _split_pair_string(it["raw"])
                if not lab and it.get("label"):
                    lab = clean_text(it["label"])
            else:
                src = _find_key(it, ["source", "from", "src", "start", "parent", "cause", "subject", "node1", "a", "tail", "source_id", "from_id"])
                dst = _find_key(it, ["target", "to", "dst", "end", "child", "effect", "object", "node2", "b", "head", "target_id", "to_id"])
                lab = clean_text(_find_key(it, ["label", "relation", "meaning", "text", "type", "interaction", "description", "verb", "note", "name", "label_text"]) or "")
                both = bool(_find_key(it, ["bidirectional", "both", "mutual", "two_way", "undirected"]) or False)
                direction = str(_find_key(it, ["direction", "arrow", "arrow_direction", "dir", "orientation"]) or "").strip().lower()
                reversed_flag = bool(_find_key(it, ["reversed", "reverse", "flip", "inverted"]) or False)
                if direction in ("<->", "↔", "both", "bidirectional", "two-way", "two_way", "mutual", "双向", "双向箭头"):
                    both = True
                if direction in ("reverse", "reversed", "backward", "back", "<-", "←", "反向", "逆向") or reversed_flag:
                    src, dst = dst, src
                if src is None or dst is None:
                    # maybe only from/to keys inside nested relation
                    continue
            s = _resolve_node_ref(src, aliases, nodes, auto_nodes, create_missing)
            t = _resolve_node_ref(dst, aliases, nodes, auto_nodes, create_missing)
            if s and t:
                edges.append(Edge(source=s, target=t, label=clean_text(lab), bidirectional=both, original_index=i))
    return edges


def parse_case_graph(case: Dict[str, Any], input_dir: str) -> Dict[str, Any]:
    """Extract canonical nodes/edges/layout/observed errors from case dict."""
    low = {str(k).lower(): v for k, v in case.items()}
    case_id = str(_find_key(case, ["case_id", "id", "task_id", "uid"]) or os.path.basename(input_dir.rstrip("/\\")) or "g02-case")
    title = clean_text(_find_key(case, ["title", "figure_title", "chart_title", "diagram_title", "caption"]) or "")
    auto_nodes: List[str] = []
    raw_nodes = _find_key(case, ["nodes", "node_list", "entities", "elements", "items", "concepts", "components", "objects", "vertices"])
    # Some cases nest graph under "graph"/"diagram"/"input_graph"
    graph_obj = None
    for gk in ("graph", "diagram", "relation_graph", "input_graph", "network"):
        gv = low.get(gk)
        if isinstance(gv, dict) and (_has_key(gv, ["nodes", "relations", "edges", "links"])):
            graph_obj = {str(k).lower(): v for k, v in gv.items()}
            break
    if raw_nodes is None and graph_obj is not None:
        raw_nodes = _find_key(graph_obj, ["nodes", "node_list", "entities", "elements", "vertices"])
    nodes = parse_nodes(raw_nodes)
    raw_relations = _find_key(case, ["relations", "relation_list", "correct_relations", "edges", "links",
                                     "connections", "directed_edges", "relationships", "arrows", "dependencies",
                                     "interactions", "pairs"])
    if raw_relations is None and graph_obj is not None:
        raw_relations = _find_key(graph_obj, ["relations", "edges", "links", "connections", "relations_list"])
    if raw_relations is None:
        # Maybe "correct_relations" nested inside "relations_info"
        ri = _find_key(case, ["relation_info", "relations_info", "answers", "ground_truth", "correction"])
        if isinstance(ri, dict):
            raw_relations = _find_key(ri, ["relations", "edges", "links", "connections", "correct_relations"])
    if raw_relations is None:
        # Check relations listed with direction field under other names
        for k in ("output_relations", "desired_relations", "target_relations", "true_relations"):
            if k in low:
                raw_relations = low[k]; break
    edges = parse_relations(raw_relations, nodes, auto_nodes)
    if not nodes and edges:
        # create nodes in edge order
        pass
    # Ensure nodes referenced exist (parse_relations adds auto nodes)
    aliases = build_node_aliases(nodes)
    # validate edges endpoints exist
    valid_edges = []
    for e in edges:
        if e.source not in aliases.values() or e.target not in aliases.values():
            continue
        valid_edges.append(e)
    edges = valid_edges
    # Observed / existing / erroneous arrows
    observed_raw = None
    for k in ("existing_relations", "observed_relations", "current_relations", "diagram_relations",
              "observed_edges", "existing_edges", "original_relations", "before_relations", "old_relations",
              "existing_arrows", "observed_arrows", "shown_relations"):
        if low.get(k) is not None:
            observed_raw = low[k]; break
    observed_edges = parse_relations(observed_raw, nodes, [], create_missing=False) if observed_raw is not None else []
    error_specs = []
    for k in ("wrong_arrows", "arrow_errors", "errors", "incorrect_arrows", "problems", "corrections", "arrow_corrections", "mistakes"):
        v = low.get(k)
        if v is not None:
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, (dict, str)):
                        error_specs.append(item)
            elif isinstance(v, dict):
                if _has_key(v, ["source", "from", "target", "to", "raw"]):
                    error_specs.append(v)
                else:
                    for kk, vv in v.items():
                        if isinstance(vv, dict):
                            error_specs.append({"raw": kk, **vv})
                        else:
                            error_specs.append({"raw": kk, "description": str(vv)})
            break
    layout = parse_layout(case, input_dir)
    return {
        "case_id": case_id, "title": title, "nodes": nodes, "edges": edges,
        "observed_edges": observed_edges, "error_specs": error_specs, "auto_created_nodes": auto_nodes,
        "layout": layout,
    }


def parse_layout(case: Dict[str, Any], input_dir: str) -> Dict[str, Any]:
    low = {str(k).lower(): v for k, v in case.items()}
    raw_parts: List[str] = []
    container = None
    for k in ("target_layout", "layout", "layout_requirements", "layout_requirement", "target_orientation",
              "orientation", "target_format", "format", "page", "canvas", "page_layout", "output_layout"):
        v = low.get(k)
        if v is None: continue
        if isinstance(v, str):
            raw_parts.append(v)
        elif isinstance(v, dict):
            container = container or {}
            container.update({str(kk).lower(): vv for kk, vv in v.items()})
            raw_parts.append(json.dumps(v, ensure_ascii=False))
        elif isinstance(v, list):
            raw_parts.extend(str(x) for x in v)
    for k in ("direction", "flow_direction", "edge_direction", "layout_style", "layout_type"):
        if isinstance(low.get(k), str):
            raw_parts.append(low[k])
    text = " ; ".join(raw_parts).lower()
    # explicit width/height
    W = H = None
    def grab_dim(names):
        for k in names:
            if k in low and isinstance(low[k], (int, float)):
                return int(low[k])
            if container and k in container and isinstance(container[k], (int, float)):
                return int(container[k])
        return None
    W = grab_dim(["width", "canvas_width", "image_width", "page_width", "out_width", "w"])
    H = grab_dim(["height", "canvas_height", "image_height", "page_height", "out_height", "h"])
    ratio = None
    for k in ("aspect_ratio", "ratio", "size"):
        v = container.get(k) if container else None
        if v is None:
            v = low.get(k)
        if isinstance(v, str):
            m = re.search(r"(\d+(?:\.\d+)?)\s*[:x×/]\s*(\d+(?:\.\d+)?)", v)
            if m:
                ratio = float(m.group(1)) / float(m.group(2)); break
        elif isinstance(v, (list, tuple)) and len(v) == 2:
            try:
                ratio = float(v[0]) / float(v[1]); break
            except Exception:
                pass
    orient = None
    if any(k in text for k in ("竖版", "竖屏", "竖向", "纵版", "portrait", "vertical", "top-to-bottom", "top_to_bottom",
                               "top to bottom", "top-down", "top_down", "自上而下", "上下", "tb")):
        orient = "portrait"
    if any(k in text for k in ("横版", "横屏", "横向", "landscape", "horizontal", "left-to-right", "left_to_right",
                               "left to right", "自左向右", "左右", "lr", "lr布局")):
        # If both "横版改竖版" appear, prefer the target after 改/为/成/to
        if re.search(r"(竖版|竖屏|portrait|vertical)", text) and not re.search(r"(横版|landscape|horizontal)", text.split("改")[-1] if "改" in text else text.rsplit("to", 1)[-1]):
            orient = "portrait"
        elif orient is None:
            orient = "landscape"
        elif any(k in text for k in ("横版改竖版", "横版转竖版", "landscape to portrait", "from landscape to portrait")):
            orient = "portrait"
    if any(k in text for k in ("方形", "square", "1:1")):
        orient = "square"
    if W and H:
        if W > H * 1.08: orient = "landscape"
        elif H > W * 1.08: orient = "portrait"
        else: orient = "square"
    elif ratio:
        if ratio > 1.08: orient = "landscape"
        elif ratio < 0.92: orient = "portrait"
        else: orient = "square"
    if orient is None:
        # preserve original image orientation if exists
        imgs = [p for p in glob.glob(os.path.join(input_dir, "**", "*"), recursive=True)
                if os.path.isfile(p) and p.lower().endswith(IMAGE_EXTS)]
        if imgs:
            try:
                im = Image.open(imgs[0]); w0, h0 = im.size
                orient = "landscape" if w0 >= h0 else "portrait"
            except Exception:
                orient = "landscape"
        else:
            orient = "landscape"
    # direction
    direction = None
    if re.search(r"\bLR\b|left.?to.?right|自左向右|从左到右|左右|横向流程", text, flags=re.I):
        direction = "LR"
    if re.search(r"\bRL\b|right.?to.?left|自右向左|从右到左", text, flags=re.I):
        direction = "RL"
    if re.search(r"\bTB\b|\bTD\b|top.?to.?bottom|top.?down|自上而下|从上到下|上下|纵向流程|vertical", text, flags=re.I):
        direction = "TB"
    if re.search(r"\bBT\b|bottom.?to.?top|bottom.?up|自下而上|从下到上", text, flags=re.I):
        direction = "BT"
    # explicit direction key may be plain "LR"
    dkey = str(low.get("direction") or low.get("flow_direction") or (container or {}).get("direction") or "").strip().upper()
    if dkey in ("LR", "RL", "TB", "BT", "TD", "BT"):
        direction = "TB" if dkey == "TD" else dkey
    # Layout style
    style = "layered"
    if any(k in text for k in ("grid", "网格", "矩阵", "matrix", "tiled")):
        style = "grid"
    elif any(k in text for k in ("circular", "radial", "环形", "圆形布局", "中心辐射", "radial-layout")):
        style = "circular"
    elif any(k in text for k in ("layered", "hierarchical", "分层", "层次布局", "flowchart", "流程", "tree", "树状")):
        style = "layered"
    if direction is None:
        if style == "grid":
            direction = "TB" if orient == "portrait" else "LR"
        elif orient == "portrait":
            direction = "TB"
        elif orient == "landscape":
            direction = "LR"
        else:
            direction = "LR"
    if orient == "portrait" and style == "layered" and direction == "LR":
        # Respect explicit LR request even on portrait, but default changed earlier unless explicit
        pass
    # Canvas size
    if orient == "landscape":
        dw, dh = 1600, 980
    elif orient == "portrait":
        dw, dh = 1100, 1500
    else:
        dw, dh = 1200, 1200
    if W and H:
        if W * H > 4_500_000:
            scale = math.sqrt(4_500_000.0 / (W * H)); W = int(W * scale); H = int(H * scale)
        dw, dh = W, H
    elif W:
        dw, dh = W, int(round(W / (ratio or (16 / 9 if orient == "landscape" else 9 / 16 if orient == "portrait" else 1))))
    elif H:
        dw, dh = int(round(H * (ratio or (16 / 9 if orient == "landscape" else 9 / 16 if orient == "portrait" else 1)))), H
    elif ratio:
        if ratio >= 1:
            dw, dh = 1600, int(round(1600 / ratio))
        else:
            dw, dh = 1100, int(round(1100 / ratio))
        if max(dw, dh) > 1900:
            sc = 1900 / max(dw, dh); dw, dh = int(dw * sc), int(dh * sc)
    # keep min sensible
    dw = max(600, min(2000, dw)); dh = max(500, min(2000, dh))
    if orient == "landscape" and dw <= dh: dw, dh = max(dw, dh + 200), min(dh, dw)
    if orient == "portrait" and dh <= dw: dh, dw = max(dh, dw + 200), min(dw, dh)
    return {
        "orientation": orient, "direction": direction, "style": style,
        "width": int(dw), "height": int(dh), "raw_text": text,
    }


def find_images(input_dir: str) -> List[str]:
    imgs = []
    for p in glob.glob(os.path.join(input_dir, "**", "*"), recursive=True):
        if os.path.isfile(p) and p.lower().endswith(IMAGE_EXTS):
            imgs.append(p)
    return sorted(imgs)
