#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimalist SpecLoom User-Study Interface Generator with Prefix-Driven Repair & Joint Subspecs."""

import argparse
from html import escape as html_escape
import json
import re
import sys
from pathlib import Path

INTERFACE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(INTERFACE_DIR))
import generate_topology_svgs as topo_gen  # noqa: E402

INDEX_TEMPLATE = INTERFACE_DIR / "templates" / "index.html"


def highlight_translation_text(text: str, is_output: bool = True) -> str:
    """Apply SpecLens's exact keyword coloring to tooltip translation text, graying out default/unchanged attributes."""
    if not text:
        return text
    if text.startswith("{gray}") and "{/gray}" not in text:
        return f'<span class="subspec-default-op">{html_escape(text[6:])}</span>'

    raw_placeholders = []

    def _stash_inline_gray(match):
        key = f"__INLGRAY_{len(raw_placeholders)}__"
        raw_placeholders.append(f'<span class="subspec-default-op">{html_escape(match.group(1))}</span>')
        return key

    pre = re.sub(r"\{gray\}(.*?)(?:\{/gray\}|$)", _stash_inline_gray, text)
    h = html_escape(pre)
    placeholders = []

    def _stash_default(match):
        key = f"__DEFOP_{len(placeholders)}__"
        placeholders.append(f'<span class="subspec-default-op">{match.group(0)}</span>')
        return key

    # Combined default LP=100 + MED=0 line first (so the separator comma is also gray), then individual default ops
    default_patterns = [
        r"Local-Preference\s*(?:=|应为)\s*100\b\s*[,，]\s*MED\s*(?:=|应为)\s*0\b",
        r"AS-path\s+前置扩展，长度应为\s+0\b",
        r"AS-path\s+prepend\s+length\s*=\s*0\b",
        r"Local-Preference\s*(?:=|应为)\s*100\b",
        r"\bLP\s*(?:=|应为)\s*100\b",
        r"\bMED\s*(?:=|应为)\s*0\b",
    ]
    for pat in default_patterns:
        h = re.sub(pat, _stash_default, h, flags=re.IGNORECASE)

    h = re.sub(r"\b(permit|deny|true|false)\b", r'<span style="color: #ff8800; font-weight: 900;">\1</span>', h, flags=re.IGNORECASE)
    h = re.sub(r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?:/\d{1,2})?)", r'<span style="color: #0080ff; font-weight: 900;">\1</span>', h)
    h = re.sub(r"(\d+:\d+)", r'<span style="color: #0080ff; font-weight: 900;">\1</span>', h)
    if is_output:
        h = re.sub(
            r"\b(AS-len\s*(?:=|应为)\s*)([A-Za-z]\s*[+-]\s*\d+|\d+|[A-Za-z])\b",
            r'\1<span style="color: #16a34a; font-weight: 900;">\2</span>',
            h,
            flags=re.IGNORECASE,
        )
    h = re.sub(r"(AS-path\s+前置扩展，长度应为\s+)(\d+)", r'\1<span style="color: #16a34a; font-weight: 900;">\2</span>', h)
    h = re.sub(r"(AS-path\s+prepend\s+length\s*=\s*)(\d+)", r'\1<span style="color: #16a34a; font-weight: 900;">\2</span>', h, flags=re.IGNORECASE)
    h = re.sub(r"(Local-Preference\s*(?:=|应为)\s*)(\d+)", r'\1<span style="color: #16a34a; font-weight: 900;">\2</span>', h, flags=re.IGNORECASE)
    h = re.sub(r"\b(LP\s*(?:=|应为)\s*)(\d+)", r'\1<span style="color: #16a34a; font-weight: 900;">\2</span>', h, flags=re.IGNORECASE)
    h = re.sub(r"\b(MED\s*(?:=|应为)\s*)(\d+)", r'\1<span style="color: #16a34a; font-weight: 900;">\2</span>', h, flags=re.IGNORECASE)

    for idx, val in enumerate(placeholders):
        h = h.replace(f"__DEFOP_{idx}__", val)
    for idx, val in enumerate(raw_placeholders):
        h = h.replace(f"__INLGRAY_{idx}__", val)
    return h


REPAIR_ICON_HTML = (
    '<span class="rule-role-icon repair">'
    '<svg class="repair-wrench-svg" viewBox="0 0 24 24" aria-hidden="true">'
    '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>'
    "</svg>"
    '<span class="copy-only-glyph">\U0001f6e0</span>'
    "</span>"
)
PROTECT_ICON_HTML = '<span class="rule-role-icon protect">\u2713</span>'


def _rule_constraint_signature(rule: dict, lang: str, show_in_out_header: bool):
    if show_in_out_header:
        out_key = "outZh" if lang == "zh" else "outEn"
        in_lang_key = "inZh" if lang == "zh" else "inEn"
        return (
            rule.get("objectLabel") or "",
            tuple(
                (p.get(in_lang_key, p.get("in", "")) or "", p.get(out_key, p.get("out", "")) or "")
                for p in (rule.get("pairs") or [])
            ),
        )
    return (
        rule.get("objectLabel") or "",
        tuple(rule.get(lang) or []),
    )


def format_rules_table(
    rules: list,
    lang: str,
    filter_prefix: str = None,
    show_in_out_header: bool = False,
) -> str:
    """Render clean structured (prefix | inRoute | -> | outRoute or Prefix -> Constraints) HTML table."""
    selected = []
    for r in (rules or []):
        pfxs = r.get("prefixes") or []
        if filter_prefix is not None:
            if filter_prefix in pfxs:
                selected.append({**r, "prefixes": [filter_prefix]})
        else:
            selected.append(r)

    selected = sorted(
        selected,
        key=lambda r: 0 if r.get("role", "protect") == "repair" else 1,
    )
    has_repair = any(r.get("role") == "repair" for r in selected)
    has_protect = any(r.get("role", "protect") != "repair" for r in selected)

    # Merge repair + protect rules when their constraints are 100% identical
    merged_rules = []
    for r in selected:
        role = r.get("role", "protect")
        sig = _rule_constraint_signature(r, lang, show_in_out_header)
        tagged_pfxs = [(role, p) for p in (r.get("prefixes") or [])]
        if merged_rules and merged_rules[-1]["_sig"] == sig:
            merged_rules[-1]["_tagged_pfxs"].extend(tagged_pfxs)
            merged_rules[-1]["_roles"].add(role)
        else:
            merged_rules.append({
                **r,
                "_sig": sig,
                "_tagged_pfxs": tagged_pfxs,
                "_roles": {role},
            })

    all_merged_into_both = (
        len(merged_rules) == 1
        and "repair" in merged_rules[0]["_roles"]
        and "protect" in merged_rules[0]["_roles"]
    )
    repair_note = (
        "为修复违规前缀，需满足："
        if lang == "zh"
        else "To repair violated prefix(es):"
    )
    preserve_note = (
        "若修改该对象，需同时保持："
        if lang == "zh"
        else "If you modify this object, must also preserve:"
    )
    combined_note = (
        f"需修复（{REPAIR_ICON_HTML}）并在修改该对象时保持（{PROTECT_ICON_HTML}）："
        if lang == "zh"
        else f"To repair ({REPAIR_ICON_HTML}) &amp; preserve if modified ({PROTECT_ICON_HTML}):"
    )

    if show_in_out_header and merged_rules:
        rows_html = [
            '<tr class="subspec-inout-hdr">'
            '<td class="subspec-pfx">prefix</td>'
            '<td class="subspec-in">inRoute</td>'
            '<td class="subspec-inout-arrow-hdr"></td>'
            '<td class="subspec-req">outRoute</td>'
            "</tr>"
        ]
        out_key = "outZh" if lang == "zh" else "outEn"
        in_lang_key = "inZh" if lang == "zh" else "inEn"
        inserted_repair_header = False
        inserted_preserve_header = False
        for idx, rule in enumerate(merged_rules):
            roles = rule["_roles"]
            just_inserted_header = False
            if all_merged_into_both and idx == 0:
                rows_html.append(
                    '<tr class="subspec-repair-row">'
                    f'<td colspan="4" class="subspec-repair-note">{combined_note}</td>'
                    "</tr>"
                )
                just_inserted_header = True
            else:
                if has_repair and "repair" in roles and not inserted_repair_header:
                    rows_html.append(
                        '<tr class="subspec-repair-row">'
                        f'<td colspan="4" class="subspec-repair-note">{repair_note}</td>'
                        "</tr>"
                    )
                    inserted_repair_header = True
                    just_inserted_header = True
                elif has_repair and has_protect and "repair" not in roles and not inserted_preserve_header:
                    rows_html.append(
                        '<tr class="subspec-preserve-row">'
                        f'<td colspan="4" class="subspec-preserve-note">{preserve_note}</td>'
                        "</tr>"
                    )
                    inserted_preserve_header = True
                    just_inserted_header = True

            pfx_items = [
                f"{REPAIR_ICON_HTML if r_role == 'repair' else PROTECT_ICON_HTML}{highlight_translation_text(p, is_output=False)}"
                for r_role, p in rule["_tagged_pfxs"]
            ]
            pairs = rule.get("pairs") or []

            first_in_idx = 0
            for p_idx, pair in enumerate(pairs):
                raw_in = pair.get(in_lang_key, pair.get("in", ""))
                if raw_in:
                    first_in_idx = p_idx
                    break

            total_subrows = max(len(pairs), first_in_idx + len(pfx_items), 1)
            out_texts = [
                (pairs[s].get(out_key, pairs[s].get("out", "")) or "") if s < len(pairs) else ""
                for s in range(total_subrows)
            ]
            span_single_out = (
                total_subrows > 1
                and bool(out_texts[0])
                and all(not t for t in out_texts[1:])
            )

            for s_idx in range(total_subrows):
                pfx_idx = s_idx - first_in_idx
                pfx_cell = pfx_items[pfx_idx] if 0 <= pfx_idx < len(pfx_items) else ""

                raw_in = ""
                if s_idx < len(pairs):
                    pair = pairs[s_idx]
                    raw_in = pair.get(in_lang_key, pair.get("in", "")) or ""
                raw_out = out_texts[s_idx]

                in_cell = highlight_translation_text(raw_in, is_output=False) if raw_in else ""
                out_cell = highlight_translation_text(raw_out, is_output=True) if raw_out else ""

                sub_classes = ["subspec-subrow"]
                if s_idx == 0:
                    sub_classes.append("subspec-rule-start")
                    if idx > 0 and not just_inserted_header:
                        sub_classes.append("subspec-row-sep")
                if s_idx == total_subrows - 1:
                    sub_classes.append("subspec-rule-end")

                cls_attr = f' class="{" ".join(sub_classes)}"'
                arrow_td = (
                    f'<td class="subspec-inout-arrow" rowspan="{total_subrows}">&rarr;</td>'
                    if s_idx == 0
                    else ""
                )
                if span_single_out:
                    out_td = (
                        f'<td class="subspec-req subspec-req-centered" rowspan="{total_subrows}">{out_cell}</td>'
                        if s_idx == 0
                        else ""
                    )
                else:
                    out_td = f'<td class="subspec-req">{out_cell}</td>'

                rows_html.append(
                    f"<tr{cls_attr}>"
                    f'<td class="subspec-pfx">{pfx_cell}</td>'
                    f'<td class="subspec-in">{in_cell}</td>'
                    f"{arrow_td}"
                    f"{out_td}"
                    "</tr>"
                )
        return f'<table class="subspec-table inout-3col">{"".join(rows_html)}</table>'

    rows_html = []
    inserted_repair_header = False
    inserted_preserve_header = False
    for idx, rule in enumerate(merged_rules):
        roles = rule["_roles"]
        just_inserted_header = False
        if all_merged_into_both and idx == 0:
            rows_html.append(
                '<tr class="subspec-repair-row">'
                f'<td colspan="3" class="subspec-repair-note">{combined_note}</td>'
                "</tr>"
            )
            just_inserted_header = True
        else:
            if has_repair and "repair" in roles and not inserted_repair_header:
                rows_html.append(
                    '<tr class="subspec-repair-row">'
                    f'<td colspan="3" class="subspec-repair-note">{repair_note}</td>'
                    "</tr>"
                )
                inserted_repair_header = True
                just_inserted_header = True
            elif has_repair and has_protect and "repair" not in roles and not inserted_preserve_header:
                rows_html.append(
                    '<tr class="subspec-preserve-row">'
                    f'<td colspan="3" class="subspec-preserve-note">{preserve_note}</td>'
                    "</tr>"
                )
                inserted_preserve_header = True
                just_inserted_header = True

        reqs = rule.get(lang) or []
        pfx_lines = "<br>".join(
            f"{REPAIR_ICON_HTML if r_role == 'repair' else PROTECT_ICON_HTML}{highlight_translation_text(p, is_output=False)}"
            for r_role, p in rule["_tagged_pfxs"]
        )
        req_lines = "<br>".join(highlight_translation_text(x, is_output=True) for x in reqs)
        obj_label = rule.get("objectLabel")
        obj_hdr = f'<div class="joint-obj-tag">{obj_label}</div>' if obj_label else ""
        row_cls = ' class="subspec-row-sep"' if (idx > 0 and not just_inserted_header) else ""
        v_cls = ' subspec-vcenter' if len(rule["_tagged_pfxs"]) > 1 and len(reqs) == 1 else ""
        rows_html.append(
            f"<tr{row_cls}>"
            f'<td class="subspec-pfx">{pfx_lines}</td>'
            f'<td class="subspec-arrow{v_cls}">&rarr;</td>'
            f'<td class="subspec-req{v_cls}">{obj_hdr}{req_lines}</td>'
            f"</tr>"
        )
    return f'<table class="subspec-table">{"".join(rows_html)}</table>' if rows_html else ""


def prebuild_object_views(meta: dict, islands_by_id: dict) -> dict:
    """Precompute clean EN/ZH tooltip payloads scoped to the object's Repair Island."""
    island_id = meta.get("islandId", "island_1")
    isl_info = islands_by_id.get(island_id) or {}
    island_color = isl_info.get("color", "blue")
    isl_num = "1" if island_id.endswith("1") else ("2" if island_id.endswith("2") else island_id)
    is_ref_site = bool(meta.get("isReferenceSite", False))
    show_in_out = bool(meta.get("showInOutHeader", False))

    repairs = meta.get("repairs") or []
    protects = meta.get("protects") or []
    rules = meta.get("rules") or []
    is_empty = bool(meta.get("empty", False))

    if is_empty:
        full_en = f"Cannot satisfy Prefix Group {isl_num} alone"
        full_zh = f"无法单独满足前缀组 {isl_num}"
        full_fm = "empty"
    elif not repairs and protects:
        tbl_en = format_rules_table(rules, "en", show_in_out_header=show_in_out)
        tbl_zh = format_rules_table(rules, "zh", show_in_out_header=show_in_out)
        if is_ref_site:
            note_en = f'<div class="subspec-note-line">Modifying only this reference cannot repair Prefix Group {isl_num}; if you modify this object, must preserve:</div>'
            note_zh = f'<div class="subspec-note-line">仅修改该引用处无法修复前缀组 {isl_num}；若修改该对象，需保持：</div>'
        else:
            note_en = f'<div class="subspec-note-line">Cannot satisfy Prefix Group {isl_num} alone; if you modify this object, must preserve:</div>'
            note_zh = f'<div class="subspec-note-line">无法单独满足前缀组 {isl_num}；若修改该对象，需保持：</div>'
        full_en = note_en + tbl_en
        full_zh = note_zh + tbl_zh
        full_fm = meta.get("formula", "empty")
    else:
        full_en = format_rules_table(rules, "en", show_in_out_header=show_in_out)
        full_zh = format_rules_table(rules, "zh", show_in_out_header=show_in_out)
        full_fm = meta.get("formula", "empty")

    return {
        "islandId": island_id,
        "islandColor": island_color,
        "empty": is_empty,
        "canRepair": (not is_empty) and bool(repairs),
        "repairs": repairs,
        "protects": protects,
        "full": {"en": full_en, "zh": full_zh, "formula": full_fm},
    }


def prebuild_joint_repairs(raw_joint: dict) -> dict:
    """Precompute EN/ZH structured tooltip payloads for multi-object Joint Functional Subspecs."""
    out = {}
    for pfx, groups in (raw_joint or {}).items():
        out[pfx] = []
        for idx, g in enumerate(groups):
            rules = g.get("rules") or []
            coup_en = "<br>".join(highlight_translation_text(x) for x in (g.get("couplingEn") or []))
            coup_zh = "<br>".join(highlight_translation_text(x) for x in (g.get("couplingZh") or []))
            hdr_en = '<div class="joint-header-line">Joint Functional Subspec (modify together):</div>'
            hdr_zh = '<div class="joint-header-line">联合函数子规约（需同时满足）：</div>'
            extra_en = f'<div class="joint-coupling-box">{coup_en}</div>' if coup_en else ""
            extra_zh = f'<div class="joint-coupling-box">{coup_zh}</div>' if coup_zh else ""
            out[pfx].append({
                "id": g.get("id", f"joint_{idx}"),
                "objects": g.get("objects") or [],
                "en": hdr_en + format_rules_table(rules, "en") + extra_en,
                "zh": hdr_zh + format_rules_table(rules, "zh") + extra_zh,
                "formula": g.get("formula", ""),
            })
    return out


def read_text(path: Path) -> str:
    if not path.exists():
        print(f"[WARN] Missing file: {path}")
        return ""
    return path.read_text(encoding="utf-8").strip()


def parse_question_file(content: str):
    lines = content.splitlines()
    intro_lines = []
    options = []
    cur_opt = None
    in_diff = False
    diff_lines = []

    for line in lines:
        s = line.strip()
        if not in_diff and re.match(r"^option\d+\s*:", s):
            if cur_opt is not None:
                cur_opt["rawDiff"] = "\n".join(diff_lines)
                options.append(cur_opt)
            left, right = s.split(":", 1)
            opt_num = left.replace("option", "").strip()
            cur_opt = {
                "id": f"option{opt_num}",
                "value": f"option_{opt_num}",
                "correct": "[yes]" in right.lower(),
                "rawDiff": "",
            }
            diff_lines = []
        elif s.startswith("```diff"):
            in_diff = True
            diff_lines = []
        elif in_diff and s == "```":
            in_diff = False
        elif in_diff:
            diff_lines.append(line)
        elif cur_opt is None and s:
            intro_lines.append(line)

    if cur_opt is not None:
        cur_opt["rawDiff"] = "\n".join(diff_lines)
        options.append(cur_opt)

    return {"text": "<br><br>".join(intro_lines), "options": options}


def compute_router_def_lines(router_lower: str, content: str) -> dict:
    """Compute contiguous line-number ranges for every defined object on a router."""
    spans = {}
    cur_rm = None
    for raw in content.splitlines():
        m = re.match(r"^\s*(\d+)\s(.*)$", raw)
        if not m:
            continue
        lno = int(m.group(1))
        plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m.group(2)).rstrip()
        stripped = plain.strip()

        m_pfx = re.match(r"^ip\s+prefix-list\s+(\S+)\b", stripped)
        m_comm = re.match(r"^ip\s+community-list\s+(?:(?:expanded|standard)\s+)?(\S+)\b", stripped)
        m_rm = re.match(r"^route-map\s+(\S+)\b", stripped)

        if m_pfx:
            cur_rm = None
            oid = f"{router_lower}:prefix_list:{m_pfx.group(1)}"
            spans.setdefault(oid, []).append(lno)
        elif m_comm:
            cur_rm = None
            oid = f"{router_lower}:community_list:{m_comm.group(1)}"
            spans.setdefault(oid, []).append(lno)
        elif m_rm:
            oid = f"{router_lower}:route_map:{m_rm.group(1)}"
            cur_rm = oid
            spans.setdefault(oid, []).append(lno)
        elif cur_rm and plain.startswith(" ") and stripped and not stripped.startswith("!"):
            spans[cur_rm].append(lno)
        elif stripped.startswith("!!!"):
            cur_rm = None

    return {
        oid: list(range(min(lns), max(lns) + 1))
        for oid, lns in spans.items()
        if lns
    }


def load_task_bundle(task_num: int):
    qdir = INTERFACE_DIR / f"question{task_num}"
    routers = []
    router_def_lines = {}
    for r in ("r1", "r2", "r3"):
        p = qdir / f"3_configuration_{r}.txt"
        if p.exists():
            lines = p.read_text(encoding="utf-8").rstrip().splitlines()
            while lines and not lines[0].strip():
                lines.pop(0)
            joined = "\n".join(lines)
            routers.append({"router": r.upper(), "content": joined})
            router_def_lines[r.upper()] = compute_router_def_lines(r, joined)

    sub_doc = json.loads((qdir / "3_object_subspecs.json").read_text(encoding="utf-8"))
    prefixes = sub_doc.get("prefixes") or []
    islands = sub_doc.get("islands") or []
    islands_by_id = {isl["id"]: isl for isl in islands if "id" in isl}
    raw_sub = sub_doc["objects"]
    objects = {oid: prebuild_object_views(meta, islands_by_id) for oid, meta in raw_sub.items()}
    joint_repairs = prebuild_joint_repairs(sub_doc.get("jointRepairs") or {})

    highlights = [ln.strip() for ln in read_text(qdir / "3_highlight.txt").splitlines() if ln.strip()]

    full_svg_path = qdir / "0_network-topology.svg"
    mini_svg_path = qdir / "0_network-topology-mini.svg"
    # Prefer on-disk SVG if manually edited later, else generate dynamically
    full_svg = full_svg_path.read_text(encoding="utf-8") if full_svg_path.exists() else topo_gen.build_full_svg(task_num)
    mini_svg = mini_svg_path.read_text(encoding="utf-8") if mini_svg_path.exists() else topo_gen.build_mini_svg(task_num)
    if 'class="svg-pfx-row"' not in full_svg:
        full_svg = topo_gen.build_full_svg(task_num)
    if 'class="topo-svg-mini"' not in mini_svg:
        mini_svg = topo_gen.build_mini_svg(task_num)

    return {
        "taskNum": task_num,
        "prefixes": prefixes,
        "islands": islands,
        "routers": routers,
        "routerDefLines": router_def_lines,
        "objects": objects,
        "jointRepairs": joint_repairs,
        "highlights": highlights,
        "svgFull": full_svg,
        "svgMini": mini_svg,
        "en": {
            "spec": read_text(qdir / "2_specification.txt"),
            "question": parse_question_file(read_text(qdir / "4_question.txt")),
            "answer": read_text(qdir / "9_answer.txt"),
        },
        "zh": {
            "spec": read_text(qdir / "2_specification_zh.txt"),
            "question": parse_question_file(read_text(qdir / "4_question_zh.txt")),
            "answer": read_text(qdir / "9_answer_zh.txt"),
        },
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="__INIT_LANG__">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Explainable Network Configuration Repair via Functional Subspecifications - User Study</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: 'Times New Roman', Times, serif;
            line-height: 1.55;
            color: #2c3e50;
            background-color: #f3f5f9;
            font-size: 16px;
            font-weight: 525;
        }

        .container {
            max-width: 1600px;
            margin: 0 auto;
            padding: 14px 20px 24px 20px;
        }

        .header {
            text-align: center;
            margin-bottom: 16px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 12px 156px;
            border-radius: 10px;
            box-shadow: 0 4px 12px rgba(102, 126, 234, 0.18);
            position: relative;
        }

        .header h1 {
            font-size: 1.42em;
            line-height: 1.28;
            letter-spacing: -0.2px;
            margin: 0;
        }

        .header-status-row {
            display: flex;
            justify-content: center;
            align-items: center;
            flex-wrap: wrap;
            gap: 22px;
            margin-top: 7px;
            padding-top: 6px;
            border-top: 1px solid rgba(255, 255, 255, 0.24);
            font-size: 0.95em;
            line-height: 1.28;
        }

        .progress-text {
            font-weight: 700;
            color: #ffffff;
            background: rgba(255, 255, 255, 0.2);
            padding: 2px 12px;
            border-radius: 12px;
        }

        .timer {
            font-weight: 700;
            color: #fff8dc;
            font-variant-numeric: tabular-nums;
        }

        .language-switcher {
            position: absolute;
            top: 50%;
            right: 14px;
            transform: translateY(-50%);
            display: flex;
            gap: 8px;
        }

        .fixed-bar-toggle-btn {
            position: absolute;
            top: 50%;
            right: 14px;
            transform: translateY(-50%);
            background: rgba(255, 255, 255, 0.2);
            border: 1.5px solid rgba(255, 255, 255, 0.35);
            color: white;
            padding: 5px 13px;
            border-radius: 16px;
            cursor: pointer;
            transition: all 0.25s ease;
            font-size: 13px;
            font-weight: bold;
            white-space: nowrap;
            display: none;
        }

        .fixed-bar-toggle-btn:hover { background: rgba(255, 255, 255, 0.3); }
        .fixed-bar-toggle-btn.active { background: white; color: #667eea; border-color: white; }

        .lang-btn {
            background: rgba(255, 255, 255, 0.2);
            border: 1.5px solid rgba(255, 255, 255, 0.35);
            color: white;
            padding: 5px 13px;
            border-radius: 16px;
            cursor: pointer;
            transition: all 0.25s ease;
            font-size: 13px;
            font-weight: bold;
        }

        .lang-btn:hover { background: rgba(255, 255, 255, 0.3); }
        .lang-btn.active { background: white; color: #667eea; border-color: white; }

        @media (max-width: 960px) {
            .header { padding: 10px 16px; }
            .language-switcher, .fixed-bar-toggle-btn {
                position: static;
                transform: none;
                justify-content: center;
                margin-top: 6px;
            }
        }

        .section {
            background: white;
            margin-bottom: 16px;
            padding: 15px 18px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
        }

        .question-layout {
            display: grid;
            grid-template-columns: 1fr 1fr;
            grid-template-rows: auto auto;
            gap: 16px;
            margin-bottom: 20px;
        }

        .question-layout > .section {
            margin-bottom: 0;
        }

        .panel-topology { grid-column: 1; grid-row: 1; display: flex; flex-direction: column; }
        .panel-specification { grid-column: 2; grid-row: 1; display: flex; flex-direction: column; }
        .panel-config { grid-column: 1; grid-row: 2; }
        .panel-questions { grid-column: 2; grid-row: 2; display: flex; flex-direction: column; }

        @media (max-width: 1200px) {
            .question-layout { grid-template-columns: 1fr; grid-template-rows: auto; }
            .panel-topology, .panel-specification, .panel-config, .panel-questions { grid-column: 1; grid-row: auto; }
        }

        .section h2 {
            color: #667eea;
            margin-bottom: 13px;
            font-size: 1.26em;
            line-height: 1.28;
            border-bottom: 2px solid #667eea;
            padding-bottom: 7px;
            min-height: 34px;
            display: flex;
            align-items: center;
        }

        /* Inline Topology + Concrete/Symbolic RIB SVG & interactive prefix highlight */
        .panel-topology h2.topology-heading {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
        }

        .rib-mode-toggle-btn {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            font-size: 12.5px;
            font-weight: 700;
            padding: 3px 11px;
            border-radius: 6px;
            border: 1.5px solid #cbd5e1;
            background: #f8fafc;
            color: #475569;
            cursor: pointer;
            transition: all 0.18s ease;
            white-space: nowrap;
            line-height: 1.28;
        }

        .rib-mode-toggle-btn:hover {
            background: #eef2ff;
            border-color: #93a3f8;
            color: #4355c8;
        }

        .rib-mode-toggle-btn.active {
            background: #667eea;
            color: #ffffff;
            border-color: #5568d8;
            box-shadow: 0 2px 5px rgba(102, 126, 234, 0.25);
        }

        .topology-image {
            text-align: center;
            margin: 2px 0;
            flex: 1;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .topology-image svg.topo-svg-inline { width: 100%; max-width: 100%; height: auto; display: block; margin: 0 auto; }
        .topo-svg-inline .rib-layer-symbolic { display: none; }
        .topo-svg-inline.symbolic-mode .rib-layer-concrete { display: none; }
        .topo-svg-inline.symbolic-mode .rib-layer-symbolic { display: inline; }
        .topo-svg-inline .svg-pfx-row { cursor: pointer; transition: opacity 0.18s ease; }
        .topo-svg-inline .svg-pfx-row:hover .rib-cell-bg { fill: #fffbed !important; }
        .topo-svg-inline.has-active-prefix .svg-pfx-row.rib-dimmed { opacity: 0.36; }
        .topo-svg-inline.has-active-prefix .svg-pfx-row.rib-active-violated .rib-cell-bg { fill: #fff3f1 !important; }
        .topo-svg-inline.has-active-prefix .svg-pfx-row.rib-active-violated .rib-row-outline { stroke: #d32f2f !important; }
        .topo-svg-inline.has-active-prefix .svg-pfx-row.rib-active-intact .rib-cell-bg { fill: #f2fbf5 !important; }
        .topo-svg-inline.has-active-prefix .svg-pfx-row.rib-active-intact .rib-row-outline { stroke: #2e7d32 !important; }
        .topo-svg-inline .rib-cell-bg.rib-cell-sym-diff { fill: #fff6db !important; }
        .topo-svg-inline .svg-pfx-row:hover .rib-cell-bg.rib-cell-sym-diff { fill: #ffefc2 !important; }
        .topo-svg-inline .rib-cell-bg.rib-cell-added-diff { fill: #eefbf2 !important; }
        .topo-svg-inline .svg-pfx-row:hover .rib-cell-bg.rib-cell-added-diff { fill: #dff7e6 !important; }
        .topo-svg-inline .rib-cell-bg.rib-cell-deleted-diff { fill: #fff0f0 !important; }
        .topo-svg-inline .svg-pfx-row:hover .rib-cell-bg.rib-cell-deleted-diff { fill: #ffe2e2 !important; }

        .specification-text {
            font-family: 'Times New Roman', 'Noto Serif CJK SC', 'Songti SC', Times, serif;
            font-size: 16px;
            font-weight: 400;
            line-height: 1.46;
            color: #2b2b2b;
            margin-top: 2px;
            margin-bottom: 12px;
        }

        .spec-prop-table {
            border-collapse: separate;
            border-spacing: 0 12px;
            width: 100%;
            margin: -6px 0;
        }

        .spec-prop-pfxs {
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 13.5px;
            font-weight: 700;
            letter-spacing: 0;
            color: #1e293b;
            white-space: nowrap;
            vertical-align: middle;
            padding: 3px 14px 3px 0;
            width: 1%;
            line-height: 1.42;
        }

        .spec-prop-desc {
            font-family: 'Times New Roman', 'Noto Serif CJK SC', 'Songti SC', Times, serif;
            font-size: 16px;
            font-weight: 400;
            color: #2b2b2b;
            vertical-align: middle;
            padding: 3px 0 3px 14px;
            border-left: 2px solid #94a3b8;
            line-height: 1.48;
        }

        .spec-neg {
            color: #c62828;
            font-weight: 600;
        }

        /* Fixed top bar on scroll (right half) */
        .fixed-top-bar {
            position: fixed;
            top: 0;
            left: 50%;
            right: 0;
            background: white;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.12);
            z-index: 999;
            opacity: 0;
            visibility: hidden;
            transform: translateY(-100%);
            transition: opacity 0.3s ease, transform 0.3s ease, visibility 0.3s ease;
            padding: 8px 18px;
            border-bottom: 2px solid #667eea;
            border-left: 2px solid #667eea;
            border-bottom-left-radius: 8px;
        }

        .fixed-top-bar.visible { opacity: 1; visibility: visible; transform: translateY(0); }
        .fixed-topology-mini svg { width: 100%; max-width: 100%; height: auto; display: block; }
        .fixed-question-instruction {
            font-family: 'Times New Roman', Times, serif;
            font-size: 14.5px;
            font-weight: 525;
            line-height: 1.35;
            color: #333;
            margin-top: 4px;
        }

        @media (max-width: 1200px) {
            .fixed-top-bar { left: 0; right: 0; }
        }

        /* Prefix Group Bar (inside bottom of Network Specification; full-width Blue & Purple cards, no outer gray box) */
        .island-inspector {
            width: 100%;
            margin-top: auto;
            padding-top: 10px;
            margin-bottom: 0;
            background: transparent;
            border: none;
        }

        .island-rows {
            display: flex;
            flex-direction: column;
            gap: 8px;
            width: 100%;
        }

        .island-row {
            width: 100%;
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 6px 12px;
            border-radius: 8px;
            cursor: pointer;
            transition: all 0.18s ease;
        }

        .island-row.island-theme-blue {
            background: rgba(184, 220, 249, 0.24);
            border: 1.5px solid #90caf9;
        }

        .island-row.island-theme-blue:hover {
            background: rgba(184, 220, 249, 0.42);
            border-color: #42a5f5;
        }

        .island-row.island-theme-blue.active {
            background: rgba(184, 220, 249, 0.60);
            border-color: #1e88e5;
            box-shadow: 0 2px 6px rgba(30, 136, 229, 0.20);
        }

        .island-row.island-theme-purple {
            background: rgba(226, 192, 232, 0.24);
            border: 1.5px solid #ce93d8;
        }

        .island-row.island-theme-purple:hover {
            background: rgba(226, 192, 232, 0.42);
            border-color: #ab47bc;
        }

        .island-row.island-theme-purple.active {
            background: rgba(226, 192, 232, 0.60);
            border-color: #8e24aa;
            box-shadow: 0 2px 6px rgba(142, 36, 170, 0.20);
        }

        .island-row.island-row-dimmed {
            opacity: 0.44;
        }

        .island-row-label {
            font-family: 'Times New Roman', 'Noto Serif CJK SC', 'Songti SC', Times, serif;
            font-size: 14.5px;
            font-weight: 700;
            color: #1e293b;
            width: 130px;
            flex-shrink: 0;
            white-space: nowrap;
            display: inline-flex;
            align-items: center;
            gap: 6px;
        }

        html[lang="zh"] .island-row-label {
            width: 92px;
        }

        .island-color-swatch {
            width: 13px;
            height: 13px;
            border-radius: 3px;
            flex-shrink: 0;
        }

        .island-color-swatch.blue {
            background: #B8DCF9;
            border: 1px solid #64b5f6;
        }

        .island-color-swatch.purple {
            background: #E2C0E8;
            border: 1px solid #ba68c8;
        }

        .prefix-pills {
            flex: 1;
            display: grid;
            grid-template-columns: repeat(3, minmax(140px, 166px));
            gap: 9px;
            align-items: center;
        }

        @media (max-width: 640px) {
            .island-row { flex-direction: column; align-items: flex-start; }
            .prefix-pills { width: 100%; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); }
        }

        .prefix-pill {
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 13px;
            font-weight: 700;
            line-height: 1.28;
            letter-spacing: 0;
            width: 100%;
            padding: 3px 9px;
            border-radius: 6px;
            display: inline-flex;
            align-items: center;
            justify-content: flex-start;
            gap: 5px;
            background: white;
            white-space: nowrap;
        }

        .prefix-pill.violated {
            color: #c62828;
            border: 1.5px solid #ef9a9a;
            background: #fffafa;
        }

        .prefix-pill.intact {
            color: #2e7d32;
            border: 1.5px solid #a5d6a7;
            background: #f8fcf8;
        }

        .pfx-icon {
            font-family: sans-serif;
            font-weight: 900;
            font-size: 12px;
        }

        /* Config Legend (compact single-row bar with balanced cushion) */
        .config-legend {
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 7px;
            padding: 6px 12px;
            margin: 0 0 11px 0;
            font-size: 12.5px;
            line-height: 1.3;
        }

        .legend-items { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 11px; }
        .legend-item { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; color: #334155; }
        .legend-color { width: 13px; height: 13px; border-radius: 3px; border: 1px solid #d1d5db; flex-shrink: 0; }
        .legend-color.route-map { background: transparent; border: 1.8px solid #e65100; }
        .legend-color.prefix-list { background: transparent; border: 1.8px solid #1565c0; }
        .legend-color.community-list { background: transparent; border: 1.8px solid #2e7d32; }
        .legend-color.island-blue { background: #B8DCF9; }
        .legend-color.island-purple { background: #E2C0E8; }
        .legend-color.func-level {
            background: linear-gradient(135deg, #B8DCF9 0%, #B8DCF9 50%, #E2C0E8 50%, #E2C0E8 100%);
        }
        .legend-color.joint-level { background: #dcd7ff; border: 1.5px dashed #5b54d6; }
        .legend-color.empty-level {
            background: linear-gradient(135deg, rgba(184, 220, 249, 0.55) 0%, rgba(184, 220, 249, 0.55) 50%, rgba(226, 192, 232, 0.55) 50%, rgba(226, 192, 232, 0.55) 100%);
        }

        /* Wrapper for Router Collapsibles + SVG Joint & Ref->Def Dashed Connector Overlays */
        .config-routers-stage {
            position: relative;
        }

        .joint-connector-svg,
        .ref-connector-svg {
            position: absolute;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            pointer-events: none;
            z-index: 6;
            overflow: visible;
        }

        .joint-arc-path {
            fill: none;
            stroke: #5b54d6;
            stroke-width: 1.8;
            stroke-dasharray: 5 4;
            opacity: 0.85;
            transition: stroke-width 0.18s ease, opacity 0.18s ease;
        }

        .joint-arc-path.hovered {
            stroke: #4338ca;
            stroke-width: 2.5;
            opacity: 1;
        }

        .joint-arc-dot {
            fill: #5b54d6;
        }

        .ref-arc-path {
            fill: none;
            stroke: #455a64;
            stroke-width: 1.8;
            stroke-dasharray: 5 4;
            opacity: 0.94;
        }

        .ref-arc-path.ref-arc-peer {
            stroke: #546e7a;
            stroke-width: 1.55;
            opacity: 0.66;
        }

        .ref-arc-dot {
            fill: #455a64;
        }

        .ref-arc-dot.ref-arc-peer {
            fill: #546e7a;
            opacity: 0.72;
        }

        .def-group-box {
            fill: rgba(84, 110, 122, 0.06);
            stroke: #455a64;
            stroke-width: 1.75;
            stroke-dasharray: 4 3;
        }

        /* Compact Router Buttons on Right of Core Configuration Heading + Zero-Header Expanded Config Blocks */
        .panel-config h2.config-heading {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            flex-wrap: wrap;
        }

        .config-router-tabs {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            margin: 0 0 0 auto;
            flex-shrink: 0;
        }

        .config-router-tab {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 4px;
            padding: 3px 10px;
            background: #f8fafc;
            border: 1.5px solid #cbd5e1;
            border-radius: 6px;
            cursor: pointer;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            font-size: 12.5px;
            font-weight: 700;
            line-height: 1.28;
            color: #475569;
            white-space: nowrap;
            transition: all 0.18s ease;
        }

        .config-router-tab:hover {
            background: #eef2ff;
            border-color: #93a3f8;
            color: #4355c8;
        }

        .config-router-tab.expanded {
            background: #667eea;
            border-color: #5568d8;
            color: #ffffff;
            box-shadow: 0 2px 5px rgba(102, 126, 234, 0.25);
        }

        .config-caret {
            transition: transform 0.2s ease;
            font-size: 9.5px;
            color: currentColor;
            display: inline-block;
            line-height: 1;
        }

        .config-caret.expanded { transform: rotate(90deg); }
        .config-title { font-weight: 700; font-size: 12.5px; color: inherit; }

        .config-collapsible {
            display: none;
            position: relative;
            margin: 8px 0 0 0;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            overflow: hidden;
            scroll-margin-top: 20px;
            background: white;
        }

        .config-collapsible.expanded {
            display: block;
        }

        .config-floating-tag {
            position: absolute;
            top: 7px;
            right: 9px;
            z-index: 4;
            padding: 2px 9px;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            font-size: 11.5px;
            font-weight: 700;
            line-height: 1.35;
            color: #475569;
            background: #f1f5f9;
            border: 1px solid #cbd5e1;
            border-radius: 5px;
            cursor: pointer;
            transition: all 0.16s ease;
        }

        .config-floating-tag:hover {
            background: #e2e8f0;
            color: #1e293b;
            border-color: #94a3b8;
        }

        .config-content {
            background: white;
            padding: 10px 12px 10px 14px;
            display: none;
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 13.5px;
            font-weight: 525;
            line-height: 1.46;
            color: #222;
            overflow-x: auto;
            text-align: left;
        }

        .config-content.expanded { display: block; }

        .browser-chrome .config-content,
        .browser-edge .config-content,
        .browser-other .config-content,
        .browser-chrome .config-field,
        .browser-edge .config-field,
        .browser-other .config-field,
        .browser-chrome .option-diff-content,
        .browser-edge .option-diff-content,
        .browser-other .option-diff-content,
        .browser-chrome .diff-line,
        .browser-edge .diff-line,
        .browser-other .diff-line {
            font-weight: 600 !important;
        }

        .config-line {
            margin: 0 !important;
            padding: 0 4px !important;
            line-height: 1.46 !important;
            display: block;
            white-space: pre;
            border-radius: 2px;
            transition: background-color 0.15s ease;
        }

        .config-line.config-line-obj-hover {
            background-color: rgba(184, 220, 249, 0.30) !important;
        }

        .config-line.config-line-obj-hover.island-purple-hover {
            background-color: rgba(226, 192, 232, 0.30) !important;
        }

        .config-line-number { color: #666; font-weight: normal; }

        /* Exact SpecLens Blue (#B8DCF9) & Purple (#E2C0E8) Island Subspec Highlights */
        .config-field {
            background: #B8DCF9;
            color: #000;
            padding: 1px 4px;
            border-radius: 3px;
            cursor: pointer;
            transition: background-color 0.2s ease, box-shadow 0.2s ease, opacity 0.2s ease;
            position: relative;
            font-weight: 600;
            display: inline;
            box-sizing: content-box;
        }

        .config-field.island-purple {
            background: #E2C0E8;
        }

        .config-field.kind-route-map { color: #e65100; }
        .config-field.kind-prefix-list { color: #1565c0; }
        .config-field.kind-community-list { color: #2e7d32; }

        .config-field.joint-subspec {
            background: #dcd7ff;
            outline: 1.5px dashed #5b54d6;
            outline-offset: 0px;
        }

        .config-field.empty-subspec {
            background: rgba(220, 240, 255, 0.5);
        }

        .config-field.island-purple.empty-subspec {
            background: rgba(240, 220, 250, 0.5);
        }

        .config-field.island-muted:not(:hover):not(.config-field-showing-tooltip) {
            background: transparent !important;
            outline: none !important;
        }

        .config-field.config-field-def-target {
            outline: 1.8px dashed #455a64;
            outline-offset: 1px;
            box-shadow: 0 0 0 3px rgba(84, 110, 122, 0.16);
        }

        .config-field.config-field-ref-peer {
            outline: 1.5px dashed rgba(69, 90, 100, 0.62);
            outline-offset: 1px;
        }

        .config-field:hover,
        .config-field.config-field-showing-tooltip {
            background: #78909c !important;
            color: #fff !important;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
        }

        .highlight-route-map { color: #e65100 !important; font-weight: 600 !important; }
        .highlight-prefix-list { color: #1565c0 !important; font-weight: 600 !important; }
        .highlight-community-list { color: #2e7d32 !important; font-weight: 600 !important; }
        .highlight-number {
            color: #8B4513 !important;
            font-weight: 525 !important;
            background: rgba(139, 69, 19, 0.05);
            padding: 1px 2px;
            border-radius: 2px;
        }

        .browser-chrome .highlight-route-map,
        .browser-other .highlight-route-map,
        .browser-chrome .highlight-prefix-list,
        .browser-other .highlight-prefix-list,
        .browser-chrome .highlight-community-list,
        .browser-other .highlight-community-list {
            font-weight: 700 !important;
        }

        .config-line-highlighted {
            background-color: #fff3cd !important;
            border-left: 4px solid #ffc107 !important;
            padding-left: 8px !important;
        }

        .config-line-highlighted-removed {
            background-color: #ffebee !important;
            border-left: 4px solid #d32f2f !important;
            padding-left: 8px !important;
        }

        .config-line-highlighted-added,
        .config-line-added-display {
            background-color: #e8f5e9 !important;
            border-left: 4px solid #388e3c !important;
            padding-left: 8px !important;
        }

        .config-line-highlighted .config-field:not(.island-purple):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-removed .config-field:not(.island-purple):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-added .config-field:not(.island-purple):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-added-display .config-field:not(.island-purple):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip) {
            background: #8FC5E8;
        }

        .config-line-highlighted .config-field.island-purple:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-removed .config-field.island-purple:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-added .config-field.island-purple:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-added-display .config-field.island-purple:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip) {
            background: #C99DD4;
        }

        .config-line-highlighted .config-field:not(.island-purple).empty-subspec:not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-removed .config-field:not(.island-purple).empty-subspec:not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-added .config-field:not(.island-purple).empty-subspec:not(:hover):not(.config-field-showing-tooltip),
        .config-line-added-display .config-field:not(.island-purple).empty-subspec:not(:hover):not(.config-field-showing-tooltip) {
            background: rgba(180, 220, 255, 0.75);
        }

        .config-line-highlighted .config-field.island-purple.empty-subspec:not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-removed .config-field.island-purple.empty-subspec:not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-added .config-field.island-purple.empty-subspec:not(:hover):not(.config-field-showing-tooltip),
        .config-line-added-display .config-field.island-purple.empty-subspec:not(:hover):not(.config-field-showing-tooltip) {
            background: rgba(220, 200, 240, 0.75);
        }

        /* Exact SpecLens Tooltip (2 clean sections: structured translation + complete formula) */
        .tooltip {
            position: fixed;
            background: #eeeeee;
            color: #9e9e9e;
            padding: 13px 18px;
            border-radius: 10px;
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 13.5px;
            font-weight: 600;
            max-width: 880px;
            z-index: 1000;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
            opacity: 0;
            visibility: hidden;
            pointer-events: none;
            line-height: 1.42;
            border: 1px solid #9e9e9e;
        }

        .tooltip.show { opacity: 1; visibility: visible; }

        .tooltip-translated {
            color: #000 !important;
            font-size: 13.5px;
            line-height: 1.45;
        }

        .subspec-note-line {
            color: #444;
            margin-bottom: 5px;
        }

        .subspec-default-op {
            color: #858585;
        }

        .joint-header-line {
            color: #4338ca;
            font-weight: 800;
            margin-bottom: 6px;
        }

        .joint-obj-tag {
            display: inline-block;
            font-size: 12px;
            color: #4338ca;
            background: #e5e2ff;
            padding: 0 5px;
            border-radius: 3px;
            margin-bottom: 2px;
        }

        .joint-coupling-box {
            margin-top: 6px;
            padding-top: 6px;
            border-top: 1px dashed #b5b0e8;
            color: #222;
        }

        .rule-role-icon {
            display: inline-flex;
            align-items: center;
            width: 17px;
            font-family: sans-serif;
            font-weight: 900;
            position: relative;
            vertical-align: middle;
        }

        .rule-role-icon.repair { color: #d97706; }
        .rule-role-icon.protect { color: #2e7d32; }

        .repair-wrench-svg {
            width: 13px;
            height: 13px;
            stroke: currentColor;
            stroke-width: 2.35;
            fill: none;
            stroke-linecap: round;
            stroke-linejoin: round;
            display: inline-block;
            flex-shrink: 0;
        }

        .copy-only-glyph {
            font-size: 0;
            line-height: 0;
            opacity: 0;
            position: absolute;
            pointer-events: none;
        }

        .subspec-table {
            border-collapse: collapse;
            width: auto;
        }

        .subspec-table td {
            vertical-align: top;
            padding: 3px 0;
        }

        .subspec-table tr.subspec-inout-hdr td {
            color: #444;
            font-size: 12.5px;
            font-weight: 800;
            border-bottom: 1px solid #bcbcbc;
            padding-top: 0 !important;
            padding-bottom: 4px !important;
        }

        .subspec-table.inout-3col tr.subspec-subrow td {
            padding-top: 1px;
            padding-bottom: 1px;
        }

        .subspec-table.inout-3col tr.subspec-rule-start td {
            padding-top: 6px;
        }

        .subspec-table.inout-3col tr.subspec-rule-end:not(:last-child) td {
            padding-bottom: 6px;
        }

        .subspec-table tr.subspec-repair-row td.subspec-repair-note .rule-role-icon,
        .subspec-table tr.subspec-preserve-row td.subspec-preserve-note .rule-role-icon {
            width: auto;
            margin: 0 1px;
        }

        .subspec-table.inout-3col .subspec-pfx {
            padding-right: 16px !important;
        }

        .subspec-in {
            color: #000;
            white-space: nowrap;
            padding-right: 10px !important;
        }

        .subspec-inout-arrow {
            color: #666;
            white-space: nowrap;
            vertical-align: middle !important;
            padding-left: 0 !important;
            padding-right: 12px !important;
        }

        .subspec-req.subspec-req-centered,
        .subspec-table td.subspec-vcenter {
            vertical-align: middle !important;
        }

        .subspec-table tr.subspec-row-sep td {
            border-top: 1px dashed #c4c4c4;
            padding-top: 7px;
        }

        .subspec-table tr.subspec-repair-row td.subspec-repair-note {
            padding-top: 5px;
            padding-bottom: 2px !important;
            color: #444;
        }

        .subspec-table:not(.inout-3col) tr.subspec-repair-row td.subspec-repair-note {
            padding-top: 0;
            padding-bottom: 3px !important;
        }

        .subspec-table tr.subspec-preserve-row td.subspec-preserve-note {
            border-top: 1px dashed #c4c4c4;
            padding-top: 7px;
            padding-bottom: 3px !important;
            color: #444;
        }

        .subspec-table:not(.inout-3col) tr:not(:last-child) td {
            padding-bottom: 6px;
        }

        .subspec-pfx {
            white-space: nowrap;
            padding-right: 10px !important;
        }

        .subspec-arrow {
            color: #666;
            padding: 3px 10px 3px 0 !important;
            white-space: nowrap;
        }

        .subspec-req {
            color: #000;
            white-space: nowrap;
        }

        .tooltip-separator {
            border-top: 1px solid #b5b5b5;
            margin: 10px 0;
        }

        .tooltip-formula {
            color: #555555;
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 12px;
            font-weight: 500;
            white-space: pre-wrap;
            word-break: break-word;
            line-height: 1.4;
        }

        .tooltip::after {
            content: '';
            position: absolute;
            top: var(--arrow-top, 100%);
            left: var(--arrow-left, 20px);
            border-width: 6px;
            border-style: solid;
            border-color: var(--arrow-border, #9e9e9e transparent transparent transparent);
            transform: var(--arrow-transform, translateX(-50%));
        }

        /* Question & Options (harmonious outer/inner frame & vertical rhythm) */
        .question-text {
            font-family: 'Times New Roman', 'Noto Serif CJK SC', 'Songti SC', Times, serif;
            font-size: 15.5px;
            font-weight: 525;
            margin-bottom: 12px;
            line-height: 1.44;
            color: #2c3e50;
        }

        .question-options { margin-top: 4px; }

        .option-item {
            display: flex;
            align-items: center;
            margin: 11px 0;
            padding: 7px 9px 7px 12px;
            background: #ffffff;
            border-radius: 8px;
            border: 1.5px solid #e2e8f0;
            cursor: pointer;
            transition: all 0.2s ease;
        }

        .option-item:hover {
            border-color: #b8c4ea;
            background: #fcfdff;
        }

        .option-item.option-preview-active {
            border-color: #667eea;
            background: #f6f8ff;
            box-shadow: 0 2px 10px rgba(102, 126, 234, 0.15);
        }

        .option-item.option-preview-active .config-reference {
            color: #004499;
            font-weight: 700 !important;
            text-decoration-style: solid;
        }

        .option-item input[type="checkbox"] {
            margin-right: 12px;
            transform: scale(1.2);
            accent-color: #667eea;
            cursor: pointer;
            flex-shrink: 0;
        }

        .option-item .option-content-wrapper { flex: 1; min-width: 0; cursor: pointer; }

        .option-diff-content {
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 13.5px;
            font-weight: 525;
            line-height: 1.46;
            background: white;
            border: 1px solid #cbd5e1;
            border-radius: 6px;
            padding: 8px 11px;
            margin: 0;
            color: #222;
            overflow-x: auto;
        }

        .diff-line { white-space: pre; display: block; }
        .diff-line.diff-spacer { height: 8px; line-height: 8px; }
        .diff-removed { color: #C73E3E !important; }
        .diff-removed *:not(.config-field) { color: #C73E3E !important; }
        .diff-added { color: #388E3C !important; }
        .diff-added *:not(.config-field) { color: #388E3C !important; }
        .diff-context { color: #000; }

        .config-reference {
            color: #0066cc;
            cursor: pointer;
            text-decoration: underline;
            text-decoration-style: dotted;
            font-weight: 525;
        }

        .config-reference:hover {
            color: #004499;
            text-decoration-style: solid;
            text-decoration-thickness: 2px;
        }

        .user-notes-input {
            display: block;
            width: 100%;
            min-height: 62px;
            height: 66px;
            margin: 14px 0 0 0;
            padding: 9px 13px;
            border: 1.5px solid #d8dee9;
            border-radius: 8px;
            background: #f9fafc;
            font-family: 'Times New Roman', 'Noto Serif CJK SC', 'Songti SC', Times, serif;
            font-size: 15px;
            line-height: 1.45;
            color: #2c3e50;
            resize: vertical;
            transition: border-color 0.18s ease, box-shadow 0.18s ease, background-color 0.18s ease;
        }

        .user-notes-input::placeholder {
            color: #94a3b8;
        }

        .user-notes-input:focus {
            outline: none;
            border-color: #667eea;
            background: #ffffff;
            box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.12);
        }

        .btn-container { display: flex; justify-content: center; gap: 16px; margin-top: 16px; width: 100%; }
        .panel-questions .btn-container { margin-top: 16px; }
        .panel-questions .btn { padding: 12px 26px; font-size: 1.05em; }
        .btn-container .btn { width: 100%; flex: 1; }

        .btn, .submit-survey-btn {
            padding: 13px 28px;
            font-size: 1.05em;
            border-radius: 8px;
            cursor: pointer;
            transition: all 0.25s ease;
            border: none;
            font-weight: bold;
        }

        .btn-primary, .submit-survey-btn { background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; }
        .btn-primary:hover, .submit-survey-btn:hover { transform: translateY(-1px); box-shadow: 0 4px 12px rgba(102, 126, 234, 0.28); }
        .btn-secondary { background: #64748b; color: white; }
        .btn-secondary:hover { background: #475569; transform: translateY(-1px); }

        /* Start screen */
        .start-screen { text-align: center; padding: 18px 12px 28px 12px; }
        .start-info {
            background: white;
            border-radius: 10px;
            padding: 26px 32px;
            margin: 8px auto;
            max-width: 780px;
            box-shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
            text-align: left;
        }
        .start-info h3 {
            color: #667eea;
            margin-bottom: 14px;
            padding-bottom: 8px;
            border-bottom: 2px solid #667eea;
            font-size: 1.26em;
        }
        .start-info ul { list-style: none; padding: 0; }
        .start-info li { padding: 10px 0; border-bottom: 1px solid #f1f5f9; line-height: 1.55; color: #334155; }
        .start-info li:last-child { border-bottom: none; }
        .start-info li::before { content: "✓ "; color: #27ae60; font-weight: bold; margin-right: 8px; }
        .start-info .btn-container { margin-top: 22px; }
        .start-info .btn-container .btn { max-width: 240px; }

        /* Completion & Answer Review & SUS */
        .completion-screen { padding: 4px 0 20px 0; }
        .completion-description {
            text-align: center;
            background: white;
            border-radius: 10px;
            padding: 20px 26px;
            margin-bottom: 16px;
            box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
        }
        .completion-description h2 { color: #667eea; font-size: 1.55em; margin-bottom: 8px; }
        .completion-text { font-size: 16px; color: #475569; line-height: 1.58; }
        .completion-layout { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
        @media (max-width: 1200px) { .completion-layout { grid-template-columns: 1fr; } }
        .completion-card { background: white; border-radius: 10px; padding: 20px 24px; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06); }
        .completion-card h3 {
            color: #667eea;
            font-size: 1.24em;
            padding-bottom: 7px;
            margin-bottom: 14px;
            border-bottom: 2px solid #667eea;
            text-align: left;
        }
        .sus-scale-legend { background: #f8fafc; border: 1px solid #e2e8f0; padding: 8px 12px; border-radius: 8px; margin-bottom: 12px; }
        .sus-likert-labels, .sus-likert-scale { display: grid; grid-template-columns: repeat(5, 1fr); text-align: center; gap: 6px; }
        .sus-likert-labels span { font-size: 12px; color: #475569; font-weight: 600; }
        .sus-question { padding: 8px 6px; border-bottom: 1px solid #f1f5f9; font-size: 15px; }
        .sus-question label { display: block; margin-bottom: 6px; font-weight: 600; color: #2c3e50; }
        .sus-likert-option input[type="radio"] { transform: scale(1.18); accent-color: #667eea; cursor: pointer; }
        .survey-question { margin-bottom: 16px; }
        .survey-question label { display: block; font-weight: 600; margin-bottom: 8px; color: #2c3e50; font-size: 15.5px; }
        .survey-question textarea { width: 100%; min-height: 110px; padding: 11px 13px; border: 1.5px solid #d8dee9; border-radius: 8px; font-family: inherit; font-size: 15px; resize: vertical; background: #f9fafc; }
        .survey-question textarea:focus { outline: none; border-color: #667eea; background: #ffffff; box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.12); }
        .completion-buttons { display: flex; gap: 12px; margin-top: 18px; }
        .completion-buttons button { flex: 1; }

        .answer-navigation-container { background: white; margin-bottom: 16px; padding: 11px 18px; border-radius: 10px; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06); }
        .answer-navigation-row { display: flex; justify-content: space-between; align-items: center; }
        .answer-nav-buttons { display: flex; gap: 10px; }
        .answer-nav-buttons .btn { padding: 8px 18px; font-size: 0.95em; border-radius: 7px; }
        .answer-page { display: none; }
        .answer-page.active { display: block; }
        .answer-option-checkmark {
            display: inline-flex; align-items: center; justify-content: center;
            width: 22px; height: 22px; margin-right: 12px; font-weight: bold; border-radius: 5px; color: white; flex-shrink: 0;
        }
        .answer-option-checkmark.correct { background: #16a34a; }
        .answer-option-checkmark.incorrect { background: #dc2626; }
        .answer-explanation {
            background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px;
            padding: 15px 18px; margin-top: 14px; font-size: 15.5px; line-height: 1.55; white-space: pre-line; color: #2c3e50;
        }
        .answer-explanation h4 { color: #667eea; margin-bottom: 8px; font-size: 1.12em; }
        .answer-explanation code {
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 13.5px;
            background: #eef2f7;
            padding: 1px 5px;
            border-radius: 4px;
        }

        .modal { display: none; position: fixed; z-index: 2000; left: 0; top: 0; width: 100%; height: 100%; background-color: rgba(15, 23, 42, 0.45); }
        .modal-content { background: white; margin: 12% auto; padding: 26px 28px; border-radius: 10px; width: 90%; max-width: 460px; text-align: center; box-shadow: 0 12px 32px rgba(15, 23, 42, 0.22); }
        .modal h3 { color: #667eea; margin-bottom: 14px; font-size: 1.35em; }
        .modal p { margin-bottom: 22px; line-height: 1.55; color: #475569; font-size: 15.5px; }
        .modal-buttons { display: flex; justify-content: center; gap: 12px; }
        .modal-buttons .btn { padding: 10px 22px; font-size: 0.98em; }
        .netlify-form-hidden { display: none; }
    </style>
</head>
<body>
    <form name="user-study-results" netlify netlify-honeypot="bot-field" action="/" method="POST" class="netlify-form-hidden">
        <input type="hidden" name="form-name" value="user-study-results">
        <input type="hidden" name="timestamp">
        <input type="hidden" name="userGroup">
        <input type="hidden" name="language">
        <input type="hidden" name="userNumber">
        <input type="hidden" name="totalTime">
        <input type="hidden" name="score">
        <input type="hidden" name="totalQuestions">
        <input type="hidden" name="questionTimes">
        <input type="hidden" name="answers">
        <input type="hidden" name="userNotes">
        <input type="hidden" name="questionCorrectness">
        <input type="hidden" name="surveyQ1">
        <input type="hidden" name="surveyQ2">
        <input type="hidden" name="susTotalScore">
        <input type="hidden" name="susScores">
        <input type="hidden" name="bot-field">
    </form>

    <div class="fixed-top-bar" id="fixedTopBar">
        <div class="fixed-topology-mini" id="fixedTopologyMini"></div>
        <div class="fixed-question-instruction" id="fixedQuestionInstruction"></div>
    </div>

    <div class="container">
        <div class="header">
            <h1 id="header-title">Explainable Network Configuration Repair via Functional Subspecifications - User Study</h1>
            <div class="header-status-row" id="progressBarContainer" style="display: none;">
                <div class="progress-text">
                    <span id="progressLabel">Question</span> <span id="currentQuestion">1</span> / <span id="totalQuestionsNum">2</span>
                </div>
                <div class="timer">
                    <span id="totalTimeLabel">Total Time</span>: <span id="totalTimer">00:00</span> |
                    <span id="currentQuestionLabel">Current Question</span>: <span id="questionTimer">00:00</span>
                </div>
            </div>
            <div class="language-switcher" id="langSwitcher">
                <button class="lang-btn" id="lang-en" onclick="switchLanguage('en')">English</button>
                <button class="lang-btn" id="lang-zh" onclick="switchLanguage('zh')">中文</button>
            </div>
            <button class="fixed-bar-toggle-btn active" id="fixedBarToggleBtn" onclick="toggleFixedBar()">
                <span id="fixedBarToggleText">Hide Fixed Bar</span>
            </button>
        </div>

        <div id="testContent"></div>
    </div>

    <div id="confirmModal" class="modal">
        <div class="modal-content">
            <h3 id="confirm-title">Confirm Selection</h3>
            <p id="confirm-text">You cannot go back to the previous question after confirming your selection, please choose carefully.</p>
            <div class="modal-buttons">
                <button class="btn btn-secondary" onclick="closeConfirmModal()" id="confirm-cancel">Cancel</button>
                <button class="btn btn-primary" onclick="confirmSelection()" id="confirm-confirm">Confirm Selection</button>
            </div>
        </div>
    </div>

    <div id="susValidationModal" class="modal">
        <div class="modal-content">
            <h3 id="sus-validation-title">⚠️ SUS Questions Required</h3>
            <p id="sus-validation-text">Please answer all 10 System Usability Scale questions before completing the survey.</p>
            <div class="modal-buttons">
                <button class="btn btn-primary" onclick="closeSusValidationModal()" id="sus-validation-ok">OK</button>
            </div>
        </div>
    </div>

    <script>
        const TASKS = __TASKS_JSON__;
        let userGroup = '__FIXED_GROUP__';
        let currentLanguage = '__FIXED_LANG__';
        let userNumber = '';

        // Both tasks display subspecs by default in this version
        const groupConfig = {
            'A': [true, true],
            'B': [true, true]
        };

        const textConstants = {
            'en': {
                title: 'Explainable Network Configuration Repair via Functional Subspecifications - User Study',
                progress: 'Question',
                totalTimeLabel: 'Total Time',
                currentQuestionLabel: 'Current Question',
                networkTopology: 'Network Topology',
                showSymbolicRib: 'Show Symbolic RIB',
                showingSymbolicRib: 'Symbolic RIB: ON',
                networkSpec: 'Network Specification',
                coreConfig: 'Core Configuration Fragment',
                coreConfigWithSubspecs: 'Core Configuration Fragment (with subspecs annotations)',
                maintenanceTask: 'Repair Task',
                prefixBarTitle: 'Prefixes — click a prefix to highlight its Symbolic RIB & functional subspecs:',
                prefixBarHint: '(click active prefix again to show all)',
                prefixSatisfiedLabel: 'Satisfied:',
                prefixViolatedLabel: 'Violated:',
                functionalSubspecs: 'functional subspecs',
                jointLevelSubspecs: 'joint functional subspecs',
                emptyLevelSubspecs: 'empty / non-repair subspecs',
                userNotes: 'Question Notes',
                userNotesPlaceholder: 'Record any thoughts, observations, or notes about this question...',
                nextQuestion: 'Next Question',
                confirmTitle: 'Confirm Selection',
                confirmText: 'You cannot go back to the previous question after confirming your selection, please choose carefully.',
                cancel: 'Cancel',
                confirm: 'Confirm Selection',
                showFixedBar: 'Show Fixed Bar',
                hideFixedBar: 'Hide Fixed Bar',
                instructions: 'Test Instructions',
                instruction1: 'You will be presented with two configuration repair questions. Please read each question carefully and select all correct patches.',
                instruction2: 'You cannot go back to the previous question after confirming your selection, please choose carefully.',
                instruction3: 'You may quit the user study at any time during the session.',
                startTest: 'Enter',
                completionTitle: '🎉 Test Completed!',
                completionText: '<strong>Thank you for participating in this user study.</strong><br><em>You can click "VIEW ANSWER EXPLANATIONS" to see our provided answers with subspecs.</em><br><em>Please complete the System Usability Scale (SUS), then click "Complete" to submit your responses.</em>',
                viewAnswerExplanations: 'View Answer Explanations',
                backToResults: 'Back to Results',
                previousAnswer: 'Previous Answer',
                nextAnswer: 'Next Answer',
                answerCounter: 'Answer',
                of: 'of',
                answerExplanation: 'Answer Explanation',
                sus: 'System Usability Scale',
                susQuestion1: 'I think that I would like to use this system frequently.',
                susQuestion2: 'I found the system unnecessarily complex.',
                susQuestion3: 'I thought the system was easy to use.',
                susQuestion4: 'I think that I would need the support of a technical person to be able to use this system.',
                susQuestion5: 'I found the various functions in this system were well integrated.',
                susQuestion6: 'I thought there was too much inconsistency in this system.',
                susQuestion7: 'I would imagine that most people would learn to use this system very quickly.',
                susQuestion8: 'I found the system very cumbersome to use.',
                susQuestion9: 'I felt very confident using the system.',
                susQuestion10: 'I needed to learn a lot of things before I could get going with this system.',
                stronglyDisagree: 'Strongly Disagree',
                disagree: 'Disagree',
                neutral: 'Neutral',
                agree: 'Agree',
                stronglyAgree: 'Strongly Agree',
                survey: 'Survey',
                surveyQuestion1: 'When debugging or repairing routing configurations, what challenges have you run into?',
                surveyQuestion1Placeholder: 'Please describe the challenges you encountered...',
                surveyQuestion2: 'Do you think our functional subspecifications are helpful for configuration repair? If yes, could you describe how?',
                surveyQuestion2Placeholder: 'Please describe how our tool is helpful...',
                complete: 'Complete',
                submitted: 'Submitted ✓',
                submitSuccessMsg: '✅ Responses submitted successfully! Thank you for your participation.',
                susValidationTitle: '⚠️ SUS Questions Required',
                susValidationText: 'Please answer all 10 System Usability Scale questions before completing the survey.'
            },
            'zh': {
                title: '基于函数子规约的可解释网络配置修复 - 用户研究',
                progress: '问题',
                totalTimeLabel: '总时间',
                currentQuestionLabel: '当前问题',
                networkTopology: '网络拓扑',
                showSymbolicRib: '显示 Symbolic RIB',
                showingSymbolicRib: '已显示 Symbolic RIB',
                networkSpec: '网络规约',
                coreConfig: '核心配置片段',
                coreConfigWithSubspecs: '核心配置片段（带子规约提示注释）',
                maintenanceTask: '修复任务',
                prefixBarTitle: '路由前缀 — 点击前缀查看对应 Symbolic RIB 条目与函数子规约：',
                prefixBarHint: '（再次点击已选前缀可显示全部）',
                prefixSatisfiedLabel: '正确前缀：',
                prefixViolatedLabel: '错误前缀：',
                functionalSubspecs: '函数子规约',
                jointLevelSubspecs: '联合函数子规约',
                emptyLevelSubspecs: '空 / 不可单独修复子规约',
                userNotes: '问题笔记',
                userNotesPlaceholder: '记录您对此问题的任何想法、观察或笔记...',
                nextQuestion: '下一题',
                confirmTitle: '确认选择',
                confirmText: '您确认选择后，就无法返回到上一题了。请仔细选择。',
                cancel: '取消',
                confirm: '确认选择',
                showFixedBar: '显示固定栏',
                hideFixedBar: '隐藏固定栏',
                instructions: '测试说明',
                instruction1: '您将看到两道网络配置修复问题。请仔细阅读每个问题，并选择所有正确的补丁选项。',
                instruction2: '您确认选择后，就无法返回到上一题了。请仔细选择。',
                instruction3: '您在中间可以随时退出本次用户研究。',
                startTest: '开始',
                completionTitle: '🎉 测试完成！',
                completionText: '<strong>感谢您参与本次用户研究。</strong><br><em>您可以点击“查看答案解析”按钮，查看我们提供的解答及其子规约说明。</em><br><em>请完成系统可用性量表（SUS），然后点击“完成”按钮提交您的回答。</em>',
                viewAnswerExplanations: '查看答案解析',
                backToResults: '返回结果',
                previousAnswer: '上一答案',
                nextAnswer: '下一答案',
                answerCounter: '答案',
                of: '/',
                answerExplanation: '答案解析',
                sus: '系统可用性量表',
                susQuestion1: '我认为我会经常使用这个系统。',
                susQuestion2: '我发现这个系统过于复杂。',
                susQuestion3: '我认为这个系统易于使用。',
                susQuestion4: '我认为我需要技术支持人员的帮助才能使用这个系统。',
                susQuestion5: '我发现这个系统中的各种功能整合得很好。',
                susQuestion6: '我认为这个系统存在太多不一致的地方。',
                susQuestion7: '我想大多数人会很快学会使用这个系统。',
                susQuestion8: '我发现这个系统使用起来非常麻烦。',
                susQuestion9: '我对使用这个系统感到非常自信。',
                susQuestion10: '在使用这个系统之前，我需要学习很多东西。',
                stronglyDisagree: '强烈不同意',
                disagree: '不同意',
                neutral: '中性',
                agree: '同意',
                stronglyAgree: '强烈同意',
                survey: '问卷调查',
                surveyQuestion1: '在排查或修复路由协议配置时，您通常遇到哪些挑战？',
                surveyQuestion1Placeholder: '请描述您遇到的挑战...',
                surveyQuestion2: '您认为我们的函数子规约对配置修复有帮助吗？如果有，请描述它是如何帮助的？',
                surveyQuestion2Placeholder: '请描述我们的工具是如何帮助的...',
                complete: '完成',
                submitted: '已提交 ✓',
                submitSuccessMsg: '✅ 数据已成功提交！感谢您的参与。',
                susValidationTitle: '⚠️ 需要完成SUS问题',
                susValidationText: '请完成所有10个系统可用性量表问题后再提交调查。'
            }
        };

        let texts = textConstants[currentLanguage];
        let currentQuestionIndex = -1;
        let startTime = null;
        let questionStartTime = null;
        let totalTime = 0;
        let questionTimes = [];
        let answers = [];
        let userNotes = [];
        let timerInterval = null;
        let fixedBarEnabled = true;
        let globalTooltip = null;

        function escapeHtml(str) {
            if (!str) return '';
            return String(str)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;');
        }

        function detectBrowserAndAdjustFontWeight() {
            const ua = navigator.userAgent.toLowerCase();
            const b = document.body;
            b.classList.remove('browser-chrome', 'browser-safari', 'browser-firefox', 'browser-other');
            if (ua.includes('safari') && !ua.includes('chrome')) b.classList.add('browser-safari');
            else if (ua.includes('firefox')) b.classList.add('browser-firefox');
            else if (ua.includes('chrome') || ua.includes('edg')) b.classList.add('browser-chrome');
            else b.classList.add('browser-other');
        }

        function initTest() {
            const params = new URLSearchParams(window.location.search);
            const urlNum = params.get('userNumber');
            if (urlNum && /^\d{4}$/.test(urlNum)) {
                userNumber = urlNum;
                localStorage.setItem('userNumber', userNumber);
            } else {
                userNumber = localStorage.getItem('userNumber') || '';
            }
            texts = textConstants[currentLanguage];
            document.getElementById('lang-en').classList.toggle('active', currentLanguage === 'en');
            document.getElementById('lang-zh').classList.toggle('active', currentLanguage === 'zh');
            updateStaticHeaderTexts();
            showStartScreen();
        }

        function switchLanguage(lang) {
            if (currentQuestionIndex >= 0) return;
            currentLanguage = lang;
            localStorage.setItem('selectedLanguage', lang);
            texts = textConstants[lang];
            document.getElementById('lang-en').classList.toggle('active', lang === 'en');
            document.getElementById('lang-zh').classList.toggle('active', lang === 'zh');
            updateStaticHeaderTexts();
            showStartScreen();
        }

        function updateStaticHeaderTexts() {
            document.title = texts.title;
            document.getElementById('header-title').textContent = texts.title;
            document.getElementById('progressLabel').textContent = texts.progress;
            document.getElementById('totalQuestionsNum').textContent = String(TASKS.length);
            document.getElementById('totalTimeLabel').textContent = texts.totalTimeLabel;
            document.getElementById('currentQuestionLabel').textContent = texts.currentQuestionLabel;
            document.getElementById('confirm-title').textContent = texts.confirmTitle;
            document.getElementById('confirm-text').textContent = texts.confirmText;
            document.getElementById('confirm-cancel').textContent = texts.cancel;
            document.getElementById('confirm-confirm').textContent = texts.confirm;
            document.getElementById('sus-validation-title').textContent = texts.susValidationTitle;
            document.getElementById('sus-validation-text').textContent = texts.susValidationText;
            document.getElementById('fixedBarToggleText').textContent = fixedBarEnabled ? texts.hideFixedBar : texts.showFixedBar;
        }

        function showStartScreen() {
            document.getElementById('testContent').innerHTML = `
                <div class="start-screen">
                    <div class="start-info">
                        <h3>${texts.instructions}</h3>
                        <ul>
                            <li>${texts.instruction1}</li>
                            <li>${texts.instruction2}</li>
                            <li>${texts.instruction3}</li>
                        </ul>
                        <div class="btn-container">
                            <button class="btn btn-primary" onclick="startActualTest()">${texts.startTest}</button>
                        </div>
                    </div>
                </div>
            `;
        }

        function startActualTest() {
            startTime = Date.now();
            startTimer();
            document.getElementById('langSwitcher').style.display = 'none';
            document.getElementById('fixedBarToggleBtn').style.display = 'inline-block';
            document.getElementById('progressBarContainer').style.display = 'flex';
            showQuestion(0);
        }

        function formatTime(ms) {
            const totalSec = Math.max(0, Math.floor(ms / 1000));
            const m = String(Math.floor(totalSec / 60)).padStart(2, '0');
            const s = String(totalSec % 60).padStart(2, '0');
            return `${m}:${s}`;
        }

        function startTimer() {
            if (timerInterval) clearInterval(timerInterval);
            timerInterval = setInterval(() => {
                const now = Date.now();
                if (startTime) {
                    totalTime = now - startTime;
                    const el = document.getElementById('totalTimer');
                    if (el) el.textContent = formatTime(totalTime);
                }
                if (questionStartTime) {
                    const qEl = document.getElementById('questionTimer');
                    if (qEl) qEl.textContent = formatTime(now - questionStartTime);
                }
            }, 250);
        }

        function stopTimer() {
            if (timerInterval) {
                clearInterval(timerInterval);
                timerInterval = null;
            }
        }

        function categorizeTerms(terms) {
            const routeMaps = [], prefixLists = [], communityLists = [];
            for (const raw of (terms || [])) {
                const t = raw.trim();
                if (!t) continue;
                if (/^R\d+_(IN|OUT)_(FROM|TO)_\w+/i.test(t)) routeMaps.push(t);
                else if (/(_comm|^\d{5,6}$)/i.test(t)) communityLists.push(t);
                else prefixLists.push(t);
            }
            return { routeMaps, prefixLists, communityLists };
        }

        function highlightSyntaxOutsideSpans(htmlLine, cat) {
            const placeholders = [];
            let s = htmlLine.replace(/<span\b[^>]*>[\s\S]*?<\/span>/g, (m) => {
                const key = `__PH_${placeholders.length}__`;
                placeholders.push(m);
                return key;
            });

            const applyTerms = (list, cls) => {
                for (const term of list) {
                    const esc = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                    s = s.replace(new RegExp(`\\b${esc}\\b`, 'g'), `<span class="${cls}">${term}</span>`);
                }
            };
            applyTerms(cat.routeMaps, 'highlight-route-map');
            applyTerms(cat.prefixLists, 'highlight-prefix-list');
            applyTerms(cat.communityLists, 'highlight-community-list');

            s = s.replace(/<span\b[^>]*>[\s\S]*?<\/span>/g, (m) => {
                const key = `__PH_${placeholders.length}__`;
                placeholders.push(m);
                return key;
            });

            s = s
                .replace(/\bseq(\s+)(\d+)\b/g, 'seq$1<span class="highlight-number">$2</span>')
                .replace(/\b(ge|le|eq)(\s+)(\d+)\b/g, '$1$2<span class="highlight-number">$3</span>')
                .replace(/\b(\d+\.\d+\.\d+\.\d+)\/(\d+)\b/g, '<span class="highlight-number">$1</span>/<span class="highlight-number">$2</span>')
                .replace(/\b(\d+):(\d+)\b/g, '<span class="highlight-number">$1</span>:<span class="highlight-number">$2</span>')
                .replace(/\b(permit|deny)(\s+)(\d+)\b/g, '$1$2<span class="highlight-number">$3</span>');

            for (let i = placeholders.length - 1; i >= 0; i--) {
                s = s.replace(`__PH_${i}__`, placeholders[i]);
            }
            return s;
        }

        function formatPayloadHTML(payload, showFormula) {
            if (!payload) return '';
            if (!showFormula) {
                return `<div class="tooltip-translated">${payload.transHtml}</div>`;
            }
            return `<div class="tooltip-translated">${payload.transHtml}</div><div class="tooltip-separator"></div><div class="tooltip-formula">${escapeHtml(payload.formula)}</div>`;
        }

        function buildClipboardTextFromPayload(payload) {
            if (!payload) return '';
            const tmp = document.createElement('div');
            tmp.innerHTML = payload.transHtml || '';
            const lines = [];
            tmp.querySelectorAll('.joint-header-line, .subspec-note-line').forEach(el => {
                const t = (el.innerText || el.textContent || '').trim();
                if (t) lines.push(t);
            });
            const table3Col = tmp.querySelector('.subspec-table.inout-3col');
            const rows = tmp.querySelectorAll('.subspec-table tr');
            if (table3Col && rows.length > 0) {
                const entries = [];
                let w1 = 0, w2 = 0;
                rows.forEach(tr => {
                    const repairCell = tr.querySelector('.subspec-repair-note');
                    if (repairCell) {
                        const rt = (repairCell.innerText || repairCell.textContent || '').trim();
                        if (rt) entries.push({ kind: 'repair_note', text: rt });
                        return;
                    }
                    const preserveCell = tr.querySelector('.subspec-preserve-note');
                    if (preserveCell) {
                        const pt = (preserveCell.innerText || preserveCell.textContent || '').trim();
                        if (pt) entries.push({ kind: 'note', text: pt });
                        return;
                    }
                    const isHdr = tr.classList.contains('subspec-inout-hdr');
                    const c1 = ((tr.querySelector('.subspec-pfx') || {}).textContent || '').trim();
                    const c2 = ((tr.querySelector('.subspec-in') || {}).textContent || '').trim();
                    const hasArrow = Boolean(tr.querySelector('.subspec-inout-arrow'));
                    const c3 = ((tr.querySelector('.subspec-req') || {}).textContent || '').trim();
                    w1 = Math.max(w1, c1.length);
                    w2 = Math.max(w2, c2.length);
                    entries.push({ kind: 'cols', isHdr, hasArrow, c1, c2, c3 });
                });
                entries.forEach(ent => {
                    if (ent.kind === 'repair_note') {
                        lines.push(ent.text);
                    } else if (ent.kind === 'note') {
                        lines.push('---------------------');
                        lines.push(ent.text);
                    } else {
                        const mid = ent.isHdr ? '   ' : (ent.hasArrow ? '→  ' : '   ');
                        const rowStr = `${ent.c1.padEnd(w1 + 2)}${ent.c2.padEnd(w2 + 2)}${mid}${ent.c3}`.replace(/\s+$/, '');
                        lines.push(rowStr);
                    }
                });
            } else if (rows.length > 0) {
                const htmlToLines = (cell) => {
                    if (!cell) return [];
                    const clone = cell.cloneNode(true);
                    clone.querySelectorAll('br').forEach(br => br.replaceWith('\n'));
                    return (clone.textContent || '').split('\n').map(s => s.trim()).filter(Boolean);
                };
                rows.forEach(tr => {
                    const repairCell = tr.querySelector('.subspec-repair-note');
                    if (repairCell) {
                        const rt = (repairCell.innerText || repairCell.textContent || '').trim();
                        if (rt) lines.push(rt);
                        return;
                    }
                    const preserveCell = tr.querySelector('.subspec-preserve-note');
                    if (preserveCell) {
                        const pt = (preserveCell.innerText || preserveCell.textContent || '').trim();
                        if (pt) {
                            lines.push('---------------------');
                            lines.push(pt);
                        }
                        return;
                    }
                    const pfxCell = tr.querySelector('.subspec-pfx');
                    const reqCell = tr.querySelector('.subspec-req');
                    const pfxStr = htmlToLines(pfxCell).join(', ');
                    const reqStr = htmlToLines(reqCell).join('; ');
                    if (pfxStr || reqStr) lines.push(`${pfxStr} -> ${reqStr}`);
                });
            } else if (lines.length === 0) {
                const plain = (tmp.innerText || tmp.textContent || '').trim();
                if (plain) lines.push(plain);
            }
            tmp.querySelectorAll('.joint-coupling-box').forEach(el => {
                const t = (el.innerText || el.textContent || '').trim();
                if (t) lines.push(t);
            });
            const expText = lines.join('\n');
            return `${expText}\n─────────────────────\n${payload.formula || ''}`;
        }

        let copyFeedbackTimer = null;
        function showCopyFeedback() {
            let fb = document.getElementById('copy-feedback');
            if (!fb) {
                fb = document.createElement('div');
                fb.id = 'copy-feedback';
                fb.style.cssText = 'position: fixed; top: 20px; right: 20px; background: #4caf50; color: white; padding: 10px 20px; border-radius: 4px; z-index: 10000; font-size: 14px; font-weight: 600; box-shadow: 0 2px 8px rgba(0,0,0,0.2); transition: opacity 0.3s ease; pointer-events: none;';
                document.body.appendChild(fb);
            }
            fb.textContent = currentLanguage === 'zh' ? '已复制到剪贴板' : 'Copied to clipboard';
            fb.style.display = 'block';
            fb.style.opacity = '1';
            if (copyFeedbackTimer) clearTimeout(copyFeedbackTimer);
            copyFeedbackTimer = setTimeout(() => {
                fb.style.opacity = '0';
                setTimeout(() => { fb.style.display = 'none'; }, 300);
            }, 1800);
        }

        function fallbackCopyToClipboard(text) {
            const ta = document.createElement('textarea');
            ta.value = text;
            ta.style.position = 'fixed';
            ta.style.left = '-999999px';
            ta.style.top = '-999999px';
            ta.style.opacity = '0';
            ta.style.pointerEvents = 'none';
            ta.setAttribute('readonly', '');
            document.body.appendChild(ta);
            ta.focus();
            ta.select();
            try {
                if (document.execCommand('copy')) showCopyFeedback();
            } catch (_) {}
            document.body.removeChild(ta);
        }

        function copyToClipboard(text) {
            if (!text) return;
            const isSecure = window.isSecureContext || location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1';
            if (navigator.clipboard && navigator.clipboard.writeText && isSecure) {
                navigator.clipboard.writeText(text).then(() => {
                    showCopyFeedback();
                }).catch(() => {
                    fallbackCopyToClipboard(text);
                });
                return;
            }
            fallbackCopyToClipboard(text);
        }

        function kindClassForObjId(objId) {
            if (!objId) return '';
            if (objId.includes(':route_map:')) return 'kind-route-map';
            if (objId.includes(':prefix_list:')) return 'kind-prefix-list';
            if (objId.includes(':community_list:')) return 'kind-community-list';
            return '';
        }

        function renderLineWithSubspecs(rawLine, objectsMap, showSubspecs, cat, scope) {
            let line = escapeHtml(rawLine);
            const anchorRegex = /\[([^\]]+)\]\(([^)]+)\)/g;
            if (!showSubspecs) {
                line = line.replace(anchorRegex, '$1');
            } else {
                line = line.replace(anchorRegex, (_, label, rawTarget) => {
                    let anchorRole = scope === 'diff' ? 'diff' : 'def';
                    let objId = rawTarget;
                    if (rawTarget.startsWith('def:')) {
                        anchorRole = 'def';
                        objId = rawTarget.slice(4);
                    } else if (rawTarget.startsWith('ref:')) {
                        anchorRole = 'ref';
                        objId = rawTarget.slice(4);
                    }
                    const meta = objectsMap[objId];
                    const isLight = !meta || !meta.canRepair;
                    const islId = meta ? (meta.islandId || '') : '';
                    const islColorCls = (meta && meta.islandColor === 'purple') ? 'island-purple' : 'island-blue';
                    const defId = objId.includes('@') ? objId.split('@')[0] : objId;
                    const kCls = kindClassForObjId(defId);
                    const cls = ['config-field', kCls, islColorCls, isLight ? 'empty-subspec' : ''].filter(Boolean).join(' ');
                    return `<span class="${cls}" data-obj-id="${escapeHtml(objId)}" data-def-id="${escapeHtml(defId)}" data-island-id="${escapeHtml(islId)}" data-anchor-role="${anchorRole}" data-scope="${scope}">${label}</span>`;
                });
            }
            return highlightSyntaxOutsideSpans(line, cat);
        }

        function renderIslandInspector(task) {
            const islands = task.islands || [];
            if (!islands.length) return '';
            const zh = (currentLanguage === 'zh');
            const renderChip = (pfx, status) => {
                const icon = status === 'violated' ? '✗' : '✓';
                return `<span class="prefix-pill ${status}" data-prefix="${escapeHtml(pfx)}" data-status="${status}"><span class="pfx-icon">${icon}</span><span>${escapeHtml(pfx)}</span></span>`;
            };
            const rowsHtml = islands.map((isl) => {
                const color = isl.color === 'purple' ? 'purple' : 'blue';
                const lbl = zh ? (isl.labelZh || isl.labelEn || isl.id) : (isl.labelEn || isl.id);
                const chips = [
                    ...(isl.repairPrefixes || []).map(p => renderChip(p, 'violated')),
                    ...(isl.protectedPrefixes || []).map(p => renderChip(p, 'intact'))
                ].join('');
                return `
                    <div class="island-row island-theme-${color}" data-island-id="${escapeHtml(isl.id)}">
                        <span class="island-row-label">
                            <span class="island-color-swatch ${color}"></span>
                            <span>${escapeHtml(lbl)}</span>
                        </span>
                        <div class="prefix-pills">${chips}</div>
                    </div>
                `;
            }).join('');
            return `<div class="island-inspector"><div class="island-rows">${rowsHtml}</div></div>`;
        }

        function renderRouterTabs(task, prefix) {
            return task.routers.map((rObj) => {
                const rName = rObj.router;
                const blockId = `${prefix}-cfg-${task.taskNum}-${rName}`;
                const expanded = (rName === 'R3');
                return `
                    <button type="button" class="config-router-tab ${expanded ? 'expanded' : ''}" data-router="${rName}" data-target="${blockId}" onclick="toggleConfig('${blockId}')">
                        <span class="config-caret ${expanded ? 'expanded' : ''}" id="caret-${blockId}">▶</span>
                        <span class="config-title">${rName}</span>
                    </button>
                `;
            }).join('');
        }

        function renderRouterConfigs(task, showSubspecs, prefix) {
            const cat = categorizeTerms(task.highlights);
            const hasAnyJoint = Object.values(task.jointRepairs || {}).some(arr => arr && arr.length > 0);

            const legendHtml = `
                <div class="config-legend">
                    <div class="legend-items">
                        <div class="legend-item"><div class="legend-color route-map"></div><span>route-maps</span></div>
                        <div class="legend-item"><div class="legend-color prefix-list"></div><span>prefix-lists</span></div>
                        <div class="legend-item"><div class="legend-color community-list"></div><span>community-lists</span></div>
                        ${showSubspecs ? `
                            <div class="legend-item"><div class="legend-color func-level"></div><span>${texts.functionalSubspecs}</span></div>
                            ${hasAnyJoint ? `<div class="legend-item"><div class="legend-color joint-level"></div><span>${texts.jointLevelSubspecs}</span></div>` : ''}
                            <div class="legend-item"><div class="legend-color empty-level"></div><span>${texts.emptyLevelSubspecs}</span></div>
                        ` : ''}
                    </div>
                </div>
            `;

            const blocks = task.routers.map((rObj) => {
                const rName = rObj.router;
                const blockId = `${prefix}-cfg-${task.taskNum}-${rName}`;
                const expanded = (rName === 'R3');

                const linesHtml = rObj.content.split('\n').map((raw, idx) => {
                    const m = raw.match(/^(\s*)(\d+)(\s+)(.*)$/);
                    let numHtml = '';
                    let body = raw;
                    let lineNo = idx + 1;
                    if (m) {
                        lineNo = parseInt(m[2], 10);
                        numHtml = `${m[1]}<span class="config-line-number">${m[2]}</span>${m[3]}`;
                        body = m[4];
                    }
                    return `<span class="config-line" data-line="${lineNo}">${numHtml}${renderLineWithSubspecs(body, task.objects, showSubspecs, cat, 'config')}</span>`;
                }).join('');

                return `
                    <div class="config-collapsible ${expanded ? 'expanded' : ''}" data-router="${rName}">
                        <button type="button" class="config-floating-tag" onclick="toggleConfig('${blockId}')">${rName}</button>
                        <div class="config-content ${expanded ? 'expanded' : ''}" id="${blockId}">${linesHtml}</div>
                    </div>
                `;
            }).join('');

            return `${legendHtml}<div class="config-routers-stage"><svg class="joint-connector-svg"></svg><svg class="ref-connector-svg"></svg>${blocks}</div>`;
        }

        function renderDiffOption(rawDiff, task, showSubspecs) {
            const cat = categorizeTerms(task.highlights);
            const zh = (currentLanguage === 'zh');

            return rawDiff.split('\n').map((rawLine) => {
                const trimmed = rawLine.trim();
                if (trimmed === '<br>') return `<div class="diff-line diff-spacer"><br></div>`;
                const refMatch = trimmed.match(/^@@\s+(R\d+)\s+Configuration\s+(\d+(?:,\d+)*)\s+@@$/);
                if (refMatch) {
                    const router = refMatch[1];
                    const lr = refMatch[2];
                    const title = zh ? '点击该选项块在原配置中高亮全部修改' : 'Click this option block to highlight all its changes in the configuration';
                    return `<div class="diff-line diff-context">  <span class="config-reference" data-router="${router}" data-lines="${lr}" title="${escapeHtml(title)}">@@ ${router} Configuration ${lr} @@</span></div>`;
                }
                let cls = 'diff-line diff-context';
                if (trimmed.startsWith('-')) cls = 'diff-line diff-removed';
                else if (trimmed.startsWith('+')) cls = 'diff-line diff-added';
                return `<div class="${cls}">${renderLineWithSubspecs(rawLine, task.objects, showSubspecs, cat, 'diff')}</div>`;
            }).join('');
        }

        function buildFourPanelHTML(taskIdx, showSubspecs, isReview = false) {
            const task = TASKS[taskIdx];
            const langBundle = task[currentLanguage];
            const prefix = isReview ? `ans${taskIdx}` : `q${taskIdx}`;

            const optionsHtml = langBundle.question.options.map((opt) => {
                const diffHtml = renderDiffOption(opt.rawDiff, task, showSubspecs);
                if (!isReview) {
                    return `
                        <div class="option-item">
                            <input type="checkbox" id="${opt.id}" name="options" value="${opt.value}">
                            <div class="option-content-wrapper">
                                <div class="option-diff-content">${diffHtml}</div>
                            </div>
                        </div>
                    `;
                } else {
                    const cls = opt.correct ? 'correct' : 'incorrect';
                    const sym = opt.correct ? '✓' : '✗';
                    return `
                        <div class="option-item">
                            <span class="answer-option-checkmark ${cls}">${sym}</span>
                            <div class="option-content-wrapper">
                                <div class="option-diff-content">${diffHtml}</div>
                            </div>
                        </div>
                    `;
                }
            }).join('');

            const extraHtml = !isReview
                ? `
                    <textarea class="user-notes-input" id="userNotesInput" rows="2" placeholder="${escapeHtml(texts.userNotesPlaceholder)}"></textarea>
                    <div class="btn-container">
                        <button class="btn btn-primary" onclick="openConfirmNextModal()">${texts.nextQuestion}</button>
                    </div>
                `
                : `
                    <div class="answer-explanation">
                        <h4>${texts.answerExplanation}</h4>
                        <div>${langBundle.answer}</div>
                    </div>
                `;

            return `
                <div class="question-layout" data-task-idx="${taskIdx}" data-active-island="">
                    <div class="section panel-topology">
                        <h2 class="topology-heading">
                            <span>${texts.networkTopology}</span>
                            <button type="button" class="rib-mode-toggle-btn" onclick="toggleSymbolicRib(this)">${texts.showSymbolicRib}</button>
                        </h2>
                        <div class="topology-image">
                            ${task.svgFull}
                        </div>
                    </div>

                    <div class="section panel-specification">
                        <h2>${texts.networkSpec}</h2>
                        <div class="specification-text">${langBundle.spec}</div>
                        ${renderIslandInspector(task)}
                    </div>

                    <div class="section panel-config">
                        <h2 class="config-heading">
                            <span>${showSubspecs ? texts.coreConfigWithSubspecs : texts.coreConfig}</span>
                            <div class="config-router-tabs">${renderRouterTabs(task, prefix)}</div>
                        </h2>
                        ${renderRouterConfigs(task, showSubspecs, prefix)}
                    </div>

                    <div class="section panel-questions">
                        <h2>${texts.maintenanceTask}</h2>
                        <div class="question-text">${langBundle.question.text}</div>
                        <div class="question-options">${optionsHtml}</div>
                        ${extraHtml}
                    </div>
                </div>
            `;
        }

        function toggleSymbolicRib(btnEl) {
            if (!btnEl) return;
            const panel = btnEl.closest('.panel-topology');
            const svg = panel ? panel.querySelector('.topo-svg-inline') : null;
            if (!svg) return;
            const isSymbolic = svg.classList.toggle('symbolic-mode');
            btnEl.classList.toggle('active', isSymbolic);
            btnEl.textContent = isSymbolic ? texts.showingSymbolicRib : texts.showSymbolicRib;
        }

        function syncConfigFieldHighlights(layoutEl) {
            if (!layoutEl) return;
            const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
            const task = TASKS[taskIdx];
            if (!task) return;
            const activeIsland = layoutEl.getAttribute('data-active-island') || '';
            const jointList = (activeIsland && task.jointRepairs && task.jointRepairs[activeIsland]) ? task.jointRepairs[activeIsland] : [];
            const objToJoint = {};
            for (const jg of jointList) {
                for (const oid of (jg.objects || [])) {
                    objToJoint[oid] = jg;
                }
            }
            layoutEl.querySelectorAll('.panel-config .config-field').forEach(el => {
                const oid = el.getAttribute('data-obj-id');
                const meta = task.objects[oid];
                el.classList.remove('empty-subspec', 'joint-subspec', 'island-muted');
                el.removeAttribute('data-joint-id');

                if (!meta) {
                    el.classList.add('empty-subspec');
                    if (activeIsland) el.classList.add('island-muted');
                    return;
                }
                if (!meta.canRepair) {
                    el.classList.add('empty-subspec');
                }
                if (activeIsland && meta.islandId !== activeIsland) {
                    el.classList.add('island-muted');
                } else if (objToJoint[oid]) {
                    el.classList.remove('empty-subspec');
                    el.classList.add('joint-subspec');
                    el.setAttribute('data-joint-id', objToJoint[oid].id);
                }
            });
        }

        // Apply active Island selection to a .question-layout container (updates Island cards, Symbolic RIB SVG, config highlights & joint connectors)
        function applyIslandSelection(layoutEl, islandIdStr) {
            if (!layoutEl) return;
            hideTooltip();
            const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
            const task = TASKS[taskIdx];
            if (!task) return;

            const activeIsland = islandIdStr || '';
            layoutEl.setAttribute('data-active-island', activeIsland);

            // 1. Update Island cards
            layoutEl.querySelectorAll('.island-row').forEach(row => {
                const rid = row.getAttribute('data-island-id') || '';
                row.classList.toggle('active', Boolean(activeIsland) && rid === activeIsland);
                row.classList.toggle('island-row-dimmed', Boolean(activeIsland) && rid !== activeIsland);
            });

            // 2. Update Symbolic RIB SVG rows (highlight all prefixes of the selected Island!)
            const pfxInfoByCidr = {};
            for (const pe of (task.prefixes || [])) {
                pfxInfoByCidr[pe.prefix] = pe;
            }
            const topoSvg = layoutEl.querySelector('.topo-svg-inline');
            if (topoSvg) {
                topoSvg.classList.toggle('has-active-prefix', Boolean(activeIsland));
                topoSvg.querySelectorAll('.svg-pfx-row').forEach(g => {
                    const rowPfx = g.getAttribute('data-prefix') || '';
                    const pInfo = pfxInfoByCidr[rowPfx];
                    g.classList.remove('rib-dimmed', 'rib-active-violated', 'rib-active-intact');
                    if (activeIsland) {
                        if (pInfo && pInfo.islandId === activeIsland) {
                            g.classList.add(pInfo.status === 'violated' ? 'rib-active-violated' : 'rib-active-intact');
                        } else {
                            g.classList.add('rib-dimmed');
                        }
                    }
                });
            }

            // 3. Auto-expand routers holding active joint members (if any)
            const jointList = (activeIsland && task.jointRepairs && task.jointRepairs[activeIsland]) ? task.jointRepairs[activeIsland] : [];
            for (const jg of jointList) {
                for (const oid of (jg.objects || [])) {
                    const rPrefix = oid.split(':')[0].toUpperCase();
                    const sec = layoutEl.querySelector(`.config-collapsible[data-router="${rPrefix}"]`);
                    if (sec) {
                        const c = sec.querySelector('.config-content');
                        if (c && !c.classList.contains('expanded')) {
                            setRouterBlockExpanded(c.id, true);
                        }
                    }
                }
            }

            // 4. Update config-field highlight classes in the left Configuration panel
            syncConfigFieldHighlights(layoutEl);

            // 5. Redraw SVG dashed curves for any active multi-object Joint Functional Subspecification
            requestAnimationFrame(() => drawJointConnectors(layoutEl));
        }

        function drawJointConnectors(layoutEl) {
            if (!layoutEl) return;
            const stage = layoutEl.querySelector('.config-routers-stage');
            const svg = stage ? stage.querySelector('.joint-connector-svg') : null;
            if (!stage || !svg) return;
            svg.innerHTML = '';

            const activeKey = layoutEl.getAttribute('data-active-island') || '';
            const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
            const task = TASKS[taskIdx];
            if (!activeKey || !task || !task.jointRepairs || !task.jointRepairs[activeKey]) return;

            const stageRect = stage.getBoundingClientRect();
            if (stageRect.width <= 0) return;

            const ns = 'http://www.w3.org/2000/svg';
            task.jointRepairs[activeKey].forEach((jg, gIdx) => {
                const anchors = [];
                for (const oid of (jg.objects || [])) {
                    const el = stage.querySelector(`.config-field[data-obj-id="${CSS.escape(oid)}"]`);
                    if (el && el.offsetParent !== null) {
                        const r = el.getBoundingClientRect();
                        anchors.push({
                            x: r.left - stageRect.left - 3,
                            y: r.top - stageRect.top + r.height / 2
                        });
                    }
                }
                anchors.sort((a, b) => a.y - b.y);
                for (let i = 0; i + 1 < anchors.length; i++) {
                    const a = anchors[i], b = anchors[i + 1];
                    const span = Math.max(24, Math.min(46, Math.abs(b.y - a.y) * 0.32)) + gIdx * 8;
                    const cx = Math.max(4, Math.min(a.x, b.x) - span);
                    const path = document.createElementNS(ns, 'path');
                    path.setAttribute('d', `M ${a.x} ${a.y} C ${cx} ${a.y}, ${cx} ${b.y}, ${b.x} ${b.y}`);
                    path.setAttribute('class', 'joint-arc-path');
                    path.setAttribute('data-joint-id', jg.id);
                    svg.appendChild(path);

                    for (const pt of [a, b]) {
                        const dot = document.createElementNS(ns, 'circle');
                        dot.setAttribute('cx', String(pt.x));
                        dot.setAttribute('cy', String(pt.y));
                        dot.setAttribute('r', '2.8');
                        dot.setAttribute('class', 'joint-arc-dot');
                        dot.setAttribute('data-joint-id', jg.id);
                        svg.appendChild(dot);
                    }
                }
            });
        }

        function resolveTooltipPayloadForField(field) {
            const layoutEl = field.closest('.question-layout');
            if (!layoutEl) return null;
            const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
            const task = TASKS[taskIdx];
            if (!task) return null;

            const oid = field.getAttribute('data-obj-id');
            const scope = field.getAttribute('data-scope') || 'config';
            const activeIsland = layoutEl.getAttribute('data-active-island') || '';
            const langKey = (currentLanguage === 'zh') ? 'zh' : 'en';

            if (scope === 'config' && activeIsland) {
                const jointId = field.getAttribute('data-joint-id');
                if (jointId && task.jointRepairs && task.jointRepairs[activeIsland]) {
                    const jg = task.jointRepairs[activeIsland].find(g => g.id === jointId);
                    if (jg) return { transHtml: jg[langKey], formula: jg.formula };
                }
            }

            const meta = task.objects[oid];
            if (!meta) return null;
            return { transHtml: meta.full[langKey], formula: meta.full.formula };
        }

        function showQuestion(index) {
            hideTooltip();
            if (index >= TASKS.length) {
                showCompletionScreen();
                return;
            }
            currentQuestionIndex = index;
            const showSubspecs = groupConfig[userGroup][index];
            document.getElementById('currentQuestion').textContent = String(index + 1);
            const pbEl = document.getElementById('progressBar');
            if (pbEl) pbEl.style.width = `${((index + 1) / TASKS.length) * 100}%`;
            document.getElementById('testContent').innerHTML = buildFourPanelHTML(index, showSubspecs, false);

            const task = TASKS[index];
            document.getElementById('fixedTopologyMini').innerHTML = task.svgMini;
            document.getElementById('fixedQuestionInstruction').innerHTML = task[currentLanguage].question.text;

            // Default to no Island selected (both Islands shown in their Blue & Purple colors)
            const layoutEl = document.querySelector('#testContent .question-layout');
            applyIslandSelection(layoutEl, '');

            questionStartTime = Date.now();
            document.getElementById('questionTimer').textContent = '00:00';
            window.scrollTo(0, 0);
            checkScrollStickyBar();
        }

        function setRouterBlockExpanded(blockId, exp) {
            const content = document.getElementById(blockId);
            if (!content) return;
            const sec = content.closest('.config-collapsible');
            const caret = document.getElementById(`caret-${blockId}`);
            const tab = caret ? caret.closest('.config-router-tab') : null;
            content.classList.toggle('expanded', exp);
            if (sec) sec.classList.toggle('expanded', exp);
            if (caret) caret.classList.toggle('expanded', exp);
            if (tab) tab.classList.toggle('expanded', exp);
        }

        function toggleConfig(blockId) {
            hideTooltip();
            const content = document.getElementById(blockId);
            if (!content) return;
            const exp = !content.classList.contains('expanded');
            setRouterBlockExpanded(blockId, exp);
            const layoutEl = content.closest('.question-layout');
            if (layoutEl) requestAnimationFrame(() => drawJointConnectors(layoutEl));
        }

        function clearOptionDiffPreview(layoutEl) {
            const root = layoutEl || document;
            root.querySelectorAll('.option-item.option-preview-active').forEach(el => el.classList.remove('option-preview-active'));
            root.querySelectorAll('.config-reference[data-active]').forEach(el => el.removeAttribute('data-active'));
            root.querySelectorAll('.config-line-added-display').forEach(el => el.remove());
            root.querySelectorAll('.config-line[data-original-html]').forEach(line => {
                line.innerHTML = line.getAttribute('data-original-html');
                line.removeAttribute('data-original-html');
            });
            root.querySelectorAll('.config-line-highlighted, .config-line-highlighted-removed, .config-line-highlighted-added').forEach(line => {
                line.classList.remove('config-line-highlighted', 'config-line-highlighted-removed', 'config-line-highlighted-added');
            });
            if (layoutEl) syncConfigFieldHighlights(layoutEl);
        }

        function toggleOptionDiffPreview(optItem) {
            const layoutEl = optItem.closest('.question-layout');
            if (!layoutEl) return;
            hideTooltip();

            const wasActive = optItem.classList.contains('option-preview-active');
            clearOptionDiffPreview(layoutEl);
            if (wasActive) {
                requestAnimationFrame(() => drawJointConnectors(layoutEl));
                return;
            }

            const diffBox = optItem.querySelector('.option-diff-content');
            if (!diffBox) return;

            const hunks = [];
            let curHunk = null;
            for (const child of Array.from(diffBox.children)) {
                const refEl = child.querySelector ? child.querySelector('.config-reference') : null;
                if (refEl) {
                    const router = refEl.getAttribute('data-router') || '';
                    const nums = (refEl.getAttribute('data-lines') || '').split(',').map(n => parseInt(n.trim(), 10)).filter(n => !isNaN(n));
                    if (router && nums.length) {
                        curHunk = {
                            refEl,
                            router,
                            startLine: Math.min(...nums),
                            endLine: Math.max(...nums),
                            lines: []
                        };
                        hunks.push(curHunk);
                    } else {
                        curHunk = null;
                    }
                } else if (child.classList && child.classList.contains('diff-spacer')) {
                    curHunk = null;
                } else if (curHunk && child.classList && child.classList.contains('diff-line')) {
                    curHunk.lines.push(child);
                }
            }
            if (!hunks.length) return;

            optItem.classList.add('option-preview-active');
            hunks.forEach(h => h.refEl.setAttribute('data-active', '1'));

            // Expand all routers referenced by this option (and collapse unreferenced routers)
            const touchedRouters = [...new Set(hunks.map(h => h.router))];
            layoutEl.querySelectorAll('.panel-config .config-collapsible').forEach(sec => {
                const rName = sec.getAttribute('data-router') || '';
                const content = sec.querySelector('.config-content');
                const shouldExpand = touchedRouters.includes(rName);
                if (content) setRouterBlockExpanded(content.id, shouldExpand);
            });

            let firstHighlightedEl = null;
            const recordFirst = (el) => {
                if (!firstHighlightedEl && el) firstHighlightedEl = el;
            };

            for (const hunk of hunks) {
                const section = layoutEl.querySelector(`.panel-config .config-collapsible[data-router="${hunk.router}"]`);
                if (!section) continue;

                const origMap = new Map();
                section.querySelectorAll('.config-line:not(.config-line-added-display)').forEach(lineEl => {
                    const lno = parseInt(lineEl.getAttribute('data-line') || '0', 10);
                    if (lno > 0) origMap.set(lno, lineEl);
                });

                const maxDigits = String(hunk.endLine).length;
                const gutterWidth = Math.max(2, maxDigits + 1);
                const formatGutter = (sign, lineNo) => {
                    const numStr = String(lineNo);
                    const pad = ' '.repeat(Math.max(0, gutterWidth - 1 - numStr.length));
                    return `${sign}${pad}<span class="config-line-number">${numStr}</span> `;
                };

                const createAddedDisplayEl = (diffLineEl, displayLineNo) => {
                    const bodyHtml = diffLineEl.innerHTML.replace(/^\s*\+ ?/, '');
                    const el = document.createElement('span');
                    el.className = 'config-line config-line-added-display';
                    el.setAttribute('data-line', String(displayLineNo));
                    el.innerHTML = formatGutter('+', displayLineNo) + bodyHtml;
                    const plainBody = (diffLineEl.textContent || '').replace(/^\s*\+ ?/, '').trim();
                    const roleForAdded = /^match\b/i.test(plainBody) ? 'ref' : 'def';
                    el.querySelectorAll('.config-field').forEach(cf => {
                        cf.setAttribute('data-scope', 'config');
                        cf.setAttribute('data-anchor-role', roleForAdded);
                    });
                    return el;
                };

                let curOrig = hunk.startLine;
                let lastAnchorEl = null;

                for (const dl of hunk.lines) {
                    const txt = (dl.textContent || '').trim();
                    if (!txt) continue;

                    if (dl.classList.contains('diff-added')) {
                        const dispNo = lastAnchorEl
                            ? Math.min(hunk.endLine, Math.max(hunk.startLine, curOrig - 1))
                            : hunk.startLine;
                        const addedEl = createAddedDisplayEl(dl, dispNo);
                        if (lastAnchorEl && lastAnchorEl.parentNode) {
                            lastAnchorEl.parentNode.insertBefore(addedEl, lastAnchorEl.nextSibling);
                            lastAnchorEl = addedEl;
                            recordFirst(addedEl);
                        } else {
                            const firstOrig = origMap.get(hunk.startLine);
                            if (firstOrig && firstOrig.parentNode) {
                                firstOrig.parentNode.insertBefore(addedEl, firstOrig);
                                recordFirst(addedEl);
                            }
                        }
                    } else {
                        const dlTrim = (dl.textContent || '').replace(/^\s*- ?/, '').trim();
                        while (curOrig < hunk.endLine) {
                            const cand = origMap.get(curOrig);
                            if (!cand) break;
                            const clone = cand.cloneNode(true);
                            const numSpan = clone.querySelector('.config-line-number');
                            if (numSpan) numSpan.remove();
                            const candTrim = (clone.textContent || '').trim();
                            if (candTrim === '!' && dlTrim !== '!') {
                                if (!cand.hasAttribute('data-original-html')) {
                                    cand.setAttribute('data-original-html', cand.innerHTML);
                                }
                                const origHtml = cand.getAttribute('data-original-html');
                                const m = origHtml.match(/^\s*<span class="config-line-number">\d+<\/span>\s(.*)$/);
                                cand.classList.add('config-line-highlighted');
                                cand.innerHTML = formatGutter(' ', curOrig) + (m ? m[1] : origHtml);
                                recordFirst(cand);
                                lastAnchorEl = cand;
                                curOrig++;
                            } else {
                                break;
                            }
                        }

                        const origEl = origMap.get(curOrig);
                        if (origEl) {
                            if (!origEl.hasAttribute('data-original-html')) {
                                origEl.setAttribute('data-original-html', origEl.innerHTML);
                            }
                            const origHtml = origEl.getAttribute('data-original-html');
                            const m = origHtml.match(/^\s*<span class="config-line-number">\d+<\/span>\s(.*)$/);
                            const origBodyHtml = m ? m[1] : origHtml;
                            if (dl.classList.contains('diff-removed')) {
                                origEl.classList.add('config-line-highlighted-removed');
                                origEl.innerHTML = formatGutter('-', curOrig) + origBodyHtml;
                            } else {
                                origEl.classList.add('config-line-highlighted');
                                origEl.innerHTML = formatGutter(' ', curOrig) + origBodyHtml;
                            }
                            recordFirst(origEl);
                            lastAnchorEl = origEl;
                        }
                        curOrig++;
                    }
                }
            }

            syncConfigFieldHighlights(layoutEl);
            requestAnimationFrame(() => drawJointConnectors(layoutEl));

            if (firstHighlightedEl) {
                const r = firstHighlightedEl.getBoundingClientRect();
                if (r.top < 70 || r.bottom > window.innerHeight - 40) {
                    firstHighlightedEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
                }
            }
        }

        // Clickable subspec object (expand formula + copy all), prefix pill, Symbolic RIB row, or entire option block (except checkbox)
        document.addEventListener('click', (e) => {
            if (e.target.closest('input[type="checkbox"]')) {
                return;
            }

            const subspecField = e.target.closest('.config-field');
            if (subspecField) {
                e.preventDefault();
                e.stopPropagation();
                const payload = resolveTooltipPayloadForField(subspecField);
                if (payload) {
                    renderTooltipForField(subspecField, true);
                    copyToClipboard(buildClipboardTextFromPayload(payload));
                }
                return;
            }

            const islandRow = e.target.closest('.island-row');
            if (islandRow) {
                e.preventDefault();
                const layoutEl = islandRow.closest('.question-layout');
                if (!layoutEl) return;
                const clicked = islandRow.getAttribute('data-island-id') || '';
                const current = layoutEl.getAttribute('data-active-island') || '';
                applyIslandSelection(layoutEl, clicked === current ? '' : clicked);
                return;
            }

            const svgRow = e.target.closest('.svg-pfx-row');
            if (svgRow) {
                const layoutEl = svgRow.closest('.question-layout');
                if (!layoutEl) return;
                const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
                const task = TASKS[taskIdx];
                const rowPfx = svgRow.getAttribute('data-prefix') || '';
                const pEntry = (task && task.prefixes || []).find(p => p.prefix === rowPfx);
                const clickedIsland = pEntry ? (pEntry.islandId || '') : '';
                if (!clickedIsland) return;
                const current = layoutEl.getAttribute('data-active-island') || '';
                applyIslandSelection(layoutEl, clickedIsland === current ? '' : clickedIsland);
                return;
            }

            const optItem = e.target.closest('.option-item');
            if (optItem) {
                e.preventDefault();
                e.stopPropagation();
                toggleOptionDiffPreview(optItem);
            }
        });

        // Hover Tooltip Delegation (highlights same-object clauses + joint partner objects & dashed arc)
        function ensureTooltip() {
            if (!globalTooltip) {
                globalTooltip = document.createElement('div');
                globalTooltip.className = 'tooltip';
                document.body.appendChild(globalTooltip);
            }
            return globalTooltip;
        }

        function clearRefHoverArtifacts() {
            document.querySelectorAll('.config-field-def-target').forEach(el => el.classList.remove('config-field-def-target'));
            document.querySelectorAll('.config-field-ref-peer').forEach(el => el.classList.remove('config-field-ref-peer'));
            document.querySelectorAll('.config-line-obj-hover').forEach(el => el.classList.remove('config-line-obj-hover', 'island-purple-hover'));
            document.querySelectorAll('.ref-connector-svg').forEach(svg => { svg.innerHTML = ''; });
        }

        function collectLiveDefLineElements(routerSec, task, routerName, baseDefId) {
            if (!routerSec || !baseDefId) return [];
            const contentEl = routerSec.querySelector('.config-content');
            if (!contentEl) return [];
            const staticSet = new Set((task && task.routerDefLines && task.routerDefLines[routerName] && task.routerDefLines[routerName][baseDefId]) || []);
            const isRouteMap = baseDefId.includes(':route_map:');
            const escDef = CSS.escape(baseDefId);
            const result = [];
            let inAddedRouteMapClause = false;

            for (const lineEl of Array.from(contentEl.querySelectorAll('.config-line'))) {
                const isAdded = lineEl.classList.contains('config-line-added-display');
                const hasOwnDef = Boolean(lineEl.querySelector(`.config-field[data-anchor-role="def"][data-def-id="${escDef}"]`));
                if (hasOwnDef) {
                    result.push(lineEl);
                    if (isRouteMap && isAdded) inAddedRouteMapClause = true;
                    continue;
                }
                if (isAdded) {
                    if (isRouteMap && inAddedRouteMapClause) {
                        const clone = lineEl.cloneNode(true);
                        const numS = clone.querySelector('.config-line-number');
                        if (numS) numS.remove();
                        const rawAfterGutter = (clone.textContent || '').replace(/^[+-]\s*/, '');
                        if (/^\s+\S/.test(rawAfterGutter)) {
                            result.push(lineEl);
                            continue;
                        }
                    }
                    inAddedRouteMapClause = false;
                } else {
                    inAddedRouteMapClause = false;
                    const lno = parseInt(lineEl.getAttribute('data-line') || '0', 10);
                    if (staticSet.has(lno)) result.push(lineEl);
                }
            }
            return result;
        }

        function drawRefToDefConnectors(routerSec, defFields, refFields, activeField) {
            const firstDef = (defFields && defFields.length) ? defFields[0] : null;
            const stage = firstDef ? firstDef.closest('.config-routers-stage') : null;
            const svg = stage ? stage.querySelector('.ref-connector-svg') : null;
            if (!stage || !svg || !firstDef) return;
            svg.innerHTML = '';

            const stageR = stage.getBoundingClientRect();
            if (stageR.width <= 0) return;

            const ns = 'http://www.w3.org/2000/svg';
            let minLeft = Infinity, maxRight = -Infinity, minTop = Infinity, maxBottom = -Infinity;
            for (const df of defFields) {
                const r = df.getBoundingClientRect();
                minLeft = Math.min(minLeft, r.left - stageR.left);
                maxRight = Math.max(maxRight, r.right - stageR.left);
                minTop = Math.min(minTop, r.top - stageR.top);
                maxBottom = Math.max(maxBottom, r.bottom - stageR.top);
            }

            const multiDef = defFields.length > 1;
            if (multiDef) {
                const padX = 3;
                const padY = 2.5;
                const box = document.createElementNS(ns, 'rect');
                box.setAttribute('x', (minLeft - padX).toFixed(1));
                box.setAttribute('y', (minTop - padY).toFixed(1));
                box.setAttribute('width', Math.max(4, (maxRight - minLeft) + padX * 2).toFixed(1));
                box.setAttribute('height', Math.max(4, (maxBottom - minTop) + padY * 2).toFixed(1));
                box.setAttribute('rx', '4');
                box.setAttribute('ry', '4');
                box.setAttribute('class', 'def-group-box');
                svg.appendChild(box);
            }

            if (!refFields || !refFields.length) return;

            const uid = Math.random().toString(36).slice(2, 8);
            const primaryMarkerId = `ref-arrow-pri-${uid}`;
            const peerMarkerId = `ref-arrow-peer-${uid}`;
            const defs = document.createElementNS(ns, 'defs');

            const addMarker = (id, fill) => {
                const m = document.createElementNS(ns, 'marker');
                m.setAttribute('id', id);
                m.setAttribute('markerWidth', '7');
                m.setAttribute('markerHeight', '7');
                m.setAttribute('refX', '5.5');
                m.setAttribute('refY', '3.5');
                m.setAttribute('orient', 'auto');
                const poly = document.createElementNS(ns, 'polygon');
                poly.setAttribute('points', '0 0.5, 6 3.5, 0 6.5');
                poly.setAttribute('fill', fill);
                m.appendChild(poly);
                defs.appendChild(m);
            };
            addMarker(primaryMarkerId, '#455a64');
            addMarker(peerMarkerId, '#546e7a');
            svg.insertBefore(defs, svg.firstChild);

            const isDefActive = Boolean(activeField && activeField.getAttribute('data-anchor-role') === 'def');
            const defCenterX = (minLeft + maxRight) / 2;
            const defMidY = stageR.top + (minTop + maxBottom) / 2;
            const targetPad = multiDef ? 5 : 3;

            const belowItems = [];
            const aboveItems = [];
            for (const rf of refFields) {
                const r = rf.getBoundingClientRect();
                const item = { el: rf, rect: r, midY: (r.top + r.bottom) / 2 };
                if (item.midY >= defMidY) belowItems.push(item);
                else aboveItems.push(item);
            }

            const renderGroup = (items, defAbove) => {
                if (!items.length) return;
                // Sort by distance from def: idx 0 = inner arc (closest), idx N-1 = outer arc (furthest)
                items.sort((a, b) => defAbove ? (a.midY - b.midY) : (b.midY - a.midY));
                const N = items.length;

                // Point to bottommost def when refs are below, or topmost def when refs are above
                const tx = defCenterX;
                const ty = defAbove ? (maxBottom + targetPad) : (minTop - targetPad);
                let maxRefCenter = 0;
                let maxRefRight = 0;
                for (const it of items) {
                    const rl = it.rect.left - stageR.left;
                    const rr = it.rect.right - stageR.left;
                    maxRefCenter = Math.max(maxRefCenter, (rl + rr) / 2);
                    maxRefRight = Math.max(maxRefRight, rr);
                }

                // Draw peer arcs first so the active arc sits cleanly on top at the shared landing point
                const drawOrder = items.map((it, idx) => ({ it, idx }));
                drawOrder.sort((a, b) => {
                    const aPri = isDefActive || a.it.el === activeField ? 1 : 0;
                    const bPri = isDefActive || b.it.el === activeField ? 1 : 0;
                    return aPri - bPri;
                });

                for (const { it, idx } of drawOrder) {
                    const isPrimary = isDefActive || (it.el === activeField);
                    const refLeft = it.rect.left - stageR.left;
                    const refW = it.rect.width;
                    const startFrac = (N === 1) ? 0.5 : (0.5 + 0.36 * (idx / (N - 1)));
                    const sx = refLeft + refW * startFrac;
                    const sy = defAbove ? (it.rect.top - stageR.top - 1) : (it.rect.bottom - stageR.top + 1);
                    const dy = Math.abs(sy - ty);
                    const bow = Math.min(34, Math.max(18, dy * 0.16)) + idx * 32;
                    const anchorX = (idx === 0)
                        ? Math.max(sx, tx)
                        : Math.max(maxRefRight - 14, maxRefCenter, tx);

                    const cx1 = Math.min(stageR.width - 8, anchorX + bow);
                    const cy1 = defAbove
                        ? (sy - dy * (idx === 0 ? 0.35 : 0.38))
                        : (sy + dy * (idx === 0 ? 0.35 : 0.38));
                    const cx2 = Math.min(stageR.width - 8, anchorX + bow);
                    const topPull = 0.35 - Math.min(0.14, idx * 0.05);
                    const cy2 = defAbove ? (ty + dy * topPull) : (ty - dy * topPull);

                    const path = document.createElementNS(ns, 'path');
                    path.setAttribute('d', `M ${sx.toFixed(1)} ${sy.toFixed(1)} C ${cx1.toFixed(1)} ${cy1.toFixed(1)}, ${cx2.toFixed(1)} ${cy2.toFixed(1)}, ${tx.toFixed(1)} ${ty.toFixed(1)}`);
                    path.setAttribute('class', isPrimary ? 'ref-arc-path' : 'ref-arc-path ref-arc-peer');
                    path.setAttribute('marker-end', `url(#${isPrimary ? primaryMarkerId : peerMarkerId})`);
                    svg.appendChild(path);

                    const startDot = document.createElementNS(ns, 'circle');
                    startDot.setAttribute('cx', sx.toFixed(1));
                    startDot.setAttribute('cy', sy.toFixed(1));
                    startDot.setAttribute('r', isPrimary ? '2.5' : '2.2');
                    startDot.setAttribute('class', isPrimary ? 'ref-arc-dot' : 'ref-arc-dot ref-arc-peer');
                    svg.appendChild(startDot);
                }
            };

            renderGroup(belowItems, true);
            renderGroup(aboveItems, false);
        }

        function measureTightLineRect(el) {
            try {
                const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
                let firstNode = null, firstIdx = 0;
                let lastNode = null, lastIdx = 0;
                let n;
                while ((n = walker.nextNode())) {
                    const val = n.nodeValue || '';
                    const mStart = val.search(/\S/);
                    if (mStart !== -1) {
                        if (!firstNode) {
                            firstNode = n;
                            firstIdx = mStart;
                        }
                        const trimmedRight = val.replace(/\s+$/, '');
                        lastNode = n;
                        lastIdx = trimmedRight.length;
                    }
                }
                if (firstNode && lastNode) {
                    const range = document.createRange();
                    range.setStart(firstNode, firstIdx);
                    range.setEnd(lastNode, lastIdx);
                    const r = range.getBoundingClientRect();
                    if (r && r.width > 0 && r.height > 0) return r;
                }
            } catch (_) {}
            return el.getBoundingClientRect();
        }

        function maxSvgPathRightInYBand(pathEl, stageRect, yTop, yBottom) {
            let maxX = -Infinity;
            try {
                const total = pathEl.getTotalLength();
                const steps = 32;
                for (let i = 0; i <= steps; i++) {
                    const pt = pathEl.getPointAtLength((total * i) / steps);
                    const vy = stageRect.top + pt.y;
                    if (vy >= yTop && vy <= yBottom) {
                        const vx = stageRect.left + pt.x;
                        if (vx > maxX) maxX = vx;
                    }
                }
            } catch (_) {}
            return maxX;
        }

        function collectTooltipAvoidContext(field, task, layoutEl, routerSec, routerName, scope, anchorRole, oid, defId, jointId) {
            const fRect = field.getBoundingClientRect();
            const lineRects = [fRect];
            let stageRect = null;
            let svgPaths = [];

            const baseDefId = defId || oid;
            if (scope === 'config' && routerSec && baseDefId) {
                const stage = field.closest('.config-routers-stage');
                if (stage) {
                    stageRect = stage.getBoundingClientRect();
                    svgPaths = [
                        ...Array.from(stage.querySelectorAll('.ref-arc-path')),
                        ...Array.from(stage.querySelectorAll('.joint-arc-path.hovered'))
                    ];
                }
                if (jointId && layoutEl && task && task.jointRepairs) {
                    const activeKey = layoutEl.getAttribute('data-active-island') || '';
                    const jg = (task.jointRepairs[activeKey] || []).find(g => g.id === jointId);
                    const memberOids = jg ? (jg.objects || [oid]) : [oid];
                    for (const mOid of memberOids) {
                        const mDef = mOid.includes('@') ? mOid.split('@')[0] : mOid;
                        const rPfx = mDef.split(':')[0].toUpperCase();
                        const sec = layoutEl.querySelector(`.config-collapsible[data-router="${rPfx}"]`);
                        const lns = (task.routerDefLines && task.routerDefLines[rPfx] && task.routerDefLines[rPfx][mDef]) || [];
                        if (sec) {
                            for (const ln of lns) {
                                const lineEl = sec.querySelector(`.config-line[data-line="${ln}"]`);
                                if (lineEl) lineRects.push(measureTightLineRect(lineEl));
                            }
                        }
                    }
                } else if (anchorRole === 'ref') {
                    const hostLine = field.closest('.config-line');
                    if (hostLine) lineRects.push(measureTightLineRect(hostLine));
                } else {
                    const liveDefLines = collectLiveDefLineElements(routerSec, task, routerName, baseDefId);
                    for (const lineEl of liveDefLines) {
                        lineRects.push(measureTightLineRect(lineEl));
                    }
                }
            } else if (scope === 'diff') {
                const diffBox = field.closest('.option-diff-content');
                const hostLine = field.closest('.diff-line');
                if (diffBox && hostLine) {
                    const children = Array.from(diffBox.children);
                    const idx = children.indexOf(hostLine);
                    if (idx >= 0) {
                        let lo = idx, hi = idx;
                        const isHunkBodyLine = (el) => el && el.classList.contains('diff-line') && !el.classList.contains('diff-spacer') && !el.querySelector('.config-reference');
                        while (lo > 0 && isHunkBodyLine(children[lo - 1])) lo--;
                        while (hi + 1 < children.length && isHunkBodyLine(children[hi + 1])) hi++;
                        for (let k = lo; k <= hi; k++) {
                            if (isHunkBodyLine(children[k])) {
                                lineRects.push(measureTightLineRect(children[k]));
                            }
                        }
                    }
                }
            }

            let top = fRect.top, bottom = fRect.bottom, left = fRect.left, right = fRect.right;
            for (const r of lineRects) {
                if (!r || (r.width <= 0 && r.height <= 0)) continue;
                if (r.top < top) top = r.top;
                if (r.bottom > bottom) bottom = r.bottom;
                if (r.left < left) left = r.left;
                if (r.right > right) right = r.right;
            }
            return { top, bottom, left, right, lineRects, stageRect, svgPaths };
        }

        function rectOverlapArea(a, b) {
            const xOverlap = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
            const yOverlap = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
            return xOverlap * yOverlap;
        }

        function positionTooltipAvoidingBlock(tp, fieldRect, ctx, scope) {
            const SIDE_GAP = 10;
            const VERT_GAP = 12;
            const MARGIN = 10;
            const vw = window.innerWidth;
            const vh = window.innerHeight;
            const tpW = tp.offsetWidth;
            const tpH = tp.offsetHeight;
            const clampX = (x) => Math.max(MARGIN, Math.min(vw - tpW - MARGIN, x));
            const clampY = (y) => Math.max(MARGIN, Math.min(vh - tpH - MARGIN, y));
            const fCenterX = fieldRect.left + fieldRect.width / 2;
            const fCenterY = fieldRect.top + fieldRect.height / 2;

            const sideTop = clampY(fCenterY - tpH / 2);
            const sideBottom = sideTop + tpH;

            // Compute snug right/left boundaries strictly within the tooltip's vertical band [sideTop, sideBottom]
            let bandRight = fieldRect.right;
            let bandLeft = fieldRect.left;
            for (const r of (ctx.lineRects || [])) {
                if (!r || (r.width <= 0 && r.height <= 0)) continue;
                if (r.bottom >= sideTop - 2 && r.top <= sideBottom + 2) {
                    if (r.right > bandRight) bandRight = r.right;
                    if (r.left < bandLeft) bandLeft = r.left;
                }
            }
            if (ctx.stageRect && ctx.svgPaths && ctx.svgPaths.length > 0) {
                for (const pEl of ctx.svgPaths) {
                    const arcRight = maxSvgPathRightInYBand(pEl, ctx.stageRect, sideTop - 3, sideBottom + 3);
                    if (arcRight > bandRight) bandRight = arcRight + 4;
                }
            }

            const makeRight = () => {
                const rawLeft = bandRight + SIDE_GAP;
                const left = clampX(rawLeft);
                const top = sideTop;
                return {
                    dir: 'right',
                    fits: rawLeft + tpW <= vw - MARGIN,
                    left,
                    top,
                    applyArrow: () => {
                        tp.style.setProperty('--arrow-left', '-12px');
                        tp.style.setProperty('--arrow-top', `${Math.max(18, Math.min(tpH - 18, fCenterY - top))}px`);
                        tp.style.setProperty('--arrow-transform', 'translateY(-50%)');
                        tp.style.setProperty('--arrow-border', 'transparent #9e9e9e transparent transparent');
                    }
                };
            };

            const makeLeft = () => {
                const rawLeft = bandLeft - tpW - SIDE_GAP;
                const left = clampX(rawLeft);
                const top = sideTop;
                return {
                    dir: 'left',
                    fits: rawLeft >= MARGIN,
                    left,
                    top,
                    applyArrow: () => {
                        tp.style.setProperty('--arrow-left', '100%');
                        tp.style.setProperty('--arrow-top', `${Math.max(18, Math.min(tpH - 18, fCenterY - top))}px`);
                        tp.style.setProperty('--arrow-transform', 'translateY(-50%)');
                        tp.style.setProperty('--arrow-border', 'transparent transparent transparent #9e9e9e');
                    }
                };
            };

            const makeAbove = () => {
                const rawTop = ctx.top - tpH - VERT_GAP;
                const left = clampX(fCenterX - tpW / 2);
                const top = clampY(rawTop);
                return {
                    dir: 'above',
                    fits: rawTop >= MARGIN,
                    left,
                    top,
                    applyArrow: () => {
                        tp.style.setProperty('--arrow-top', '100%');
                        tp.style.setProperty('--arrow-left', `${Math.max(20, Math.min(tpW - 20, fCenterX - left))}px`);
                        tp.style.setProperty('--arrow-transform', 'translateX(-50%)');
                        tp.style.setProperty('--arrow-border', '#9e9e9e transparent transparent transparent');
                    }
                };
            };

            const makeBelow = () => {
                const rawTop = ctx.bottom + VERT_GAP;
                const left = clampX(fCenterX - tpW / 2);
                const top = clampY(rawTop);
                return {
                    dir: 'below',
                    fits: rawTop + tpH <= vh - MARGIN,
                    left,
                    top,
                    applyArrow: () => {
                        tp.style.setProperty('--arrow-top', '-12px');
                        tp.style.setProperty('--arrow-left', `${Math.max(20, Math.min(tpW - 20, fCenterX - left))}px`);
                        tp.style.setProperty('--arrow-transform', 'translateX(-50%)');
                        tp.style.setProperty('--arrow-border', 'transparent transparent #9e9e9e transparent');
                    }
                };
            };

            const right = makeRight(), left = makeLeft(), above = makeAbove(), below = makeBelow();
            // Pure configuration subspecs -> RIGHT; Option diff subspecs -> LEFT
            const candidates = (scope === 'diff')
                ? [left, above, below, right]
                : [right, above, below, left];

            let chosen = candidates.find(c => c.fits);
            if (!chosen) {
                chosen = candidates.reduce((best, cur) => {
                    const curArea = rectOverlapArea(
                        { left: cur.left, top: cur.top, right: cur.left + tpW, bottom: cur.top + tpH },
                        ctx
                    );
                    const bestArea = rectOverlapArea(
                        { left: best.left, top: best.top, right: best.left + tpW, bottom: best.top + tpH },
                        ctx
                    );
                    return curArea < bestArea ? cur : best;
                });
                tp.style.setProperty('--arrow-border', 'transparent');
            } else {
                chosen.applyArrow();
            }

            tp.style.left = `${chosen.left}px`;
            tp.style.top = `${chosen.top}px`;
        }

        let currentHoveredField = null;

        function hideTooltip() {
            currentHoveredField = null;
            if (globalTooltip) {
                globalTooltip.classList.remove('show');
                globalTooltip.style.visibility = 'hidden';
                globalTooltip.style.opacity = '0';
            }
            document.querySelectorAll('.config-field-showing-tooltip').forEach(f => f.classList.remove('config-field-showing-tooltip'));
            document.querySelectorAll('.joint-arc-path.hovered').forEach(p => p.classList.remove('hovered'));
            clearRefHoverArtifacts();
        }

        function renderTooltipForField(field, showFormula) {
            const payload = resolveTooltipPayloadForField(field);
            if (!payload) return;
            const subspecHtml = formatPayloadHTML(payload, showFormula);
            if (!subspecHtml) return;

            currentHoveredField = field;
            document.querySelectorAll('.config-field-showing-tooltip').forEach(f => f.classList.remove('config-field-showing-tooltip'));
            document.querySelectorAll('.joint-arc-path.hovered').forEach(p => p.classList.remove('hovered'));
            clearRefHoverArtifacts();

            const layoutEl = field.closest('.question-layout');
            const taskIdx = layoutEl ? parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10) : 0;
            const task = TASKS[taskIdx];
            const panel = field.closest('.section') || document;
            const routerSec = field.closest('.config-collapsible');
            const routerName = routerSec ? routerSec.getAttribute('data-router') : '';
            const scope = field.getAttribute('data-scope') || 'config';
            const anchorRole = field.getAttribute('data-anchor-role') || 'def';
            const jointId = field.getAttribute('data-joint-id');
            const oid = field.getAttribute('data-obj-id');
            const defId = field.getAttribute('data-def-id') || (oid && oid.includes('@') ? oid.split('@')[0] : oid);
            let hasRefSpan = false;

            if (scope === 'config' && routerSec && defId) {
                const liveDefLines = collectLiveDefLineElements(routerSec, task, routerName, defId);
                const isPurpleObj = field.classList.contains('island-purple');
                if (liveDefLines.length > 1) {
                    for (const lineEl of liveDefLines) {
                        lineEl.classList.add('config-line-obj-hover');
                        if (isPurpleObj) lineEl.classList.add('island-purple-hover');
                    }
                }

                const allDefs = Array.from(routerSec.querySelectorAll(`.config-field[data-anchor-role="def"][data-def-id="${CSS.escape(defId)}"]`)).filter(el => el.offsetParent !== null);
                const allRefs = Array.from(routerSec.querySelectorAll(`.config-field[data-anchor-role="ref"][data-def-id="${CSS.escape(defId)}"]`)).filter(el => el.offsetParent !== null);

                if (jointId) {
                    panel.querySelectorAll(`.config-field[data-joint-id="${CSS.escape(jointId)}"]`).forEach(f => f.classList.add('config-field-showing-tooltip'));
                    panel.querySelectorAll(`.joint-arc-path[data-joint-id="${CSS.escape(jointId)}"]`).forEach(p => p.classList.add('hovered'));
                } else if (anchorRole === 'ref') {
                    field.classList.add('config-field-showing-tooltip');
                    if (allDefs.length > 0) {
                        if (allDefs.length === 1) {
                            allDefs[0].classList.add('config-field-def-target');
                        }
                        allRefs.forEach(rf => {
                            if (rf !== field) rf.classList.add('config-field-ref-peer');
                        });
                        drawRefToDefConnectors(routerSec, allDefs, allRefs, field);
                    }
                } else {
                    allDefs.forEach(df => df.classList.add('config-field-showing-tooltip'));
                    if (allDefs.length > 0 && allRefs.length > 0) {
                        allRefs.forEach(rf => rf.classList.add('config-field-def-target'));
                        drawRefToDefConnectors(routerSec, allDefs, allRefs, allDefs[0]);
                    }
                }
            } else {
                field.classList.add('config-field-showing-tooltip');
            }

            const tp = ensureTooltip();
            tp.innerHTML = subspecHtml;
            tp.style.display = 'block';

            requestAnimationFrame(() => {
                const fieldRect = field.getBoundingClientRect();
                const avoidCtx = collectTooltipAvoidContext(field, task, layoutEl, routerSec, routerName, scope, anchorRole, oid, defId, jointId);
                positionTooltipAvoidingBlock(tp, fieldRect, avoidCtx, scope);
                tp.style.visibility = 'visible';
                tp.style.opacity = '1';
                tp.classList.add('show');
            });
        }

        document.addEventListener('mouseover', (e) => {
            const field = e.target.closest('.config-field');
            if (!field) return;
            if (field === currentHoveredField) return;
            renderTooltipForField(field, false);
        });

        document.addEventListener('mouseout', (e) => {
            const field = e.target.closest('.config-field');
            if (!field) return;
            if (field.contains(e.relatedTarget)) return;
            hideTooltip();
        });

        function toggleFixedBar() {
            fixedBarEnabled = !fixedBarEnabled;
            document.getElementById('fixedBarToggleBtn').classList.toggle('active', fixedBarEnabled);
            document.getElementById('fixedBarToggleText').textContent = fixedBarEnabled ? texts.hideFixedBar : texts.showFixedBar;
            checkScrollStickyBar();
        }

        function checkScrollStickyBar() {
            const bar = document.getElementById('fixedTopBar');
            if (!bar) return;
            if (!fixedBarEnabled || currentQuestionIndex < 0 || currentQuestionIndex >= TASKS.length) {
                bar.classList.remove('visible');
                return;
            }
            const topo = document.querySelector('#testContent .panel-topology');
            if (!topo) {
                bar.classList.remove('visible');
                return;
            }
            bar.classList.toggle('visible', topo.getBoundingClientRect().bottom < 30);
        }

        window.addEventListener('scroll', checkScrollStickyBar, { passive: true });
        window.addEventListener('resize', () => {
            checkScrollStickyBar();
            document.querySelectorAll('.question-layout').forEach(el => drawJointConnectors(el));
        }, { passive: true });

        function openConfirmNextModal() { document.getElementById('confirmModal').style.display = 'block'; }
        function closeConfirmModal() { document.getElementById('confirmModal').style.display = 'none'; }
        function closeSusValidationModal() { document.getElementById('susValidationModal').style.display = 'none'; }

        function confirmSelection() {
            closeConfirmModal();
            const selected = Array.from(document.querySelectorAll('#testContent input[name="options"]:checked')).map(cb => cb.value);
            const noteEl = document.getElementById('userNotesInput');
            answers.push(selected);
            userNotes.push(noteEl ? noteEl.value.trim() : '');
            questionTimes.push(Date.now() - questionStartTime);
            showQuestion(currentQuestionIndex + 1);
        }

        function checkTaskCorrect(selectedValues, taskIdx) {
            const opts = TASKS[taskIdx][currentLanguage].question.options;
            const expected = opts.filter(o => o.correct).map(o => o.value).sort();
            const actual = [...(selectedValues || [])].sort();
            return expected.length === actual.length && expected.every((v, i) => v === actual[i]);
        }

        let currentAnswerReviewIdx = 0;

        function showCompletionScreen() {
            currentQuestionIndex = TASKS.length;
            stopTimer();
            hideTooltip();
            document.getElementById('fixedTopBar').classList.remove('visible');
            document.getElementById('fixedBarToggleBtn').style.display = 'none';
            document.getElementById('progressBarContainer').style.display = 'none';

            const susHtml = Array.from({ length: 10 }, (_, idx) => {
                const q = idx + 1;
                const radios = [1, 2, 3, 4, 5].map(v => `
                    <div class="sus-likert-option"><input type="radio" name="sus${q}" value="${v}"></div>
                `).join('');
                return `<div class="sus-question"><label>${q}. ${texts[`susQuestion${q}`]}</label><div class="sus-likert-scale">${radios}</div></div>`;
            }).join('');

            const reviewHtml = TASKS.map((_, idx) => `
                <div class="answer-page ${idx === 0 ? 'active' : ''}" id="answerPage${idx}">
                    ${buildFourPanelHTML(idx, true, true)}
                </div>
            `).join('');

            document.getElementById('testContent').innerHTML = `
                <div class="completion-screen" id="completionMainView">
                    <div class="completion-description">
                        <h2>${texts.completionTitle}</h2>
                        <p class="completion-text">${texts.completionText}</p>
                    </div>
                    <div class="completion-layout">
                        <div class="completion-card">
                            <h3>${texts.sus}</h3>
                            <div class="sus-scale-legend">
                                <div class="sus-likert-labels">
                                    <span>1 (${texts.stronglyDisagree})</span>
                                    <span>2 (${texts.disagree})</span>
                                    <span>3 (${texts.neutral})</span>
                                    <span>4 (${texts.agree})</span>
                                    <span>5 (${texts.stronglyAgree})</span>
                                </div>
                            </div>
                            ${susHtml}
                        </div>
                        <div class="completion-card">
                            <h3>${texts.survey}</h3>
                            <div class="survey-question">
                                <label>1. ${texts.surveyQuestion1}</label>
                                <textarea id="surveyQ1" placeholder="${escapeHtml(texts.surveyQuestion1Placeholder)}"></textarea>
                            </div>
                            <div class="survey-question">
                                <label>2. ${texts.surveyQuestion2}</label>
                                <textarea id="surveyQ2" placeholder="${escapeHtml(texts.surveyQuestion2Placeholder)}"></textarea>
                            </div>
                            <div class="completion-buttons">
                                <button class="btn btn-primary" onclick="openAnswerReview()">${texts.viewAnswerExplanations}</button>
                                <button class="submit-survey-btn" id="completeBtn" onclick="submitSurvey()">${texts.complete}</button>
                            </div>
                        </div>
                    </div>
                </div>

                <div id="answerPagesContainer" style="display: none;">
                    <div class="answer-navigation-container">
                        <div class="answer-navigation-row">
                            <div class="answer-nav-buttons">
                                <button class="btn btn-secondary" onclick="closeAnswerReview()">${texts.backToResults}</button>
                                <button class="btn btn-primary" id="prevAnsBtn" onclick="stepAnswerReview(-1)">${texts.previousAnswer}</button>
                                <button class="btn btn-primary" id="nextAnsBtn" onclick="stepAnswerReview(1)">${texts.nextAnswer}</button>
                            </div>
                            <div style="font-weight:bold;color:#667eea;font-size:1.1em;">
                                ${texts.answerCounter} <span id="ansIdxLabel">1</span> ${texts.of} ${TASKS.length}
                            </div>
                        </div>
                    </div>
                    ${reviewHtml}
                </div>
            `;
            window.scrollTo(0, 0);
        }

        function openAnswerReview() {
            hideTooltip();
            document.getElementById('completionMainView').style.display = 'none';
            document.getElementById('answerPagesContainer').style.display = 'block';
            showAnswerReviewPage(0);
        }

        function closeAnswerReview() {
            hideTooltip();
            document.getElementById('answerPagesContainer').style.display = 'none';
            document.getElementById('completionMainView').style.display = 'block';
            window.scrollTo(0, 0);
        }

        function stepAnswerReview(delta) {
            const next = currentAnswerReviewIdx + delta;
            if (next >= 0 && next < TASKS.length) showAnswerReviewPage(next);
        }

        function showAnswerReviewPage(idx) {
            hideTooltip();
            currentAnswerReviewIdx = idx;
            TASKS.forEach((t, i) => {
                const el = document.getElementById(`answerPage${i}`);
                if (el) {
                    el.classList.toggle('active', i === idx);
                    if (i === idx) {
                        const layoutEl = el.querySelector('.question-layout');
                        applyIslandSelection(layoutEl, '');
                    }
                }
            });
            document.getElementById('ansIdxLabel').textContent = String(idx + 1);
            document.getElementById('prevAnsBtn').disabled = (idx === 0);
            document.getElementById('nextAnsBtn').disabled = (idx === TASKS.length - 1);
            window.scrollTo(0, 0);
        }

        function downloadDataAsFile(testData) {
            const blob = new Blob([JSON.stringify(testData, null, 2)], { type: 'application/json' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `user-study-data-${userNumber || 'anon'}-${testData.timestamp.replace(/[:.]/g, '-')}.json`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        }

        function showNetlifySubmitBanner() {
            const btnWrap = document.querySelector('.completion-buttons');
            if (!btnWrap || document.getElementById('netlifySubmitSuccess')) return;
            const msg = document.createElement('div');
            msg.id = 'netlifySubmitSuccess';
            msg.style.cssText = 'text-align: center; padding: 12px 16px; background: #ecfdf5; border: 1px solid #a7f3d0; border-radius: 8px; margin-top: 14px; color: #065f46; font-weight: 600; font-size: 15px;';
            msg.textContent = texts.submitSuccessMsg;
            btnWrap.insertAdjacentElement('afterend', msg);
        }

        function submitToNetlify(testData) {
            if (window.location.protocol === 'file:') {
                downloadDataAsFile(testData);
                return;
            }
            try {
                const form = document.querySelector('form[name="user-study-results"]');
                if (!form) {
                    downloadDataAsFile(testData);
                    return;
                }
                form.querySelector('input[name="timestamp"]').value = testData.timestamp;
                form.querySelector('input[name="userGroup"]').value = testData.userGroup;
                form.querySelector('input[name="language"]').value = testData.language;
                form.querySelector('input[name="userNumber"]').value = testData.userNumber || '';
                form.querySelector('input[name="totalTime"]').value = testData.totalTime || '00:00';
                form.querySelector('input[name="score"]').value = String(testData.score ?? 0);
                form.querySelector('input[name="totalQuestions"]').value = String(testData.totalQuestions ?? 0);
                form.querySelector('input[name="questionTimes"]').value = JSON.stringify(testData.questionTimes || []);
                form.querySelector('input[name="answers"]').value = JSON.stringify(testData.answers || []);
                form.querySelector('input[name="userNotes"]').value = JSON.stringify(testData.userNotes || []);
                form.querySelector('input[name="questionCorrectness"]').value = JSON.stringify(testData.questionCorrectness || []);
                form.querySelector('input[name="surveyQ1"]').value = testData.survey.question1 || '';
                form.querySelector('input[name="surveyQ2"]').value = testData.survey.question2 || '';
                form.querySelector('input[name="susTotalScore"]').value = String(testData.sus.totalScore ?? 0);
                form.querySelector('input[name="susScores"]').value = JSON.stringify(testData.sus.scores || {});
                form.querySelector('input[name="bot-field"]').value = '';

                const encoded = new URLSearchParams(new FormData(form)).toString();
                fetch('/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                    body: encoded
                })
                .then(resp => {
                    if (resp.ok) {
                        showNetlifySubmitBanner();
                    } else {
                        downloadDataAsFile(testData);
                    }
                })
                .catch(() => {
                    downloadDataAsFile(testData);
                });
            } catch (_) {
                downloadDataAsFile(testData);
            }
        }

        function submitSurvey() {
            const susData = {};
            for (let i = 1; i <= 10; i++) {
                const sel = document.querySelector(`input[name="sus${i}"]:checked`);
                if (!sel) {
                    document.getElementById('susValidationModal').style.display = 'block';
                    return;
                }
                susData[`question${i}`] = parseInt(sel.value, 10);
            }
            let odd = 0, even = 0;
            for (let i = 1; i <= 10; i++) {
                if (i % 2 === 1) odd += susData[`question${i}`];
                else even += susData[`question${i}`];
            }
            const susScore = Math.round(2.5 * (20 + odd - even) * 100) / 100;
            const correctness = TASKS.map((_, i) => checkTaskCorrect(answers[i], i));

            const testData = {
                timestamp: new Date().toISOString(),
                userGroup: userGroup,
                language: currentLanguage,
                userNumber: userNumber,
                totalTime: formatTime(totalTime),
                score: correctness.filter(Boolean).length,
                totalQuestions: TASKS.length,
                questionTimes: questionTimes.map(t => formatTime(t)),
                answers: answers,
                userNotes: userNotes,
                questionCorrectness: correctness,
                sus: { scores: susData, totalScore: susScore },
                survey: {
                    question1: (document.getElementById('surveyQ1').value || '').trim(),
                    question2: (document.getElementById('surveyQ2').value || '').trim()
                }
            };

            const btn = document.getElementById('completeBtn');
            btn.disabled = true;
            btn.textContent = texts.submitted;
            btn.style.background = '#28a745';
            btn.style.cursor = 'not-allowed';

            submitToNetlify(testData);
        }

        document.addEventListener('DOMContentLoaded', () => {
            detectBrowserAndAdjustFontWeight();
            initTest();
        });
    </script>
</body>
</html>
"""


def build_all(output_dir: Path, refresh_svgs_in_place: bool = False):
    if refresh_svgs_in_place:
        for task_num in (1, 2):
            qdir = INTERFACE_DIR / f"question{task_num}"
            (qdir / "0_network-topology.svg").write_text(topo_gen.build_full_svg(task_num), encoding="utf-8")
            (qdir / "0_network-topology-mini.svg").write_text(topo_gen.build_mini_svg(task_num), encoding="utf-8")
            for stale_name in ("0_network-topology-baseline.svg", "0_network-topology-baseline-mini.svg"):
                stale_path = qdir / stale_name
                if stale_path.exists():
                    stale_path.unlink()

    tasks = [load_task_bundle(1), load_task_bundle(2)]
    tasks_json = json.dumps(tasks, ensure_ascii=False).replace("</", "<\\/")

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.html").write_text(INDEX_TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")

    for grp in ("A", "B"):
        for lang in ("en", "zh"):
            page = (
                HTML_TEMPLATE
                .replace("__INIT_LANG__", lang)
                .replace("__TASKS_JSON__", tasks_json)
                .replace("__FIXED_GROUP__", grp)
                .replace("__FIXED_LANG__", lang)
            )
            (output_dir / f"group{grp}_{lang}.html").write_text(page, encoding="utf-8")

    print(f"✅ Generated SpecLoom user-study HTML files in {output_dir}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", type=Path, default=INTERFACE_DIR / "generated")
    ap.add_argument("--refresh-svgs", action="store_true")
    args = ap.parse_args()
    build_all(args.output_dir.resolve(), refresh_svgs_in_place=args.refresh_svgs)


if __name__ == "__main__":
    main()
