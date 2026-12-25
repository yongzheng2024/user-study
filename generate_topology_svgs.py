#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimalist SpecLens-style SVG generator for Topology + Concrete/Symbolic 6-Column RIBs.

Renders R1 (top-left), R2 (bottom-left), and R3 split into top-right & bottom-right blocks,
all sharing the uniform 6-column schema:
  prefix | nexthop | AS-len | LP | MED | comm

Includes two synchronized layers inside each SVG:
  - .rib-layer-concrete (default visible): Current Concrete RIB
  - .rib-layer-symbolic (toggled via UI button): Selective-Symbolic RIB highlighting cells
    that relax to '*' while keeping unchanged concrete cells untouched.
"""
import argparse
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

RIB_HEADERS = ["prefix", "nexthop", "AS-len", "LP", "MED", "comm"]
RIB_COL_WIDTHS = [122, 55, 48, 35, 40, 62]  # total = 362px


def _rect(x, y, w, h, fill, stroke="#101843", sw=1.0, rx=0, cls=""):
    extra = f' rx="{rx}" ry="{rx}"' if rx else ""
    c_attr = f' class="{cls}"' if cls else ""
    return f'<rect{c_attr} x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{extra}/>'


def _text(x, y, content, size=13.0, weight="normal", fill="#191919", anchor="start", mono=False):
    fam = "'Consolas', 'Courier New', monospace" if mono else "'Times New Roman', 'Liberation Serif', serif"
    s_txt = str(content)
    style = f"font-family:{fam};font-size:{size}px;font-weight:{weight};font-style:normal;fill:{fill};"
    # Render math subscript tokens like L_1, P_2, M_3 with explicit coordinates (zero <tspan> overlap across all SVG engines)
    if "_" in s_txt and len(s_txt.split("_")) == 2 and s_txt.split("_")[0].isalpha() and s_txt.split("_")[1].isdigit():
        base, sub = s_txt.split("_")
        sub_sz = max(9.2, round(size * 0.75, 1))
        sub_style = f"font-family:{fam};font-size:{sub_sz}px;font-weight:{weight};font-style:normal;fill:{fill};"
        bx = round(x - 3.0, 2) if anchor == "middle" else x
        sx = round(x + 4.9, 2) if anchor == "middle" else round(x + 8.4, 2)
        sy = round(y + 2.4, 2)
        return (
            f'<text x="{bx}" y="{y}" text-anchor="{anchor}" style="{style}">{escape(base)}</text>'
            f'<text x="{sx}" y="{sy}" text-anchor="{anchor}" style="{sub_style}">{escape(sub)}</text>'
        )
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" style="{style}">{escape(s_txt)}</text>'


def _line(x1, y1, x2, y2, stroke="#191919", sw=2.0):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}"/>'


def _poly(pts, fill="#fbfaf5", stroke="#888888", sw=0.55):
    p_str = " ".join(f"{x},{y}" for x, y in pts)
    return f'<polygon points="{p_str}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def _sym_star():
    """Soft 40%-tint pale yellow cell spec for concrete -> symbolic '*' relaxation."""
    return {
        "text": "*",
        "fg": "#a16207",
        "weight": "bold",
        "bg": "#fff6db",
        "diff": "sym",
    }


def _sym_var(symbol: str):
    """Soft 40%-tint pale yellow cell spec for shared ECMP symbolic variable (L_1, P_1, M_1)."""
    return {
        "text": symbol,
        "fg": "#a16207",
        "weight": "bold",
        "bg": "#fff6db",
        "diff": "sym",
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


def _draw_node(parts, x, y, w, h, name, asn, fill, pill=False):
    rx = 18 if pill else 0
    sw = 1.9 if pill else 1.35
    parts.append(_rect(x, y, w, h, fill=fill, stroke="#101843", sw=sw, rx=rx))
    cx = x + w / 2
    parts.append(_text(cx, y + 14.8, name, size=14.0, weight="bold", fill="#191919", anchor="middle"))
    parts.append(_text(cx, y + 30.2, asn, size=12.5, weight="bold", fill="#666666", anchor="middle"))


def _draw_origin_tag(parts, x, y, w, prefixes):
    row_h = 15.8
    for i, pfx in enumerate(prefixes):
        ry = y + i * row_h
        parts.append(f'<g class="svg-pfx-row" data-prefix="{escape(pfx)}">')
        parts.append(_rect(x, ry, w, row_h, fill="#fbfaf5", stroke="#888888", sw=0.5, cls="rib-cell-bg"))
        parts.append(_text(x + 5, ry + 12.0, pfx, size=12.2, weight="bold", fill="#191919"))
        parts.append("</g>")


def _draw_rib_table(parts, x, y, col_widths, headers, rows, pointer=None):
    hdr_h = 17.2
    row_h = 17.0
    total_w = sum(col_widths)
    if pointer:
        parts.append(_poly(pointer))

    cx = x
    for w, h_txt in zip(col_widths, headers):
        parts.append(_rect(cx, y, w, hdr_h, fill="#f1efe8", stroke="#888888", sw=0.5))
        parts.append(_text(cx + w / 2, y + 12.9, h_txt, size=12.8, weight="bold", fill="#191919", anchor="middle"))
        cx += w

    for r_idx, row in enumerate(rows):
        ry = y + hdr_h + r_idx * row_h
        fg = row.get("fg", "#191919")
        wt = row.get("weight", "normal")
        bg = row.get("bg", "#fbfaf5")
        row_diff = str(row.get("row_diff", "") or "")
        strike = bool(row.get("strikethrough", False))
        raw_pfx = row["cells"][0]["text"] if isinstance(row["cells"][0], dict) else str(row["cells"][0])
        parts.append(f'<g class="svg-pfx-row" data-prefix="{escape(raw_pfx)}">')
        cx = x
        for c_idx, (w, val) in enumerate(zip(col_widths, row["cells"])):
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
            parts.append(_rect(cx, ry, w, row_h, fill=c_bg, stroke="#888888", sw=0.48, cls=cell_cls))
            center = (c_idx > 0)
            tx = cx + w / 2 if center else cx + 5
            anc = "middle" if center else "start"
            txt_size = 14.5 if str(txt) == "*" else 13.0
            txt_y = (ry + 14.2) if str(txt) == "*" else (ry + 12.8)
            parts.append(_text(tx, txt_y, txt, size=txt_size, weight=c_wt, fill=c_fg, anchor=anc))
            cx += w
        if strike:
            sy = ry + 8.7
            parts.append(_line(x + 4, sy, x + total_w - 4, sy, stroke=fg, sw=1.25))
        parts.append(_rect(x, ry, total_w, row_h, fill="none", stroke="none", sw=1.5, cls="rib-row-outline"))
        parts.append("</g>")


def _layout_metrics(task_num: int):
    """Compute compact vertical geometry so RIB tables sit snugly near the topology."""
    hdr_h, row_h = 17.2, 17.0
    r1_h = hdr_h + 3 * row_h                      # 68.2px
    r3_top_rows = 4 if task_num == 1 else 2
    r3_top_h = hdr_h + r3_top_rows * row_h        # 85.2px (task 1) or 51.2px (task 2)
    top_band_bottom = 3 + max(r1_h, r3_top_h)     # 88.2 (task 1) or 71.2 (task 2)
    r1_y = round(top_band_bottom - r1_h, 1)
    r3_top_y = round(top_band_bottom - r3_top_h, 1)

    top_y = int(round(top_band_bottom + 11))      # snug 11px gap
    node_h = 36
    bot_y = top_y + node_h + 16
    mid_y = (top_y + bot_y) // 2

    # Bottom RIBs start snugly below R2 / ISP2 origin tags
    isp2_orig_bottom = (bot_y - 4 + 3 * 15.8) if task_num == 1 else (bot_y + 10 + 15.8)
    bot_band_top = int(round(max(bot_y + node_h + 11, isp2_orig_bottom + 6)))
    svg_h = int(round(bot_band_top + hdr_h + 4 * row_h + 3))
    return {
        "r1_y": r1_y,
        "r3_top_y": r3_top_y,
        "top_band_bottom": round(top_band_bottom, 1),
        "top_y": top_y,
        "mid_y": mid_y,
        "bot_y": bot_y,
        "node_h": node_h,
        "bot_band_top": bot_band_top,
        "svg_h": svg_h,
    }


def _draw_core(parts, task_num, top_y, mid_y, bot_y, h=36):
    isp_x, isp_w = 132, 72
    r12_x, r12_w = 242, 74
    r3_x, r3_w = 392, 74
    c_x, c_w = 540, 72

    half = h / 2.0
    # Links
    parts.append(_line(isp_x + isp_w, top_y + half, r12_x, top_y + half))
    parts.append(_line(isp_x + isp_w, bot_y + half, r12_x, bot_y + half))
    parts.append(_line(r12_x + r12_w / 2, top_y + h, r12_x + r12_w / 2, bot_y))
    parts.append(_line(r12_x + r12_w, top_y + half + 1, r3_x, mid_y + 12))
    parts.append(_line(r12_x + r12_w, bot_y + half - 1, r3_x, mid_y + h - 12))
    parts.append(_line(r3_x + r3_w, mid_y + 12, c_x, top_y + half + 1))
    parts.append(_line(r3_x + r3_w, mid_y + h - 12, c_x, bot_y + half - 1))

    # Routers (also slightly softer 85% pastel node fills)
    _draw_node(parts, isp_x, top_y, isp_w, h, "ISP1", "AS 400", "#bdd7ff", pill=False)
    _draw_node(parts, isp_x, bot_y, isp_w, h, "ISP2", "AS 500", "#a6dfbb", pill=False)
    _draw_node(parts, r12_x, top_y, r12_w, h, "R1", "AS 100", "#ffeac7", pill=True)
    _draw_node(parts, r12_x, bot_y, r12_w, h, "R2", "AS 200", "#ffeac7", pill=True)
    _draw_node(parts, r3_x, mid_y, r3_w, h, "R3", "AS 300", "#ffeac7", pill=True)
    _draw_node(parts, c_x, top_y, c_w, h, "C1", "AS 600", "#ffbfbf", pill=False)
    _draw_node(parts, c_x, bot_y, c_w, h, "C2", "AS 700", "#ffbfbf", pill=False)

    # Originated prefixes
    _draw_origin_tag(parts, 8, top_y + 2, 114, ["192.0.2.0/24", "198.51.100.0/24"])
    if task_num == 1:
        _draw_origin_tag(parts, 8, bot_y - 4, 114, ["192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"])
    else:
        _draw_origin_tag(parts, 8, bot_y + 10, 114, ["203.0.113.0/24"])

    _draw_origin_tag(parts, 622, top_y + 10, 126, ["192.168.128.0/24"])
    _draw_origin_tag(parts, 622, bot_y + 2, 126, ["192.168.128.0/24", "192.168.129.0/24"])


def _rib_data_for_task(task_num: int, symbolic: bool):
    s = _sym_star
    if task_num == 1:
        if not symbolic:
            r1 = [
                {"cells": ["192.0.2.0/24", "ISP1", "1", "100", "0", "400:100"]},
                {"cells": ["198.51.100.0/24", "ISP1", "1", "100", "0", "400:100"]},
                {"cells": ["203.0.113.0/24", "R2", "2", "100", "0", "500:200"]},
            ]
            r2 = [
                {"cells": ["192.0.2.0/24", "ISP2", "1", "100", "0", "500:200"]},
                {"cells": ["198.51.100.0/24", "ISP2", "1", "100", "0", "500:200"]},
                {"cells": ["203.0.113.0/24", "ISP2", "1", "100", "0", "500:200"]},
            ]
            r3_top = [
                {"cells": ["192.0.2.0/24", "R1", "2", "100", "0", "400:100"]},
                {"cells": ["192.0.2.0/24", "R2", "2", "100", "0", "500:200"]},
                {"cells": ["198.51.100.0/24", "R1", "2", "100", "0", "400:100"]},
                {"cells": ["198.51.100.0/24", "R2", "2", "100", "0", "500:200"]},
            ]
            r3_bot = [
                {"cells": ["203.0.113.0/24", "R2", "2", "100", "0", "500:200"]},
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-", "-"]},
                {"cells": ["192.168.129.0/24", "C2", "1", "100", "0", "-"]},
            ]
        else:
            # Tightened G_r1 & G_r2: unmodified upstream AS-len & comm stay concrete; LP/MED relax to '*'
            r1 = [
                {"cells": ["192.0.2.0/24", "ISP1", "1", s(), s(), "400:100"]},
                {"cells": ["198.51.100.0/24", "ISP1", "1", s(), s(), "400:100"]},
                {"cells": ["203.0.113.0/24", "R2", "2", s(), s(), "500:200"]},
            ]
            r2 = [
                {"cells": ["192.0.2.0/24", "ISP2", "1", s(), s(), "500:200"]},
                {"cells": ["198.51.100.0/24", "ISP2", "1", s(), s(), "500:200"]},
                {"cells": ["203.0.113.0/24", "ISP2", "1", s(), s(), "500:200"]},
            ]
            # G_r3 (modified=True): ECMP rows share symbolic (L_i, P_i, M_i) pairwise equality; comm is independent '*'
            v = _sym_var
            r3_top = [
                {"cells": ["192.0.2.0/24", "R1", v("L_1"), v("P_1"), v("M_1"), s()]},
                {"cells": ["192.0.2.0/24", "R2", v("L_1"), v("P_1"), v("M_1"), s()]},
                {"cells": ["198.51.100.0/24", "R1", v("L_2"), v("P_2"), v("M_2"), s()]},
                {"cells": ["198.51.100.0/24", "R2", v("L_2"), v("P_2"), v("M_2"), s()]},
            ]
            r3_bot = [
                _added_row(["203.0.113.0/24", "R1", "L_3", "P_3", "M_3", "*"]),
                {"cells": ["203.0.113.0/24", "R2", v("L_3"), v("P_3"), v("M_3"), s()]},
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-", "-"]},
                _deleted_row(["192.168.129.0/24", "C2", "1", "100", "0", "-"]),
            ]
    else:
        if not symbolic:
            r1 = [
                {"cells": ["192.0.2.0/24", "ISP1", "1", "100", "0", "400:100"]},
                {"cells": ["198.51.100.0/24", "ISP1", "1", "100", "0", "400:100"]},
                {"cells": ["203.0.113.0/24", "R2", "2", "100", "0", "200:100"]},
            ]
            r2 = [
                {"cells": ["192.0.2.0/24", "R1", "2", "100", "0", "400:100"]},
                {"cells": ["198.51.100.0/24", "R1", "2", "100", "0", "400:100"]},
                {"cells": ["203.0.113.0/24", "ISP2", "1", "100", "0", "500:200"]},
            ]
            r3_top = [
                {"cells": ["192.0.2.0/24", "R2", "3", "100", "0", "400:100"]},
                {"cells": ["198.51.100.0/24", "R2", "3", "100", "0", "400:100"]},
            ]
            r3_bot = [
                {"cells": ["203.0.113.0/24", "R2", "2", "100", "0", "500:200"]},
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-", "-"]},
                {"cells": ["192.168.129.0/24", "C2", "1", "100", "0", "-"]},
            ]
        else:
            # Tightened G_r1 & G_r2: unmodified upstream AS-len & comm stay concrete; LP/MED relax to '*'
            r1 = [
                {"cells": ["192.0.2.0/24", "ISP1", "1", s(), s(), "400:100"]},
                {"cells": ["198.51.100.0/24", "ISP1", "1", s(), s(), "400:100"]},
                {"cells": ["203.0.113.0/24", "R2", "2", s(), s(), "200:100"]},
            ]
            r2 = [
                {"cells": ["192.0.2.0/24", "R1", "2", s(), s(), "400:100"]},
                {"cells": ["198.51.100.0/24", "R1", "2", s(), s(), "400:100"]},
                {"cells": ["203.0.113.0/24", "ISP2", "1", s(), s(), "500:200"]},
            ]
            # G_r3 (modified=True): single-path rows use '*', ECMP 203.0.113.0/24 rows share (L_1, P_1, M_1)
            v = _sym_var
            r3_top = [
                {"cells": ["192.0.2.0/24", "R2", s(), s(), s(), s()]},
                {"cells": ["198.51.100.0/24", "R2", s(), s(), s(), s()]},
            ]
            r3_bot = [
                _added_row(["203.0.113.0/24", "R1", "L_1", "P_1", "M_1", "*"]),
                {"cells": ["203.0.113.0/24", "R2", v("L_1"), v("P_1"), v("M_1"), s()]},
                {"cells": ["192.168.128.0/24", "-", "-", "-", "-", "-"]},
                _deleted_row(["192.168.129.0/24", "C2", "1", "100", "0", "-"]),
            ]
    return r1, r2, r3_top, r3_bot


def _draw_all_ribs_layer(parts, task_num: int, symbolic: bool, m: dict):
    cls = "rib-layer rib-layer-symbolic" if symbolic else "rib-layer rib-layer-concrete"
    parts.append(f'<g class="{cls}">')
    r1_rows, r2_rows, r3_top_rows, r3_bot_rows = _rib_data_for_task(task_num, symbolic)

    top_bot = m["top_band_bottom"]
    bot_top = m["bot_band_top"]
    nh = m["node_h"]

    # 1. R1 RIB (Top-Left, pointing down to R1 at cx=279)
    _draw_rib_table(
        parts, x=8, y=m["r1_y"], col_widths=RIB_COL_WIDTHS, headers=RIB_HEADERS, rows=r1_rows,
        pointer=[(271, top_bot), (287, top_bot), (279, m["top_y"] - 1.5)],
    )

    # 2. R3 RIB — Top Block (Top-Right, pointing down to R3 at cx=429)
    _draw_rib_table(
        parts, x=386, y=m["r3_top_y"], col_widths=RIB_COL_WIDTHS, headers=RIB_HEADERS, rows=r3_top_rows,
        pointer=[(422, top_bot), (438, top_bot), (429, m["mid_y"] - 1.5)],
    )

    # 3. R2 RIB (Bottom-Left, pointing up to R2 at cx=279)
    _draw_rib_table(
        parts, x=8, y=bot_top, col_widths=RIB_COL_WIDTHS, headers=RIB_HEADERS, rows=r2_rows,
        pointer=[(271, bot_top), (287, bot_top), (279, m["bot_y"] + nh + 1.5)],
    )

    # 4. R3 RIB — Bottom Block (Bottom-Right, pointing up to R3 at cx=429)
    _draw_rib_table(
        parts, x=386, y=bot_top, col_widths=RIB_COL_WIDTHS, headers=RIB_HEADERS, rows=r3_bot_rows,
        pointer=[(422, bot_top), (438, bot_top), (429, m["mid_y"] + nh + 1.5)],
    )

    parts.append("</g>")


def build_full_svg(task_num: int) -> str:
    m = _layout_metrics(task_num)
    w, h = 756, m["svg_h"]
    parts = [
        f'<svg class="topo-svg-inline" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">',
        "<style>"
        ".rib-layer-symbolic{display:none;}"
        "svg.symbolic-mode .rib-layer-concrete{display:none;}"
        "svg.symbolic-mode .rib-layer-symbolic{display:inline;}"
        "</style>",
        _rect(0, 0, w, h, fill="#ffffff", stroke="none", sw=0),
    ]
    _draw_core(parts, task_num, m["top_y"], m["mid_y"], m["bot_y"], m["node_h"])
    _draw_all_ribs_layer(parts, task_num, symbolic=False, m=m)
    _draw_all_ribs_layer(parts, task_num, symbolic=True, m=m)
    parts.append("</svg>")
    return "\n".join(parts)


def build_mini_svg(task_num: int) -> str:
    w, h = 756, 108
    parts = [
        f'<svg class="topo-svg-mini" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">',
        _rect(0, 0, w, h, fill="#ffffff", stroke="none", sw=0),
    ]
    _draw_core(parts, task_num, top_y=8, mid_y=35, bot_y=62, h=36)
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
    print("Generated 6-column Concrete + Symbolic RIB topology SVGs.")


if __name__ == "__main__":
    main()
