#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimalist SpecLens-style SVG generator for Topology + Per-(Router, Prefix) Concrete/Symbolic RIBs.

Renders R1 (top-left), R2 (bottom-left), and R3 (top-right + optional bottom-right block),
all sharing the same columns:
  Prefix | Nexthop | Comm | LP | AS-Path

By default, every (router, prefix) group displays its Original Misconfigured Concrete RIB
(`.rib-row-concrete`). Clicking an object's functional subspec selectively switches only
that object's relevant (router, prefix) groups to `.rib-row-symbolic` (green added rows,
red strikethrough deleted rows, and gray 'any' values and pale-yellow constraints) while
dimming unrelated Concrete RIB rows.
"""
import argparse
from collections import OrderedDict
import math
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

RIB_HEADERS = ["Prefix", "Nexthop", "Comm", "LP", "AS-Path"]
RIB_COL_WIDTHS = [108, 54, 60, 44, 96]  # total = 362px
# Row data is authored as [prefix, nexthop, as-path, lp, comm]; display order is [prefix, nexthop, comm, lp, as-path]
RIB_CELL_ORDER = [0, 1, 4, 3, 2]
VALID_TOPO_NODES = {"ISP1", "ISP2", "R1", "R2", "R3", "C1", "C2"}

# Shared horizontal layout coordinates (58px balanced gaps across ISP-R1/R2, R1/R2-R3, and R3-C1/C2)
ISP_X, ISP_W = 132, 74
R12_X, R12_W = 264, 76
R3_X, R3_W = 398, 76
C_X, C_W = 532, 74


def _rect(x, y, w, h, fill, stroke="#101843", sw=1.0, rx=0, cls=""):
    extra = f' rx="{rx}" ry="{rx}"' if rx else ""
    c_attr = f' class="{cls}"' if cls else ""
    return f'<rect{c_attr} x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{extra}/>'


def _text(x, y, content, size=11.3, weight="500", fill="#1e293b", anchor="start", mono=False):
    fam = (
        "'Consolas', 'Courier New', monospace"
        if mono
        else "Inter, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', Arial, sans-serif"
    )
    w_norm = "650" if weight == "bold" else ("500" if weight == "normal" else str(weight))
    s_txt = str(content)
    style = (
        f"font-family:{fam};font-size:{size}px;font-weight:{w_norm};"
        f"font-style:normal;font-variant-numeric:tabular-nums;fill:{fill};"
    )
    if "_" in s_txt and len(s_txt.split("_")) == 2 and s_txt.split("_")[0].isalpha() and s_txt.split("_")[1].isdigit():
        base, sub = s_txt.split("_")
        sub_sz = max(8.8, round(size * 0.75, 1))
        sub_style = (
            f"font-family:{fam};font-size:{sub_sz}px;font-weight:{w_norm};"
            f"font-style:normal;font-variant-numeric:tabular-nums;fill:{fill};"
        )
        bx = round(x - 3.0, 2) if anchor == "middle" else x
        sx = round(x + 4.9, 2) if anchor == "middle" else round(x + 8.4, 2)
        sy = round(y + 2.4, 2)
        return (
            f'<text x="{bx}" y="{y}" text-anchor="{anchor}" style="{style}">{escape(base)}</text>'
            f'<text x="{sx}" y="{sy}" text-anchor="{anchor}" style="{sub_style}">{escape(sub)}</text>'
        )
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" style="{style}">{escape(s_txt)}</text>'


def _line(x1, y1, x2, y2, stroke="#b8c4d3", sw=2.2, cls="", attrs=""):
    c_attr = f' class="{cls}"' if cls else ""
    extra = f" {attrs}" if attrs else ""
    return f'<line{c_attr}{extra} x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round"/>'


def _poly(pts, fill="#fbfaf5", stroke="#9aa5b4", sw=0.6):
    p_str = " ".join(f"{x},{y}" for x, y in pts)
    return f'<polygon points="{p_str}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def _sym_cell(label: str):
    """Soft 40%-tint pale yellow cell spec for Expected RIB symbolic constraint (e.g. 'any 200 500', '≥100')."""
    return {
        "text": label,
        "fg": "#905407",
        "weight": "bold",
        "bg": "#fff6db",
        "diff": "sym",
    }


def _any_cell():
    """Muted gray 'any' cell: attribute left unconstrained by the clicked object's functional subspec."""
    return {
        "text": "any",
        "fg": "#64748b",
        "weight": "500",
        "bg": "#fbfaf5",
        "diff": "",
    }


def _added_row(cells):
    """Soft 40%-tint pale green added RIB row in target Symbolic RIB."""
    return {
        "fg": "#1f7a3f",
        "weight": "bold",
        "bg": "#eefbf2",
        "row_diff": "added",
        "cells": cells,
    }


def _deleted_row(cells):
    """Soft 40%-tint pale red deleted RIB row with strikethrough (original fields kept)."""
    return {
        "fg": "#c24141",
        "weight": "normal",
        "bg": "#fff0f0",
        "row_diff": "deleted",
        "strikethrough": True,
        "cells": cells,
    }


def _draw_node(parts, x, y, w, h, name, asn, fill, stroke="#b5b697", pill=False):
    rx = 12 if pill else 6
    sw = 1.6 if pill else 1.5
    parts.append(f'<g class="topo-node" data-node="{escape(name)}">')
    parts.append(
        f'<rect class="topo-node-halo" x="{round(x - 3.5, 2)}" y="{round(y - 3.5, 2)}" '
        f'width="{round(w + 7, 2)}" height="{round(h + 7, 2)}" '
        f'rx="{round(rx + 3.5, 2)}" ry="{round(rx + 3.5, 2)}" '
        f'fill="none" stroke="none" stroke-width="1.65" stroke-dasharray="4 3"/>'
    )
    parts.append(_rect(x, y, w, h, fill=fill, stroke=stroke, sw=sw, rx=rx, cls="topo-node-body"))
    cx = round(x + w / 2, 2)
    node_fam = "Inter, 'Segoe UI', Arial, sans-serif"
    name_style = f"font-family:{node_fam};font-size:14px;font-weight:700;fill:#203550;"
    asn_style = f"font-family:{node_fam};font-size:11.8px;font-weight:500;fill:#7e90a4;"
    parts.append(f'<text x="{cx}" y="{round(y + 15.4, 2)}" text-anchor="middle" style="{name_style}">{escape(name)}</text>')
    parts.append(f'<text x="{cx}" y="{round(y + 30.2, 2)}" text-anchor="middle" style="{asn_style}">{escape(asn)}</text>')
    parts.append("</g>")


def _draw_origin_tag(parts, router_name, x, y, w, prefixes):
    row_h = 15.8
    for i, pfx in enumerate(prefixes):
        ry = y + i * row_h
        parts.append(
            f'<g class="svg-pfx-row rib-origin-row" data-router="{escape(router_name)}" data-prefix="{escape(pfx)}">'
        )
        parts.append(_rect(x, ry, w, row_h, fill="#fbfaf5", stroke="#888888", sw=0.5, cls="rib-cell-bg"))
        parts.append(_text(x + 5, ry + 11.7, pfx, size=11.1, weight="600", fill="#1e293b"))
        parts.append("</g>")


def _raw_row_prefix(row) -> str:
    c0 = row["cells"][0]
    return c0["text"] if isinstance(c0, dict) else str(c0)


def _emit_single_rib_row_cells(parts, outline_parts, x, ry, col_widths, row):
    row_h = 17.0
    total_w = sum(col_widths)
    fg = row.get("fg", "#191919")
    wt = row.get("weight", "normal")
    bg = row.get("bg", "#fbfaf5")
    row_diff = str(row.get("row_diff", "") or "")
    strike = bool(row.get("strikethrough", False))

    if row_diff == "added":
        cell_stroke = "#86cfa0"
        cell_sw = 0.52
    elif row_diff == "deleted":
        cell_stroke = "#e9a2a2"
        cell_sw = 0.52
    else:
        cell_stroke = "#888888"
        cell_sw = 0.48

    cx = x
    display_cells = [row["cells"][i] for i in RIB_CELL_ORDER]
    for c_idx, (w, val) in enumerate(zip(col_widths, display_cells)):
        c_fg = fg
        c_wt = wt
        c_bg = bg
        diff_kind = row_diff
        txt = val
        if isinstance(val, dict):
            txt = val["text"]
            c_fg = val.get("fg", fg)
            c_wt = val.get("weight", wt)
            c_bg = val.get("bg", bg)
            d_val = val.get("diff", row_diff)
            diff_kind = "sym" if d_val is True else str(d_val or "")
        if diff_kind == "added":
            cell_cls = "rib-cell-bg rib-cell-added-diff"
        elif diff_kind == "deleted":
            cell_cls = "rib-cell-bg rib-cell-deleted-diff"
        elif diff_kind == "sym":
            cell_cls = "rib-cell-bg rib-cell-sym-diff"
        else:
            cell_cls = "rib-cell-bg"
        parts.append(_rect(cx, ry, w, row_h, fill=c_bg, stroke=cell_stroke, sw=cell_sw, cls=cell_cls))
        center = (c_idx > 0)
        tx = cx + w / 2 if center else cx + 5
        anc = "middle" if center else "start"
        s_val = str(txt)
        if c_idx > 0 and len(s_val) >= 13:
            txt_size = 10.6
            txt_y = ry + 12.1
        else:
            txt_size = 11.2
            txt_y = ry + 12.3
        parts.append(_text(tx, txt_y, txt, size=txt_size, weight=c_wt, fill=c_fg, anchor=anc))
        cx += w
    if strike:
        sy = ry + 8.7
        parts.append(_line(x + 4, sy, x + total_w - 4, sy, stroke=fg, sw=1.25))

    if row_diff == "added":
        outline_parts.append((
            1,
            _rect(
                round(x + 0.35, 2), round(ry + 0.35, 2),
                round(total_w - 0.7, 2), round(row_h - 0.7, 2),
                fill="none", stroke="#2e8540", sw=1.15, rx=1.0,
                cls="rib-row-outline rib-row-outline-added",
            ),
        ))
    elif row_diff == "deleted":
        outline_parts.append((
            1,
            _rect(
                round(x + 0.35, 2), round(ry + 0.35, 2),
                round(total_w - 0.7, 2), round(row_h - 0.7, 2),
                fill="none", stroke="#d9383a", sw=1.15, rx=1.0,
                cls="rib-row-outline rib-row-outline-deleted",
            ),
        ))
    else:
        outline_parts.append((
            0,
            _rect(
                x, ry, total_w, row_h,
                fill="none", stroke="none", sw=0.7,
                cls="rib-row-outline rib-row-outline-normal",
            ),
        ))


def _draw_rib_table_dual(parts, router_name, x, y, col_widths, headers, concrete_rows, symbolic_rows, pointer=None, show_header=True, object_groups=None):
    if not concrete_rows and not symbolic_rows:
        return
    hdr_h = 17.2 if show_header else 0.0
    row_h = 17.0
    if pointer:
        parts.append(_poly(pointer))

    if show_header:
        cx = x
        for w, h_txt in zip(col_widths, headers):
            parts.append(_rect(cx, y, w, hdr_h, fill="#f1efe8", stroke="#888888", sw=0.5))
            parts.append(_text(cx + w / 2, y + 12.3, h_txt, size=11.3, weight="650", fill="#1e293b", anchor="middle"))
            cx += w

    def _emit_grouped(rows, mode_cls, obj_id="", only_prefixes=None):
        by_pfx = OrderedDict()
        for r_idx, row in enumerate(rows):
            if "prefix" in row and row["prefix"] is None:
                parts.append(f'<g class="rib-row-empty" data-router="{escape(router_name)}">')
                _emit_single_rib_row_cells(parts, [], x, y + hdr_h + r_idx * row_h, col_widths, row)
                parts.append("</g>")
                continue
            pfx = row.get("prefix") or _raw_row_prefix(row)
            by_pfx.setdefault(pfx, []).append((r_idx, row))
        for pfx, indexed_rows in by_pfx.items():
            if only_prefixes is not None and pfx not in only_prefixes:
                continue
            obj_attr = f' data-obj="{escape(obj_id)}"' if mode_cls == "rib-row-symbolic" else ""
            kept_hops, added_hops, deleted_hops = [], [], []
            for _, row in indexed_rows:
                nh_raw = row["cells"][1]
                nh = nh_raw["text"] if isinstance(nh_raw, dict) else str(nh_raw)
                if nh not in VALID_TOPO_NODES:
                    continue
                rdiff = str(row.get("row_diff", "") or "")
                if rdiff == "added":
                    if nh not in added_hops:
                        added_hops.append(nh)
                elif rdiff == "deleted":
                    if nh not in deleted_hops:
                        deleted_hops.append(nh)
                else:
                    if nh not in kept_hops:
                        kept_hops.append(nh)
            hop_attrs = ""
            if kept_hops:
                hop_attrs += f' data-hops="{escape(",".join(kept_hops))}"'
            if added_hops:
                hop_attrs += f' data-added-hops="{escape(",".join(added_hops))}"'
            if deleted_hops:
                hop_attrs += f' data-deleted-hops="{escape(",".join(deleted_hops))}"'
            parts.append(
                f'<g class="svg-pfx-row {mode_cls}" data-router="{escape(router_name)}" data-prefix="{escape(pfx)}"{obj_attr}{hop_attrs}>'
            )
            outline_parts = []
            for r_idx, row in indexed_rows:
                ry = y + hdr_h + r_idx * row_h
                _emit_single_rib_row_cells(parts, outline_parts, x, ry, col_widths, row)
            for _, outline_svg in sorted(outline_parts, key=lambda item: item[0]):
                parts.append(outline_svg)
            parts.append("</g>")

    _emit_grouped(concrete_rows, "rib-row-concrete")
    _emit_grouped(symbolic_rows, "rib-row-symbolic")
    for oid, full_rows, prefixes in (object_groups or []):
        _emit_grouped(full_rows, "rib-row-symbolic", obj_id=oid, only_prefixes=set(prefixes))


def _layout_metrics(task_num: int):
    """Align top RIB headers (R1 & R3-top), align bottom RIB row-1 without repeating headers, and keep balanced air to routers."""
    hdr_h, row_h = 17.2, 17.0
    if task_num == 1:
        r1_rows = 3
        r3_top_rows = 4
        bot_max_rows = 3  # R2 has 3 rows, R3 bottom has max 2 rows in Expected RIB mode
    else:
        r1_rows = 2
        r3_top_rows = 2
        bot_max_rows = 2  # R2 has 2 rows, R3 only needs top table

    top_rib_y = 4.0
    r1_bottom = round(top_rib_y + hdr_h + r1_rows * row_h, 1)
    r3_top_bottom = round(top_rib_y + hdr_h + r3_top_rows * row_h, 1)
    top_band_bottom = max(r1_bottom, r3_top_bottom)

    topo_gap = 20
    top_y = int(round(top_band_bottom + topo_gap))
    node_h = 38
    bot_y = top_y + node_h + 34
    mid_y = (top_y + bot_y) // 2

    if task_num == 1:
        orig_bottom = bot_y - 4 + 3 * 15.8  # ISP2 has 3 origin prefixes
    else:
        orig_bottom = bot_y + 3 + 2 * 15.8  # C2 has 2 origin prefixes
    bot_band_top = int(round(max(bot_y + node_h + topo_gap, orig_bottom + 14)))
    # Bottom RIB tables omit repeated header row (first data rows align across R2 & R3-bottom)
    svg_h = int(round(bot_band_top + bot_max_rows * row_h + 4))
    return {
        "r1_y": top_rib_y,
        "r3_top_y": top_rib_y,
        "r1_bottom": r1_bottom,
        "r3_top_bottom": r3_top_bottom,
        "top_band_bottom": round(top_band_bottom, 1),
        "top_y": top_y,
        "mid_y": mid_y,
        "bot_y": bot_y,
        "node_h": node_h,
        "bot_band_top": bot_band_top,
        "svg_h": svg_h,
    }


def _draw_links(parts, edges):
    # Links layer (drawn behind router nodes; 'X' diagonals meet cleanly behind R3's center)
    parts.append('<g class="topo-links-layer">')
    for a, b, (lx1, ly1, lx2, ly2), _, _ in edges:
        edge_key = f"{a}:{b}"
        parts.append(_line(lx1, ly1, lx2, ly2, stroke="#b8c4d3", sw=2.2, cls="topo-link-base", attrs=f'data-edge="{edge_key}"'))

    for a, b, (lx1, ly1, lx2, ly2), (vx1, vy1, vx2, vy2), compact in edges:
        edge_key = f"{a}:{b}"
        midx = round((vx1 + vx2) / 2.0, 2)
        midy = round((vy1 + vy2) / 2.0, 2)
        arrow_d = "M-4.2 -4.9 4.2 0 -4.2 4.9" if compact else "M-4.6 -5.3 4.6 0 -4.6 5.3"
        arrow_sw = "2.65" if compact else "2.75"
        for u, v, dx, dy in (
            (a, b, vx2 - vx1, vy2 - vy1),
            (b, a, vx1 - vx2, vy1 - vy2),
        ):
            ang = round(math.degrees(math.atan2(dy, dx)), 2)
            parts.append(
                f'<g class="topo-link-dir" data-dir="{u}:{v}" data-edge="{edge_key}">'
                f'<line class="topo-link-active" x1="{lx1}" y1="{ly1}" x2="{lx2}" y2="{ly2}" '
                f'stroke="#2763ca" stroke-width="3.5" stroke-linecap="round"/>'
                f'<path class="topo-link-arrow" d="{arrow_d}" fill="none" stroke="#2763ca" '
                f'stroke-width="{arrow_sw}" stroke-linejoin="round" stroke-linecap="round" '
                f'transform="translate({midx},{midy}) rotate({ang})"/>'
                f"</g>"
            )
    parts.append("</g>")


def _draw_core(parts, task_num, top_y, mid_y, bot_y, h=38):
    isp_x, isp_w = ISP_X, ISP_W
    r12_x, r12_w = R12_X, R12_W
    r3_x, r3_w = R3_X, R3_W   # center = 436, equidistant between R1/R2 right (340) and C1/C2 left (532)
    c_x, c_w = C_X, C_W

    cy_top = round(top_y + h / 2.0, 2)
    cy_mid = round(mid_y + h / 2.0, 2)
    cy_bot = round(bot_y + h / 2.0, 2)
    r3_cx = round(r3_x + r3_w / 2.0, 2)
    r12_cx = round(r12_x + r12_w / 2.0, 2)
    r12_right = r12_x + r12_w
    isp_right = isp_x + isp_w
    r3_left = r3_x
    r3_right = r3_x + r3_w

    # Visible intersections at R3 left/right edges for collinear 'X' links meeting at (r3_cx, cy_mid)
    t_l = (r3_left - r12_right) / float(r3_cx - r12_right)
    t_r = (r3_right - r3_cx) / float(c_x - r3_cx)
    r1_r3_vy = round(cy_top + t_l * (cy_mid - cy_top), 2)
    r2_r3_vy = round(cy_bot + t_l * (cy_mid - cy_bot), 2)
    r3_c1_vy = round(cy_mid + t_r * (cy_top - cy_mid), 2)
    r3_c2_vy = round(cy_mid + t_r * (cy_bot - cy_mid), 2)

    edges = [
        # (node_a, node_b, full_line_pts, visible_seg_pts, compact_arrow)
        ("ISP1", "R1", (isp_right, cy_top, r12_x, cy_top), (isp_right, cy_top, r12_x, cy_top), False),
        ("ISP2", "R2", (isp_right, cy_bot, r12_x, cy_bot), (isp_right, cy_bot, r12_x, cy_bot), False),
        ("R1", "R2", (r12_cx, top_y + h, r12_cx, bot_y), (r12_cx, top_y + h, r12_cx, bot_y), True),
        ("R1", "R3", (r12_right, cy_top, r3_cx, cy_mid), (r12_right, cy_top, r3_left, r1_r3_vy), False),
        ("R2", "R3", (r12_right, cy_bot, r3_cx, cy_mid), (r12_right, cy_bot, r3_left, r2_r3_vy), False),
        ("R3", "C1", (r3_cx, cy_mid, c_x, cy_top), (r3_right, r3_c1_vy, c_x, cy_top), False),
        ("R3", "C2", (r3_cx, cy_mid, c_x, cy_bot), (r3_right, r3_c2_vy, c_x, cy_bot), False),
    ]

    _draw_links(parts, edges)

    # Routers layer (SpecLoom-Task-Layout palette: ISP mint, Core R ivory pill, Customer warm peach)
    parts.append('<g class="topo-nodes-layer">')
    _draw_node(parts, isp_x, top_y, isp_w, h, "ISP1", "AS 400", "#d9f1e5", stroke="#61b892", pill=False)
    _draw_node(parts, isp_x, bot_y, isp_w, h, "ISP2", "AS 500", "#d9f1e5", stroke="#61b892", pill=False)
    _draw_node(parts, r12_x, top_y, r12_w, h, "R1", "AS 100", "#f7f6eb", stroke="#b5b697", pill=True)
    _draw_node(parts, r12_x, bot_y, r12_w, h, "R2", "AS 200", "#f7f6eb", stroke="#b5b697", pill=True)
    _draw_node(parts, r3_x, mid_y, r3_w, h, "R3", "AS 300", "#f7f6eb", stroke="#b5b697", pill=True)
    _draw_node(parts, c_x, top_y, c_w, h, "C1", "AS 600", "#ffecd0", stroke="#e5a463", pill=False)
    _draw_node(parts, c_x, bot_y, c_w, h, "C2", "AS 700", "#ffecd0", stroke="#e5a463", pill=False)
    parts.append("</g>")

    if task_num == 1:
        _draw_origin_tag(parts, "ISP1", 8, top_y + 3, 115, ["192.0.2.0/24", "198.51.100.0/24"])
        _draw_origin_tag(parts, "ISP2", 8, bot_y - 4, 115, ["192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"])
    else:
        _draw_origin_tag(parts, "C1", 615, top_y + 11, 125, ["192.168.128.0/24"])
        _draw_origin_tag(parts, "C2", 615, bot_y + 3, 125, ["192.168.128.0/24", "192.168.129.0/24"])


def _rib_data_for_task(task_num: int, symbolic: bool):
    sc = _sym_cell
    if task_num == 1:
        r1 = [
            {"cells": ["192.0.2.0/24", "ISP1", "400", "100", "400:100"]},
            {"cells": ["198.51.100.0/24", "ISP1", "400", "100", "400:100"]},
            {"cells": ["203.0.113.0/24", "R2", "200 500", "100", "500:200"]},
        ]
        r2 = [
            {"cells": ["192.0.2.0/24", "ISP2", "500", "100", "500:200"]},
            {"cells": ["198.51.100.0/24", "ISP2", "500", "100", "500:200"]},
            {"cells": ["203.0.113.0/24", "ISP2", "500", "100", "500:200"]},
        ]
        r3_top = [
            {"cells": ["192.0.2.0/24", "R1", "100 400", "100", "400:100"]},
            {"cells": ["192.0.2.0/24", "R2", "200 500", "100", "500:200"]},
            {"cells": ["198.51.100.0/24", "R1", "100 400", "100", "400:100"]},
            {"cells": ["198.51.100.0/24", "R2", "200 500", "100", "500:200"]},
        ]
        if not symbolic:
            r3_bot = [
                {"cells": ["203.0.113.0/24", "R2", "200 500", "100", "500:200"]},
            ]
        else:
            r3_bot = [
                _added_row(["203.0.113.0/24", "R1", "100 200 500", "100", "500:200"]),
                {"cells": ["203.0.113.0/24", "R2", sc("any 200 500"), "100", "500:200"]},
            ]
    else:
        if not symbolic:
            r1 = [
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-"]},
                {"cells": ["192.168.129.0/24", "R3", "300 700", "100", "-"]},
            ]
            r2 = [
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-"]},
                {"cells": ["192.168.129.0/24", "R3", "300 700", "100", "-"]},
            ]
            r3_top = [
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-"]},
                {"cells": ["192.168.129.0/24", "C2", "700", "100", "-"]},
            ]
            r3_bot = []
        else:
            r1 = [
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-"]},
                _deleted_row(["192.168.129.0/24", "R3", "300 700", "100", "-"]),
            ]
            r2 = [
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-"]},
                _deleted_row(["192.168.129.0/24", "R3", "300 700", "100", "-"]),
            ]
            r3_top = [
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-"]},
                _deleted_row(["192.168.129.0/24", "C2", "700", "100", "-"]),
            ]
            r3_bot = []
    return r1, r2, r3_top, r3_bot


def _object_rib_overrides(task_num: int):
    """Per-object Expected RIB: only cells directly decided by the clicked object follow its outRoute subspec.

    Cells left unconstrained -> gray 'any'; changed / inequality constraints -> yellow; all other cells stay concrete.
    Row cells are authored as [prefix, nexthop, as-path, lp, comm].
    """
    sc = _sym_cell
    an = _any_cell
    if task_num != 1:
        return {}
    return {
        "r3:route_map:R3_IN_FROM_R2": {
            "r3_top": {
                "192.0.2.0/24": [
                    {"cells": ["192.0.2.0/24", "R1", "100 400", "100", "400:100"]},
                    {"cells": ["192.0.2.0/24", "R2", "200 500", "100", an()]},
                ],
                "198.51.100.0/24": [
                    {"cells": ["198.51.100.0/24", "R1", "100 400", "100", "400:100"]},
                    {"cells": ["198.51.100.0/24", "R2", "200 500", "100", an()]},
                ],
            },
            "r3_bot": {
                "203.0.113.0/24": [
                    _added_row(["203.0.113.0/24", "R1", "100 200 500", "100", "500:200"]),
                    {"cells": ["203.0.113.0/24", "R2", sc("any 200 500"), "100", an()]},
                ],
            },
        },
        "r2:route_map:R2_IN_FROM_ISP2": {
            "r2": {
                "192.0.2.0/24": [{"cells": ["192.0.2.0/24", "ISP2", "500", sc("≥100"), "500:200"]}],
                "198.51.100.0/24": [{"cells": ["198.51.100.0/24", "ISP2", "500", sc("≥100"), "500:200"]}],
                "203.0.113.0/24": [{"cells": ["203.0.113.0/24", "ISP2", "500", an(), "500:200"]}],
            },
        },
        "r1:route_map:R1_IN_FROM_ISP1": {
            "r1": {
                "192.0.2.0/24": [{"cells": ["192.0.2.0/24", "ISP1", "400", sc("≥100"), "400:100"]}],
                "198.51.100.0/24": [{"cells": ["198.51.100.0/24", "ISP1", "400", sc("≥100"), "400:100"]}],
            },
        },
    }


def _build_object_groups(task_num: int, table_key: str, concrete_rows):
    """Return [(oid, full_rows, overridden_prefixes)] for one RIB table."""
    groups = []
    for oid, tables in _object_rib_overrides(task_num).items():
        ov = tables.get(table_key)
        if not ov:
            continue
        full_rows, seen = [], set()
        for row in concrete_rows:
            pfx = _raw_row_prefix(row)
            if pfx in ov:
                if pfx not in seen:
                    full_rows.extend(ov[pfx])
                    seen.add(pfx)
            else:
                full_rows.append(row)
        for pfx, rows in ov.items():
            if pfx not in seen:
                full_rows.extend(rows)
        groups.append((oid, full_rows, list(ov.keys())))
    return groups


def _draw_all_ribs_dual(parts, task_num: int, m: dict):
    c_r1, c_r2, c_r3_top, c_r3_bot = _rib_data_for_task(task_num, symbolic=False)
    s_r1, s_r2, s_r3_top, s_r3_bot = _rib_data_for_task(task_num, symbolic=True)

    r1_bot = m["r1_bottom"]
    r3_top_bot = m["r3_top_bottom"]
    bot_top = m["bot_band_top"]
    nh = m["node_h"]
    r12_cx = R12_X + R12_W // 2
    r3_cx = R3_X + R3_W // 2

    # 1. R1 RIB (Top-Left, header aligned with R3 top)
    _draw_rib_table_dual(
        parts, router_name="R1", x=8, y=m["r1_y"], col_widths=RIB_COL_WIDTHS, headers=RIB_HEADERS,
        concrete_rows=c_r1, symbolic_rows=s_r1,
        pointer=[(r12_cx - 8, r1_bot), (r12_cx + 8, r1_bot), (r12_cx, m["top_y"] - 2.0)],
        show_header=True,
        object_groups=_build_object_groups(task_num, "r1", c_r1),
    )

    # 2. R3 RIB — Top Block (Top-Right, header aligned with R1)
    _draw_rib_table_dual(
        parts, router_name="R3", x=386, y=m["r3_top_y"], col_widths=RIB_COL_WIDTHS, headers=RIB_HEADERS,
        concrete_rows=c_r3_top, symbolic_rows=s_r3_top,
        pointer=[(r3_cx - 8, r3_top_bot), (r3_cx + 8, r3_top_bot), (r3_cx, m["mid_y"] - 2.0)],
        show_header=True,
        object_groups=_build_object_groups(task_num, "r3_top", c_r3_top),
    )

    # 3. R2 RIB (Bottom-Left, no repeated header; row 1 aligned with R3 bottom)
    _draw_rib_table_dual(
        parts, router_name="R2", x=8, y=bot_top, col_widths=RIB_COL_WIDTHS, headers=RIB_HEADERS,
        concrete_rows=c_r2, symbolic_rows=s_r2,
        pointer=[(r12_cx - 8, bot_top), (r12_cx + 8, bot_top), (r12_cx, m["bot_y"] + nh + 2.0)],
        show_header=False,
        object_groups=_build_object_groups(task_num, "r2", c_r2),
    )

    # 4. R3 RIB — Bottom Block (Bottom-Right, no repeated header; row 1 aligned with R2)
    if c_r3_bot or s_r3_bot:
        _draw_rib_table_dual(
            parts, router_name="R3", x=386, y=bot_top, col_widths=RIB_COL_WIDTHS, headers=RIB_HEADERS,
            concrete_rows=c_r3_bot, symbolic_rows=s_r3_bot,
            pointer=[(r3_cx - 8, bot_top), (r3_cx + 8, bot_top), (r3_cx, m["mid_y"] + nh + 2.0)],
            show_header=False,
            object_groups=_build_object_groups(task_num, "r3_bot", c_r3_bot),
        )


def build_full_svg(task_num: int) -> str:
    m = _layout_metrics(task_num)
    w, h = 756, m["svg_h"]
    parts = [
        f'<svg class="topo-svg-inline" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">',
        "<style>"
        ".rib-row-symbolic{display:none;}"
        ".rib-row-concrete.rib-sym-hidden{display:none;}"
        ".rib-row-symbolic.rib-sym-active{display:inline;}"
        ".topo-link-dir{display:none;}"
        "</style>",
        _rect(0, 0, w, h, fill="#ffffff", stroke="none", sw=0),
    ]
    _draw_core(parts, task_num, m["top_y"], m["mid_y"], m["bot_y"], m["node_h"])
    _draw_all_ribs_dual(parts, task_num, m=m)
    parts.append("</svg>")
    return "\n".join(parts)


def build_mini_svg(task_num: int) -> str:
    w, h = 756, 122
    parts = [
        f'<svg class="topo-svg-mini" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">',
        "<style>.topo-link-dir{display:none;}</style>",
        _rect(0, 0, w, h, fill="#ffffff", stroke="none", sw=0),
    ]
    _draw_core(parts, task_num, top_y=6, mid_y=41, bot_y=76, h=38)
    parts.append("</svg>")
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", type=Path, default=BASE_DIR)
    args = ap.parse_args()
    out_base = args.output_dir.resolve()
    for task_num in (1, 2):
        qdir = out_base / f"question{task_num}"
        qdir.mkdir(parents=True, exist_ok=True)
        full_svg = build_full_svg(task_num)
        mini_svg = build_mini_svg(task_num)
        ET.fromstring(full_svg)
        ET.fromstring(mini_svg)
        (qdir / "0_network-topology.svg").write_text(full_svg, encoding="utf-8")
        (qdir / "0_network-topology-mini.svg").write_text(mini_svg, encoding="utf-8")
    print("Generated per-(router, prefix) Concrete + Symbolic RIB topology SVGs.")


if __name__ == "__main__":
    main()
