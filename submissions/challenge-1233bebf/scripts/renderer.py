# -*- coding: utf-8 -*-
"""Layout, edge routing, high-quality raster rendering and auditing for G02 graphs."""
from __future__ import annotations

import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from graphlib import (Edge, FontBook, Node, clean_text, darken, lighten, parse_color,
                      text_width, wrap_text)

Point = Tuple[float, float]
Box = Tuple[float, float, float, float]  # x, y, w, h

ARROW_COLOR = (51, 65, 85)
TEXT_COLOR = (17, 24, 39)
BG_COLOR = (255, 255, 255)
LINE_WIDTH = 2.6
ARROW_LEN = 17.0
ARROW_HALF_W = 8.0


def box_of(n: Node) -> Box:
    return (n.x, n.y, n.w, n.h)


def center_of(n: Node) -> Point:
    return (n.x + n.w / 2.0, n.y + n.h / 2.0)


def boxes_overlap(a: Box, b: Box, pad: float = 0.0) -> bool:
    return not (a[0] + a[2] + pad <= b[0] or b[0] + b[2] + pad <= a[0] or
                a[1] + a[3] + pad <= b[1] or b[1] + b[3] + pad <= a[1])


def point_in_box(px: float, py: float, b: Box, pad: float = 0.0) -> bool:
    return (b[0] - pad <= px <= b[0] + b[2] + pad) and (b[1] - pad <= py <= b[1] + b[3] + pad)


# ---------------------------------------------------------------------------
# Layer assignment and ordering
# ---------------------------------------------------------------------------

def assign_layers(nodes: List[Node], edges: List[Edge]) -> List[List[str]]:
    """Layer nodes for flowcharts while treating feedback edges as back-edges (not SCC collapse).

    Directed edges are traversed in input order via DFS; edges closing a cycle are ignored for
    layering only (they are still rendered later by the outer-lane router). Bidirectional edges
    contribute one forward direction for layering.
    """
    ids = [n.id for n in nodes]
    if not ids:
        return []
    adj: Dict[str, List[str]] = {i: [] for i in ids}
    indeg: Dict[str, int] = {i: 0 for i in ids}
    for e in edges:
        if e.source in adj and e.target in adj and e.source != e.target:
            if e.target not in adj[e.source]:
                adj[e.source].append(e.target)
    # adjacency above already includes both directions only if both directed edges were listed;
    # for a bidirectional flag add reverse too but DFS will drop a cycle-closing direction if needed.
    for e in edges:
        if e.bidirectional and e.source in adj and e.target in adj and e.source != e.target:
            if e.source not in adj[e.target]:
                adj[e.target].append(e.source)
    # Visit roots first so the main forward flow defines edge direction; feedback arrows become back-edges.
    roots = [i for i in ids if indeg.get(i, 0) == 0]
    # indeg not computed yet; approximate roots as nodes never appearing as target
    targets = set()
    for u in ids:
        for v in adj[u]:
            targets.add(v)
    roots = [i for i in ids if i not in targets]
    order = roots + [i for i in ids if i not in roots]
    color: Dict[str, int] = {i: 0 for i in ids}
    dag_adj: Dict[str, List[str]] = {i: [] for i in ids}
    skipped_back = set()

    def dfs(u: str):
        color[u] = 1
        for v in adj[u]:
            if color[v] == 0:
                dag_adj[u].append(v)
                dfs(v)
            elif color[v] == 1:
                skipped_back.add((u, v))  # feedback / cycle-closing edge
            else:
                dag_adj[u].append(v)
        color[u] = 2

    for v in order:
        if color[v] == 0:
            dfs(v)
    # Deduplicate DAG edges and Kahn topological order
    indeg2: Dict[str, int] = {i: 0 for i in ids}
    for u in ids:
        dag_adj[u] = list(dict.fromkeys(dag_adj[u]))
        for v in dag_adj[u]:
            indeg2[v] += 1
    q = [i for i in ids if indeg2[i] == 0]
    topo = []
    while q:
        u = q.pop(0); topo.append(u)
        for v in dag_adj[u]:
            indeg2[v] -= 1
            if indeg2[v] == 0:
                q.append(v)
    if len(topo) < len(ids):
        topo += [i for i in ids if i not in topo]
    layer_of = {i: 0 for i in ids}
    for u in topo:
        for v in dag_adj[u]:
            layer_of[v] = max(layer_of[v], layer_of[u] + 1)
    maxl = max(layer_of.values()) if layer_of else 0
    layers: List[List[str]] = [[] for _ in range(maxl + 1)]
    for n in nodes:
        layers[layer_of[n.id]].append(n.id)
    return [l for l in layers if l]


def count_crossings(l1: List[str], l2: List[str], edge_pairs: List[Tuple[str, str]]) -> int:
    pos1 = {v: i for i, v in enumerate(l1)}
    pos2 = {v: i for i, v in enumerate(l2)}
    segs = []
    for u, v in edge_pairs:
        if u in pos1 and v in pos2:
            segs.append((pos1[u], pos2[v]))
        elif u in pos2 and v in pos1:
            segs.append((pos1[v], pos2[u]))
    c = 0
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            a, b = segs[i], segs[j]
            if (a[0] - b[0]) * (a[1] - b[1]) < 0:
                c += 1
    return c


def order_layers(layers: List[List[str]], edges: List[Edge], nodes: List[Node]) -> List[List[str]]:
    if len(layers) <= 1:
        return layers
    idx = {n.id: n.index for n in nodes}
    layers = [sorted(l, key=lambda v: idx.get(v, 0)) for l in layers]
    und: Dict[str, List[str]] = {n.id: [] for n in nodes}
    for e in edges:
        und.setdefault(e.source, []).append(e.target)
        und.setdefault(e.target, []).append(e.source)
        if e.bidirectional:
            und[e.source].append(e.target); und[e.target].append(e.source)
    pairs = [(e.source, e.target) for e in edges]
    if any(e.bidirectional for e in edges):
        pairs += [(e.target, e.source) for e in edges if e.bidirectional]

    def total_cross(ls):
        return sum(count_crossings(ls[i], ls[i + 1], pairs) for i in range(len(ls) - 1))

    best = [l[:] for l in layers]; best_c = total_cross(best)
    for _ in range(4):
        # forward
        for i in range(1, len(layers)):
            prev_pos = {v: j for j, v in enumerate(layers[i - 1])}
            def key_f(v):
                nbs = [prev_pos[u] for u in und.get(v, []) if u in prev_pos]
                return (sum(nbs) / len(nbs) if nbs else idx.get(v, 0) + 1000, idx.get(v, 0))
            layers[i] = sorted(layers[i], key=key_f)
        # backward
        for i in range(len(layers) - 2, -1, -1):
            next_pos = {v: j for j, v in enumerate(layers[i + 1])}
            def key_b(v):
                nbs = [next_pos[u] for u in und.get(v, []) if u in next_pos]
                return (sum(nbs) / len(nbs) if nbs else idx.get(v, 0) + 1000, idx.get(v, 0))
            layers[i] = sorted(layers[i], key=key_b)
        c = total_cross(layers)
        if c < best_c:
            best_c = c; best = [l[:] for l in layers]
    return best


# ---------------------------------------------------------------------------
# Measurement and layout
# ---------------------------------------------------------------------------

def palette_for_nodes(nodes: List[Node], layers: Optional[List[List[str]]] = None) -> Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int]]]:
    from graphlib import NODE_FILLS
    group_color: Dict[str, int] = {}
    layer_of: Dict[str, int] = {}
    if layers:
        for li, l in enumerate(layers):
            for v in l:
                layer_of[v] = li
    palette: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int]]] = {}
    for n in nodes:
        if n.group:
            if n.group not in group_color:
                # match group name keywords to stable colors
                gl = n.group.lower()
                desired = None
                if any(k in gl for k in ("输入", "input", "源", "source", "起始", "start")): desired = 0
                elif any(k in gl for k in ("输出", "output", "结果", "result", "sink", "结束", "end")): desired = 1
                elif any(k in gl for k in ("处理", "process", "机制", "mechanism", "方法", "method")): desired = 2
                elif any(k in gl for k in ("调控", "control", "反馈", "feedback", "调节", "regulat")): desired = 3
                if desired is not None and desired not in group_color.values():
                    group_color[n.group] = desired
                else:
                    used = set(group_color.values())
                    for ci in range(len(NODE_FILLS)):
                        if ci not in used:
                            group_color[n.group] = ci; break
                    else:
                        group_color[n.group] = len(group_color) % len(NODE_FILLS)
            fill, border = NODE_FILLS[group_color[n.group] % len(NODE_FILLS)]
        else:
            fill, border = NODE_FILLS[(layer_of.get(n.id, n.index)) % len(NODE_FILLS)]
        if n.fill is not None:
            lum = 0.299 * n.fill[0] + 0.587 * n.fill[1] + 0.114 * n.fill[2]
            if lum < 145:
                # dark specified color: use it as border and a readable light tint as fill
                border = n.border or n.fill
                fill = lighten(n.fill, 0.78)
            else:
                fill = n.fill
                border = n.border or darken(n.fill, 0.66)
        if n.border is not None:
            border = n.border
        palette[n.id] = (fill, border)
    return palette


def measure_node(n: Node, fb: FontBook, fs: int, max_text_w: float) -> None:
    font = fb.get(fs)
    n.font_size = fs
    pad_x = max(12, int(fs * 0.85))
    pad_y = max(8, int(fs * 0.55))
    n.lines = wrap_text(n.label, font, max(40.0, max_text_w - 2 * pad_x), max_lines=5)
    tw = max(text_width(ln, font) for ln in n.lines) if n.lines else 0.0
    lh = fs * 1.28
    th = lh * len(n.lines)
    if n.shape == "circle":
        side = max(86.0, math.sqrt(tw * tw + th * th) * 1.35, th + 34, tw + 34)
        n.w = side; n.h = side
    elif n.shape == "pill":
        n.w = max(92.0, tw + 2 * pad_x + 16); n.h = max(56.0, th + 2 * pad_y + 2)
    elif n.shape == "diamond":
        n.w = max(112.0, (tw + 2 * pad_x) * 1.55); n.h = max(84.0, (th + 2 * pad_y) * 1.65)
    elif n.shape == "hexagon":
        n.w = max(112.0, tw + 2 * pad_x + 26); n.h = max(62.0, th + 2 * pad_y + 4)
    else:
        n.w = max(104.0, tw + 2 * pad_x); n.h = max(58.0, th + 2 * pad_y)
    n.w = min(n.w, max_text_w + 2 * pad_x + 30)
    n.h = min(n.h, lh * 5 + 2 * pad_y + 4)


def title_height(title: str, fb: FontBook, W: int) -> int:
    if not title:
        return 0
    fs = 28 if W >= 1000 else 24
    font = fb.get(fs, bold=True)
    lines = wrap_text(title, font, W - 150, max_lines=2)
    return int(len(lines) * fs * 1.28 + 18)


def legend_items(nodes: List[Node]) -> List[str]:
    out = []
    for n in nodes:
        if n.group and n.group not in out:
            out.append(n.group)
    return out


def layout_graph(nodes: List[Node], edges: List[Edge], layout: Dict[str, Any], fb: FontBook,
                 title: str = "") -> Tuple[int, int, Dict[str, Any]]:
    W = int(layout["width"]); H = int(layout["height"])
    orient = layout["orientation"]; direction = layout["direction"]; style = layout["style"]
    layers = order_layers(assign_layers(nodes, edges), edges, nodes) if (style == "layered" and edges) else []
    if style == "layered" and not layers:
        # no edges: fall back to grid
        style = "grid"
    palette = palette_for_nodes(nodes, layers)
    groups = legend_items(nodes)
    show_legend = len(groups) >= 2 and len(groups) <= 6
    legend_h = 44 if show_legend else 0
    th = title_height(title, fb, W)
    mt = max(48, th + 34)
    mb = 52 + legend_h
    ml = 64; mr = 64

    def attempt_layout(cw: int, ch: int, fs: int) -> Optional[Dict[str, Any]]:
        usableW = cw - ml - mr; usableH = ch - mt - mb
        if usableW < 250 or usableH < 200:
            return None
        if direction in ("LR", "RL"):
            max_text_w = min(320.0, usableW * 0.30)
        else:
            max_text_w = min(340.0, usableW * 0.44)
        if style == "grid":
            return attempt_grid(cw, ch, fs, max_text_w, usableW, usableH)
        if style == "circular":
            return attempt_circular(cw, ch, fs, max_text_w, usableW, usableH)
        return attempt_layered(cw, ch, fs, max_text_w, usableW, usableH, layers)

    def attempt_layered(cw, ch, fs, max_text_w, usableW, usableH, layers_):
        if not layers_:
            return None
        for n in nodes:
            measure_node(n, fb, fs, max_text_w)
        L = len(layers_)
        node_map = {n.id: n for n in nodes}
        if direction in ("LR", "RL"):
            col_w = [max(node_map[v].w for v in layer) for layer in layers_]
            sum_w = sum(col_w)
            min_gap = 58.0
            if L > 1 and sum_w + min_gap * (L - 1) > usableW + 0.5:
                return None
            for layer in layers_:
                hs = [node_map[v].h for v in layer]
                if len(layer) == 1:
                    if hs[0] > usableH + 0.5: return None
                else:
                    gapv = (usableH - sum(hs)) / (len(layer) + 1)
                    if gapv < 8.0:
                        return None
            max_gap = 200.0
            if L > 1:
                gap = min(max_gap, (usableW - sum_w) / (L - 1))
                if gap < min_gap: gap = (usableW - sum_w) / (L - 1)
            else:
                gap = 0.0
            span = sum_w + gap * (L - 1)
            x_cursor = ml + (usableW - span) / 2.0
            seq = list(range(L)) if direction == "LR" else list(range(L - 1, -1, -1))
            for li in seq:
                layer = layers_[li]
                colx = x_cursor
                # occupy col_w[li]
                hs = [node_map[v].h for v in layer]
                if len(layer) == 1:
                    cy = mt + usableH / 2.0
                    n = node_map[layer[0]]
                    n.x = colx + (col_w[li] - n.w) / 2.0; n.y = cy - n.h / 2.0; n.layer = li
                else:
                    gapv = (usableH - sum(hs)) / (len(layer) + 1)
                    y_cursor = mt + gapv
                    for v in layer:
                        n = node_map[v]
                        n.x = colx + (col_w[li] - n.w) / 2.0; n.y = y_cursor; n.layer = li
                        y_cursor += n.h + gapv
                x_cursor += col_w[li] + gap
        else:  # TB / BT
            row_h = [max(node_map[v].h for v in layer) for layer in layers_]
            sum_h = sum(row_h)
            min_gap = 54.0
            if L > 1 and sum_h + min_gap * (L - 1) > usableH + 0.5:
                return None
            for layer in layers_:
                ws = [node_map[v].w for v in layer]
                if len(layer) == 1:
                    if ws[0] > usableW + 0.5: return None
                else:
                    gaph = (usableW - sum(ws)) / (len(layer) + 1)
                    if gaph < 10.0:
                        return None
            max_gap = 150.0
            if L > 1:
                gap = min(max_gap, (usableH - sum_h) / (L - 1))
                if gap < min_gap: gap = (usableH - sum_h) / (L - 1)
            else:
                gap = 0.0
            span = sum_h + gap * (L - 1)
            y_cursor = mt + (usableH - span) / 2.0
            seq = list(range(L)) if direction == "TB" else list(range(L - 1, -1, -1))
            for li in seq:
                layer = layers_[li]
                rowy = y_cursor
                ws = [node_map[v].w for v in layer]
                if len(layer) == 1:
                    cx = ml + usableW / 2.0
                    n = node_map[layer[0]]
                    n.x = cx - n.w / 2.0; n.y = rowy + (row_h[li] - n.h) / 2.0; n.layer = li
                else:
                    gaph = (usableW - sum(ws)) / (len(layer) + 1)
                    x_cursor = ml + gaph
                    for v in layer:
                        n = node_map[v]
                        n.x = x_cursor; n.y = rowy + (row_h[li] - n.h) / 2.0; n.layer = li
                        x_cursor += n.w + gaph
                y_cursor += row_h[li] + gap
        return {"layers": [[*layer] for layer in layers_]}

    def attempt_grid(cw, ch, fs, max_text_w, usableW, usableH):
        N = len(nodes)
        if N == 0: return None
        for n in nodes:
            measure_node(n, fb, fs, max_text_w)
        if orient == "landscape":
            cols = int(math.ceil(math.sqrt(N * 1.65)))
        elif orient == "portrait":
            cols = int(math.ceil(math.sqrt(N / 1.65)))
        else:
            cols = int(math.ceil(math.sqrt(N)))
        cols = max(1, min(N, cols))
        rows = int(math.ceil(N / cols))
        cell_w = usableW / cols; cell_h = usableH / rows
        for n in nodes:
            if n.w > cell_w - 10 or n.h > cell_h - 10:
                return None
        placed_layers = [[] for _ in range(rows)]
        for i, n in enumerate(nodes):
            r = i // cols; c = i % cols
            row_nodes = nodes[r * cols:min(N, (r + 1) * cols)]
            row_span = sum(m.w for m in row_nodes) + 22 * (len(row_nodes) - 1)
            x_cursor = ml + (usableW - row_span) / 2.0
            # place only if this row is current r
        # compute once per row
        for r in range(rows):
            row_nodes = nodes[r * cols:min(N, (r + 1) * cols)]
            row_span = sum(m.w for m in row_nodes) + 26 * (len(row_nodes) - 1)
            x_cursor = ml + (usableW - row_span) / 2.0
            cy = mt + (r + 0.5) * cell_h
            for n in row_nodes:
                n.x = x_cursor
                n.y = cy - n.h / 2.0
                n.layer = r
                placed_layers[r].append(n.id)
                x_cursor += n.w + 26
        return {"layers": placed_layers}

    def attempt_circular(cw, ch, fs, max_text_w, usableW, usableH):
        N = len(nodes)
        if N == 0: return None
        for n in nodes:
            measure_node(n, fb, fs, max_text_w)
        maxw = max(n.w for n in nodes); maxh = max(n.h for n in nodes)
        rx = usableW / 2.0 - maxw / 2.0 - 8
        ry = usableH / 2.0 - maxh / 2.0 - 8
        if rx < 80 or ry < 80:
            return None
        cx0 = ml + usableW / 2.0; cy0 = mt + usableH / 2.0
        if style == "circular":
            # check adjacent chord enough for node boxes
            for i in range(N):
                a1 = -math.pi / 2 + 2 * math.pi * i / N
                a2 = -math.pi / 2 + 2 * math.pi * (i + 1) / N
                p1 = (cx0 + rx * math.cos(a1), cy0 + ry * math.sin(a1))
                p2 = (cx0 + rx * math.cos(a2), cy0 + ry * math.sin(a2))
                if N > 2 and math.hypot(p1[0] - p2[0], p1[1] - p2[1]) < max(60, min(maxw, maxh) * 0.85):
                    return None
        for i, n in enumerate(nodes):
            ang = -math.pi / 2 + 2 * math.pi * i / max(1, N)
            cx = cx0 + rx * math.cos(ang); cy = cy0 + ry * math.sin(ang)
            n.x = cx - n.w / 2.0; n.y = cy - n.h / 2.0; n.layer = 0
        return {"layers": [[n.id for n in nodes]], "circular": True}

    chosen_fs = None; res_layout = None; cw, ch = W, H
    for scale_try in range(5):
        for fs in (26, 24, 23, 22, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11):
            # reset palette-independent sizes via attempt
            res = attempt_layout(cw, ch, fs)
            if res is not None:
                chosen_fs = fs; res_layout = res; break
        if res_layout is not None:
            break
        # enlarge canvas 15% each direction preserving orientation
        cw = int(cw * 1.15); ch = int(ch * 1.15)
        if cw > 2400 or ch > 2400:
            break
    if res_layout is None:
        # ultimate fallback: grid with tiny font on enlarged canvas
        cw, ch = max(W, 1500), max(H, 1200)
        if orient == "portrait" and ch <= cw: ch = cw + 300
        if orient == "landscape" and cw <= ch: cw = ch + 300
        for n in nodes:
            measure_node(n, fb, 11, min(260, cw * 0.3))
        cols = max(1, int(math.ceil(math.sqrt(len(nodes)))))
        rows = int(math.ceil(len(nodes) / max(1, cols)))
        for i, n in enumerate(nodes):
            r, c = divmod(i, cols)
            n.x = 60 + c * ((cw - 120) / cols); n.y = 80 + r * ((ch - 160) / rows); n.layer = r
        res_layout = {"layers": [list(range(0))]}; chosen_fs = 11
    # update layout info and canvas
    layout["width"] = cw; layout["height"] = ch
    layout["style"] = style
    palette = palette_for_nodes(nodes, res_layout.get("layers"))
    info = {
        "font_size": chosen_fs, "layers": res_layout.get("layers", []),
        "title_height": th, "legend_items": groups if show_legend else [],
        "legend_height": legend_h, "margins": {"left": ml, "right": mr, "top": mt, "bottom": mb},
        "palette": palette, "font_path": fb.path or "",
    }
    return cw, ch, info


# ---------------------------------------------------------------------------
# Edge geometry and routing
# ---------------------------------------------------------------------------

def boundary_point(n: Node, toward: Point) -> Point:
    cx, cy = center_of(n)
    dx = toward[0] - cx; dy = toward[1] - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return (cx, cy)
    hw, hh = n.w / 2.0, n.h / 2.0
    if n.shape in ("circle", "ellipse"):
        denom = math.sqrt((dx / hw) ** 2 + (dy / hh) ** 2)
        t = 1.0 / denom
    elif n.shape == "diamond":
        denom = abs(dx) / hw + abs(dy) / hh
        t = 1.0 / denom
    elif n.shape == "hexagon":
        # approximate rect
        tx = hw / abs(dx) if abs(dx) > 1e-6 else 1e9
        ty = hh / abs(dy) if abs(dy) > 1e-6 else 1e9
        t = min(tx, ty)
    else:
        tx = hw / abs(dx) if abs(dx) > 1e-6 else 1e9
        ty = hh / abs(dy) if abs(dy) > 1e-6 else 1e9
        t = min(tx, ty)
    return (cx + dx * t, cy + dy * t)


def segment_hits_boxes(p1: Point, p2: Point, boxes: List[Box], pad: float = 2.0) -> bool:
    # sample line (cheap robust for axis-ish short segments)
    L = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    steps = max(2, int(L / 5.0))
    for i in range(1, steps):
        t = i / steps
        x = p1[0] + (p2[0] - p1[0]) * t; y = p1[1] + (p2[1] - p1[1]) * t
        for b in boxes:
            if point_in_box(x, y, b, -pad):
                return True
    return False


def path_hits_boxes(points: List[Point], boxes: List[Box], pad: float = 2.0) -> bool:
    for a, b in zip(points[:-1], points[1:]):
        if segment_hits_boxes(a, b, boxes, pad):
            return True
    return False


def bezier_points(p0: Point, p1: Point, p2: Point, steps: int = 24) -> List[Point]:
    pts = []
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def _route_edges_legacy(nodes: List[Node], edges: List[Edge], layout: Dict[str, Any], info: Dict[str, Any]):
    W, H = layout["width"], layout["height"]
    direction = layout["direction"]
    node_map = {n.id: n for n in nodes}
    mt = info["margins"]["top"]; mb = info["margins"]["bottom"]
    ml = info["margins"]["left"]; mr = info["margins"]["right"]
    # detect opposite pairs and parallel duplicates
    pair_edges: Dict[Tuple[str, str], List[int]] = {}
    und_pair: Dict[Tuple[str, str], List[int]] = {}
    for i, e in enumerate(edges):
        und_pair.setdefault(tuple(sorted((e.source, e.target))), []).append(i)
    lane_counter = 0
    for i, e in enumerate(edges):
        s = node_map[e.source]; t = node_map[e.target]
        if s.id == t.id:
            # self loop
            pts = [(s.x + s.w * 0.72, s.y + 4.0), (s.x + s.w + 26, s.y - 10),
                   (s.x + s.w * 0.88, s.y - 42), (s.x + s.w * 0.62, s.y + 2)]
            e.points = pts; e.route = "self_loop"
            continue
        pair_key = tuple(sorted((s.id, t.id)))
        idxs = und_pair.get(pair_key, [])
        has_opposite = any(edges[j].source == e.target and edges[j].target == e.source for j in idxs if j != i)
        if has_opposite:
            # curved parallel arcs on opposite sides
            cs = center_of(s); ct = center_of(t)
            dx, dy = ct[0] - cs[0], ct[1] - cs[1]
            L = math.hypot(dx, dy) or 1.0
            px, py = -dy / L, dx / L
            # canonical perp (for sorted pair orientation)
            a, b = sorted((s.id, t.id))
            na, nb = node_map[a], node_map[b]
            ca, cb = center_of(na), center_of(nb)
            dx2, dy2 = cb[0] - ca[0], cb[1] - ca[1]
            L2 = math.hypot(dx2, dy2) or 1.0
            px2, py2 = -dy2 / L2, dx2 / L2
            sign = 1.0 if e.source == a else -1.0
            mid = ((cs[0] + ct[0]) / 2.0, (cs[1] + ct[1]) / 2.0)
            ctrl = (mid[0] + px2 * 46.0 * sign, mid[1] + py2 * 46.0 * sign)
            p0 = boundary_point(s, ctrl)
            p1 = boundary_point(t, ctrl)
            e.points = bezier_points(p0, ctrl, p1, 26)
            e.route = "curved_pair"
            continue
        # determine desired ports/layer relation
        layer_diff = s.layer - t.layer if direction in ("LR", "RL", "TB", "BT") else 0
        same_layer = (s.layer == t.layer) if (direction in ("LR", "RL", "TB", "BT") and layout["style"] == "layered") else False
        # straight line collision test
        cs, ct = center_of(s), center_of(t)
        p0 = boundary_point(s, ct); p1 = boundary_point(t, cs)
        others = [box_of(n) for n in nodes if n.id not in (s.id, t.id)]
        straight_ok = not segment_hits_boxes(p0, p1, others, pad=2.0)
        # In layered layouts, use outer lanes for long edges / back edges / same-layer edges.
        need_outer = False
        if layout["style"] == "layered":
            if direction in ("LR", "RL"):
                fwd = (t.x > s.x + s.w * 0.5) if direction == "LR" else (t.x < s.x + s.w * 0.5)
                if not fwd or abs((s.layer or 0) - (t.layer or 0)) > 1:
                    need_outer = True
            else:
                fwd = (t.y > s.y + s.h * 0.5) if direction == "TB" else (t.y < s.y + s.h * 0.5)
                if not fwd or abs((s.layer or 0) - (t.layer or 0)) > 1:
                    need_outer = True
        elif not straight_ok:
            need_outer = True
        if layout["style"] == "circular":
            need_outer = False  # chords inside ring; node occlusion check still audited
        if need_outer:
            # route around top/bottom (LR) or left/right (TB) margin lanes
            top = lane_counter % 2 == 0
            if direction in ("LR", "RL"):
                lane_y = (18 + (lane_counter // 2) * 7) if top else (H - 18 - (lane_counter // 2) * 7)
                p_start = (s.x + s.w / 2.0, s.y if top else s.y + s.h)
                p_end = (t.x + t.w / 2.0, t.y if top else t.y + t.h)
                # leave node away from it: if start top but p_start y = s.y, line goes up; end comes from lane down to top = y decreasing? top port y=t.y; lane_y < t.y -> comes from above down into t.y good.
                pts = [p_start, (p_start[0], lane_y), (p_end[0], lane_y), p_end]
            else:
                lane_x = (18 + (lane_counter // 2) * 7) if top else (W - 18 - (lane_counter // 2) * 7)
                p_start = (s.x if top else s.x + s.w, s.y + s.h / 2.0)
                p_end = (t.x if top else t.x + t.w, t.y + t.h / 2.0)
                pts = [p_start, (lane_x, p_start[1]), (lane_x, p_end[1]), p_end]
            # validate outer route; if lane collides nodes (e.g., nodes closer to border), fallback to straight
            e.points = pts; e.route = "outer_lane_top" if top else "outer_lane_bottom" if direction in ("LR", "RL") else ("outer_lane_left" if top else "outer_lane_right")
            lane_counter += 1
        elif layout["style"] == "layered" and straight_ok:
            e.points = [p0, p1]; e.route = "straight"
        else:
            # grid / circular: straight if clear, otherwise outer route
            if straight_ok:
                e.points = [p0, p1]; e.route = "straight"
            else:
                top = lane_counter % 2 == 0
                lane_y = (20 + (lane_counter // 2) * 7) if top else (H - 20 - (lane_counter // 2) * 7)
                p_start = (s.x + s.w / 2.0, s.y if top else s.y + s.h)
                p_end = (t.x + t.w / 2.0, t.y if top else t.y + t.h)
                e.points = [p_start, (p_start[0], lane_y), (p_end[0], lane_y), p_end]
                e.route = "outer_lane_top" if top else "outer_lane_bottom"
                lane_counter += 1


def _astar_route(s: Node, t: Node, nodes: List[Node], W: int, H: int, step: int = 12) -> Optional[List[Point]]:
    """Obstacle-avoiding orthogonal route on a coarse grid for grid/circular/fallback layouts."""
    import heapq
    pad = 11.0
    def ports(n: Node):
        cx, cy = center_of(n)
        return [
            ("top", (cx, n.y), (cx, n.y - pad)),
            ("bottom", (cx, n.y + n.h), (cx, n.y + n.h + pad)),
            ("left", (n.x, cy), (n.x - pad, cy)),
            ("right", (n.x + n.w, cy), (n.x + n.w + pad, cy)),
        ]
    sx, sy = center_of(s); tx, ty = center_of(t)
    if abs(tx - sx) >= abs(ty - sy):
        s_order = ["right" if tx >= sx else "left", "top", "bottom", "left" if tx >= sx else "right"]
        t_order = ["left" if tx >= sx else "right", "top", "bottom", "right" if tx >= sx else "left"]
    else:
        s_order = ["bottom" if ty >= sy else "top", "left", "right", "top" if ty >= sy else "bottom"]
        t_order = ["top" if ty >= sy else "bottom", "left", "right", "bottom" if ty >= sy else "top"]
    s_ports = {k: (b, q) for k, b, q in ports(s)}
    t_ports = {k: (b, q) for k, b, q in ports(t)}
    other_boxes = [box_of(n) for n in nodes if n.id not in (s.id, t.id)]
    def blocked(x: float, y: float) -> bool:
        if x < 6 or y < 6 or x > W - 6 or y > H - 6:
            return True
        for b in other_boxes:
            if point_in_box(x, y, b, pad=8.0):
                return True
        return False
    nx = int(W // step) + 1; ny = int(H // step) + 1
    def snap(p: Point) -> Optional[Tuple[int, int]]:
        ix = int(round(p[0] / step)); iy = int(round(p[1] / step))
        best = None
        for r in range(0, 3):
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    qx, qy = ix + dx, iy + dy
                    if 0 <= qx < nx and 0 <= qy < ny and not blocked(qx * step, qy * step):
                        d = abs(qx - ix) + abs(qy - iy)
                        if best is None or d < best[0]:
                            best = (d, (qx, qy))
            if best:
                return best[1]
        return None
    # target grid points mapped to port names
    target_cells: Dict[Tuple[int, int], str] = {}
    target_port_grid: Dict[str, Tuple[Tuple[float, float], Tuple[int, int]]] = {}
    for name in t_order:
        bport, qport = t_ports[name]
        cell = snap(qport)
        if cell is not None:
            target_cells.setdefault(cell, name)
            target_port_grid[name] = (bport, cell)
    if not target_cells:
        return None
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    for sname in s_order[:2]:
        sb, sq = s_ports[sname]
        scell = snap(sq)
        if scell is None:
            continue
        # start direction points outward from source
        init_dir = {"right": 0, "left": 1, "bottom": 2, "top": 3}[sname]
        pq = [(0.0, 0, scell[0], scell[1], init_dir)]
        dist = {(scell[0], scell[1], init_dir): 0.0}
        parent: Dict[Tuple[int, int, int], Optional[Tuple[int, int, int]]] = {(scell[0], scell[1], init_dir): None}
        goal_state = None; goal_cell = None
        while pq:
            f, g, x, y, dcur = heapq.heappop(pq)
            key = (x, y, dcur)
            if dist.get(key, 1e18) < g - 1e-9:
                continue
            if (x, y) in target_cells:
                goal_state = key; goal_cell = (x, y); break
            for nd, (ddx, ddy) in enumerate(dirs):
                # disallow immediate U-turn
                if (nd ^ 1) == dcur and dcur in (0, 1, 2, 3) and not (ddx == 0 and ddy == 0):
                    if {0, 1} == {dcur, nd} or {2, 3} == {dcur, nd}:
                        continue
                qx, qy = x + ddx, y + ddy
                if not (0 <= qx < nx and 0 <= qy < ny):
                    continue
                if blocked(qx * step, qy * step):
                    continue
                ng = g + 1.0 + (2.2 if nd != dcur else 0.0)
                nk = (qx, qy, nd)
                if ng + 1e-9 < dist.get(nk, 1e18):
                    dist[nk] = ng
                    parent[nk] = key
                    h = min(abs(qx - cx0) + abs(qy - cy0) for (cx0, cy0) in target_cells)
                    heapq.heappush(pq, (ng + h, ng, qx, qy, nd))
        if goal_state is None:
            continue
        # reconstruct cell path
        cells = []
        st = goal_state
        while st is not None:
            cells.append((st[0], st[1]))
            st = parent[st]
        cells.reverse()
        full = [sb]
        # start port q to first grid point
        q0 = (cells[0][0] * step, cells[0][1] * step)
        full.append(q0)
        for cx, cy in cells[1:]:
            full.append((cx * step, cy * step))
        tname = target_cells[goal_cell]
        tb, tq = t_ports[tname]
        last = full[-1]
        # line from last grid point to target outside port, then boundary port
        if math.hypot(last[0] - tq[0], last[1] - tq[1]) > 0.5:
            full.append(tq)
        full.append(tb)
        # simplify collinear points and duplicates
        clean = []
        for p in full:
            if clean and math.hypot(p[0] - clean[-1][0], p[1] - clean[-1][1]) < 0.5:
                continue
            if len(clean) >= 2:
                a, b = clean[-2], clean[-1]
                if (abs((b[0] - a[0]) * (p[1] - b[1]) - (b[1] - a[1]) * (p[0] - b[0])) < 1e-6):
                    clean[-1] = p
                    continue
            clean.append(p)
        # verify no collision with other nodes on final path
        if not path_hits_boxes(clean, other_boxes, pad=2.0):
            return clean
    return None


def route_edges(nodes: List[Node], edges: List[Edge], layout: Dict[str, Any], info: Dict[str, Any]):
    W, H = layout["width"], layout["height"]
    direction = layout["direction"]
    style = layout["style"]
    node_map = {n.id: n for n in nodes}
    title_h = info.get("title_height", 0)
    mt = info["margins"]["top"]; mb = info["margins"]["bottom"]
    # detect opposite pairs
    und_pair: Dict[Tuple[str, str], List[int]] = {}
    for i, e in enumerate(edges):
        und_pair.setdefault(tuple(sorted((e.source, e.target))), []).append(i)
    # layer/row geometric bounds for gap-aware orthogonal lane routes
    def layer_nodes(li):
        return [n for n in nodes if getattr(n, "layer", None) == li]
    def col_right(li): return max((n.x + n.w for n in layer_nodes(li)), default=0.0)
    def col_left(li): return min((n.x for n in layer_nodes(li)), default=0.0)
    def row_bottom(li): return max((n.y + n.h for n in layer_nodes(li)), default=0.0)
    def row_top(li): return min((n.y for n in layer_nodes(li)), default=float(H))
    lane_counter = 0
    for i, e in enumerate(edges):
        s = node_map[e.source]; t = node_map[e.target]
        if s.id == t.id:
            pts = [(s.x + s.w * 0.72, s.y + 4.0), (s.x + s.w + 26, s.y - 10),
                   (s.x + s.w * 0.88, s.y - 42), (s.x + s.w * 0.62, s.y + 2)]
            e.points = pts; e.route = "self_loop"
            continue
        pair_key = tuple(sorted((s.id, t.id)))
        idxs = und_pair.get(pair_key, [])
        has_opposite = any(edges[j].source == e.target and edges[j].target == e.source for j in idxs if j != i)
        cs, ct = center_of(s), center_of(t)
        if has_opposite:
            a, b = sorted((s.id, t.id))
            na, nb = node_map[a], node_map[b]
            ca, cb = center_of(na), center_of(nb)
            dx2, dy2 = cb[0] - ca[0], cb[1] - ca[1]
            L2 = math.hypot(dx2, dy2) or 1.0
            px2, py2 = -dy2 / L2, dx2 / L2
            sign = 1.0 if e.source == a else -1.0
            mid = ((cs[0] + ct[0]) / 2.0, (cs[1] + ct[1]) / 2.0)
            ctrl = (mid[0] + px2 * 46.0 * sign, mid[1] + py2 * 46.0 * sign)
            p0 = boundary_point(s, ctrl)
            p1 = boundary_point(t, ctrl)
            e.points = bezier_points(p0, ctrl, p1, 26)
            e.route = "curved_pair"
            continue
        p0 = boundary_point(s, ct); p1 = boundary_point(t, cs)
        others = [box_of(n) for n in nodes if n.id not in (s.id, t.id)]
        straight_ok = not segment_hits_boxes(p0, p1, others, pad=2.0)
        need_outer = False
        if style == "layered":
            if direction in ("LR", "RL"):
                fwd = (t.x > s.x + s.w * 0.5) if direction == "LR" else (t.x < s.x + s.w * 0.5)
                if not fwd or abs((s.layer or 0) - (t.layer or 0)) > 1 or s.layer == t.layer:
                    need_outer = True
            else:
                fwd = (t.y > s.y + s.h * 0.5) if direction in ("TB",) else (t.y < s.y + s.h * 0.5)
                if not fwd or abs((s.layer or 0) - (t.layer or 0)) > 1 or s.layer == t.layer:
                    need_outer = True
        elif not straight_ok:
            need_outer = True
        if style == "circular":
            need_outer = False
        if need_outer and style == "layered":
            top = lane_counter % 2 == 0
            if direction in ("LR", "RL"):
                top_y = title_h + 18.0 + (lane_counter // 2) * 6.0
                bottom_y = H - mb + 14.0 + (lane_counter // 2) * 6.0
                lane_y = top_y if top else bottom_y
                # choose exit/entry side toward target horizontally
                to_right = t.x + t.w / 2.0 >= s.x + s.w / 2.0
                if abs(s.layer - t.layer) < 0.5:
                    if direction == "LR":
                        xs = col_right(s.layer) + 28.0; xt = xs
                        ps = (s.x + s.w, s.cy); pt = (t.x + t.w, t.cy)
                    else:
                        xs = col_left(s.layer) - 28.0; xt = xs
                        ps = (s.x, s.cy); pt = (t.x, t.cy)
                elif to_right:
                    xs = col_right(s.layer) + 28.0; xt = col_left(t.layer) - 28.0
                    ps = (s.x + s.w, s.cy); pt = (t.x, t.cy)
                else:
                    xs = col_left(s.layer) - 28.0; xt = col_right(t.layer) + 28.0
                    ps = (s.x, s.cy); pt = (t.x + t.w, t.cy)
                pts = [ps, (xs, ps[1]), (xs, lane_y), (xt, lane_y), (xt, pt[1]), pt]
            else:
                left_x = 20.0 + (lane_counter // 2) * 6.0
                right_x = W - 20.0 - (lane_counter // 2) * 6.0
                lane_x = left_x if top else right_x
                to_bottom = t.y + t.h / 2.0 >= s.y + s.h / 2.0
                if abs(s.layer - t.layer) < 0.5:
                    if direction == "TB":
                        ys = row_bottom(s.layer) + 28.0; yt = ys
                        ps = (s.cx if hasattr(s, 'cx') else s.x + s.w / 2.0, s.y + s.h)
                        pt = (t.x + t.w / 2.0, t.y + t.h)
                    else:
                        ys = row_top(s.layer) - 28.0; yt = ys
                        ps = (s.x + s.w / 2.0, s.y); pt = (t.x + t.w / 2.0, t.y)
                elif to_bottom:
                    ys = row_bottom(s.layer) + 28.0; yt = row_top(t.layer) - 28.0
                    ps = (s.x + s.w / 2.0, s.y + s.h); pt = (t.x + t.w / 2.0, t.y)
                else:
                    ys = row_top(s.layer) - 28.0; yt = row_bottom(t.layer) + 28.0
                    ps = (s.x + s.w / 2.0, s.y); pt = (t.x + t.w / 2.0, t.y + t.h)
                pts = [ps, (ps[0], ys), (lane_x, ys), (lane_x, yt), (pt[0], yt), pt]
            # ensure lane route not overlapping other nodes; if it does, fallback to A*
            if path_hits_boxes(pts, others, pad=3.0):
                ar = _astar_route(s, t, nodes, W, H)
                if ar:
                    pts = ar; e.route = "astar_orthogonal"
                else:
                    e.route = "outer_lane_fallback"
            else:
                e.route = "outer_lane_top" if top else "outer_lane_bottom"
                if direction in ("TB", "BT"):
                    e.route = "outer_lane_left" if top else "outer_lane_right"
            e.points = pts
            lane_counter += 1
        elif straight_ok:
            e.points = [p0, p1]; e.route = "straight"
        else:
            ar = _astar_route(s, t, nodes, W, H)
            if ar:
                e.points = ar; e.route = "astar_orthogonal"
            else:
                top = lane_counter % 2 == 0
                lane_y = (16 + (lane_counter // 2) * 7) if top else (H - 16 - (lane_counter // 2) * 7)
                p_start = (s.x + s.w / 2.0, s.y if top else s.y + s.h)
                p_end = (t.x + t.w / 2.0, t.y if top else t.y + t.h)
                e.points = [p_start, (p_start[0], lane_y), (p_end[0], lane_y), p_end]
                e.route = "outer_lane_fallback"
                lane_counter += 1


def place_edge_labels(nodes: List[Node], edges: List[Edge], W: int, H: int, fb: FontBook):
    node_boxes = [box_of(n) for n in nodes]
    placed: List[Box] = []
    for e in edges:
        if not e.label:
            continue
        font = fb.get(15, bold=False)
        tw = text_width(e.label, font); th = 15 * 1.25
        bw = tw + 14; bh = th + 8
        # choose longest segment
        segs = list(zip(e.points[:-1], e.points[1:]))
        if not segs:
            e.label_pos = None; continue
        seg = max(segs, key=lambda s: math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]))
        mx = (seg[0][0] + seg[1][0]) / 2.0; my = (seg[0][1] + seg[1][1]) / 2.0
        dx = seg[1][0] - seg[0][0]; dy = seg[1][1] - seg[0][1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        candidates = [(mx + nx * 18, my + ny * 18), (mx - nx * 18, my - ny * 18),
                      (mx + nx * 34, my + ny * 34), (mx - nx * 34, my - ny * 34),
                      (mx, my)]
        # also slide along segment if needed
        tdirx, tdiry = dx / L, dy / L
        for frac in (-0.25, 0.25, -0.4, 0.4):
            for sign in (1, -1):
                candidates.append((mx + nx * 18 * sign + tdirx * L * frac, my + ny * 18 * sign + tdiry * L * frac))
        best = None
        for cx, cy in candidates:
            bx = cx - bw / 2.0; by = cy - bh / 2.0
            b = (bx, by, bw, bh)
            if bx < 4 or by < 4 or bx + bw > W - 4 or by + bh > H - 4:
                continue
            if any(boxes_overlap(b, nb, pad=4.0) for nb in node_boxes):
                continue
            if any(boxes_overlap(b, pb, pad=2.0) for pb in placed):
                continue
            best = (cx, cy, b); break
        if best is None:
            best = (mx, my, (mx - bw / 2, my - bh / 2, bw, bh))
        e.label_pos = (best[0], best[1])
        placed.append(best[2])


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------

def draw_graph_png(nodes: List[Node], edges: List[Edge], layout: Dict[str, Any],
                   info: Dict[str, Any], title: str, fb: FontBook, out_path: str,
                   supersample: int = 2) -> Dict[str, Any]:
    W, H = layout["width"], layout["height"]
    S = max(1, int(supersample))
    img = Image.new("RGB", (W * S, H * S), BG_COLOR)
    d = ImageDraw.Draw(img)

    def sc(v: float) -> float:
        return v * S

    def sc_pt(p: Point) -> Tuple[float, float]:
        return (p[0] * S, p[1] * S)

    # Title
    if title:
        fs = 28 if W >= 1000 else 24
        font = fb.get(fs * S, bold=True)
        lines = wrap_text(title, fb.get(fs, bold=True), W - 150, max_lines=2)
        lh = fs * 1.28
        total_h = len(lines) * lh
        y = 22.0
        for ln in lines:
            tw = text_width(ln, fb.get(fs, bold=True))
            d.text((sc(W / 2.0), sc(y + lh / 2.0)), ln, fill=TEXT_COLOR, font=font, anchor="mm")
            y += lh
    # Edges first (so nodes cover stray joins)
    for e in edges:
        if len(e.points) < 2:
            continue
        pts = [sc_pt(p) for p in e.points]
        wline = max(1, int(round(LINE_WIDTH * S)))
        # shorten line ends under arrowheads
        draw_pts = list(pts)
        if not e.bidirectional:
            # shorten last segment slightly
            p_prev, p_end = draw_pts[-2], draw_pts[-1]
            dx = p_end[0] - p_prev[0]; dy = p_end[1] - p_prev[1]
            L = math.hypot(dx, dy) or 1.0
            trim = (ARROW_LEN - 2.0) * S
            draw_pts[-1] = (p_end[0] - dx / L * trim, p_end[1] - dy / L * trim)
        else:
            p0, p1 = draw_pts[0], draw_pts[1]
            dx = p1[0] - p0[0]; dy = p1[1] - p0[1]
            L = math.hypot(dx, dy) or 1.0
            trim = (ARROW_LEN - 2.0) * S
            draw_pts[0] = (p0[0] + dx / L * trim, p0[1] + dy / L * trim)
            p_prev, p_end = draw_pts[-2], draw_pts[-1]
            dx = p_end[0] - p_prev[0]; dy = p_end[1] - p_prev[1]
            L = math.hypot(dx, dy) or 1.0
            draw_pts[-1] = (p_end[0] - dx / L * trim, p_end[1] - dy / L * trim)
        d.line(draw_pts, fill=ARROW_COLOR, width=wline, joint="curve")
        # joint circles for crisp turns
        for q in draw_pts[1:-1]:
            r = wline / 2.0
            d.ellipse([q[0] - r, q[1] - r, q[0] + r, q[1] + r], fill=ARROW_COLOR)
        # arrowheads
        def arrow_head(tip: Point, frm: Point):
            dx = tip[0] - frm[0]; dy = tip[1] - frm[1]
            L = math.hypot(dx, dy) or 1.0
            ux, uy = dx / L, dy / L
            px, py = -uy, ux
            hl = ARROW_LEN * S; hw = ARROW_HALF_W * S
            base = (tip[0] - ux * hl, tip[1] - uy * hl)
            tri = [tip, (base[0] + px * hw, base[1] + py * hw), (base[0] - px * hw, base[1] - py * hw)]
            d.polygon(tri, fill=ARROW_COLOR)
        if e.bidirectional:
            arrow_head(pts[0], pts[1])
        arrow_head(pts[-1], pts[-2])
    # Nodes
    palette = info["palette"]
    inspect_nodes = []
    for n in nodes:
        fill, border = palette.get(n.id, ((232, 241, 251), (47, 111, 176)))
        x, y, w, h = n.x, n.y, n.w, n.h
        # subtle shadow
        sh = (x + 2.5, y + 3.0, w, h)
        _draw_shape(d, n.shape, (sc(sh[0]), sc(sh[1]), sc(sh[0] + sh[2]), sc(sh[1] + sh[3])),
                    fill=(226, 232, 240), outline=None, width=0, S=S)
        _draw_shape(d, n.shape, (sc(x), sc(y), sc(x + w), sc(y + h)), fill=fill, outline=border,
                    width=max(1, int(round(2.4 * S))), S=S)
        # text
        font = fb.get(n.font_size * S)
        lh = n.font_size * 1.28
        total_h = len(n.lines) * lh
        cy = y + h / 2.0 - total_h / 2.0 + lh / 2.0
        max_line_w = 0.0
        for ln in n.lines:
            tw = text_width(ln, fb.get(n.font_size))
            max_line_w = max(max_line_w, tw)
            d.text((sc(x + w / 2.0), sc(cy)), ln, fill=TEXT_COLOR, font=font, anchor="mm")
            cy += lh
        # text fit estimate (logical)
        if n.shape == "circle":
            inner_w = w * 0.70; inner_h = h * 0.70
        elif n.shape == "diamond":
            inner_w = w * 0.60; inner_h = h * 0.52
        elif n.shape == "hexagon":
            inner_w = w * 0.74; inner_h = h * 0.78
        else:
            inner_w = w - 12; inner_h = h - 8
        fits = max_line_w <= inner_w + 2 and total_h <= inner_h + 2
        inspect_nodes.append({"id": n.id, "label": n.label, "shape": n.shape, "x": round(x, 1), "y": round(y, 1),
                              "w": round(w, 1), "h": round(h, 1), "font_size": n.font_size,
                              "lines": n.lines, "text_fits": bool(fits), "max_line_width": round(max_line_w, 1)})
    # Edge labels on top
    for e in edges:
        if not e.label or e.label_pos is None:
            continue
        cx, cy = e.label_pos
        font = fb.get(15 * S)
        tw = text_width(e.label, fb.get(15))
        bw = tw + 14; bh = 15 * 1.25 + 8
        box = [sc(cx - bw / 2.0), sc(cy - bh / 2.0), sc(cx + bw / 2.0), sc(cy + bh / 2.0)]
        d.rounded_rectangle(box, radius=sc(5), fill=(255, 255, 255), outline=(226, 232, 240), width=max(1, int(S)))
        d.text((sc(cx), sc(cy)), e.label, fill=(51, 65, 85), font=font, anchor="mm")
    # Legend
    groups = info.get("legend_items") or []
    if groups:
        lx = 32.0; ly = H - 32.0
        font = fb.get(16 * S)
        for gi, g in enumerate(groups):
            fill, border = palette.get(next(n.id for n in nodes if n.group == g), ((232, 241, 251), (47, 111, 176)))
            tw = text_width(g, fb.get(16))
            d.rounded_rectangle([sc(lx), sc(ly - 9), sc(lx + 20), sc(ly + 9)], radius=sc(4), fill=fill,
                                outline=border, width=max(1, int(round(1.6 * S))))
            d.text((sc(lx + 27), sc(ly)), g, fill=TEXT_COLOR, font=font, anchor="lm")
            lx += 27 + tw + 26
    img = img.resize((W, H), Image.LANCZOS)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    img.save(out_path)
    return {"node_geometry": inspect_nodes}


def _draw_shape(d: ImageDraw.ImageDraw, shape: str, box: Sequence[float], fill, outline, width: int, S: int = 1):
    x0, y0, x1, y1 = [float(v) for v in box]
    w, h = x1 - x0, y1 - y0
    if shape == "circle":
        d.ellipse([x0, y0, x1, y1], fill=fill, outline=outline, width=width)
    elif shape == "diamond":
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        d.polygon([(cx, y0), (x1, cy), (cx, y1), (x0, cy)], fill=fill, outline=outline)
        if outline and width > 0:
            d.line([(cx, y0), (x1, cy), (cx, y1), (x0, cy), (cx, y0)], fill=outline, width=width)
    elif shape == "hexagon":
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        rx, ry = w / 2.0, h / 2.0
        pts = [(cx + rx * math.cos(math.pi / 3 * i), cy + ry * math.sin(math.pi / 3 * i)) for i in range(6)]
        d.polygon(pts, fill=fill, outline=outline)
        if outline and width > 0:
            d.line(pts + [pts[0]], fill=outline, width=width)
    elif shape == "pill":
        d.rounded_rectangle([x0, y0, x1, y1], radius=h / 2.0, fill=fill, outline=outline, width=width)
    else:
        radius = min(16.0 * S, h * 0.2)
        d.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill, outline=outline, width=width)


def audit_graph(nodes: List[Node], edges: List[Edge], layout: Dict[str, Any], info: Dict[str, Any],
                geom: Dict[str, Any], parsed: Dict[str, Any]) -> Dict[str, Any]:
    W, H = layout["width"], layout["height"]
    node_boxes = {n.id: box_of(n) for n in nodes}
    overlaps = []
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            if boxes_overlap(box_of(nodes[i]), box_of(nodes[j]), pad=-0.5):
                overlaps.append([nodes[i].id, nodes[j].id])
    inside = all(n.x >= -0.5 and n.y >= -0.5 and n.x + n.w <= W + 0.5 and n.y + n.h <= H + 0.5 for n in nodes)
    # edge occlusion by non-endpoint nodes
    occlusions = []
    for e in edges:
        if len(e.points) < 2:
            continue
        others = [box_of(n) for n in nodes if n.id not in (e.source, e.target)]
        if path_hits_boxes(e.points, others, pad=3.0):
            occlusions.append({"from": e.source, "to": e.target, "label": e.label})
    # edge label overlaps nodes
    label_overlap_nodes = []
    for e in edges:
        if not e.label or e.label_pos is None:
            continue
        font_w = len(e.label) * 15 * 0.62 + 14
        bh = 15 * 1.25 + 8
        b = (e.label_pos[0] - font_w / 2, e.label_pos[1] - bh / 2, font_w, bh)
        if any(boxes_overlap(b, box_of(n), pad=2.0) for n in nodes):
            label_overlap_nodes.append({"from": e.source, "to": e.target, "label": e.label})
    # expected relations match
    expected_pairs = []
    for e in parsed["edges"]:
        if e.bidirectional:
            expected_pairs.append((e.source, e.target, e.label, True))
        else:
            expected_pairs.append((e.source, e.target, e.label, False))
    actual_pairs = [(e.source, e.target, e.label, e.bidirectional) for e in edges]
    def norm_list(lst):
        return sorted([(str(a), str(b), clean_text(c), bool(d)) for a, b, c, d in lst])
    relations_match = norm_list(expected_pairs) == norm_list(actual_pairs)
    expected_node_ids = [n.id for n in parsed["nodes"]]
    actual_node_ids = [n.id for n in nodes]
    nodes_match = sorted(expected_node_ids) == sorted(actual_node_ids)
    text_fits = all(g["text_fits"] for g in geom.get("node_geometry", []))
    orientation = "landscape" if W > H * 1.05 else "portrait" if H > W * 1.05 else "square"
    orientation_ok = orientation == layout["orientation"]
    checks = {
        "all_nodes_present": bool(nodes_match),
        "all_relations_present": bool(relations_match),
        "all_node_labels_exact": all(clean_text(n.label) == clean_text(p.label) for n, p in zip(nodes, parsed["nodes"])),
        "node_count": len(nodes), "relation_count": len(edges),
        "expected_node_count": len(parsed["nodes"]), "expected_relation_count": len(parsed["edges"]),
        "node_overlaps": len(overlaps), "node_overlap_pairs": overlaps,
        "all_nodes_within_canvas": bool(inside),
        "all_node_text_fits": bool(text_fits),
        "edge_node_occlusions": len(occlusions), "occlusion_edges": occlusions,
        "edge_label_overlaps_nodes": len(label_overlap_nodes),
        "arrow_directions_match_input": bool(relations_match),
        "bidirectional_edges_rendered_with_two_heads": sum(1 for e in edges if e.bidirectional),
        "layout_orientation": orientation, "layout_target_orientation": layout["orientation"],
        "layout_orientation_matches_target": bool(orientation_ok),
        "layout_style": layout["style"], "flow_direction": layout["direction"],
        "canvas": [W, H],
        "edge_routes": {e.route: sum(1 for x in edges if x.route == e.route) for e in edges},
        "auto_created_nodes": parsed.get("auto_created_nodes", []),
        "font_path": info_font_path(info),
    }
    checks["passed"] = bool(
        checks["all_nodes_present"] and checks["all_relations_present"] and checks["all_node_labels_exact"]
        and checks["node_overlaps"] == 0 and checks["all_nodes_within_canvas"] and checks["all_node_text_fits"]
        and checks["edge_node_occlusions"] == 0 and checks["edge_label_overlaps_nodes"] == 0
        and checks["arrow_directions_match_input"] and checks["layout_orientation_matches_target"]
    )
    return checks


def info_font_path(info: Dict[str, Any]) -> str:
    return info.get("font_path", "")
