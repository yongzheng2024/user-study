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


# Match communities as a unit before individual numbers.
SUBSPEC_VALUE = re.compile(
    r"(?P<comm_label>\bComm\s*=\s*)(?P<comm_any>any\b)"
    r"|(?P<community>\d+:\d+)|(?P<action>\b(?:permit|deny|true|false)\b)"
    r"|(?P<number>\b(?:\d+|any)\b)",
    re.IGNORECASE,
)


def highlight_translation_text(text: str, is_output: bool = True) -> str:
    """Color output values only. Column styles supersede legacy gray annotations."""
    plain = html_escape(text.replace("{gray}", "").replace("{/gray}", ""))
    if not is_output:
        return plain

    def highlight(match):
        if match.lastgroup == "comm_any":
            return f'{match["comm_label"]}<span class="subspec-community">{match["comm_any"]}</span>'
        return f'<span class="subspec-{match.lastgroup}">{match.group()}</span>'

    return SUBSPEC_VALUE.sub(highlight, plain)


REPAIR_ICON_HTML = (
    '<span class="rule-role-icon repair" aria-hidden="true">'
    '<svg viewBox="0.31 -0.31 24 24">'
    '<path d="M13 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-8"/>'
    '<path d="M18 3a2.12 2.12 0 0 1 3 3l-9 9-4 1 1-4z"/></svg></span>'
)
PROTECT_ICON_HTML = (
    '<svg class="rule-role-icon protect" viewBox="0 0 24 24" aria-hidden="true">'
    '<circle cx="12" cy="12" r="9"/><path d="m8 12 2.7 2.7L16 9.4"/></svg>'
)
FREE_ICON_HTML = (
    '<svg class="rule-role-icon" viewBox="0 0 24 24" aria-hidden="true">'
    '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/></svg>'
)


SUBSPEC_TITLES = {
    "en": {
        "required": "Required Changes",
        "preserve": "Preserved Constraints",
        "relaxed": "Preserved or Relaxed Constraints",
        "free": "Unconstrained",
        "joint": "Joint Functional Subspec (modify together)",
    },
    "zh": {
        "required": "需要修改的行为",
        "preserve": "需要维持的行为",
        "relaxed": "需要维持或可放宽的行为",
        "free": "无约束行为",
        "joint": "联合修复要求（需同时满足）",
    },
}


def format_unconstrained(lang):
    title = SUBSPEC_TITLES[lang]["free"]
    if lang == "zh":
        description = "该对象的行为不影响网络是否满足规约。"
    else:
        description = "This object's behavior does not affect<br>the satisfaction of the network specification."
    return (
        '<div class="subspec-free">'
        f'<div class="diff-heading">{FREE_ICON_HTML}{title}</div>'
        f'<p>{description}</p></div>'
    )


ROUTE_FIELDS = ("Comm", "LP", "ASLen")
FIELD_LABELS = {"ASLen": "AS-Path Len"}


def constraint_change(old, new):
    """Classify the concrete values, wildcards and LP bounds used by these tasks."""
    if old == new:
        return "unchanged"
    if new == "any" or (isinstance(new, str) and new.startswith("≥") and old >= int(new[1:])):
        return "relaxed"
    return "changed"


def format_constraint(field, old, new, change):
    label = "" if field == "Match" else FIELD_LABELS.get(field, field) + " = "
    if field == "Comm" and str(new).startswith("contains ") and change == "unchanged":
        label = "Comm "
    if change == "unchanged":
        return label + html_escape(str(new))
    return (
        f'{label}<span class="diff-{change}"><span class="diff-old">{html_escape(str(old))}</span>'
        f' <span class="diff-new">-&gt; {html_escape(str(new))}</span></span>'
    )


def route_inputs(values, fields):
    return "<br>".join(f"{FIELD_LABELS.get(k, k)} = {html_escape(str(values[k]))}" for k in fields)


def format_object_table(kind, rules, lang="en"):
    """Split each rule by output constraint. A prefix may appear in both sections."""
    headers = {
        "route_map": ("Prefix", "Input Route", "Output Route"),
        "prefix_list": ("Prefix", "Match Result"),
        "community_list": ("Prefix", "Input Community", "Match Result"),
    }[kind]
    compares_input = any("originalInput" in rule for rule in rules)
    if compares_input:
        headers = ("Prefix", "Original Input", "Symbolic Input", "Output Route")
    sections = []
    for required in (True, False):
        rows = []
        has_relaxed = False
        for rule in rules:
            original, current = rule["original"], rule["current"]
            # A rejected route has only an action. MED remains in the full input
            # and formula, as in the original study's compact route view.
            fields = [k for k in ("Action", *ROUTE_FIELDS, "Match") if k in current]
            # A constrained output attribute already implies acceptance.
            if (
                kind == "route_map"
                and original.get("Action") == current.get("Action") == "permit"
                and any(current.get(k, "any") != "any" for k in ROUTE_FIELDS)
            ):
                fields.remove("Action")
            changes = {k: constraint_change(original[k], current[k]) for k in fields}
            visible = [k for k in fields if (changes[k] == "changed") == required]
            if not visible:
                continue
            if any(changes[k] == "relaxed" for k in visible):
                has_relaxed = True
            prefixes = "<br>".join(html_escape(p) for p in rule["prefixes"])
            cells = [f'<td>{prefixes}</td>']
            inputs = rule["input"]
            if kind == "route_map":
                keys = [k for k in ROUTE_FIELDS if k in visible]
                if changes.get("Action") == "changed" or not keys:
                    keys = ROUTE_FIELDS
                if compares_input:
                    cells.append(f'<td>{route_inputs(rule["originalInput"], keys)}</td>')
                full = route_inputs(inputs, (*ROUTE_FIELDS, "MED")).replace("<br>", ", ")
                title = "Full input route · " + full
                cells.append(f'<td title="{title}">{route_inputs(inputs, keys)}</td>')
            elif kind == "community_list":
                cells.append(f'<td>{html_escape(inputs["Comm"])}</td>')
            output = "<br>".join(format_constraint(k, original[k], current[k], changes[k]) for k in visible)
            cells.append(f'<td>{output}</td>')
            rows.append(f'<tr>{"".join(cells)}</tr>')
        if not rows:
            continue
        if required:
            role, icon = "required", REPAIR_ICON_HTML
            title = SUBSPEC_TITLES[lang]["required"]
        else:
            role, icon = "preserve", PROTECT_ICON_HTML
            title = SUBSPEC_TITLES[lang]["relaxed" if has_relaxed else "preserve"]
        columns = "".join(f'<th scope="col">{label}</th>' for label in headers)
        sections.append(
            f'<tbody class="diff-{role}">'
            f'<tr><th class="diff-heading" colspan="{len(headers)}" scope="rowgroup">{icon}{title}</th></tr>'
            f'<tr>{columns}</tr>{"".join(rows)}</tbody>'
        )
    return f'<table class="subspec-diff">{"".join(sections)}</table>'


def _rule_constraint_signature(rule: dict, lang: str):
    role = rule.get("role", "protect")
    return (
        role,
        rule.get("objectLabel") or "",
        tuple(rule.get(lang) or []),
    )


def format_rules_table(rules: list, lang: str) -> str:
    """Render legacy joint constraints, which can couple multiple objects."""
    selected = rules or []
    selected = sorted(
        selected,
        key=lambda r: 0 if r.get("role", "protect") == "repair" else 1,
    )
    has_repair = any(r.get("role") == "repair" for r in selected)
    has_protect = any(r.get("role", "protect") != "repair" for r in selected)

    # Merge adjacent rules of the same role when their constraints are 100% identical
    merged_rules = []
    for r in selected:
        role = r.get("role", "protect")
        sig = _rule_constraint_signature(r, lang)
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

    repair_note = SUBSPEC_TITLES[lang]["required"]
    preserve_note = SUBSPEC_TITLES[lang]["preserve"]

    rows_html = []
    inserted_repair_header = False
    inserted_preserve_header = False
    for idx, rule in enumerate(merged_rules):
        roles = rule["_roles"]
        just_inserted_header = False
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
            f"{REPAIR_ICON_HTML if r_role == 'repair' else PROTECT_ICON_HTML}{html_escape(p)}"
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


VIOLATED_PEC_PALETTE = ("blue", "purple", "brown")


def _normalize_pec_color(color: str) -> str:
    return color if color in ("blue", "purple", "brown", "gray") else "blue"


def prebuild_object_views(oid: str, meta: dict, raw_sub: dict, islands_by_id: dict) -> dict:
    """Precompute clean EN/ZH tooltip payloads scoped to PECs."""
    island_id = meta.get("islandId", "pec_1")
    isl_info = islands_by_id.get(island_id) or {}
    has_viol = bool(isl_info.get("repairPrefixes"))
    is_ref_site = bool(meta.get("isReferenceSite", False))

    repairs = meta.get("repairs") or []
    protects = meta.get("protects") or []
    rules = meta.get("rules") or []
    is_free = bool(meta.get("free", False))
    is_empty = bool(meta.get("empty", False))
    can_repair = (not is_empty) and (not is_free) and bool(repairs)
    has_preserve_constraints = (not is_empty) and (not is_free) and (not repairs) and bool(protects)
    repairs_pecs = meta.get("repairsPecs") or ([island_id] if can_repair else [])
    protects_pecs = meta.get("protectsPecs") or ([island_id] if has_preserve_constraints else [])
    touch_pecs = meta.get("touchPecs") or list(dict.fromkeys(repairs_pecs + protects_pecs))

    if can_repair and repairs_pecs:
        first_rpec = islands_by_id.get(repairs_pecs[0]) or isl_info
        island_color = _normalize_pec_color(first_rpec.get("color", "blue"))
    else:
        island_color = _normalize_pec_color(isl_info.get("color", "blue")) if has_viol else "gray"

    # Scheme C: non-repair constrained subspecs touching a violated PEC or sharing a repairable base object use light PEC color
    def_id = oid.split("@")[0] if "@" in oid else oid
    def_meta = (raw_sub.get(def_id) or {}) if def_id != oid else {}
    def_can_repair = (
        bool(def_meta)
        and (not def_meta.get("empty", False))
        and (not def_meta.get("free", False))
        and bool(def_meta.get("repairs"))
    )
    shared_repair_pecs = (
        (def_meta.get("repairsPecs") or ([def_meta.get("islandId", "pec_1")] if def_can_repair else []))
        if (is_ref_site and def_can_repair)
        else []
    )
    viol_protects = [
        pid for pid in protects_pecs
        if bool((islands_by_id.get(pid) or {}).get("repairPrefixes"))
    ]
    light_pec_ids = list(dict.fromkeys(viol_protects + shared_repair_pecs))
    has_light_pec = has_preserve_constraints and bool(light_pec_ids)
    light_pec_color = ""
    if has_light_pec:
        first_lpec = islands_by_id.get(light_pec_ids[0]) or {}
        c = _normalize_pec_color(first_lpec.get("color", "blue"))
        light_pec_color = c if c in VIOLATED_PEC_PALETTE else "blue"

    if is_free:
        full_en = format_unconstrained("en")
        full_zh = format_unconstrained("zh")
        full_fm = meta.get("formula", "true")
    elif is_empty:
        full_en = "No feasible behavior satisfies these constraints."
        full_zh = "不存在满足这些约束的行为。"
        full_fm = "empty"
    else:
        kind = oid.split(":")[1]
        full_en = format_object_table(kind, rules, "en")
        full_zh = format_object_table(kind, rules, "zh")
        full_fm = meta.get("formula", "")

    return {
        "islandId": island_id,
        "islandColor": island_color,
        "repairsPecs": repairs_pecs,
        "protectsPecs": protects_pecs,
        "lightPecIds": light_pec_ids,
        "hasLightPec": has_light_pec,
        "lightPecColor": light_pec_color,
        "touchPecs": touch_pecs,
        "free": is_free,
        "empty": is_empty,
        "hasPreserve": has_preserve_constraints,
        "canRepair": can_repair,
        "repairs": repairs,
        "protects": protects,
        "symbolicRibTargets": meta.get("symbolicRibTargets") or [],
        "linkedRibTargets": meta.get("linkedRibTargets") or [],
        "originalRibTargets": meta.get("originalRibTargets") or [],
        "specLinks": meta.get("specLinks") or [],
        "origLinks": meta.get("origLinks") or [],
        "full": {"en": full_en, "zh": full_zh, "formula": full_fm},
    }


def prebuild_joint_repairs(raw_joint: dict, views: dict) -> dict:
    """Precompute EN/ZH structured tooltip payloads for multi-object Joint Functional Subspecs."""
    out = {}
    for pfx, groups in (raw_joint or {}).items():
        out[pfx] = []
        for idx, g in enumerate(groups):
            rules = g.get("rules") or []
            coup_en = "<br>".join(highlight_translation_text(x) for x in (g.get("couplingEn") or []))
            coup_zh = "<br>".join(highlight_translation_text(x) for x in (g.get("couplingZh") or []))
            hdr_en = f'<div class="joint-header-line">{SUBSPEC_TITLES["en"]["joint"]}</div>'
            hdr_zh = f'<div class="joint-header-line">{SUBSPEC_TITLES["zh"]["joint"]}</div>'
            extra_en = f'<div class="joint-coupling-box">{coup_en}</div>' if coup_en else ""
            extra_zh = f'<div class="joint-coupling-box">{coup_zh}</div>' if coup_zh else ""
            def joint_table(lang):
                if rules:
                    return format_rules_table(rules, lang)
                return "".join(
                    f'<div class="joint-member">{html_escape(oid.split(":")[-1])}</div>'
                    + views[oid]["full"][lang] for oid in g["objects"]
                )

            out[pfx].append({
                "id": g.get("id", f"joint_{idx}"),
                "objects": g.get("objects") or [],
                "en": hdr_en + joint_table("en") + extra_en,
                "zh": hdr_zh + joint_table("zh") + extra_zh,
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


def _route_map_to_link(rm_name: str):
    m_in = re.match(r"^(R\d+)_IN_FROM_([A-Z0-9]+)$", rm_name, re.IGNORECASE)
    if m_in:
        return f"{m_in.group(2).upper()}:{m_in.group(1).upper()}"
    m_out = re.match(r"^(R\d+)_OUT_TO_([A-Z0-9]+)$", rm_name, re.IGNORECASE)
    if m_out:
        return f"{m_out.group(1).upper()}:{m_out.group(2).upper()}"
    return None


def attach_object_policy_links(routers: list, objects: dict):
    ref_to_rms = {}
    for r_obj in routers:
        cur_rm = None
        for raw in (r_obj.get("content") or "").splitlines():
            m_rm = re.search(r"\broute-map\s+\[([^\]]+)\]\(def:[^)]+\)", raw)
            if m_rm:
                cur_rm = m_rm.group(1).strip()
                continue
            if re.search(r"^\s*\d+\s+!!!", raw):
                cur_rm = None
                continue
            if cur_rm:
                for m_ref in re.finditer(r"\(ref:([^)]+)\)", raw):
                    ref_target = m_ref.group(1).strip()
                    base_def = ref_target.split("@", 1)[0]
                    ref_to_rms.setdefault(base_def, [])
                    if cur_rm not in ref_to_rms[base_def]:
                        ref_to_rms[base_def].append(cur_rm)

    for oid, view in objects.items():
        host_router = oid.split(":", 1)[0].upper() if ":" in oid else ""
        links = []
        if "@" in oid:
            lk = _route_map_to_link(oid.split("@", 1)[1])
            if lk:
                links.append(lk)
        elif ":route_map:" in oid:
            lk = _route_map_to_link(oid.rsplit(":", 1)[-1])
            if lk:
                links.append(lk)
        else:
            for rm_name in ref_to_rms.get(oid, []):
                lk = _route_map_to_link(rm_name)
                if lk and lk not in links:
                    links.append(lk)
        view["hostRouter"] = host_router
        view["policyLinks"] = links


def load_task_bundle(task_num):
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
    viol_pec_idx = 0
    for isl in islands:
        if isl.get("repairPrefixes"):
            isl["color"] = VIOLATED_PEC_PALETTE[viol_pec_idx % len(VIOLATED_PEC_PALETTE)]
            viol_pec_idx += 1
        else:
            isl["color"] = "gray"
    islands_by_id = {isl["id"]: isl for isl in islands if "id" in isl}
    raw_sub = sub_doc["objects"]
    objects = {oid: prebuild_object_views(oid, meta, raw_sub, islands_by_id) for oid, meta in raw_sub.items()}
    attach_object_policy_links(routers, objects)
    joint_repairs = prebuild_joint_repairs(sub_doc.get("jointRepairs") or {}, objects)

    highlights = [ln.strip() for ln in read_text(qdir / "3_highlight.txt").splitlines() if ln.strip()]

    full_svg_path = qdir / "0_network-topology.svg"
    # Prefer on-disk SVG if manually edited later, else generate dynamically
    full_svg = full_svg_path.read_text(encoding="utf-8") if full_svg_path.exists() else topo_gen.build_full_svg(task_num)
    if 'data-obj=' not in full_svg or 'class="topo-link-dir"' not in full_svg or ">Comm<" not in full_svg or "Times New Roman" in full_svg:
        full_svg = topo_gen.build_full_svg(task_num)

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


SUBSPEC_CSS = r"""        .subspec-diff {
            --change-color: #c45105;
            --constraint-color: #414954;
            --divider-gap: 20px;
            font-family: var(--config-font);
            font-size: 13.5px;
            font-weight: 525;
            line-height: 1.46;
            border-collapse: collapse;
            width: max-content;
            text-align: left;
            white-space: nowrap;
            color: #000;
        }

        .subspec-diff th, .subspec-diff td {
            padding: 4px 0;
            vertical-align: middle;
        }

        .subspec-diff :is(th, td):not(:last-child) { padding-right: 4ch; }
        .subspec-diff th {
            color: var(--constraint-color);
            font-weight: inherit;
            text-align: left;
            padding-bottom: 1px;
        }

        .subspec-diff .diff-heading, .subspec-free .diff-heading {
            font-weight: 700;
            font-size: 14px;
            padding: 0 0 2px;
        }

        .subspec-free { color: #626b78; }
        .subspec-free .diff-heading { color: #525d6c; margin-bottom: 4px; }

        .diff-required .diff-heading, .diff-changed .diff-new { color: var(--change-color); }
        .diff-changed .diff-new {
            font-weight: 900;
            /* Keep the change distinct when the monospace font has only one bold face. */
            -webkit-text-stroke: 0.45px currentColor;
        }
        .diff-preserve { color: var(--constraint-color); }
        .diff-preserve .diff-heading { color: #1e4680; }
        .subspec-diff tbody + tbody .diff-heading {
            border-top: 1px solid #dce1e7;
            padding-top: var(--divider-gap);
        }
        .subspec-diff tbody:not(:last-child) tr:last-child td { padding-bottom: var(--divider-gap); }
        .subspec-diff tr:has(td) + tr td { border-top: 1px dashed #dce1e7; }
        .subspec-diff tbody:last-child tr:last-child td { padding-bottom: 0; }

        .subspec-action { color: #ff8800; font-weight: 900; }
        .subspec-community { color: #0080ff; font-weight: 900; }
        .subspec-number { color: #16a34a; font-weight: 900; }

        .joint-member { font-weight: 700; margin: 14px 0 5px; }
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
            width: 16px;
            height: 16px;
            margin-right: 7px;
            vertical-align: -3px;
            stroke: currentColor;
            stroke-width: 1.95;
            fill: none;
            stroke-linecap: round;
            stroke-linejoin: round;
        }

        .rule-role-icon.repair {
            display: inline-grid;
            place-items: center;
        }

        .rule-role-icon.repair svg {
            width: 100%;
            height: 100%;
        }

"""


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="__INIT_LANG__">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Explainable Network Configuration Repair via Symbolic Functional Subspecification - User Study</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        :root {
            --ink: #1e293b;
            --sub: #5b6b82;
            --line: #dfe5f0;
            --line-soft: #e7ecf4;
            --pale: #f6f8fc;
            --theme-grad: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            --theme-grad-h: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
            --blue: #5b6ee1;
            --blue-dark: #4857c7;
            --bluebg: #eef1ff;
            --ui-font: Inter, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif;
            --config-font: 'Consolas', 'Monaco', 'Courier New', monospace;
            --bar-h: 53px;
            --grad-line: linear-gradient(90deg, rgba(102, 126, 234, 0.82) 0%, rgba(118, 75, 162, 0.82) 100%);
            --grad-line-diag: linear-gradient(135deg, rgba(102, 126, 234, 0.82) 0%, rgba(118, 75, 162, 0.82) 100%);
            --grad-border-w: 1.5px;
        }

        body {
            font-family: var(--ui-font);
            line-height: 1.55;
            color: var(--ink);
            background-color: #f3f5fa;
            font-size: 14px;
            font-weight: 400;
            font-variant-numeric: tabular-nums;
            -webkit-font-smoothing: antialiased;
        }

        /* Full-width non-sticky top header bar with Blue->Purple gradient top & bottom accents */
        .bar {
            position: relative;
            width: 100%;
            z-index: 100;
            background:
                linear-gradient(#ffffff, #ffffff) padding-box,
                var(--grad-line) border-box;
            border-top: none;
            border-left: none;
            border-right: none;
            border-bottom: var(--grad-border-w) solid transparent;
        }

        .bar::before {
            content: '';
            display: block;
            width: 100%;
            height: 3.5px;
            background: var(--theme-grad-h);
        }

        .barin {
            max-width: 1640px;
            margin: 0 auto;
            padding: 8px 20px;
            min-height: calc(var(--bar-h) - 3px);
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px 16px;
            flex-wrap: wrap;
        }

        .brand {
            display: flex;
            align-items: center;
            gap: 11px;
            min-width: 0;
            flex: 1 1 360px;
            font-family: var(--ui-font);
        }

        .brand-name {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            padding: 3px 11px;
            border-radius: 5px;
            background: var(--theme-grad);
            color: #ffffff;
            font-size: 13.5px;
            font-weight: 700;
            letter-spacing: 0.2px;
            line-height: 1.38;
            white-space: nowrap;
            box-shadow: 0 1px 4px rgba(102, 126, 234, 0.25);
            flex-shrink: 0;
        }

        .brand h1 {
            font-size: 14.5px;
            font-weight: 600;
            line-height: 1.32;
            letter-spacing: 0;
            color: #283852;
            margin: 0;
            min-width: 0;
            overflow-wrap: break-word;
        }

        .bar-right {
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 8px 12px;
            flex-wrap: wrap;
            margin-left: auto;
            min-width: 0;
            font-family: var(--ui-font);
        }

        .header-status-row {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 4px 7px;
            font-size: 12.5px;
            line-height: 1.35;
            color: var(--sub);
            min-width: 0;
        }

        .progress-text {
            font-weight: 550;
            color: var(--sub);
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
        }

        .timer {
            display: inline-flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 4px 7px;
            font-weight: 550;
            color: var(--sub);
            font-variant-numeric: tabular-nums;
        }

        .timer-seg {
            white-space: nowrap;
        }

        .language-switcher {
            display: inline-flex;
            align-items: center;
            gap: 2px;
            background: #edf1f7;
            padding: 3px;
            border-radius: 8px;
        }

        .lang-btn {
            background: transparent;
            border: none;
            color: #435676;
            padding: 3px 11px;
            border-radius: 6px;
            cursor: pointer;
            transition: all 0.16s ease;
            font-family: var(--ui-font);
            font-size: 12.5px;
            font-weight: 550;
            line-height: 1.5;
        }

        .lang-btn:hover { color: var(--blue); background: #f6f7ff; }
        .lang-btn.active {
            background: #ffffff;
            color: #4f5bd5;
            font-weight: 650;
            box-shadow: 0 1px 3px rgba(79, 91, 213, 0.15);
        }

        .fixed-bar-toggle-btn {
            background: #eef1f8;
            border: 1px solid transparent;
            color: #475573;
            padding: 4px 11px;
            border-radius: 7px;
            cursor: pointer;
            transition: all 0.16s ease;
            font-family: var(--ui-font);
            font-size: 12.5px;
            font-weight: 600;
            white-space: nowrap;
            display: none;
        }

        .fixed-bar-toggle-btn:hover { color: var(--blue); background: #e8ecfc; }
        .fixed-bar-toggle-btn.active {
            background: var(--bluebg);
            color: #4a56c8;
            border-color: #cdd5fb;
        }

        .fixed-bar-toggle-grid {
            display: inline-grid;
            align-items: center;
            justify-items: center;
        }

        .fixed-bar-toggle-grid > span {
            grid-area: 1 / 1;
            text-align: center;
        }

        .fixed-bar-toggle-sizer {
            visibility: hidden;
            pointer-events: none;
            user-select: none;
            height: 0;
            overflow: hidden;
        }

        .container {
            max-width: 1640px;
            margin: 0 auto;
            padding: 14px 20px 24px 20px;
        }

        @media (max-width: 1240px) {
            .barin {
                flex-direction: column;
                align-items: stretch;
                gap: 6px;
                padding: 9px 20px;
            }
            .brand {
                flex: none;
                width: 100%;
            }
            .bar-right {
                width: 100%;
                margin-left: 0;
                justify-content: space-between;
                padding-top: 6px;
                border-top: 1px solid var(--line-soft);
            }
            .bar-right > .language-switcher,
            .bar-right > .fixed-bar-toggle-btn {
                margin-left: auto;
            }
        }

        @media (max-width: 680px) {
            .barin { padding: 8px 14px; }
            .brand { align-items: flex-start; gap: 9px; }
            .brand-name { font-size: 12.5px; padding: 2px 9px; margin-top: 1px; }
            .brand h1 { font-size: 13px; line-height: 1.36; }
            .bar-right { gap: 6px 10px; }
            .header-status-row { font-size: 12px; }
        }

        /* Understated 4-panel cards & subtle header bars (SpecLoom-Task-Layout style) */
        .section {
            background: #ffffff;
            margin-bottom: 14px;
            padding: 0;
            border: 1px solid var(--line);
            border-radius: 12px;
            box-shadow: 0 2px 4px rgba(18, 47, 80, 0.03);
        }

        .question-layout {
            display: grid;
            grid-template-columns: 1fr 1fr;
            grid-template-rows: auto auto;
            gap: 14px;
            margin-bottom: 20px;
        }

        .question-layout > .section {
            margin-bottom: 0;
        }

        .panel-topology { grid-column: 1; grid-row: 1; display: flex; flex-direction: column; }
        .panel-specification { grid-column: 2; grid-row: 1; display: flex; flex-direction: column; }
        .panel-config { grid-column: 1; grid-row: 2; display: flex; flex-direction: column; }
        .panel-questions { grid-column: 2; grid-row: 2; display: flex; flex-direction: column; }

        @media (max-width: 1200px) {
            .question-layout { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto; }
            .panel-topology, .panel-specification, .panel-config, .panel-questions { grid-column: 1; grid-row: auto; }
        }

        .section > h2 {
            color: var(--ink);
            font-family: var(--ui-font);
            font-size: 14.5px;
            font-weight: 650;
            letter-spacing: 0.1px;
            line-height: 1.3;
            margin: 0;
            padding: 0 16px;
            min-height: 44px;
            border-bottom: 1px solid var(--line-soft);
            border-radius: 12px 12px 0 0;
            background: #ffffff;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
        }

        .ph-title {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            min-width: 0;
        }

        .ph-icon {
            width: 16px;
            height: 16px;
            color: #667eea;
            flex-shrink: 0;
        }

        .panel-body {
            padding: 12px 16px 15px 16px;
            flex: 1;
            display: flex;
            flex-direction: column;
            min-width: 0;
        }

        .panel-config .panel-body {
            display: block;
        }

        /* Inline Topology + Concrete/Symbolic RIB SVG & interactive prefix highlight */
        .panel-topology h2.topology-heading {
            display: grid;
            grid-template-columns: minmax(max-content, 1fr) max-content 1fr;
            gap: 4px 16px;
            padding-block: 5px;
            container-type: inline-size;
        }

        .rib-active-obj-badge {
            display: none;
            grid-column: 3;
            justify-self: end;
            align-items: center;
            min-height: 28px;
            box-sizing: border-box;
            font-family: var(--ui-font);
            font-size: 12px;
            font-weight: 600;
            padding: 2px 11px;
            border-radius: 7px;
            border: 1px solid #cbd3fb;
            background: var(--bluebg);
            color: #4552c2;
            cursor: pointer;
            transition: all 0.16s ease;
            line-height: 1.15;
        }

        @container (max-width: 575px) {
            .topology-heading .rib-active-obj-badge { grid-column: 1 / -1; }
        }
        @container (max-width: 400px) {
            .topology-heading .route-legend { grid-column: 1 / -1; justify-self: center; }
        }

        .rib-active-obj-badge.visible {
            display: inline-flex;
        }

        .rib-active-obj-badge:hover {
            background: #e2e7ff;
            border-color: #9fabf5;
            color: #3541a8;
        }

        .rib-active-obj-badge:focus,
        .config-router-tab:focus,
        .config-floating-tag:focus {
            outline: none;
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
        .topo-svg-inline .rib-row-symbolic { display: none; }
        .topo-svg-inline .rib-row-concrete.rib-sym-hidden { display: none; }
        .topo-svg-inline .rib-row-symbolic.rib-sym-active { display: inline; }
        .topo-svg-inline .svg-pfx-row { cursor: pointer; transition: opacity 0.18s ease; }
        .topo-svg-inline .svg-pfx-row:hover .rib-cell-bg { fill: #fffbed !important; }
        /* Darken the original ivory background for linked RIB rows while keeping all other rows fully opaque. */
        .topo-svg-inline .rib-obj-linked .rib-cell-bg { fill: #ebe7d8 !important; }
        .topo-svg-inline .rib-obj-linked:hover .rib-cell-bg { fill: #e3decb !important; }
        .topo-svg-inline.has-active-prefix .svg-pfx-row.rib-obj-linked .rib-row-outline-normal,
        .topo-svg-inline.has-active-obj-rib .svg-pfx-row.rib-obj-linked .rib-row-outline-normal { stroke: #64748b !important; stroke-width: 0.85 !important; }
        .topo-svg-inline.has-active-obj-rib .svg-pfx-row.rib-obj-linked .rib-row-outline-added { stroke: #2e8540 !important; stroke-width: 1.15 !important; }
        .topo-svg-inline.has-active-obj-rib .svg-pfx-row.rib-obj-linked .rib-row-outline-deleted { stroke: #d9383a !important; stroke-width: 1.15 !important; }
        .topo-svg-inline .rib-cell-bg.rib-cell-sym-diff { fill: #fff6db !important; }
        .topo-svg-inline .svg-pfx-row:hover .rib-cell-bg.rib-cell-sym-diff { fill: #ffefc2 !important; }
        .topo-svg-inline .rib-cell-bg.rib-cell-added-diff { fill: #eefbf2 !important; }
        .topo-svg-inline .svg-pfx-row:hover .rib-cell-bg.rib-cell-added-diff { fill: #dff7e6 !important; }
        .topo-svg-inline .rib-cell-bg.rib-cell-deleted-diff { fill: #fff0f0 !important; }
        .topo-svg-inline .svg-pfx-row:hover .rib-cell-bg.rib-cell-deleted-diff { fill: #ffe2e2 !important; }

        /* SpecLoom-Task-Layout style directional topology links (Blue kept / Green added / Red removed / Indigo policy scope) & router halos */
        .topo-svg-inline .topo-link-base,
        .topo-svg-inline .topo-node { transition: opacity 0.18s ease; }
        .topo-svg-inline.has-topo-highlight .topo-link-base.link-covered { opacity: 0.14; }
        .link-active-blue, .node-tone-blue { --route-color: #2763ca; }
        .link-active-green, .node-tone-green { --route-color: #2e8540; }
        .link-active-red, .node-tone-red { --route-color: #d9383a; }
        .link-active-policy, .node-tone-policy { --route-color: #5b6ee1; }
        .topo-svg-inline .topo-link-dir:is(.link-active-blue, .link-active-green, .link-active-red, .link-active-policy) { display: inline; }
        .topo-svg-inline .topo-link-dir :is(.topo-link-active, .topo-link-arrow) { stroke: var(--route-color) !important; }
        .link-active-red .topo-link-active { stroke-dasharray: 6.5 4; }
        .link-active-policy .topo-link-active { stroke-dasharray: 5 3.5; }
        .topo-svg-inline .link-active-policy .topo-link-active { stroke-width: 2.9 !important; }
        .topo-svg-inline .link-active-policy .topo-link-arrow { stroke-width: 2.5 !important; }
        .topo-svg-inline .topo-node:is(.node-tone-blue, .node-tone-green, .node-tone-red, .node-tone-policy) .topo-node-body {
            stroke: var(--route-color) !important;
            stroke-width: 2.2 !important;
        }
        .topo-svg-inline .topo-node.node-tone-policy .topo-node-body { stroke-width: 2.1 !important; }
        .topo-svg-inline .topo-node.node-host-selected .topo-node-halo { stroke: #4f5bd5 !important; }

        /* Only a pinned object or selected prefix reveals the key, never hover. */
        .route-legend, .config-legend {
            font-family: var(--ui-font);
            font-size: 12px;
            font-weight: 500;
            line-height: 1.35;
        }
        .route-legend {
            display: none;
            grid-template-columns: max-content max-content;
            column-gap: 12px;
            color: #334155;
            letter-spacing: normal;
        }
        :is(.question-layout, .fixed-topology-mini)[data-pinned-obj-id] .route-legend,
        :is(.question-layout, .fixed-topology-mini)[data-active-prefix]:not([data-active-prefix=""]) .route-legend { display: grid; }
        .route-legend > span { display: flex; align-items: center; gap: 5px; }
        /* Show the whole second row when either change is highlighted in the diagram. */
        :is(.question-layout, .fixed-topology-mini):not(:has(.topo-link-dir:is(.link-active-green, .link-active-red))) .route-legend > .route-change {
            display: none;
        }
        .route-legend svg { width: 23px; stroke: var(--route-color); }
        .route-legend :is(.link-active-policy, .link-active-red) .topo-link-active { stroke-linecap: butt; }
        @media (min-width: 1201px) and (max-width: 1440px), (max-width: 700px) {
            .panel-topology h2.topology-heading { column-gap: 10px; }
            .route-legend { column-gap: 8px; }
            .route-legend svg { width: 20px; }
            .rib-active-obj-badge { padding-inline: 7px; font-size: 11.5px; }
        }
        /* Policy-only highlights do not establish whether a route propagated. */
        .route-legend .policy-only,
        :is(.question-layout, .fixed-topology-mini)[data-pinned-obj-id]:not(:has(.has-active-obj-rib)) .route-legend .no-propagation { display: none; }
        :is(.question-layout, .fixed-topology-mini)[data-pinned-obj-id]:not(:has(.has-active-obj-rib)) .route-legend .policy-only { display: inline; }

        .specification-text {
            font-family: var(--ui-font);
            font-size: 13.8px;
            font-weight: 450;
            line-height: 1.52;
            color: #24364e;
            margin-top: 2px;
            margin-bottom: 0;
        }

        .spec-prop-table {
            border-collapse: separate;
            border-spacing: 0 12px;
            width: 100%;
            margin: -6px 0;
        }

        .spec-prop-pfxs {
            font-family: var(--ui-font);
            font-variant-numeric: tabular-nums;
            font-size: 13.5px;
            font-weight: 450;
            letter-spacing: 0;
            color: #24364e;
            white-space: nowrap;
            vertical-align: middle;
            padding: 3px 14px 3px 0;
            width: 1%;
            line-height: 1.5;
        }

        .spec-prop-desc {
            font-family: var(--ui-font);
            font-size: 13.8px;
            font-weight: 450;
            color: #24364e;
            vertical-align: middle;
            padding: 3px 0 3px 14px;
            border-left: var(--grad-border-w) solid #94a3b8;
            line-height: 1.52;
        }

        .spec-neg {
            color: #c62828;
            font-weight: 600;
        }

        .spec-notes {
            margin-top: 14px;
            padding-top: 12px;
            border-top: 1px solid var(--line-soft);
            font-family: var(--ui-font);
            font-size: 13.2px;
            font-weight: 430;
            font-style: italic;
            line-height: 1.56;
            color: #52637a;
            display: flex;
            flex-direction: column;
            gap: 5px;
        }

        .spec-notes p {
            margin: 0;
        }

        .spec-notes em {
            font-style: italic;
        }

        /* Fixed top-right RIB + topo bar with title gradient border when Network Topology is >= 50% occluded */
        .fixed-top-bar {
            display: none;
            position: fixed;
            top: 0;
            left: 50%;
            right: 0;
            background:
                linear-gradient(#ffffff, #ffffff) padding-box,
                var(--grad-line-diag) border-box;
            border-top: none;
            border-right: none;
            border-bottom: var(--grad-border-w) solid transparent;
            border-left: var(--grad-border-w) solid transparent;
            border-radius: 0 0 0 10px;
            box-shadow: 0 4px 12px rgba(102, 126, 234, 0.08);
            padding: 7px max(20px, calc((100% - 1640px) / 2 + 20px)) 8px 14px;
            z-index: 998;
        }

        .fixed-top-bar.visible { display: block; }
        .fixed-topology-mini {
            display: flex;
            justify-content: center;
            align-items: flex-end;
            gap: 4px;
        }
        .fixed-topology-mini .route-legend {
            flex: none;
            grid-template-columns: max-content;
            row-gap: 3px;
        }
        .fixed-topology-mini svg.topo-svg-inline {
            width: 95%;
            min-width: 0;
            height: auto;
            display: block;
        }

        @media (max-width: 1200px) {
            .fixed-top-bar {
                top: 0;
                left: 0;
                right: 0;
                border-left: none;
                border-bottom: var(--grad-border-w) solid transparent;
                border-radius: 0 0 10px 10px;
                padding: 7px 14px;
            }
            .fixed-topology-mini svg.topo-svg-inline {
                max-width: calc(min(320px, 40vh) * var(--figure-ratio));
            }
        }

        /* Config Legend (compact single-row bar with balanced cushion) */
        .config-legend {
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 7px;
            padding: 6px 12px;
            margin: 0 0 11px 0;
        }

        .legend-items { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 11px; }
        .legend-item { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; color: #334155; }
        .legend-color { width: 13px; height: 13px; border-radius: 3px; border: 1px solid #d1d5db; flex-shrink: 0; }
        .legend-color.route-map { background: transparent; border: 1.8px solid #C2410C; }
        .legend-color.prefix-list { background: transparent; border: 1.8px solid #1565c0; }
        .legend-color.community-list { background: transparent; border: 1.8px solid #2e7d32; }
        .legend-color.control-level { background: #e6ecf4; border: 1px solid #b6c2d1; }
        .legend-color.island-blue { background: #A9D4FA; }
        .legend-color.island-purple { background: #E5CCF0; }
        .legend-color.island-brown { background: #ECCFB1; }
        .legend-color.func-level {
            background: linear-gradient(135deg, #A9D4FA 0%, #A9D4FA 50%, #E5CCF0 50%, #E5CCF0 100%);
            border: 1.6px dashed #1D4ED8;
        }
        .legend-color.func-level-3 {
            background: linear-gradient(135deg, #A9D4FA 0%, #A9D4FA 34%, #E5CCF0 34%, #E5CCF0 67%, #ECCFB1 67%, #ECCFB1 100%);
            border: 1.6px dashed #1D4ED8;
        }
        .legend-color.func-level-blue { background: #A9D4FA; border: 1.6px dashed #1D4ED8; }
        .legend-color.func-level-purple { background: #E5CCF0; border: 1.6px dashed #7E22CE; }
        .legend-color.func-level-brown { background: #ECCFB1; border: 1.6px dashed #B45309; }
        .legend-color.joint-level { background: #dcd7ff; border: 1.5px dashed #5b54d6; }
        .legend-color.empty-level {
            background: linear-gradient(135deg, #D5EAFC 0%, #D5EAFC 34%, #F3E6F8 34%, #F3E6F8 67%, #e6ecf4 67%, #e6ecf4 100%);
            border: 1px solid #b6c2d1;
        }
        .legend-color.empty-level-3 {
            background: linear-gradient(135deg, #D5EAFC 0%, #D5EAFC 25%, #F3E6F8 25%, #F3E6F8 50%, #F6E7D7 50%, #F6E7D7 75%, #e6ecf4 75%, #e6ecf4 100%);
            border: 1px solid #b6c2d1;
        }
        .legend-color.empty-level-blue {
            background: linear-gradient(135deg, #D5EAFC 0%, #D5EAFC 50%, #e6ecf4 50%, #e6ecf4 100%);
            border: 1px solid #b6c2d1;
        }
        .legend-color.empty-level-purple {
            background: linear-gradient(135deg, #F3E6F8 0%, #F3E6F8 50%, #e6ecf4 50%, #e6ecf4 100%);
            border: 1px solid #b6c2d1;
        }
        .legend-color.empty-level-brown {
            background: linear-gradient(135deg, #F6E7D7 0%, #F6E7D7 50%, #e6ecf4 50%, #e6ecf4 100%);
            border: 1px solid #b6c2d1;
        }

        /* Wrapper for Router Collapsibles + SVG Joint & Ref->Def Dashed Connector Overlays */
        .config-routers-stage {
            position: relative;
        }

        .joint-connector-svg,
        .pinned-group-svg,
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

        .pinned-group-svg {
            z-index: 7;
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
            fill: none;
            stroke: #455a64;
            stroke-width: 1.75;
            stroke-dasharray: 4 3;
        }

        .def-group-box.def-group-box-pinned {
            stroke: #4338ca;
            stroke-width: 2;
            stroke-dasharray: none;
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
            gap: 2px;
            height: 28px;
            box-sizing: border-box;
            padding: 3px;
            background: #eef2f8;
            border-radius: 7px;
            margin: 0 0 0 auto;
            flex-shrink: 0;
        }

        .config-router-tab {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 4px;
            height: 22px;
            box-sizing: border-box;
            padding: 0 10px;
            background: transparent;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-family: var(--ui-font);
            font-size: 12.5px;
            font-weight: 600;
            line-height: 1;
            color: #435676;
            white-space: nowrap;
            transition: all 0.16s ease;
        }

        .config-router-tab:hover {
            background: #f6f7ff;
            color: var(--blue);
        }

        .config-router-tab.expanded {
            background: #ffffff;
            color: #4c58c9;
            font-weight: 700;
            box-shadow: 0 1px 3px rgba(76, 88, 201, 0.15);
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
            display: inline-flex;
            align-items: center;
            justify-content: center;
            height: 22px;
            padding: 0 9px;
            box-sizing: border-box;
            font-family: var(--ui-font);
            font-size: 11.5px;
            font-weight: 650;
            line-height: 1;
            color: #4c58c9;
            background: var(--bluebg);
            border: 1px solid #d5dcfa;
            border-radius: 6px;
            cursor: pointer;
            transition: all 0.16s ease;
        }

        .config-floating-tag:hover {
            background: #e3e8ff;
            color: #3b46b8;
            border-color: #b5c1f7;
        }

        .config-content {
            background: white;
            padding: 10px 12px 10px 7px;
            display: none;
            font-family: var(--config-font);
            font-size: 13.5px;
            font-weight: 525;
            line-height: 1.46;
            color: #222;
            overflow-x: auto;
            text-align: left;
        }

        /* Keep every row as wide as the longest line during horizontal scrolling. */
        .config-content.expanded {
            display: grid;
            grid-template-columns: minmax(max-content, 1fr);
        }

        .browser-chrome .config-content,
        .browser-edge .config-content,
        .browser-other .config-content,
        .browser-chrome .subspec-diff,
        .browser-edge .subspec-diff,
        .browser-other .subspec-diff,
        .browser-chrome .config-field,
        .browser-edge .config-field,
        .browser-other .config-field,
        .browser-chrome .option-diff-content,
        .browser-edge .option-diff-content,
        .browser-other .option-diff-content,
        .browser-chrome .answer-explanation code,
        .browser-edge .answer-explanation code,
        .browser-other .answer-explanation code,
        .browser-chrome .diff-line,
        .browser-edge .diff-line,
        .browser-other .diff-line {
            font-weight: 600 !important;
        }

        .config-line {
            position: relative;
            margin: 0 !important;
            padding: 0 6px 0 16px !important;
            line-height: 1.46 !important;
            display: block;
            white-space: pre;
            border-radius: 8px;
            transition: background-color 0.15s ease;
        }

        /* Round only the outside of each run, even when a diff changes color. */
        .config-preview-line + .config-preview-line,
        .config-line-obj-hover + .config-line-obj-hover {
            border-top-left-radius: 0;
            border-top-right-radius: 0;
        }
        .config-preview-line:has(+ .config-preview-line),
        .config-line-obj-hover:has(+ .config-line-obj-hover) {
            border-bottom-left-radius: 0;
            border-bottom-right-radius: 0;
        }

        .config-line-obj-hover {
            background-color: rgba(169, 212, 250, 0.30);
        }

        .config-line-obj-hover.island-purple-hover {
            background-color: rgba(229, 204, 240, 0.34);
        }

        .config-line-obj-hover.island-brown-hover {
            background-color: rgba(236, 207, 177, 0.34);
        }

        .config-line-obj-hover.island-gray-hover {
            background-color: rgba(148, 163, 184, 0.14);
        }

        .config-line-number { color: #666; font-weight: normal; }

        /* Balanced PEC Subspec Highlights: 1st = Blue (#A9D4FA), 2nd = Purple (#E5CCF0), 3rd = Brown (#ECCFB1) */
        .config-field {
            background: #A9D4FA;
            color: #000;
            padding: 1px 4px;
            border-radius: 3px;
            cursor: pointer;
            transition: background-color 0.2s ease, box-shadow 0.2s ease, opacity 0.2s ease;
            position: relative;
            z-index: 1;
            font-weight: 600;
            display: inline;
            box-sizing: content-box;
        }

        .config-field.island-purple {
            background: #E5CCF0;
        }

        .config-field.island-brown {
            background: #ECCFB1;
        }

        .config-field.light-pec-subspec,
        .config-field.island-blue.light-pec-subspec {
            background: #D5EAFC;
        }

        .config-field.island-purple.light-pec-subspec {
            background: #F3E6F8;
        }

        .config-field.island-brown.light-pec-subspec {
            background: #F6E7D7;
        }

        .config-field.island-gray,
        .config-field.control-obj {
            background: #e6ecf4;
        }

        .config-field.kind-route-map { color: #C2410C; }
        .config-field.kind-prefix-list { color: #1565c0; }
        .config-field.kind-community-list { color: #2e7d32; }

        .config-field.repair-subspec { --repair-outline: #1D4ED8; }
        .config-field.island-purple.repair-subspec { --repair-outline: #7E22CE; }
        .config-field.island-brown.repair-subspec { --repair-outline: #B45309; }
        .config-field.joint-subspec {
            background: #dcd7ff;
            --repair-outline: #5b54d6;
        }

        .config-field:is(.repair-subspec, .joint-subspec):not(.list-run):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned):not(.config-field-def-target):not(.config-field-ref-peer) {
            outline: 1.65px dashed var(--repair-outline);
        }

        /* Only the outline spans adjacent definitions. Each label keeps its own fill. */
        .config-field.list-run {
            padding-block: 0;
            box-shadow: none;
        }
        .config-field.list-run-start:is(.repair-subspec, .joint-subspec):not(:hover, .config-field-showing-tooltip, .config-field-pinned, .config-field-def-target)::after {
            content: "";
            position: absolute;
            inset: -1px -1px calc(-1px - 1lh * var(--list-extra-rows));
            border-radius: 4px;
            pointer-events: none;
            outline: 1.65px dashed var(--repair-outline);
        }

        .config-field.empty-subspec,
        .config-field.island-purple.empty-subspec,
        .config-field.island-brown.empty-subspec,
        .config-field.island-gray.empty-subspec {
            background: #e6ecf4;
        }

        .config-field.config-field-def-target:not(.list-run) {
            outline: 1.6px dashed #455a64;
            outline-offset: 0px;
            box-shadow: none !important;
            z-index: 3;
        }

        .config-field.config-field-ref-peer {
            outline: 1.5px dashed rgba(69, 90, 100, 0.65);
            outline-offset: 0px;
            box-shadow: none !important;
            z-index: 3;
        }

        .config-field:hover,
        .config-field.config-field-showing-tooltip,
        .config-field.config-field-pinned {
            background: #78909c !important;
            color: #fff !important;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
            z-index: 3;
        }

        .config-field.config-field-pinned {
            outline: 2px solid #4338ca !important;
            outline-offset: 1px;
        }

        .config-field.config-field-pinned.config-field-pinned-group {
            outline: none !important;
            box-shadow: none !important;
        }

        .highlight-route-map,
        .highlight-prefix-list,
        .highlight-community-list {
            padding: 1px 4px;
            border-radius: 3px;
            display: inline;
            box-sizing: content-box;
            font-weight: 600 !important;
        }
        .highlight-route-map { color: #C2410C !important; }
        .highlight-prefix-list { color: #1565c0 !important; }
        .highlight-community-list { color: #2e7d32 !important; }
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
            background-color: #fff9e6 !important;
        }

        .config-line-highlighted-removed {
            background-color: #ffebee !important;
        }

        .config-line-highlighted-added,
        .config-line-added-display {
            background-color: #e8f5e9 !important;
        }

        .config-line-highlighted-removed::before {
            content: '-';
            position: absolute;
            left: 4px;
            top: 0;
            color: #c62828;
            font-weight: 700;
            pointer-events: none;
            user-select: none;
        }

        .config-line-highlighted-added::before,
        .config-line-added-display::before {
            content: '+';
            position: absolute;
            left: 4px;
            top: 0;
            color: #2e7d32;
            font-weight: 700;
            pointer-events: none;
            user-select: none;
        }

        .config-line-highlighted .config-field:not(.island-purple):not(.island-brown):not(.island-gray):not(.control-obj):not(.new-transparent-obj):not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-removed .config-field:not(.island-purple):not(.island-brown):not(.island-gray):not(.control-obj):not(.new-transparent-obj):not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-added .config-field:not(.island-purple):not(.island-brown):not(.island-gray):not(.control-obj):not(.new-transparent-obj):not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-added-display .config-field:not(.island-purple):not(.island-brown):not(.island-gray):not(.control-obj):not(.new-transparent-obj):not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip) {
            background: #82BEF0;
        }

        .config-line-highlighted .config-field.light-pec-subspec:not(.island-purple):not(.island-brown):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-removed .config-field.light-pec-subspec:not(.island-purple):not(.island-brown):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-added .config-field.light-pec-subspec:not(.island-purple):not(.island-brown):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-added-display .config-field.light-pec-subspec:not(.island-purple):not(.island-brown):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned) {
            background: #C1DFF9;
        }

        .config-line-highlighted .config-field.island-purple:not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-removed .config-field.island-purple:not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-added .config-field.island-purple:not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-added-display .config-field.island-purple:not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip) {
            background: #D2ADE3;
        }

        .config-line-highlighted .config-field.island-purple.light-pec-subspec:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-removed .config-field.island-purple.light-pec-subspec:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-added .config-field.island-purple.light-pec-subspec:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-added-display .config-field.island-purple.light-pec-subspec:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned) {
            background: #E9D3F2;
        }

        .config-line-highlighted .config-field.island-brown:not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-removed .config-field.island-brown:not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-highlighted-added .config-field.island-brown:not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip),
        .config-line-added-display .config-field.island-brown:not(.light-pec-subspec):not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip) {
            background: #DFB88F;
        }

        .config-line-highlighted .config-field.island-brown.light-pec-subspec:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-removed .config-field.island-brown.light-pec-subspec:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-added .config-field.island-brown.light-pec-subspec:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-added-display .config-field.island-brown.light-pec-subspec:not(.empty-subspec):not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned) {
            background: #EED7BE;
        }

        .config-line-highlighted .config-field.island-gray:not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-removed .config-field.island-gray:not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-added .config-field.island-gray:not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-added-display .config-field.island-gray:not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted .config-field.empty-subspec:not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-removed .config-field.empty-subspec:not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-added .config-field.empty-subspec:not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-added-display .config-field.empty-subspec:not(.joint-subspec):not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted .config-field.control-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-removed .config-field.control-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-highlighted-added .config-field.control-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-added-display .config-field.control-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned) {
            background: #d3dde9;
        }

        .config-field.new-transparent-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned),
        .config-line-added-display .config-field.new-transparent-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned) {
            background: transparent !important;
            box-shadow: none !important;
        }
        .config-field.new-transparent-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned).kind-route-map { color: #C2410C !important; }
        .config-field.new-transparent-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned).kind-prefix-list { color: #1565c0 !important; }
        .config-field.new-transparent-obj:not(:hover):not(.config-field-showing-tooltip):not(.config-field-pinned).kind-community-list { color: #2e7d32 !important; }

        /* Exact SpecLens Tooltip (2 clean sections: structured translation + complete formula) */
        .tooltip {
            position: fixed;
            background: #eeeeee;
            color: #9e9e9e;
            padding: 13px 18px;
            border-radius: 10px;
            font-family: var(--config-font);
            font-size: 13.5px;
            font-weight: 600;
            max-width: 880px;
            z-index: 1002;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
            opacity: 0;
            visibility: hidden;
            pointer-events: none;
            line-height: 1.42;
            border: 1px solid #9e9e9e;
        }

        .tooltip.show { opacity: 1; visibility: visible; }

        .tooltip.tooltip-pinned-draggable {
            pointer-events: auto;
            cursor: grab;
        }

        .tooltip.tooltip-pinned-draggable.tooltip-dragging {
            cursor: grabbing;
            user-select: none;
        }

        .tooltip.tooltip-manually-moved::after {
            display: none;
        }

        .tooltip-translated {
            color: #000 !important;
            font-size: 13.5px;
            line-height: 1.45;
        }

        .tooltip:has(.subspec-diff, .subspec-free) {
            background: #fff;
            border-color: #bac3cf;
            padding: 12px 15px;
            max-width: min(880px, 100vw - 20px);
        }

        .tooltip-translated:has(.subspec-diff, .subspec-free) {
            max-height: calc(100vh - 50px);
            overflow: auto;
        }

""" + SUBSPEC_CSS + r"""        .subspec-table .repair { color: #c45105; }
        .subspec-table .protect { color: #1e4680; }

        .subspec-table {
            border-collapse: collapse;
            width: auto;
        }

        .subspec-table td {
            vertical-align: top;
            padding: 3px 0;
        }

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

        .subspec-table tr.subspec-repair-row td.subspec-repair-note {
            padding-top: 0;
            padding-bottom: 3px !important;
        }

        .subspec-table tr.subspec-preserve-row td.subspec-preserve-note {
            border-top: 1px dashed #c4c4c4;
            padding-top: 7px;
            padding-bottom: 3px !important;
            color: #444;
        }

        .subspec-table tr:not(:last-child) td {
            padding-bottom: 6px;
        }

        .subspec-pfx {
            color: #000;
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
            font-family: var(--config-font);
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
            font-family: var(--ui-font);
            font-size: 13.8px;
            font-weight: 450;
            margin-bottom: 11px;
            line-height: 1.5;
            color: #24364e;
        }

        .question-text span[style*="red"] {
            color: #c62828 !important;
            font-weight: 600;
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
            border-color: #b4bff0;
            background: #fcfdff;
        }

        .option-item.option-preview-active {
            border-color: #667eea;
            background: #f6f7ff;
            box-shadow: 0 2px 10px rgba(102, 126, 234, 0.14);
        }

        .option-item.option-preview-active .config-reference {
            color: #3f4eb8;
            font-weight: 700 !important;
            text-decoration-style: solid;
        }

        .option-item input[type="checkbox"] {
            margin-right: 12px;
            transform: scale(1.18);
            accent-color: #667eea;
            cursor: pointer;
            flex-shrink: 0;
        }

        .option-item .option-content-wrapper { flex: 1; min-width: 0; cursor: pointer; }

        .option-diff-content {
            font-family: var(--config-font);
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
            min-height: 60px;
            height: 64px;
            margin: 13px 0 0 0;
            padding: 8px 12px;
            border: 1.5px solid #d8dee9;
            border-radius: 8px;
            background: #f9fafc;
            font-family: var(--ui-font);
            font-size: 13.2px;
            font-weight: 400;
            line-height: 1.48;
            color: #1e293b;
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

        .btn-container { display: flex; justify-content: center; gap: 16px; margin-top: 14px; width: 100%; }
        .panel-questions .btn-container { margin-top: 14px; }
        .panel-questions .btn { padding: 10px 22px; font-size: 14.5px; }
        .btn-container .btn { width: 100%; flex: 1; }

        .btn, .submit-survey-btn {
            padding: 10px 24px;
            font-family: var(--ui-font);
            font-size: 14.5px;
            border-radius: 8px;
            cursor: pointer;
            transition: transform 0.18s ease, box-shadow 0.18s ease, opacity 0.18s ease;
            border: none;
            font-weight: 600;
        }

        .btn-primary, .submit-survey-btn { background: var(--theme-grad); color: white; }
        .btn-primary:hover, .submit-survey-btn:hover { transform: translateY(-1px); box-shadow: 0 4px 12px rgba(102, 126, 234, 0.28); }
        .btn-secondary { background: #64748b; color: white; }
        .btn-secondary:hover { background: #475569; }

        #sampleAction, .answer-feedback, .answer-details summary {
            width: 100%;
            padding: 10px 22px;
            border-radius: 8px;
            font: 600 14.5px/21px var(--ui-font);
            text-align: center;
        }
        .answer-feedback {
            margin-top: 10px; scroll-margin-bottom: 12px;
            box-shadow: inset 0 0 0 1px var(--feedback-border);
        }
        .answer-feedback[data-result="incorrect"] { background: #f8d7da; color: #721c24; --feedback-border: #f5c6cb; }
        .answer-feedback[data-result="incomplete"] { background: #fff3cd; color: #856404; --feedback-border: #ffeaa7; }
        .answer-feedback[data-result="correct"] {
            padding: 0; background: #d4edda; color: #155724; --feedback-border: #c3e6cb;
        }
        .answer-feedback[data-result="partial"] {
            padding: 0; background: #eef2ff; color: #4857a5; --feedback-border: #dce3fc;
        }
        .answer-page .answer-feedback { margin-top: 0; }
        .answer-details { container-type: inline-size; }
        .answer-details summary {
            display: grid;
            grid-template-columns: 1fr auto 1fr;
            align-items: center;
            gap: 4px 12px;
            cursor: pointer;
        }
        .answer-details summary::-webkit-details-marker { display: none; }
        .answer-details summary:focus-visible { outline: 2px solid var(--blue); outline-offset: 2px; }
        .answer-details summary :where(span:first-child) { grid-column: 2; justify-self: center; }
        .answer-details summary span:last-child {
            display: inline-flex; align-items: center; gap: 10px; justify-self: end;
        }
        @container (max-width: 550px) {
            .answer-details summary:lang(en) span { grid-column: 1 / -1; }
        }
        @container (max-width: 380px) {
            .answer-details summary span { grid-column: 1 / -1; }
        }
        .answer-details summary span:last-child::after {
            content: "";
            width: 7px; height: 7px;
            border: solid currentColor;
            border-width: 0 2px 2px 0;
            transform: translateY(-2px) rotate(45deg);
        }
        .answer-details[open] summary span:last-child::after {
            transform: translateY(2px) rotate(225deg);
        }
        /* Start screen */
        .start-screen { text-align: center; padding: 20px 12px 28px 12px; }
        .start-screen h2 { color: var(--blue-dark); font-size: 28px; line-height: 1.35; }
        .group-info {
            display: flex;
            justify-content: center;
            align-items: center;
            gap: 10px 16px;
            margin: 16px auto 26px;
            color: #334155;
            font-size: 15px;
            font-weight: 500;
        }
        .group-info strong { display: inline-block; padding: 3px 12px; border-radius: 16px; color: white; background: var(--theme-grad); }
        .group-info span + span { border-left: 1px solid #bac5d6; padding-left: 16px; }
        .group-info .with-subspecs { color: #08785f; font-weight: 600; }
        .group-info .without-subspecs { color: #b33947; font-weight: 600; }
        @media (max-width: 960px) {
            .group-info { flex-direction: column; }
            .group-info span + span { border: none; padding: 0; }
        }
        .start-info {
            background: white;
            border: 1px solid var(--line);
            border-radius: 12px;
            padding: 24px 30px;
            margin: 8px auto;
            max-width: 780px;
            box-shadow: 0 2px 6px rgba(18, 47, 80, 0.04);
            text-align: left;
        }
        .start-info h3 {
            color: var(--ink);
            font-family: var(--ui-font);
            margin-bottom: 12px;
            padding-bottom: 10px;
            border-bottom: 1px solid var(--line-soft);
            font-size: 16.5px;
            font-weight: 650;
        }
        .start-info ul { list-style: none; padding: 0; }
        .start-info li { display: flex; padding: 10px 0; border-bottom: 1px solid #f1f5f9; font-size: 14px; line-height: 1.58; color: #334155; }
        .start-info li:last-child { border-bottom: none; }
        .start-info li::before { content: "✓ "; color: #08785f; font-weight: bold; margin-right: 8px; }
        .start-info .btn-container { margin-top: 22px; }
        .start-info .btn-container .btn { max-width: 240px; }

        /* Completion & Answer Review & SUS */
        .completion-screen { padding: 4px 0 20px 0; }
        .completion-description {
            text-align: center;
            background: white;
            border: 1px solid var(--line);
            border-radius: 12px;
            padding: 20px 26px;
            margin-bottom: 14px;
            box-shadow: 0 2px 4px rgba(18, 47, 80, 0.03);
        }
        .completion-description h2 { color: var(--ink); font-family: var(--ui-font); font-size: 19px; font-weight: 680; margin-bottom: 8px; }
        .completion-text { font-size: 14px; color: #475569; line-height: 1.6; }
        .completion-layout { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
        @media (max-width: 1200px) { .completion-layout { grid-template-columns: 1fr; } }
        .completion-card { background: white; border: 1px solid var(--line); border-radius: 12px; padding: 18px 22px; box-shadow: 0 2px 4px rgba(18, 47, 80, 0.03); }
        .completion-card h3 {
            color: var(--ink);
            font-family: var(--ui-font);
            font-size: 15px;
            font-weight: 650;
            padding-bottom: 9px;
            margin-bottom: 14px;
            border-bottom: 1px solid var(--line-soft);
            text-align: left;
        }
        .sus-scale-legend { background: #f8fafc; border: 1px solid #e2e8f0; padding: 8px 12px; border-radius: 8px; margin-bottom: 12px; }
        .sus-likert-labels, .sus-likert-scale { display: grid; grid-template-columns: repeat(5, 1fr); text-align: center; gap: 6px; }
        .sus-likert-labels span { font-size: 11.8px; color: #475569; font-weight: 600; }
        .sus-question { padding: 8px 6px; border-bottom: 1px solid #f1f5f9; font-size: 13.8px; }
        .sus-question label { display: block; margin-bottom: 6px; font-weight: 550; color: #24364e; }
        .sus-likert-option input[type="radio"] { transform: scale(1.16); accent-color: #667eea; cursor: pointer; }
        .survey-question { margin-bottom: 16px; }
        .survey-question label { display: block; font-weight: 550; margin-bottom: 8px; color: #24364e; font-size: 14px; }
        .survey-question textarea { width: 100%; min-height: 110px; padding: 10px 12px; border: 1.5px solid #d8dee9; border-radius: 8px; font-family: var(--ui-font); font-size: 13.5px; resize: vertical; background: #f9fafc; }
        .survey-question textarea:focus { outline: none; border-color: #667eea; background: #ffffff; box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.12); }
        .completion-buttons { display: flex; gap: 12px; margin-top: 18px; }
        .completion-buttons button { flex: 1; }

        .answer-navigation-container { background: white; border: 1px solid var(--line); margin-bottom: 14px; padding: 10px 16px; border-radius: 12px; box-shadow: 0 2px 4px rgba(18, 47, 80, 0.03); }
        .answer-navigation-row { display: flex; justify-content: space-between; align-items: center; }
        .answer-nav-buttons { display: flex; gap: 10px; }
        .answer-nav-buttons .btn { padding: 7px 16px; font-size: 13.5px; border-radius: 7px; }
        .answer-page { display: none; }
        .answer-page.active { display: block; }
        /* Preserve the participant's selection color on read-only review pages. */
        .answer-page .option-item input:disabled {
            appearance: none;
            width: 13px; height: 13px;
            border: 1px solid #8491a5;
            border-radius: 3px;
            background: white;
            opacity: 1;
            cursor: default;
        }
        .answer-page .option-item input:checked {
            background: #667eea;
            border-color: #667eea;
        }
        .answer-page .option-item input:checked::after {
            content: "";
            display: block;
            width: 5px; height: 9px;
            margin: 0 3px;
            border: solid white;
            border-width: 0 2px 2px 0;
            transform: rotate(45deg);
            box-sizing: border-box;
        }
        /* Leave a small space for the result, separate from the scrollable diff. */
        .answer-page .option-content-wrapper {
            display: flex; align-items: flex-end;
            border: 1px solid #cbd5e1; border-radius: 6px; background: white;
        }
        .answer-page .option-diff-content { flex: 1; min-width: 0; border: 0; }
        .answer-mark {
            flex: none;
            width: 26px; height: 26px;
            margin: 0 8px 8px 0;
            border-radius: 50%;
            pointer-events: none;
        }
        .answer-mark.correct { color: #268365; background: #e1f5ed; }
        .answer-mark.incorrect { color: #bd6262; background: #fcecec; }
        .answer-explanation {
            background: #f8fafc; border: 1px solid var(--feedback-border); border-radius: 0 0 8px 8px;
            padding: 10px 15px; text-align: left;
            font: 500 13.8px/1.5 var(--ui-font); color: #24364e;
        }
        .answer-explanation p + p { margin-top: 6px; }
        .answer-explanation code {
            font-family: var(--config-font);
            font-size: 13.5px;
            font-weight: 525;
            background: #eef2f7;
            padding: 1px 5px;
            border-radius: 4px;
        }

        .modal { display: none; position: fixed; z-index: 2000; left: 0; top: 0; width: 100%; height: 100%; background-color: rgba(17, 36, 61, 0.36); }
        .modal-content { background: white; border: 1px solid var(--line); margin: 12% auto; padding: 24px 26px; border-radius: 12px; width: 90%; max-width: 460px; text-align: center; box-shadow: 0 20px 60px rgba(24, 41, 66, 0.22); }
        dialog.modal-content { margin: auto; }
        dialog.modal-content::backdrop { background: rgba(17, 36, 61, 0.36); }
        .modal-content h3 { color: var(--ink); font-family: var(--ui-font); margin-bottom: 12px; font-size: 16.5px; font-weight: 650; }
        .modal-content p { margin-bottom: 20px; line-height: 1.55; color: #475569; font-size: 14px; }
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

    <header class="bar">
        <div class="barin">
            <div class="brand">
                <span class="brand-name">SpecLoom</span>
                <h1 id="header-title">Explainable Network Configuration Repair via Symbolic Functional Subspecification - User Study</h1>
            </div>
            <div class="bar-right">
                <div class="header-status-row" id="progressBarContainer" style="display: none;">
                    <div class="progress-text">
                        <span id="progressLabel">Question</span> <span id="currentQuestion">1</span> / <span id="totalQuestionsNum">2</span>
                    </div>
                    <span aria-hidden="true">·</span>
                    <div class="timer">
                        <span class="timer-seg"><span id="totalTimeLabel">Total Time</span>: <span id="totalTimer">00:00</span></span>
                        <span aria-hidden="true">·</span>
                        <span class="timer-seg"><span id="currentQuestionLabel">Current Question</span>: <span id="questionTimer">00:00</span></span>
                    </div>
                </div>

                <div class="language-switcher" id="langSwitcher">
                    <button class="lang-btn" id="lang-en" onclick="switchLanguage('en')">English</button>
                    <button class="lang-btn" id="lang-zh" onclick="switchLanguage('zh')">中文</button>
                </div>
                <button class="fixed-bar-toggle-btn active" id="fixedBarToggleBtn" onclick="toggleFixedBar()">
                    <span class="fixed-bar-toggle-grid">
                        <span id="fixedBarToggleText">Hide Fixed Bar</span>
                        <span class="fixed-bar-toggle-sizer" id="fixedBarToggleSizerShow" aria-hidden="true">Show Fixed Bar</span>
                        <span class="fixed-bar-toggle-sizer" id="fixedBarToggleSizerHide" aria-hidden="true">Hide Fixed Bar</span>
                    </span>
                </button>
            </div>
        </div>
    </header>

    <div class="fixed-top-bar" id="fixedTopBar">
        <div class="fixed-topology-mini" id="fixedTopologyMini"></div>
    </div>

    <div class="container">
        <div id="testContent"></div>
    </div>

    <dialog id="confirmModal" class="modal-content" aria-labelledby="confirm-title" aria-describedby="confirm-text">
        <h3 id="confirm-title"></h3>
        <p id="confirm-text"></p>
        <div class="modal-buttons">
            <button class="btn btn-secondary" onclick="closeConfirmModal()" id="confirm-cancel" autofocus>Cancel</button>
            <button class="btn btn-primary" onclick="confirmSelection()" id="confirm-confirm">Confirm Selection</button>
        </div>
    </dialog>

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
        const SAMPLES = __SAMPLES_JSON__;
        // Share panel rendering and event handlers. Only TASKS feed the study records.
        const PANELS = [...TASKS, ...SAMPLES];
        let sampleIndex = -1;
        let userGroup = '__FIXED_GROUP__';
        let currentLanguage = '__FIXED_LANG__';
        let userNumber = '';

        // Show SubSpecs on task 2 for odd IDs and task 1 for even IDs.
        const groupConfig = {
            'A': [false, true],
            'B': [true, false]
        };

        const textConstants = {
            'en': {
                title: 'Explainable Network Configuration Repair via Symbolic Functional Subspecification - User Study',
                progress: 'Question',
                totalTimeLabel: 'Total Time',
                currentQuestionLabel: 'Current Question',
                networkTopology: 'Network Topology',
                relatedRibLabel: 'Related RIB',
                routeLegend: ['Propagated', 'Not propagated', 'Added', 'Removed', 'Policy direction'],
                symbolicRibNoneSuffix: ' (none)',
                networkSpec: 'Network Specification',
                coreConfig: 'Network Configurations',
                maintenanceTask: 'Repair Task',
                prefixBarTitle: 'Prefixes — click a prefix to highlight related RIB entries & functional subspecs:',
                prefixBarHint: '(click active prefix again to show all)',
                prefixSatisfiedLabel: 'Satisfied:',
                prefixViolatedLabel: 'Violated:',
                pecHeaderLabel: 'Prefix Equivalence Classes (PECs):',
                prefixesHeaderLabel: 'Prefixes:',
                functionalSubspecs: 'repair functional subspecs',
                jointLevelSubspecs: 'Joint Functional Subspecs',
                emptyLevelSubspecs: 'non-repair functional subspecs',
                emptyLevelSubspecsShort: 'non-repair ...',
                controlConfigObjects: 'config objects',
                userNotes: 'Question Notes',
                userNotesPlaceholder: 'Record any thoughts, observations, or notes about this question...',
                nextQuestion: 'Next Question',
                confirmTitle: 'Confirm Selection',
                confirmText: 'Continue to the next question? Once you confirm, you cannot return to this question.',
                confirmPractice: 'Start the user study?',
                confirmLast: 'Continue to the survey? Once you confirm, you cannot change your answers.',
                cancel: 'Cancel',
                confirm: 'Confirm Selection',
                showFixedBar: 'Show Fixed Bar',
                hideFixedBar: 'Hide Fixed Bar',
                welcome: 'Welcome to the user study',
                assignedTo: 'You are assigned to',
                groupName: 'Group {group}',
                withSubspecs: 'WITH subspecs',
                withoutSubspecs: 'WITHOUT subspecs',
                instructions: 'Test Instructions',
                instruction1: 'You will answer {count} questions, including one sample question.',
                instruction2: 'Read each question carefully and select all correct options.',
                instruction3: 'Review your choices before confirming. You cannot return to a question once you confirm.',
                instruction4: 'You may leave the study at any time.',
                sampleProgress: 'Sample Question',
                startSamples: 'Enter',
                checkSample: 'Check',
                sampleFeedback: {
                    incorrect: '✗ You have selected some incorrect options.',
                    incomplete: '⚠ Please select all correct options.',
                    correct: '✓ All correct! Well done!'
                },
                completionTitle: '🎉 Test Completed!',
                completionText: '<strong>Thank you for participating in this user study.</strong><br><em>You can click "VIEW ANSWER EXPLANATIONS" to see our provided answers with subspecs.</em><br><em>Please complete the System Usability Scale (SUS), then click "Complete" to submit your responses.</em>',
                viewAnswerExplanations: 'View Answer Explanations',
                backToResults: 'Back to Results',
                previousAnswer: 'Previous Answer',
                nextAnswer: 'Next Answer',
                answerCounter: 'Answer',
                of: 'of',
                answerExplanation: 'Answer Explanation',
                yourSelection: 'Your selection for option',
                correctChoice: 'You answered correctly',
                incorrectChoice: 'You answered incorrectly',
                choiceCount: (n, total) => `${n} of ${total} correct`,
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
                title: '可解释的网络配置修复 - 用户研究',
                progress: '问题',
                totalTimeLabel: '总时间',
                currentQuestionLabel: '当前问题',
                networkTopology: '网络拓扑',
                relatedRibLabel: '关联 RIB',
                routeLegend: ['路由传播', '路由未传播', '新增', '删除', '策略方向'],
                symbolicRibNoneSuffix: '（无）',
                networkSpec: '网络规约',
                coreConfig: '网络配置',
                maintenanceTask: '修复任务',
                prefixBarTitle: 'Prefixes — 点击 Prefix 查看关联 RIB 条目与 Functional Subspecs',
                prefixBarHint: '（再次点击已选 Prefix 可显示全部）',
                prefixSatisfiedLabel: '满足规约的 Prefix',
                prefixViolatedLabel: '违反规约的 Prefix',
                pecHeaderLabel: 'Prefix Equivalence Classes (PECs)',
                prefixesHeaderLabel: 'Prefixes',
                functionalSubspecs: '候选修复对象',
                jointLevelSubspecs: '联合修复对象',
                emptyLevelSubspecs: '配置对象',
                controlConfigObjects: '配置对象',
                userNotes: '问题笔记',
                userNotesPlaceholder: '记录您对此问题的任何想法、观察或笔记...',
                nextQuestion: '下一题',
                confirmTitle: '确认选择',
                confirmText: '确定进入下一题吗？确认后将无法返回本题。',
                confirmPractice: '确认开始用户研究？',
                confirmLast: '确定进入问卷调查吗？确认后将无法修改答案。',
                cancel: '取消',
                confirm: '确认选择',
                showFixedBar: '显示固定栏',
                hideFixedBar: '隐藏固定栏',
                welcome: '欢迎参加本次用户研究',
                assignedTo: '您被分配到',
                groupName: '{group} 组',
                withSubspecs: '显示 Subspecs',
                withoutSubspecs: '不显示 Subspecs',
                instructions: '答题说明',
                instruction1: '您将完成 {count} 道题，其中包括 1 道练习题。',
                instruction2: '请仔细阅读每道题，选出所有正确选项。',
                instruction3: '请在确认前检查您的选择。确认后将无法返回本题。',
                instruction4: '您可以随时退出本次用户研究。',
                sampleProgress: '练习题',
                startSamples: '开始',
                checkSample: '确认',
                sampleFeedback: {
                    incorrect: '✗ 您选择了一些不正确的选项。',
                    incomplete: '⚠ 请选择所有正确的选项。',
                    correct: '✓ 全部正确！做得好！'
                },
                completionTitle: '🎉 测试完成！',
                completionText: '<strong>感谢您参与本次用户研究。</strong><br><em>您可以点击“查看答案解析”按钮，查看解答及对应的 Functional Subspecs。</em><br><em>请完成系统可用性量表（SUS），然后点击“完成”按钮提交您的回答。</em>',
                viewAnswerExplanations: '查看答案解析',
                backToResults: '返回结果',
                previousAnswer: '上一答案',
                nextAnswer: '下一答案',
                answerCounter: '答案',
                of: '/',
                answerExplanation: '答案解析',
                yourSelection: '你的选择 · 选项',
                correctChoice: '你答对了这一项',
                incorrectChoice: '你答错了这一项',
                choiceCount: (n, total) => `答对 ${n} / ${total} 项`,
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
                surveyQuestion2: '您认为 Functional Subspecs 对配置修复有帮助吗？如果有，请描述它是如何帮助的？',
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
            if (currentQuestionIndex >= 0 || sampleIndex >= 0) return;
            currentLanguage = lang;
            localStorage.setItem('selectedLanguage', lang);
            texts = textConstants[lang];
            document.getElementById('lang-en').classList.toggle('active', lang === 'en');
            document.getElementById('lang-zh').classList.toggle('active', lang === 'zh');
            updateStaticHeaderTexts();
            showStartScreen();
        }

        function updateStaticHeaderTexts() {
            document.documentElement.lang = currentLanguage;
            document.title = texts.title;
            document.getElementById('header-title').textContent = texts.title;
            document.getElementById('progressLabel').textContent = texts.progress;
            document.getElementById('totalQuestionsNum').textContent = String(TASKS.length);
            document.getElementById('totalTimeLabel').textContent = texts.totalTimeLabel;
            document.getElementById('currentQuestionLabel').textContent = texts.currentQuestionLabel;
            document.getElementById('confirm-title').textContent = texts.confirmTitle;
            document.getElementById('confirm-cancel').textContent = texts.cancel;
            document.getElementById('confirm-confirm').textContent = texts.confirm;
            document.getElementById('sus-validation-title').textContent = texts.susValidationTitle;
            document.getElementById('sus-validation-text').textContent = texts.susValidationText;
            document.getElementById('fixedBarToggleText').textContent = fixedBarEnabled ? texts.hideFixedBar : texts.showFixedBar;
            const sizerShow = document.getElementById('fixedBarToggleSizerShow');
            const sizerHide = document.getElementById('fixedBarToggleSizerHide');
            if (sizerShow) sizerShow.textContent = texts.showFixedBar;
            if (sizerHide) sizerHide.textContent = texts.hideFixedBar;
        }

        function questionHasSubspecs(index) {
            const pattern = groupConfig[userGroup];
            return pattern[index % pattern.length];
        }

        function showStartScreen() {
            const withSubspecs = [texts.sampleProgress];
            const withoutSubspecs = [];
            TASKS.forEach((_, index) => {
                const list = questionHasSubspecs(index) ? withSubspecs : withoutSubspecs;
                list.push(currentLanguage === 'zh' ? `第 ${index + 1} 题` : `Question ${index + 1}`);
            });
            const questionList = items => currentLanguage === 'zh' ? `（${items.join('、')}）` : ` (${items.join(', ')})`;
            document.getElementById('testContent').innerHTML = `
                <div class="start-screen">
                    <h2>${texts.welcome}</h2>
                    <div class="group-info">
                        <span>${texts.assignedTo} <strong>${texts.groupName.replace('{group}', userGroup)}</strong></span>
                        <span class="with-subspecs">${texts.withSubspecs}${questionList(withSubspecs)}</span>
                        <span class="without-subspecs">${texts.withoutSubspecs}${questionList(withoutSubspecs)}</span>
                    </div>
                    <div class="start-info">
                        <h3>${texts.instructions}</h3>
                        <ul>
                            <li>${texts.instruction1.replace('{count}', SAMPLES.length + TASKS.length)}</li>
                            <li>${texts.instruction2}</li>
                            <li>${texts.instruction3}</li>
                            <li>${texts.instruction4}</li>
                        </ul>
                        <div class="btn-container">
                            <button class="btn btn-primary" onclick="showSample(0)">${texts.startSamples}</button>
                        </div>
                    </div>
                </div>
            `;
        }

        function showSample(index) {
            if (currentQuestionIndex >= 0) return;
            clearPinnedSubspecInLayout(null);
            clearRightDockState();
            sampleIndex = index;
            if (index === 0) {
                document.getElementById('langSwitcher').style.display = 'none';
                document.getElementById('fixedBarToggleBtn').style.display = 'inline-block';
                document.getElementById('progressBarContainer').style.display = 'flex';
                startTimer();
            }
            renderQuestionPanel(TASKS.length + index, true);
        }

        function setSampleResult(layout, result) {
            const feedback = layout.querySelector('#sampleFeedback');
            feedback.dataset.result = result;
            const passed = result === 'correct';
            feedback.hidden = !result;
            feedback.querySelector('[role="status"]').textContent = passed ? '' : (texts.sampleFeedback[result] || '');
            layout.querySelector('#sampleAction').textContent = passed ? texts.nextQuestion : texts.checkSample;
            const explanation = layout.querySelector('#sampleExplanation');
            explanation.hidden = !passed;
            explanation.open = false;
            if (result) feedback.scrollIntoView({block: 'nearest'});
        }

        function checkSample() {
            const layout = document.querySelector('#testContent .question-layout');
            const options = SAMPLES[sampleIndex][currentLanguage].question.options;
            const selected = [...layout.querySelectorAll('input[name="options"]:checked')].map(cb => cb.value);
            const correct = checkTaskCorrect(selected, TASKS.length + sampleIndex);
            if (!correct) {
                const incorrect = options.some(opt => !opt.correct && selected.includes(opt.value));
                setSampleResult(layout, incorrect ? 'incorrect' : 'incomplete');
                return;
            }
            // Check gives feedback first. Only Next Question opens the confirmation.
            if (layout.querySelector('#sampleFeedback').dataset.result !== 'correct') {
                setSampleResult(layout, 'correct');
                return;
            }
            openConfirmNextModal();
        }

        function advanceSample() {
            if (sampleIndex + 1 < SAMPLES.length) {
                showSample(sampleIndex + 1);
                return;
            }
            clearPinnedSubspecInLayout(null);
            clearRightDockState();
            sampleIndex = -1;
            startTimer();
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
            startTime = Date.now();
            totalTime = 0;
            document.getElementById('totalTimer').textContent = '00:00';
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
                totalTime = Date.now() - startTime;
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
            if (!showFormula || !payload.formula) {
                return `<div class="tooltip-translated">${payload.transHtml}</div>`;
            }
            return `<div class="tooltip-translated">${payload.transHtml}</div><div class="tooltip-separator"></div><div class="tooltip-formula">${escapeHtml(payload.formula)}</div>`;
        }

        function buildClipboardTextFromPayload(payload) {
            if (!payload) return '';
            const tmp = document.createElement('div');
            tmp.innerHTML = payload.transHtml || '';
            const lines = [];
            tmp.querySelectorAll('.joint-header-line, .subspec-free > *').forEach(el => {
                el.querySelectorAll('br').forEach(br => br.replaceWith(' '));
                const t = (el.innerText || el.textContent || '').trim();
                if (t) lines.push(t);
            });
            const diff = tmp.querySelector('.subspec-diff');
            const rows = tmp.querySelectorAll('.subspec-table tr');
            if (diff) {
                diff.querySelectorAll('.rule-role-icon').forEach(icon => icon.remove());
                diff.querySelectorAll('br').forEach(br => br.replaceWith(', '));
                for (const section of diff.tBodies) {
                    if (lines.length) lines.push('');
                    for (const row of section.rows) {
                        lines.push(Array.from(row.cells, cell => cell.textContent.trim()).join('  |  '));
                    }
                }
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

        function pecColorToClass(c) {
            if (c === 'purple') return 'island-purple';
            if (c === 'brown') return 'island-brown';
            if (c === 'gray') return 'island-gray';
            return 'island-blue';
        }

        function renderLineWithSubspecs(rawLine, objectsMap, showSubspecs, cat, scope) {
            let line = escapeHtml(rawLine);
            const anchorRegex = /\[([^\]]+)\]\(([^)]+)\)/g;
            if (scope === 'diff') {
                line = line.replace(anchorRegex, '$1');
            } else if (!showSubspecs) {
                line = line.replace(anchorRegex, (_, label, rawTarget) => {
                    let anchorRole = 'def';
                    let objId = rawTarget;
                    if (rawTarget.startsWith('def:')) {
                        anchorRole = 'def';
                        objId = rawTarget.slice(4);
                    } else if (rawTarget.startsWith('ref:')) {
                        anchorRole = 'ref';
                        objId = rawTarget.slice(4);
                    }
                    const defId = objId.includes('@') ? objId.split('@')[0] : objId;
                    const kCls = kindClassForObjId(defId);
                    const cls = ['config-field', kCls, 'control-obj'].filter(Boolean).join(' ');
                    return `<span class="${cls}" data-obj-id="${escapeHtml(objId)}" data-def-id="${escapeHtml(defId)}" data-anchor-role="${anchorRole}" data-scope="${scope}">${label}</span>`;
                });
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
                    const canRep = Boolean(meta && meta.canRepair);
                    const hasPres = Boolean(meta && meta.hasPreserve);
                    const hasLightPec = Boolean(meta && meta.hasLightPec);
                    const isEmpty = !canRep && !hasPres;
                    const islId = meta ? (meta.islandId || '') : '';
                    let islColorCls = 'island-gray';
                    if (canRep) {
                        islColorCls = pecColorToClass(meta.islandColor);
                    } else if (hasLightPec) {
                        islColorCls = pecColorToClass(meta.lightPecColor);
                    }
                    const defId = objId.includes('@') ? objId.split('@')[0] : objId;
                    const kCls = kindClassForObjId(defId);
                    const cls = [
                        'config-field',
                        kCls,
                        islColorCls,
                        canRep ? 'repair-subspec' : '',
                        hasLightPec ? 'light-pec-subspec' : '',
                        isEmpty ? 'empty-subspec' : ''
                    ].filter(Boolean).join(' ');
                    return `<span class="${cls}" data-obj-id="${escapeHtml(objId)}" data-def-id="${escapeHtml(defId)}" data-island-id="${escapeHtml(islId)}" data-anchor-role="${anchorRole}" data-scope="${scope}">${label}</span>`;
                });
            }
            return highlightSyntaxOutsideSpans(line, cat);
        }

        function renderRouterTabs(task, prefix) {
            return task.routers.map((rObj) => {
                const rName = rObj.router;
                const blockId = `${prefix}-cfg-${task.taskNum}-${rName}`;
                const expanded = (rName === 'R1');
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
            const jointMembers = new Set(Object.values(task.jointRepairs || {}).flat().flatMap(group => group.objects));
            const hasAnyJoint = jointMembers.size > 0;
            const hasIndividual = Object.entries(task.objects).some(([oid, obj]) => obj.canRepair && !jointMembers.has(oid));
            const violIslands = (task.islands || []).filter(isl => isl.repairPrefixes && isl.repairPrefixes.length > 0);
            const islColors = [...new Set(violIslands.map(isl => ['blue', 'purple', 'brown'].includes(isl.color) ? isl.color : 'blue'))];
            let funcCls = 'func-level';
            let emptyCls = 'empty-level';
            if (islColors.length === 1) {
                funcCls = `func-level-${islColors[0]}`;
                emptyCls = `empty-level-${islColors[0]}`;
            } else if (islColors.length >= 3) {
                funcCls = 'func-level-3';
                emptyCls = 'empty-level-3';
            }

            const legendHtml = `
                <div class="config-legend">
                    <div class="legend-items">
                        <div class="legend-item"><div class="legend-color route-map"></div><span>route-maps</span></div>
                        <div class="legend-item"><div class="legend-color prefix-list"></div><span>prefix-lists</span></div>
                        <div class="legend-item"><div class="legend-color community-list"></div><span>community-lists</span></div>
                        ${showSubspecs ? `
                            ${hasIndividual ? `<div class="legend-item"><div class="legend-color ${funcCls}"></div><span>${texts.functionalSubspecs}</span></div>` : ''}
                            ${hasAnyJoint ? `<div class="legend-item"><div class="legend-color joint-level"></div><span>${texts.jointLevelSubspecs}</span></div>` : ''}
                            <div class="legend-item"><div class="legend-color ${emptyCls}"></div><span class="legend-nonrepair-text" data-full="${escapeHtml(texts.emptyLevelSubspecs)}" data-short="${escapeHtml(texts.emptyLevelSubspecsShort)}">${texts.emptyLevelSubspecs}</span></div>
                        ` : `
                            <div class="legend-item"><div class="legend-color control-level"></div><span>${texts.controlConfigObjects}</span></div>
                        `}
                    </div>
                </div>
            `;

            const blocks = task.routers.map((rObj) => {
                const rName = rObj.router;
                const blockId = `${prefix}-cfg-${task.taskNum}-${rName}`;
                const expanded = (rName === 'R1');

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

            return `${legendHtml}<div class="config-routers-stage"><svg class="joint-connector-svg"></svg><svg class="pinned-group-svg"></svg><svg class="ref-connector-svg"></svg>${blocks}</div>`;
        }

        function renderDiffOption(rawDiff, task) {
            const cat = categorizeTerms(task.highlights);
            return rawDiff.split('\n').map((rawLine) => {
                const trimmed = rawLine.trim();
                if (/^<br\s*\/?>$/i.test(trimmed)) return `<div class="diff-line diff-spacer"><br></div>`;
                const refMatch = trimmed.match(/^@@\s+(R\d+)\s+Configuration\s+(\d+(?:,\d+)*)\s+@@$/);
                if (refMatch) {
                    const router = refMatch[1];
                    const lr = refMatch[2];
                    return `<div class="diff-line diff-context">  <span class="config-reference" data-router="${router}" data-lines="${lr}">@@ ${router} Configuration ${lr} @@</span></div>`;
                }
                let cls = 'diff-line diff-context';
                if (trimmed.startsWith('-')) cls = 'diff-line diff-removed';
                else if (trimmed.startsWith('+')) cls = 'diff-line diff-added';
                return `<div class="${cls}">${renderLineWithSubspecs(rawLine, task.objects, false, cat, 'diff')}</div>`;
            }).join('');
        }

        const PANEL_ICONS = {
            network: '<svg class="ph-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.95" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="2" width="6" height="6" rx="1"/><rect x="2" y="16" width="6" height="6" rx="1"/><rect x="16" y="16" width="6" height="6" rx="1"/><path d="M12 8v4m-7 4v-4h14v4"/></svg>',
            target: '<svg class="ph-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.95" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/></svg>',
            code: '<svg class="ph-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.95" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m7 7-5 5 5 5M17 7l5 5-5 5M14 4l-4 16"/></svg>',
            patch: '<svg class="ph-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.95" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="m8 12 3 3 5-6"/></svg>'
        };

        function renderRouteLegend(showSubspecs) {
            const [propagated, blocked, added, removed, policy] = texts.routeLegend;
            const key = (tone, label, className = '') => `<span class="${className}">
                <svg class="link-active-${tone}" width="28" height="11" viewBox="0 0 42 16"
                     aria-hidden="true" fill="none" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round">
                    <path class="topo-link-active" d="M2 8H39"/>
                    <path d="M32 2L39 8L32 14"/>
                </svg>${label}</span>`;
            return `<span class="route-legend">
                ${key('blue', propagated)}
                ${key('policy', `<span class="no-propagation">${blocked}</span><span class="policy-only">${policy}</span>`)}
                ${showSubspecs ? key('green', added, 'route-change') + key('red', removed, 'route-change') : ''}
            </span>`;
        }

        function renderAnswerMark(correct) {
            const label = correct ? texts.correctChoice : texts.incorrectChoice;
            return `<svg class="answer-mark ${correct ? 'correct' : 'incorrect'}"
                viewBox="0 0 24 24" role="img" aria-label="${label}"
                fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
                <path d="${correct ? 'M6 12.5 10 16.5 18 8' : 'M8 8 16 16 M16 8 8 16'}"/>
            </svg>`;
        }

        function renderExplanation(answer, heading, sample = false) {
            const paragraphs = answer.trim().split(/\n\s*\n/).map(p => `<p>${p}</p>`).join('');
            return `<details class="answer-details" ${sample ? 'id="sampleExplanation" hidden' : ''}>
                <summary><span>${heading}</span><span>${texts.answerExplanation}</span></summary>
                <div class="answer-explanation">${paragraphs}</div>
            </details>`;
        }

        function buildFourPanelHTML(taskIdx, showSubspecs, isReview = false) {
            const task = PANELS[taskIdx];
            const langBundle = task[currentLanguage];
            const prefix = isReview ? `ans${taskIdx}` : `q${taskIdx}`;

            const options = langBundle.question.options;
            const selections = new Set(isReview ? answers[taskIdx] : []);
            const judgments = isReview ? options.map(opt => selections.has(opt.value) === opt.correct) : [];
            const optionsHtml = options.map((opt, index) => {
                const diffHtml = renderDiffOption(opt.rawDiff, task);
                const checkbox = isReview
                    ? `<input type="checkbox" disabled aria-label="${texts.yourSelection} ${index + 1}" ${selections.has(opt.value) ? 'checked' : ''}>`
                    : `<input type="checkbox" id="${opt.id}" name="options" value="${opt.value}">`;
                return `
                    <div class="option-item">
                        ${checkbox}
                        <div class="option-content-wrapper">
                            <div class="option-diff-content">${diffHtml}</div>
                            ${isReview ? renderAnswerMark(judgments[index]) : ''}
                        </div>
                    </div>
                `;
            }).join('');

            const isSample = taskIdx >= TASKS.length;
            const correctCount = judgments.filter(Boolean).length;
            const allCorrect = correctCount === options.length;
            const extraHtml = isSample ? `
                <div class="btn-container">
                    <button type="button" id="sampleAction" class="btn btn-primary" onclick="checkSample()">${texts.checkSample}</button>
                </div>
                <div id="sampleFeedback" class="answer-feedback" aria-live="polite" hidden>
                    <span role="status"></span>
                    ${renderExplanation(langBundle.answer, texts.sampleFeedback.correct, true)}
                </div>` : !isReview
                ? `
                    <textarea class="user-notes-input" id="userNotesInput" rows="2" placeholder="${escapeHtml(texts.userNotesPlaceholder)}"></textarea>
                    <div class="btn-container">
                        <button class="btn btn-primary" onclick="openConfirmNextModal()">${texts.nextQuestion}</button>
                    </div>
                `
                : `
                    <div class="answer-feedback" data-result="${allCorrect ? 'correct' : 'partial'}">
                        ${renderExplanation(langBundle.answer, allCorrect ? texts.sampleFeedback.correct : texts.choiceCount(correctCount, options.length))}
                    </div>
                `;

            return `
                <div class="question-layout" data-task-idx="${taskIdx}" data-active-prefix="" data-show-subspecs="${showSubspecs ? '1' : '0'}">
                    <div class="section panel-topology">
                        <h2 class="topology-heading">
                            <span class="ph-title">${PANEL_ICONS.network}<span>${texts.networkTopology}</span></span>
                            ${renderRouteLegend(showSubspecs)}
                            <button type="button" class="rib-active-obj-badge" onclick="clearPinnedSubspecInLayout(this.closest('.question-layout'))"></button>
                        </h2>
                        <div class="panel-body">
                            <div class="topology-image">
                                ${task.svgFull}
                            </div>
                        </div>
                    </div>

                    <div class="section panel-specification">
                        <h2><span class="ph-title">${PANEL_ICONS.target}<span>${texts.networkSpec}</span></span></h2>
                        <div class="panel-body">
                            <div class="specification-text">${langBundle.spec}</div>
                        </div>
                    </div>

                    <div class="section panel-config">
                        <h2 class="config-heading">
                            <span class="ph-title">${PANEL_ICONS.code}<span>${texts.coreConfig}</span></span>
                            <div class="config-router-tabs">${renderRouterTabs(task, prefix)}</div>
                        </h2>
                        <div class="panel-body">
                            ${renderRouterConfigs(task, showSubspecs, prefix)}
                        </div>
                    </div>

                    <div class="section panel-questions">
                        <h2><span class="ph-title">${PANEL_ICONS.patch}<span>${texts.maintenanceTask}</span></span></h2>
                        <div class="panel-body">
                            <div class="question-text">${langBundle.question.text}</div>
                            <div class="question-options">${optionsHtml}</div>
                            ${extraHtml}
                        </div>
                    </div>
                </div>
            `;
        }

        let pinnedSubspecField = null;
        let pinnedTooltipManualPos = null;
        let isDraggingPinnedTooltip = false;

        function shortObjDisplayName(oid) {
            // Strip router:type: while preserving the full @reference site, if present.
            return (oid || '').replace(/^[^:@]+:[^:@]+:/, '');
        }

        const TOPO_LINK_ACTIVE_CLASSES = ['link-active-blue', 'link-active-green', 'link-active-red', 'link-active-policy'];
        const TOPO_NODE_TONE_CLASSES = ['node-tone-blue', 'node-tone-green', 'node-tone-red', 'node-tone-policy'];

        function buildFixedTopology(task, layoutEl) {
            const mini = document.getElementById('fixedTopologyMini');
            mini.innerHTML = task.svgFull;
            const svg = mini.querySelector('.topo-svg-inline');
            // Cap the image width by its aspect ratio so there is no letterboxing next to the key.
            const { width, height } = svg.viewBox.baseVal;
            svg.style.setProperty('--figure-ratio', width / height);
            mini.append(layoutEl.querySelector('.route-legend').cloneNode(true));
        }

        function syncFixedTopBarFromLayout(layoutEl) {
            const activeLayout = document.querySelector('#testContent .question-layout');
            if (!layoutEl || layoutEl !== activeLayout) return;
            const mainSvg = layoutEl.querySelector('.topo-svg-inline');
            const fixedSvg = document.querySelector('#fixedTopologyMini .topo-svg-inline');
            if (!mainSvg || !fixedSvg) return;
            const mini = fixedSvg.parentElement;
            mini.dataset.activePrefix = layoutEl.dataset.activePrefix || '';
            if (layoutEl.dataset.pinnedObjId) mini.dataset.pinnedObjId = layoutEl.dataset.pinnedObjId;
            else delete mini.dataset.pinnedObjId;
            fixedSvg.setAttribute('class', mainSvg.getAttribute('class') || '');
            const sel = '.svg-pfx-row, .topo-link-base, .topo-link-dir, .topo-node';
            const srcList = mainSvg.querySelectorAll(sel);
            const dstList = fixedSvg.querySelectorAll(sel);
            if (srcList.length === dstList.length) {
                for (let i = 0; i < srcList.length; i++) {
                    const cls = srcList[i].getAttribute('class') || '';
                    if (dstList[i].getAttribute('class') !== cls) {
                        dstList[i].setAttribute('class', cls);
                    }
                }
            }
        }

        function resetTopologyLinkHighlights(topoSvg) {
            if (!topoSvg) return;
            topoSvg.classList.remove('has-topo-highlight');
            topoSvg.querySelectorAll('.topo-link-base').forEach(el => el.classList.remove('link-covered'));
            topoSvg.querySelectorAll('.topo-link-dir').forEach(el => el.classList.remove(...TOPO_LINK_ACTIVE_CLASSES));
            topoSvg.querySelectorAll('.topo-node').forEach(el => el.classList.remove('node-host-selected', ...TOPO_NODE_TONE_CLASSES));
            const hostLayout = topoSvg.closest('.question-layout');
            if (hostLayout) syncFixedTopBarFromLayout(hostLayout);
        }

        function applyTopologyLinkHighlights(topoSvg, { dirToneMap = null, activeNodes = null, hostRouter = '' } = {}) {
            if (!topoSvg) return;
            resetTopologyLinkHighlights(topoSvg);
            const dirs = dirToneMap || new Map();
            const nodes = new Set(activeNodes || []);
            if (hostRouter) nodes.add(hostRouter);
            const activeEdges = new Set();
            const nodeTone = new Map();
            const toneRank = { policy: 1, blue: 2, green: 3, red: 3 };
            const bumpNodeTone = (n, tone) => {
                if (!n) return;
                nodes.add(n);
                const prev = nodeTone.get(n);
                if (!prev || (toneRank[tone] || 0) >= (toneRank[prev] || 0)) {
                    nodeTone.set(n, tone);
                }
            };

            dirs.forEach((tone, dirKey) => {
                const g = topoSvg.querySelector(`.topo-link-dir[data-dir="${CSS.escape(dirKey)}"]`);
                if (g) {
                    g.classList.add(`link-active-${tone}`);
                    const edge = g.getAttribute('data-edge');
                    if (edge) activeEdges.add(edge);
                }
                const [u, v] = dirKey.split(':');
                bumpNodeTone(u, tone);
                bumpNodeTone(v, tone);
            });

            if (dirs.size === 0 && nodes.size === 0) return;

            topoSvg.classList.add('has-topo-highlight');
            topoSvg.querySelectorAll('.topo-link-base').forEach(el => {
                const edge = el.getAttribute('data-edge') || '';
                if (activeEdges.has(edge)) {
                    el.classList.add('link-covered');
                }
            });

            topoSvg.querySelectorAll('.topo-node').forEach(el => {
                const n = el.getAttribute('data-node') || '';
                if (hostRouter && n === hostRouter) {
                    el.classList.add('node-host-selected');
                }
                if (nodeTone.has(n)) {
                    el.classList.add(`node-tone-${nodeTone.get(n)}`);
                } else if (nodes.has(n)) {
                    el.classList.add(hostRouter && n === hostRouter && dirs.size === 0 ? 'node-tone-policy' : 'node-tone-blue');
                }
            });
            const hostLayout = topoSvg.closest('.question-layout');
            if (hostLayout) syncFixedTopBarFromLayout(hostLayout);
        }

        function collectRibGroupEdges(groupEls, originEls = []) {
            const dirToneMap = new Map();
            const activeNodes = new Set();
            const rank = { blue: 1, green: 2, red: 2 };
            const addEdge = (u, v, tone) => {
                if (!u || !v) return;
                const key = `${u}:${v}`;
                const prev = dirToneMap.get(key);
                if (!prev || (rank[tone] || 0) >= (rank[prev] || 0)) {
                    dirToneMap.set(key, tone);
                }
                activeNodes.add(u);
                activeNodes.add(v);
            };
            const splitHops = (attr) => (attr || '').split(',').map(s => s.trim()).filter(Boolean);

            for (const g of groupEls) {
                const router = g.getAttribute('data-router') || '';
                if (!router) continue;
                for (const u of splitHops(g.getAttribute('data-hops'))) addEdge(u, router, 'blue');
                for (const u of splitHops(g.getAttribute('data-added-hops'))) addEdge(u, router, 'green');
                for (const u of splitHops(g.getAttribute('data-deleted-hops'))) addEdge(u, router, 'red');
            }
            for (const og of originEls) {
                const r = og.getAttribute('data-router') || '';
                if (r) activeNodes.add(r);
            }
            return { dirToneMap, activeNodes };
        }

        function applyObjectSymbolicRibToLayout(layoutEl, objId, displayId = '') {
            if (!layoutEl) return;
            const topoSvg = layoutEl.querySelector('.topo-svg-inline');
            const badge = layoutEl.querySelector('.rib-active-obj-badge');
            const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
            const task = PANELS[taskIdx];
            if (!topoSvg || !task) return;

            // Reset all per-(router, prefix) rows back to Original Concrete RIB first
            topoSvg.classList.remove('has-active-obj-rib');
            topoSvg.querySelectorAll('.rib-row-concrete').forEach(g => {
                g.classList.remove('rib-sym-hidden', 'rib-obj-linked');
            });
            topoSvg.querySelectorAll('.rib-row-symbolic').forEach(g => {
                g.classList.remove('rib-sym-active', 'rib-obj-linked');
            });
            topoSvg.querySelectorAll('.rib-origin-row').forEach(g => {
                g.classList.remove('rib-obj-linked');
            });

            if (!objId) {
                layoutEl.removeAttribute('data-pinned-obj-id');
                layoutEl.removeAttribute('data-pinned-display-id');
                if (badge) {
                    badge.classList.remove('visible');
                    badge.textContent = '';
                }
                if (!layoutEl.getAttribute('data-active-prefix')) {
                    resetTopologyLinkHighlights(topoSvg);
                }
                syncFixedTopBarFromLayout(layoutEl);
                return;
            }

            layoutEl.setAttribute('data-active-prefix', '');
            topoSvg.classList.remove('has-active-prefix');

            const isControl = (layoutEl.getAttribute('data-show-subspecs') === '0');
            const meta = task.objects[objId];
            const symTargets = (meta && meta.symbolicRibTargets) || [];
            const linkedTargets = (meta && meta.linkedRibTargets) || [];
            const origTargets = (meta && meta.originalRibTargets && meta.originalRibTargets.length)
                ? meta.originalRibTargets
                : [...symTargets, ...linkedTargets];
            const hasAnyRibTargets = isControl ? (origTargets.length > 0) : ((symTargets.length + linkedTargets.length) > 0);
            const badgeId = displayId || objId;
            const hostRouter = (meta && meta.hostRouter) || '';
            layoutEl.setAttribute('data-pinned-obj-id', objId);
            layoutEl.setAttribute('data-pinned-display-id', badgeId);

            // Unrelated (free) objects: keep all Original RIB tables normal & undimmed, and highlight only policyLinks + hostRouter
            if (!hasAnyRibTargets) {
                if (badge) {
                    badge.classList.remove('visible');
                    badge.textContent = '';
                }
                const pDirs = new Map(((meta && meta.policyLinks) || []).map(k => [k, 'policy']));
                applyTopologyLinkHighlights(topoSvg, { dirToneMap: pDirs, hostRouter });
                syncFixedTopBarFromLayout(layoutEl);
                return;
            }

            if (badge) {
                badge.textContent = `${texts.relatedRibLabel} · ${shortObjDisplayName(badgeId)}`;
                badge.classList.add('visible');
            }

            topoSvg.classList.add('has-active-obj-rib');
            const linkedOrigins = [];
            const activeRibGroups = [];

            if (isControl) {
                const linkedKeySet = new Set(origTargets.map(t => `${t.router}|${t.prefix}`));
                topoSvg.querySelectorAll('.rib-origin-row').forEach(g => {
                    const key = `${g.getAttribute('data-router') || ''}|${g.getAttribute('data-prefix') || ''}`;
                    if (linkedKeySet.has(key)) {
                        g.classList.add('rib-obj-linked');
                        linkedOrigins.push(g);
                    }
                });
                topoSvg.querySelectorAll('.rib-row-concrete').forEach(g => {
                    const key = `${g.getAttribute('data-router') || ''}|${g.getAttribute('data-prefix') || ''}`;
                    if (linkedKeySet.has(key)) {
                        g.classList.add('rib-obj-linked');
                        activeRibGroups.push(g);
                    }
                });
            } else {
                const symKeySet = new Set(symTargets.map(t => `${t.router}|${t.prefix}`));
                const objKeySet = new Set();
                topoSvg.querySelectorAll('.rib-row-symbolic').forEach(g => {
                    if ((g.getAttribute('data-obj') || '') === objId) {
                        const k = `${g.getAttribute('data-router') || ''}|${g.getAttribute('data-prefix') || ''}`;
                        objKeySet.add(k);
                        symKeySet.add(k);
                    }
                });
                const linkedKeySet = new Set([
                    ...symKeySet,
                    ...linkedTargets.map(t => `${t.router}|${t.prefix}`)
                ]);

                topoSvg.querySelectorAll('.rib-origin-row').forEach(g => {
                    const key = `${g.getAttribute('data-router') || ''}|${g.getAttribute('data-prefix') || ''}`;
                    if (linkedKeySet.has(key)) {
                        g.classList.add('rib-obj-linked');
                        linkedOrigins.push(g);
                    }
                });

                topoSvg.querySelectorAll('.rib-row-concrete').forEach(g => {
                    const key = `${g.getAttribute('data-router') || ''}|${g.getAttribute('data-prefix') || ''}`;
                    if (symKeySet.has(key)) {
                        g.classList.add('rib-sym-hidden');
                    } else if (linkedKeySet.has(key)) {
                        g.classList.add('rib-obj-linked');
                        activeRibGroups.push(g);
                    }
                });

                topoSvg.querySelectorAll('.rib-row-symbolic').forEach(g => {
                    const key = `${g.getAttribute('data-router') || ''}|${g.getAttribute('data-prefix') || ''}`;
                    const gObj = g.getAttribute('data-obj') || '';
                    if (!symKeySet.has(key)) return;
                    const useThis = objKeySet.has(key) ? (gObj === objId) : (gObj === '');
                    if (useThis) {
                        g.classList.add('rib-sym-active', 'rib-obj-linked');
                        activeRibGroups.push(g);
                    }
                });
            }

            const explicitLinks = isControl
                ? ((meta && meta.origLinks) || [])
                : ((meta && meta.specLinks) || []);
            if (explicitLinks.length > 0) {
                const dirToneMap = new Map();
                const activeNodes = new Set();
                for (const item of explicitLinks) {
                    if (!item || !item.dir) continue;
                    dirToneMap.set(item.dir, item.tone || 'blue');
                    const [u, v] = item.dir.split(':');
                    if (u) activeNodes.add(u);
                    if (v) activeNodes.add(v);
                }
                for (const og of linkedOrigins) {
                    const r = og.getAttribute('data-router') || '';
                    if (r) activeNodes.add(r);
                }
                applyTopologyLinkHighlights(topoSvg, { dirToneMap, activeNodes, hostRouter });
            } else {
                const { dirToneMap, activeNodes } = collectRibGroupEdges(activeRibGroups, linkedOrigins);
                if (dirToneMap.size > 0) {
                    applyTopologyLinkHighlights(topoSvg, { dirToneMap, activeNodes, hostRouter });
                } else {
                    const pDirs = new Map(((meta && meta.policyLinks) || []).map(k => [k, 'policy']));
                    applyTopologyLinkHighlights(topoSvg, { dirToneMap: pDirs, activeNodes, hostRouter });
                }
            }
            syncFixedTopBarFromLayout(layoutEl);
        }

        function clearPinnedSubspecInLayout(layoutEl) {
            if (pinnedSubspecField && (!layoutEl || !pinnedSubspecField.isConnected || pinnedSubspecField.closest('.question-layout') === layoutEl)) {
                pinnedSubspecField = null;
                pinnedTooltipManualPos = null;
                if (globalTooltip) {
                    globalTooltip.classList.remove('tooltip-pinned-draggable', 'tooltip-manually-moved', 'tooltip-dragging');
                }
            }
            const root = layoutEl || document;
            root.querySelectorAll('.config-field-pinned, .config-field-pinned-group').forEach(el => el.classList.remove('config-field-pinned', 'config-field-pinned-group'));
            root.querySelectorAll('.pinned-group-svg').forEach(svg => { svg.innerHTML = ''; });
            if (layoutEl) {
                applyObjectSymbolicRibToLayout(layoutEl, '');
            } else {
                document.querySelectorAll('.question-layout').forEach(l => applyObjectSymbolicRibToLayout(l, ''));
            }
            hideTooltip(true);
        }

        function syncConfigFieldHighlights(layoutEl) {
            if (!layoutEl) return;
            const definitions = layoutEl.querySelectorAll('.panel-config .config-field[data-anchor-role="def"]');
            for (const run of groupContiguousDefFields(definitions)) {
                const grouped = run.length > 1;
                for (const field of run) {
                    field.classList.toggle('list-run', grouped);
                    field.classList.toggle('list-run-start', grouped && field === run[0]);
                    field.style.removeProperty('--list-extra-rows');
                }
                if (grouped) run[0].style.setProperty('--list-extra-rows', run.length - 1);
            }
            if (layoutEl.getAttribute('data-show-subspecs') === '0') return;
            const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
            const task = PANELS[taskIdx];
            if (!task) return;
            const jointList = Object.values((task && task.jointRepairs) || {}).flat();
            const objToJoint = {};
            for (const jg of jointList) {
                for (const oid of (jg.objects || [])) {
                    objToJoint[oid] = jg;
                }
            }
            layoutEl.querySelectorAll('.panel-config .config-field').forEach(el => {
                if (el.getAttribute('data-new-transparent') === '1') return;
                const oid = el.getAttribute('data-obj-id');
                const meta = task.objects[oid];
                el.classList.remove('repair-subspec', 'empty-subspec', 'light-pec-subspec', 'joint-subspec', 'island-blue', 'island-purple', 'island-brown', 'island-gray');
                el.removeAttribute('data-joint-id');

                if (!meta) {
                    el.classList.add('island-gray', 'empty-subspec');
                    return;
                }

                const baseColorCls = pecColorToClass(meta.islandColor);
                const lightColorCls = pecColorToClass(meta.lightPecColor || 'blue');
                if (objToJoint[oid]) {
                    el.classList.add(baseColorCls, 'joint-subspec');
                    el.setAttribute('data-joint-id', objToJoint[oid].id);
                } else if (meta.canRepair) {
                    el.classList.add(baseColorCls, 'repair-subspec');
                } else if (meta.hasLightPec) {
                    el.classList.add(lightColorCls, 'light-pec-subspec');
                } else if (meta.hasPreserve) {
                    el.classList.add('island-gray');
                } else {
                    el.classList.add('island-gray', 'empty-subspec');
                }
            });
        }

        // Highlight a single prefix's Original RIB rows & route propagation in Topology only (never touches config subspecs)
        function applyRibPrefixSelection(layoutEl, prefixStr) {
            if (!layoutEl) return;
            const activePfx = prefixStr || '';
            if (activePfx && layoutEl.getAttribute('data-pinned-obj-id')) {
                clearPinnedSubspecInLayout(layoutEl);
            }
            layoutEl.setAttribute('data-active-prefix', activePfx);

            const topoSvg = layoutEl.querySelector('.topo-svg-inline');
            if (topoSvg) {
                topoSvg.classList.toggle('has-active-prefix', Boolean(activePfx));
                const matchedConcrete = [];
                const matchedOrigins = [];
                topoSvg.querySelectorAll('.svg-pfx-row').forEach(g => {
                    const rowPfx = g.getAttribute('data-prefix') || '';
                    g.classList.remove('rib-obj-linked');
                    if (activePfx && rowPfx === activePfx) {
                        g.classList.add('rib-obj-linked');
                        if (g.classList.contains('rib-row-concrete')) matchedConcrete.push(g);
                        else if (g.classList.contains('rib-origin-row')) matchedOrigins.push(g);
                    }
                });
                if (activePfx) {
                    const { dirToneMap, activeNodes } = collectRibGroupEdges(matchedConcrete, matchedOrigins);
                    applyTopologyLinkHighlights(topoSvg, { dirToneMap, activeNodes });
                } else if (!layoutEl.getAttribute('data-pinned-obj-id')) {
                    resetTopologyLinkHighlights(topoSvg);
                }
                syncFixedTopBarFromLayout(layoutEl);
            }
        }

        function drawJointConnectors(layoutEl) {
            if (!layoutEl) return;
            const stage = layoutEl.querySelector('.config-routers-stage');
            const svg = stage ? stage.querySelector('.joint-connector-svg') : null;
            if (!stage || !svg) return;
            svg.innerHTML = '';

            const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
            const task = PANELS[taskIdx];
            const allJoints = Object.values((task && task.jointRepairs) || {}).flat();
            if (!allJoints.length) return;

            const stageRect = stage.getBoundingClientRect();
            if (stageRect.width <= 0) return;

            const ns = 'http://www.w3.org/2000/svg';
            allJoints.forEach((jg, gIdx) => {
                const anchors = [];
                for (const oid of (jg.objects || [])) {
                    const el = stage.querySelector(`.config-field[data-obj-id="${CSS.escape(oid)}"]`);
                    if (el && el.offsetParent !== null) {
                        const r = el.getBoundingClientRect();
                        const line = el.closest('.config-line').getBoundingClientRect();
                        const extra = Number(el.style.getPropertyValue('--list-extra-rows')) * line.height;
                        anchors.push({
                            top: line.top - stageRect.top,
                            bottom: line.bottom - stageRect.top + extra,
                            x: r.left - stageRect.left - 3,
                            y: r.top - stageRect.top + (r.height + extra) / 2
                        });
                    }
                }
                anchors.sort((a, b) => a.y - b.y);
                for (let i = 0; i + 1 < anchors.length; i++) {
                    const a = anchors[i], b = anchors[i + 1];
                    const span = Math.max(24, Math.min(46, Math.abs(b.y - a.y) * 0.32)) + gIdx * 8;
                    const cx = Math.max(4, Math.min(a.x, b.x) - span);
                    const path = document.createElementNS(ns, 'path');
                    // Long links run between lines and through the margin, clear of the configuration text.
                    const gutter = 10 + gIdx * 5;
                    const route = b.top - a.bottom > 30
                        ? `M ${a.x} ${a.y} Q ${a.x} ${a.bottom} ${a.x-9} ${a.bottom} H ${gutter+6} Q ${gutter} ${a.bottom} ${gutter} ${a.bottom+6} V ${b.top-6} Q ${gutter} ${b.top} ${gutter+6} ${b.top} H ${b.x-9} Q ${b.x} ${b.top} ${b.x} ${b.y}`
                        : `M ${a.x} ${a.y} C ${cx} ${a.y}, ${cx} ${b.y}, ${b.x} ${b.y}`;
                    path.setAttribute('d', route);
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
            const task = PANELS[taskIdx];
            if (!task) return null;

            const oid = field.getAttribute('data-obj-id');
            const scope = field.getAttribute('data-scope') || 'config';
            const langKey = (currentLanguage === 'zh') ? 'zh' : 'en';

            if (scope === 'config') {
                const jointId = field.getAttribute('data-joint-id');
                if (jointId && task.jointRepairs) {
                    const allJoints = Object.values(task.jointRepairs).flat();
                    const jg = allJoints.find(g => g.id === jointId);
                    if (jg) return { transHtml: jg[langKey], formula: jg.formula };
                }
            }

            const meta = task.objects[oid];
            if (!meta) return null;
            return { transHtml: meta.full[langKey], formula: meta.full.formula };
        }

        let legendResizeObserver = null;

        function syncConfigLegends(root = document) {
            root.querySelectorAll('.config-legend .legend-items').forEach(listEl => {
                if (listEl.offsetParent === null) return;
                const items = listEl.querySelectorAll('.legend-item');
                const nonRepairSpan = listEl.querySelector('.legend-nonrepair-text');
                if (items.length < 2 || !nonRepairSpan) return;
                const fullText = nonRepairSpan.getAttribute('data-full') || '';
                const shortText = nonRepairSpan.getAttribute('data-short') || fullText;
                if (nonRepairSpan.textContent !== fullText) {
                    nonRepairSpan.textContent = fullText;
                }
                const firstTop = items[0].offsetTop;
                const lastTop = items[items.length - 1].offsetTop;
                if (lastTop > firstTop + 4) {
                    nonRepairSpan.textContent = shortText;
                    nonRepairSpan.setAttribute('title', fullText);
                } else {
                    nonRepairSpan.removeAttribute('title');
                }
            });
        }

        function observeConfigLegends(root = document) {
            if (typeof ResizeObserver === 'undefined') return;
            if (!legendResizeObserver) {
                legendResizeObserver = new ResizeObserver(() => syncConfigLegends());
            }
            root.querySelectorAll('.config-legend').forEach(el => legendResizeObserver.observe(el));
        }

        function showQuestion(index) {
            clearPinnedSubspecInLayout(null);
            if (index >= TASKS.length) {
                showCompletionScreen();
                return;
            }
            currentQuestionIndex = index;
            renderQuestionPanel(index, questionHasSubspecs(index));
        }

        function renderQuestionPanel(index, showSubspecs) {
            const isSample = sampleIndex >= 0;
            document.getElementById('progressLabel').textContent = isSample ? texts.sampleProgress : texts.progress;
            document.getElementById('currentQuestion').textContent = String((isSample ? sampleIndex : index) + 1);
            document.getElementById('totalQuestionsNum').textContent = String(isSample ? SAMPLES.length : TASKS.length);
            questionStartTime = Date.now();
            document.getElementById('questionTimer').textContent = '00:00';
            document.getElementById('testContent').innerHTML = buildFourPanelHTML(index, showSubspecs, false);

            const task = PANELS[index];
            const layoutEl = document.querySelector('#testContent .question-layout');
            if (sampleIndex >= 0) {
                layoutEl.addEventListener('change', event => {
                    if (event.target.matches('input[name="options"]')) setSampleResult(layoutEl, '');
                });
            }
            buildFixedTopology(task, layoutEl);
            applyRibPrefixSelection(layoutEl, '');
            syncConfigFieldHighlights(layoutEl);
            observeConfigLegends(layoutEl || document);
            requestAnimationFrame(() => {
                syncConfigLegends(layoutEl || document);
                drawJointConnectors(layoutEl);
            });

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
            const content = document.getElementById(blockId);
            if (!content) return;
            const exp = !content.classList.contains('expanded');
            setRouterBlockExpanded(blockId, exp);
            if (!exp && pinnedSubspecField && content.contains(pinnedSubspecField)) {
                hideTooltip(true);
            } else {
                hideTooltip();
            }
            const layoutEl = content.closest('.question-layout');
            if (layoutEl) requestAnimationFrame(() => {
                drawJointConnectors(layoutEl);
                refreshPinnedDefGroupBoxes(layoutEl);
            });
        }

        function clearOptionDiffPreview(layoutEl) {
            if (pinnedSubspecField && pinnedSubspecField.closest('.config-line-added-display')) {
                clearPinnedSubspecInLayout(layoutEl);
            }
            const root = layoutEl || document;
            root.querySelectorAll('.option-item.option-preview-active').forEach(el => el.classList.remove('option-preview-active'));
            root.querySelectorAll('.config-reference[data-active]').forEach(el => el.removeAttribute('data-active'));
            root.querySelectorAll('.config-line-added-display').forEach(el => el.remove());
            root.querySelectorAll('.config-preview-line').forEach(line => {
                line.classList.remove('config-preview-line', 'config-line-highlighted', 'config-line-highlighted-removed', 'config-line-highlighted-added');
            });
            if (layoutEl) syncConfigFieldHighlights(layoutEl);
        }

        function routeMapToPolicyLink(rmName) {
            if (!rmName) return '';
            const mIn = rmName.match(/^(R\d+)_IN_FROM_([A-Z0-9]+)$/i);
            if (mIn) return `${mIn[2].toUpperCase()}:${mIn[1].toUpperCase()}`;
            const mOut = rmName.match(/^(R\d+)_OUT_TO_([A-Z0-9]+)$/i);
            if (mOut) return `${mOut[1].toUpperCase()}:${mOut[2].toUpperCase()}`;
            return '';
        }

        function parseConfigLineObjectToken(plainBody, rLower) {
            if (!plainBody || !rLower) return null;
            let m = plainBody.match(/^(\s*route-map\s+)(\S+)/);
            if (m) return { role: 'def', kind: 'route_map', name: m[2], defId: `${rLower}:route_map:${m[2]}`, prefixRe: /^(\s*route-map\s+)(\S+)/ };
            m = plainBody.match(/^(\s*ip\s+prefix-list\s+)(\S+)/);
            if (m) return { role: 'def', kind: 'prefix_list', name: m[2], defId: `${rLower}:prefix_list:${m[2]}`, prefixRe: /^(\s*ip\s+prefix-list\s+)(\S+)/ };
            m = plainBody.match(/^(\s*ip\s+community-list\s+(?:(?:expanded|standard)\s+)?)(\S+)/);
            if (m) return { role: 'def', kind: 'community_list', name: m[2], defId: `${rLower}:community_list:${m[2]}`, prefixRe: /^(\s*ip\s+community-list\s+(?:(?:expanded|standard)\s+)?)(\S+)/ };
            m = plainBody.match(/^(\s*match\s+ip\s+address\s+prefix-list\s+)(\S+)/);
            if (m) return { role: 'ref', kind: 'prefix_list', name: m[2], defId: `${rLower}:prefix_list:${m[2]}`, prefixRe: /^(\s*match\s+ip\s+address\s+prefix-list\s+)(\S+)/ };
            m = plainBody.match(/^(\s*match\s+community\s+)(\S+)/);
            if (m) return { role: 'ref', kind: 'community_list', name: m[2], defId: `${rLower}:community_list:${m[2]}`, prefixRe: /^(\s*match\s+community\s+)(\S+)/ };
            return null;
        }

        function showOptionDiffPreview(optItem, scroll = false) {
            const layoutEl = optItem.closest('.question-layout');
            hideTooltip(true);
            clearOptionDiffPreview(layoutEl);
            const diffBox = optItem.querySelector('.option-diff-content');
            if (!diffBox || !layoutEl) return;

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

            const taskIdx = parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10);
            const task = PANELS[taskIdx];
            const showSubspecs = (layoutEl.getAttribute('data-show-subspecs') !== '0');
            const cat = categorizeTerms(task ? task.highlights : []);

            // Expand all routers referenced by this option (and collapse unreferenced routers)
            const touchedRouters = [...new Set(hunks.map(h => h.router))];
            layoutEl.querySelectorAll('.panel-config .config-collapsible').forEach(sec => {
                const rName = sec.getAttribute('data-router') || '';
                const content = sec.querySelector('.config-content');
                const shouldExpand = touchedRouters.includes(rName);
                if (content) setRouterBlockExpanded(content.id, shouldExpand);
            });

            const origMapsByRouter = new Map();
            for (const rName of touchedRouters) {
                const sec = layoutEl.querySelector(`.panel-config .config-collapsible[data-router="${rName}"]`);
                if (!sec) continue;
                const m = new Map();
                sec.querySelectorAll('.config-line:not(.config-line-added-display)').forEach(lineEl => {
                    const lno = parseInt(lineEl.getAttribute('data-line') || '0', 10);
                    if (lno > 0) m.set(lno, lineEl);
                });
                origMapsByRouter.set(rName, m);
            }

            const getOrigLinePlain = (origEl) => {
                if (!origEl) return '';
                const clone = origEl.cloneNode(true);
                const ns = clone.querySelector('.config-line-number');
                if (ns) ns.remove();
                return (clone.textContent || '').replace(/^\s/, '');
            };

            const findInitialRouteMap = (origMap, startLine, rLower) => {
                let rm = '';
                for (let lno = 1; lno <= startLine; lno++) {
                    const el = origMap.get(lno);
                    if (!el) continue;
                    const plain = getOrigLinePlain(el);
                    const tok = parseConfigLineObjectToken(plain, rLower);
                    if (tok && tok.role === 'def') {
                        rm = (tok.kind === 'route_map') ? tok.name : '';
                    } else if (/^\s*!!!/.test(plain)) {
                        rm = '';
                    }
                }
                return rm;
            };

            // Pass 1: Analyze all hunks to detect existing objects, new objects, and call-site replacement inheritance
            const addedLineMeta = new Map();
            const defInheritedSources = new Map();
            const defUnreplacedRefCount = new Map();
            const newDefAllRefRms = new Map();

            for (const hunk of hunks) {
                const rLower = hunk.router.toLowerCase();
                const origMap = origMapsByRouter.get(hunk.router) || new Map();
                let curOrig = hunk.startLine;
                let curRm = findInitialRouteMap(origMap, hunk.startLine, rLower);
                let pendingRemovedRefs = { prefix_list: [], community_list: [] };

                for (const dl of hunk.lines) {
                    const rawTxt = dl.textContent || '';
                    if (!rawTxt.trim()) continue;
                    const isAdded = dl.classList.contains('diff-added');
                    const isRemoved = dl.classList.contains('diff-removed');
                    const bodyPlain = isAdded
                        ? rawTxt.replace(/^\s*\+ ?/, '')
                        : (isRemoved ? rawTxt.replace(/^\s*- ?/, '') : rawTxt.replace(/^ {0,2}/, ''));

                    let origEl = null;
                    if (!isAdded) {
                        const dlTrim = bodyPlain.trim();
                        while (curOrig < hunk.endLine) {
                            const cand = origMap.get(curOrig);
                            if (!cand) break;
                            const candTrim = getOrigLinePlain(cand).trim();
                            if (candTrim === '!' && dlTrim !== '!') {
                                pendingRemovedRefs = { prefix_list: [], community_list: [] };
                                curOrig++;
                            } else {
                                break;
                            }
                        }
                        origEl = origMap.get(curOrig) || null;
                        curOrig++;
                    }

                    const tok = parseConfigLineObjectToken(bodyPlain, rLower);
                    if (tok && tok.role === 'def') {
                        curRm = (tok.kind === 'route_map') ? tok.name : '';
                        pendingRemovedRefs = { prefix_list: [], community_list: [] };
                    } else if (bodyPlain.trim() === '!' || /^\s*!!!/.test(bodyPlain)) {
                        if (/^\s*!!!/.test(bodyPlain)) curRm = '';
                        pendingRemovedRefs = { prefix_list: [], community_list: [] };
                    }

                    if (isRemoved && tok && tok.role === 'ref') {
                        const origRefField = origEl ? origEl.querySelector('.config-field[data-anchor-role="ref"]') : null;
                        const replacedObjId = (origRefField && origRefField.getAttribute('data-obj-id'))
                            || ((curRm && task && task.objects && task.objects[`${tok.defId}@${curRm}`]) ? `${tok.defId}@${curRm}` : tok.defId);
                        if (pendingRemovedRefs[tok.kind]) {
                            pendingRemovedRefs[tok.kind].push({ defId: tok.defId, objId: replacedObjId, rmName: curRm });
                        }
                    } else if (isAdded && tok) {
                        const metaEntry = { ...tok, router: hunk.router, rLower, rmName: curRm, inheritedObjId: '' };
                        addedLineMeta.set(dl, metaEntry);
                        if (tok.role === 'ref') {
                            if (curRm) {
                                if (!newDefAllRefRms.has(tok.defId)) newDefAllRefRms.set(tok.defId, new Set());
                                newDefAllRefRms.get(tok.defId).add(curRm);
                            }
                            const queue = pendingRemovedRefs[tok.kind];
                            if (queue && queue.length > 0) {
                                const replaced = queue.shift();
                                metaEntry.inheritedObjId = replaced.objId;
                                if (!defInheritedSources.has(tok.defId)) defInheritedSources.set(tok.defId, new Set());
                                defInheritedSources.get(tok.defId).add(replaced.objId);
                            } else {
                                defUnreplacedRefCount.set(tok.defId, (defUnreplacedRefCount.get(tok.defId) || 0) + 1);
                            }
                        }
                    }
                }
            }

            const newDefInheritedObjId = new Map();
            for (const [defId, srcSet] of defInheritedSources.entries()) {
                const isNewDef = !(task && task.objects && task.objects[defId]);
                if (isNewDef && srcSet.size === 1 && (defUnreplacedRefCount.get(defId) || 0) === 0) {
                    const [soleSrc] = Array.from(srcSet);
                    newDefInheritedObjId.set(defId, soleSrc);
                }
            }

            let firstHighlightedEl = null;
            const markPreviewLine = (el) => {
                el.classList.add('config-preview-line');
                if (!firstHighlightedEl) firstHighlightedEl = el;
            };

            // Pass 2: Inject added lines with interactive .config-field tokens & highlight context/removed lines
            for (const hunk of hunks) {
                const section = layoutEl.querySelector(`.panel-config .config-collapsible[data-router="${hunk.router}"]`);
                if (!section) continue;

                const origMap = origMapsByRouter.get(hunk.router) || new Map();

                const formatAddedGutter = (lineNo) => {
                    let leadSpaces = '';
                    const refOrig = origMap.get(lineNo);
                    if (refOrig) {
                        const ns = refOrig.querySelector('.config-line-number');
                        if (ns && ns.previousSibling && ns.previousSibling.nodeType === Node.TEXT_NODE) {
                            leadSpaces = ns.previousSibling.nodeValue || '';
                        }
                    } else {
                        const numStr = String(lineNo);
                        leadSpaces = ' '.repeat(Math.max(0, 2 - numStr.length));
                    }
                    return `${leadSpaces}<span class="config-line-number">${lineNo}</span> `;
                };

                const createAddedDisplayEl = (diffLineEl, displayLineNo) => {
                    const info = addedLineMeta.get(diffLineEl);
                    let bodyHtml = diffLineEl.innerHTML.replace(/^\s*\+ ?/, '');
                    if (info) {
                        const objs = (task && task.objects) || {};
                        let resolvedObjId = '';
                        let displayId = '';
                        let isNewTransparent = false;

                        if (info.inheritedObjId) {
                            resolvedObjId = info.inheritedObjId;
                            displayId = info.rmName ? `${info.defId}@${info.rmName}` : info.defId;
                        } else if (info.role === 'def' && newDefInheritedObjId.has(info.defId)) {
                            resolvedObjId = newDefInheritedObjId.get(info.defId);
                            displayId = info.defId;
                        } else if (info.role === 'def' && objs[info.defId]) {
                            resolvedObjId = info.defId;
                            displayId = info.defId;
                        } else if (info.role === 'ref') {
                            const refKey = (info.rmName && objs[`${info.defId}@${info.rmName}`])
                                ? `${info.defId}@${info.rmName}`
                                : (objs[info.defId] ? info.defId : '');
                            if (refKey) {
                                resolvedObjId = refKey;
                                displayId = info.rmName ? `${info.defId}@${info.rmName}` : info.defId;
                            } else {
                                resolvedObjId = info.rmName ? `${info.defId}@${info.rmName}` : info.defId;
                                displayId = resolvedObjId;
                                isNewTransparent = true;
                            }
                        } else {
                            resolvedObjId = info.defId;
                            displayId = info.defId;
                            isNewTransparent = true;
                        }

                        const rawAfterPlus = (diffLineEl.textContent || '').replace(/^\s*\+ ?/, '');
                        const m = rawAfterPlus.match(info.prefixRe);
                        if (m) {
                            const lead = m[1];
                            const tokName = m[2];
                            const rest = rawAfterPlus.slice(m[0].length);
                            const kCls = kindClassForObjId(info.defId);
                            const cls = isNewTransparent
                                ? ['config-field', kCls, 'new-transparent-obj']
                                : (!showSubspecs ? ['config-field', kCls, 'control-obj'] : ['config-field', kCls]);
                            let extraAttrs = '';
                            if (isNewTransparent) {
                                const rmList = info.role === 'ref'
                                    ? (info.rmName ? [info.rmName] : [])
                                    : Array.from(newDefAllRefRms.get(info.defId) || []);
                                const pLinks = [...new Set(rmList.map(routeMapToPolicyLink).filter(Boolean))];
                                extraAttrs = ` data-new-transparent="1" data-host-router="${escapeHtml(info.router)}" data-policy-links="${escapeHtml(pLinks.join(','))}"`;
                            }
                            const spanHtml = `<span class="${cls.filter(Boolean).join(' ')}" data-obj-id="${escapeHtml(resolvedObjId)}" data-def-id="${escapeHtml(info.defId)}" data-display-id="${escapeHtml(displayId)}" data-anchor-role="${info.role}" data-scope="config"${extraAttrs}>${escapeHtml(tokName)}</span>`;
                            bodyHtml = highlightSyntaxOutsideSpans(escapeHtml(lead) + spanHtml + escapeHtml(rest), cat);
                        }
                    }
                    const el = document.createElement('span');
                    el.className = 'config-line config-line-added-display';
                    el.setAttribute('data-line', String(displayLineNo));
                    el.innerHTML = formatAddedGutter(displayLineNo) + bodyHtml;
                    return el;
                };

                let curOrig = hunk.startLine;
                const isPureInsertAfter = !hunk.lines.some(
                    dl => Boolean((dl.textContent || '').trim()) && !dl.classList.contains('diff-added')
                );
                let lastAnchorEl = isPureInsertAfter ? (origMap.get(hunk.endLine) || null) : null;

                for (const dl of hunk.lines) {
                    const txt = (dl.textContent || '').trim();
                    if (!txt) continue;

                    if (dl.classList.contains('diff-added')) {
                        const dispNo = isPureInsertAfter
                            ? hunk.endLine
                            : (lastAnchorEl
                                ? Math.min(hunk.endLine, Math.max(hunk.startLine, curOrig - 1))
                                : hunk.startLine);
                        const addedEl = createAddedDisplayEl(dl, dispNo);
                        if (lastAnchorEl && lastAnchorEl.parentNode) {
                            lastAnchorEl.parentNode.insertBefore(addedEl, lastAnchorEl.nextSibling);
                            lastAnchorEl = addedEl;
                            markPreviewLine(addedEl);
                        } else {
                            const firstOrig = origMap.get(hunk.startLine);
                            if (firstOrig && firstOrig.parentNode) {
                                firstOrig.parentNode.insertBefore(addedEl, firstOrig);
                                markPreviewLine(addedEl);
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
                                cand.classList.add('config-line-highlighted');
                                markPreviewLine(cand);
                                lastAnchorEl = cand;
                                curOrig++;
                            } else {
                                break;
                            }
                        }

                        const origEl = origMap.get(curOrig);
                        if (origEl) {
                            if (dl.classList.contains('diff-removed')) {
                                origEl.classList.add('config-line-highlighted-removed');
                            } else {
                                origEl.classList.add('config-line-highlighted');
                            }
                            markPreviewLine(origEl);
                            lastAnchorEl = origEl;
                        }
                        curOrig++;
                    }
                }
            }

            syncConfigFieldHighlights(layoutEl);
            requestAnimationFrame(() => drawJointConnectors(layoutEl));
            if (scroll && firstHighlightedEl) {
                const r = firstHighlightedEl.getBoundingClientRect();
                if (r.top < 70 || r.bottom > window.innerHeight - 40) {
                    firstHighlightedEl.scrollIntoView({ block: 'center' });
                }
            }
        }

        function toggleOptionDiffPreview(item) {
            const layout = item.closest('.question-layout');
            const unpin = item.classList.contains('option-preview-active');
            clearPinnedSubspecInLayout(layout);
            if (unpin) {
                clearOptionDiffPreview(layout);
                requestAnimationFrame(() => drawJointConnectors(layout));
            } else {
                showOptionDiffPreview(item, true);
            }
        }

        document.addEventListener('mouseover', e => {
            if (isDraggingPinnedTooltip) return;
            const field = e.target.closest('.config-field');
            if (field && field !== currentHoveredField) renderTooltipForField(field, false);
        });

        document.addEventListener('mouseout', e => {
            if (isDraggingPinnedTooltip) return;
            const field = e.target.closest('.config-field');
            if (field && !field.contains(e.relatedTarget)) hideTooltip();
        });

        // Clicking an option pins the preview. Only its checkbox changes the answer.
        document.addEventListener('click', (e) => {
            if (isDraggingPinnedTooltip) return;
            if (e.target.closest('input[type="checkbox"]')) {
                return;
            }

            const subspecField = e.target.closest('.config-field');
            if (subspecField) {
                e.preventDefault();
                e.stopPropagation();
                const layoutEl = subspecField.closest('.question-layout');
                if (!layoutEl) return;
                const isNewTransparent = (subspecField.getAttribute('data-new-transparent') === '1');
                const oid = subspecField.getAttribute('data-obj-id') || '';
                const dispId = subspecField.getAttribute('data-display-id') || oid;
                const curPinnedDispId = layoutEl.getAttribute('data-pinned-display-id') || layoutEl.getAttribute('data-pinned-obj-id') || '';
                const wasSamePinned = (pinnedSubspecField === subspecField)
                    || (curPinnedDispId === dispId && (!pinnedSubspecField || pinnedSubspecField.getAttribute('data-scope') === subspecField.getAttribute('data-scope')));
                if (wasSamePinned) {
                    clearPinnedSubspecInLayout(layoutEl);
                    return;
                }
                // Clear any active RIB prefix highlight & previous pin so the object's RIB displays cleanly
                if (layoutEl.getAttribute('data-active-prefix')) {
                    applyRibPrefixSelection(layoutEl, '');
                }
                clearPinnedSubspecInLayout(layoutEl);
                pinnedSubspecField = subspecField;
                applyPinnedFieldHighlight(subspecField);
                if (isNewTransparent) {
                    layoutEl.setAttribute('data-pinned-obj-id', dispId);
                    layoutEl.setAttribute('data-pinned-display-id', dispId);
                    const topoSvg = layoutEl.querySelector('.topo-svg-inline');
                    if (topoSvg) {
                        const pLinks = (subspecField.getAttribute('data-policy-links') || '').split(',').map(s => s.trim()).filter(Boolean);
                        const hRouter = subspecField.getAttribute('data-host-router') || '';
                        const pDirs = new Map(pLinks.map(k => [k, 'policy']));
                        applyTopologyLinkHighlights(topoSvg, { dirToneMap: pDirs, hostRouter: hRouter });
                    }
                    renderTooltipForField(subspecField, false);
                } else {
                    applyObjectSymbolicRibToLayout(layoutEl, oid, dispId);
                    renderTooltipForField(subspecField, false);
                }
                return;
            }

            const svgRow = e.target.closest('.svg-pfx-row');
            if (svgRow) {
                const layoutEl = svgRow.closest('.question-layout') || document.querySelector('#testContent .question-layout');
                if (!layoutEl) return;
                const rowPfx = svgRow.getAttribute('data-prefix') || '';
                if (!rowPfx) return;
                const current = layoutEl.getAttribute('data-active-prefix') || '';
                applyRibPrefixSelection(layoutEl, rowPfx === current ? '' : rowPfx);
                return;
            }

            const optItem = e.target.closest('.option-item');
            if (optItem) {
                e.preventDefault();
                e.stopPropagation();
                hideTooltip(true);
                toggleOptionDiffPreview(optItem);
                return;
            }

            // Clicking blank background outside interactive controls restores Original Concrete RIB
            if (!e.target.closest('button, input, textarea, a, .rib-active-obj-badge, .svg-pfx-row, .tooltip')) {
                const layoutEl = e.target.closest('.question-layout');
                if (layoutEl && layoutEl.getAttribute('data-pinned-obj-id')) {
                    clearPinnedSubspecInLayout(layoutEl);
                }
                if (layoutEl && layoutEl.getAttribute('data-active-prefix')) {
                    applyRibPrefixSelection(layoutEl, '');
                }
            }
        });

        function applyManualTooltipPos(tp, pos) {
            if (!tp || !pos) return;
            const MARGIN = 8;
            const vw = window.innerWidth;
            const vh = window.innerHeight;
            const tpW = tp.offsetWidth || 0;
            const tpH = tp.offsetHeight || 0;
            const left = Math.max(MARGIN, Math.min(pos.left, Math.max(MARGIN, vw - tpW - MARGIN)));
            const top = Math.max(MARGIN, Math.min(pos.top, Math.max(MARGIN, vh - tpH - MARGIN)));
            tp.style.left = `${Math.round(left)}px`;
            tp.style.top = `${Math.round(top)}px`;
            tp.classList.add('tooltip-manually-moved');
        }

        // Hover Tooltip Delegation (highlights same-object clauses + joint partner objects & dashed arc)
        function ensureTooltip() {
            if (!globalTooltip) {
                globalTooltip = document.createElement('div');
                globalTooltip.className = 'tooltip';
                globalTooltip.addEventListener('mousedown', (e) => {
                    if (e.button !== 0) return;
                    if (!globalTooltip.classList.contains('tooltip-pinned-draggable')) return;
                    e.preventDefault();
                    e.stopPropagation();
                    const rect = globalTooltip.getBoundingClientRect();
                    const startX = e.clientX;
                    const startY = e.clientY;
                    const origLeft = rect.left;
                    const origTop = rect.top;
                    let moved = false;
                    isDraggingPinnedTooltip = true;
                    globalTooltip.classList.add('tooltip-dragging');

                    const onMove = (ev) => {
                        const dx = ev.clientX - startX;
                        const dy = ev.clientY - startY;
                        if (!moved && Math.abs(dx) < 2 && Math.abs(dy) < 2) return;
                        moved = true;
                        const nextPos = { left: origLeft + dx, top: origTop + dy };
                        applyManualTooltipPos(globalTooltip, nextPos);
                        const updatedRect = globalTooltip.getBoundingClientRect();
                        pinnedTooltipManualPos = { left: updatedRect.left, top: updatedRect.top };
                    };

                    const onUp = () => {
                        window.removeEventListener('mousemove', onMove);
                        window.removeEventListener('mouseup', onUp);
                        window.removeEventListener('blur', onUp);
                        globalTooltip.classList.remove('tooltip-dragging');
                        setTimeout(() => { isDraggingPinnedTooltip = false; }, 0);
                    };

                    window.addEventListener('mousemove', onMove);
                    window.addEventListener('mouseup', onUp);
                    window.addEventListener('blur', onUp);
                });
                document.body.appendChild(globalTooltip);
            }
            return globalTooltip;
        }

        function clearRefHoverArtifacts() {
            document.querySelectorAll('.config-field-def-target').forEach(el => el.classList.remove('config-field-def-target'));
            document.querySelectorAll('.config-field-ref-peer').forEach(el => el.classList.remove('config-field-ref-peer'));
            document.querySelectorAll('.config-line-obj-hover').forEach(el => el.classList.remove('config-line-obj-hover', 'island-purple-hover', 'island-brown-hover', 'island-gray-hover'));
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

        function groupContiguousDefFields(defFields) {
            const runs = [];
            for (const df of (defFields || [])) {
                const lineEl = df.closest('.config-line');
                if (!runs.length) {
                    runs.push([df]);
                    continue;
                }
                const prevRun = runs[runs.length - 1];
                const prevDf = prevRun[prevRun.length - 1];
                const prevLine = prevDf.closest('.config-line');
                if (prevLine && lineEl && prevLine.nextElementSibling === lineEl &&
                    prevDf.dataset.defId === df.dataset.defId) {
                    prevRun.push(df);
                } else {
                    runs.push([df]);
                }
            }
            return runs;
        }

        function appendDefGroupBoxRect(svg, stageR, groupFields, isPinned = false) {
            if (!svg || !stageR || !groupFields || groupFields.length < 2) return;
            const ns = 'http://www.w3.org/2000/svg';
            let minLeft = Infinity, maxRight = -Infinity, minTop = Infinity, maxBottom = -Infinity;
            for (const df of groupFields) {
                const r = df.getBoundingClientRect();
                minLeft = Math.min(minLeft, r.left - stageR.left);
                maxRight = Math.max(maxRight, r.right - stageR.left);
                minTop = Math.min(minTop, r.top - stageR.top);
                maxBottom = Math.max(maxBottom, r.bottom - stageR.top);
            }
            const padX = isPinned ? 2 : 3;
            const padY = isPinned ? 2 : 2.5;
            const radius = isPinned ? '4.5' : '4';
            const box = document.createElementNS(ns, 'rect');
            box.setAttribute('x', (minLeft - padX).toFixed(1));
            box.setAttribute('y', (minTop - padY).toFixed(1));
            box.setAttribute('width', Math.max(4, (maxRight - minLeft) + padX * 2).toFixed(1));
            box.setAttribute('height', Math.max(4, (maxBottom - minTop) + padY * 2).toFixed(1));
            box.setAttribute('rx', radius);
            box.setAttribute('ry', radius);
            box.setAttribute('class', isPinned ? 'def-group-box def-group-box-pinned' : 'def-group-box');
            svg.appendChild(box);
        }

        function refreshPinnedDefGroupBoxes(root = document) {
            root.querySelectorAll('.pinned-group-svg').forEach(svg => { svg.innerHTML = ''; });
            if (!pinnedSubspecField || !pinnedSubspecField.isConnected || pinnedSubspecField.offsetParent === null) return;
            const routerSec = pinnedSubspecField.closest('.config-collapsible');
            const stage = routerSec ? routerSec.closest('.config-routers-stage') : null;
            const svg = stage ? stage.querySelector('.pinned-group-svg') : null;
            if (!routerSec || !stage || !svg) return;
            const stageR = stage.getBoundingClientRect();
            if (stageR.width <= 0) return;
            const groupDefs = Array.from(routerSec.querySelectorAll('.config-field.config-field-pinned.config-field-pinned-group'))
                .filter(el => el.offsetParent !== null);
            if (groupDefs.length < 2) return;
            for (const run of groupContiguousDefFields(groupDefs)) {
                if (run.length > 1) appendDefGroupBoxRect(svg, stageR, run, true);
            }
        }

        function applyPinnedFieldHighlight(subspecField) {
            if (!subspecField) return;
            const anchorRole = subspecField.getAttribute('data-anchor-role') || 'def';
            const oid = subspecField.getAttribute('data-obj-id') || '';
            const defId = subspecField.getAttribute('data-def-id') || (oid && oid.includes('@') ? oid.split('@')[0] : oid);
            const routerSec = subspecField.closest('.config-collapsible');
            const layoutEl = subspecField.closest('.question-layout') || document;

            if (anchorRole === 'def' && routerSec && defId) {
                const allDefs = Array.from(routerSec.querySelectorAll(`.config-field[data-anchor-role="def"][data-def-id="${CSS.escape(defId)}"]`))
                    .filter(el => el.offsetParent !== null);
                const targets = allDefs.length > 0 ? allDefs : [subspecField];
                for (const run of groupContiguousDefFields(targets)) {
                    for (const field of run) {
                        field.classList.add('config-field-pinned');
                        field.classList.toggle('config-field-pinned-group', run.length > 1);
                    }
                }
                refreshPinnedDefGroupBoxes(layoutEl);
            } else {
                subspecField.classList.add('config-field-pinned');
            }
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

            const runs = groupContiguousDefFields(defFields);
            const multiDef = runs.some(r => r.length > 1);
            for (const run of runs) {
                if (run.length > 1 && !run.every(df => df.classList.contains('config-field-pinned-group'))) {
                    appendDefGroupBoxRect(svg, stageR, run);
                }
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
                    const allJoints = Object.values(task.jointRepairs).flat();
                    const jg = allJoints.find(g => g.id === jointId);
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
            const candidates = [right, above, below, left];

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

        function hideTooltip(forceClose = false) {
            currentHoveredField = null;
            const restore = pinnedSubspecField;
            if (!forceClose && restore && restore.isConnected && restore.offsetParent !== null) {
                renderTooltipForField(restore, false);
                return;
            }
            if (globalTooltip) {
                globalTooltip.classList.remove('show', 'tooltip-pinned-draggable', 'tooltip-manually-moved', 'tooltip-dragging');
                globalTooltip.style.visibility = 'hidden';
                globalTooltip.style.opacity = '0';
            }
            document.querySelectorAll('.config-field-showing-tooltip').forEach(f => f.classList.remove('config-field-showing-tooltip'));
            document.querySelectorAll('.joint-arc-path.hovered').forEach(p => p.classList.remove('hovered'));
            clearRefHoverArtifacts();
            document.querySelectorAll('.question-layout').forEach(layoutEl => {
                if (!layoutEl.getAttribute('data-pinned-obj-id') && !layoutEl.getAttribute('data-active-prefix')) {
                    resetTopologyLinkHighlights(layoutEl.querySelector('.topo-svg-inline'));
                }
            });
        }

        function renderTooltipForField(field, showFormula) {
            const layoutEl = field.closest('.question-layout');
            const isControl = Boolean(layoutEl && layoutEl.getAttribute('data-show-subspecs') === '0');
            const isNewTransparent = (field.getAttribute('data-new-transparent') === '1');
            let subspecHtml = '';
            if (!isControl && !isNewTransparent) {
                const payload = resolveTooltipPayloadForField(field);
                if (!payload) return;
                subspecHtml = formatPayloadHTML(payload, showFormula);
                if (!subspecHtml) return;
            }

            currentHoveredField = field;
            document.querySelectorAll('.config-field-showing-tooltip').forEach(f => f.classList.remove('config-field-showing-tooltip'));
            document.querySelectorAll('.joint-arc-path.hovered').forEach(p => p.classList.remove('hovered'));
            clearRefHoverArtifacts();

            const taskIdx = layoutEl ? parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10) : 0;
            const task = PANELS[taskIdx];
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
                const isGrayObj = field.classList.contains('island-gray') || field.classList.contains('empty-subspec') || field.classList.contains('control-obj');
                const isPurpleObj = !isGrayObj && field.classList.contains('island-purple');
                const isBrownObj = !isGrayObj && field.classList.contains('island-brown');
                if (liveDefLines.length > 1) {
                    for (const lineEl of liveDefLines) {
                        lineEl.classList.add('config-line-obj-hover');
                        if (isPurpleObj) lineEl.classList.add('island-purple-hover');
                        else if (isBrownObj) lineEl.classList.add('island-brown-hover');
                        else if (isGrayObj) lineEl.classList.add('island-gray-hover');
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
                        for (const df of allDefs) {
                            if (!df.classList.contains('config-field-pinned')) df.classList.add('config-field-def-target');
                        }
                        allRefs.forEach(rf => {
                            if (rf !== field) rf.classList.add('config-field-ref-peer');
                        });
                        drawRefToDefConnectors(routerSec, allDefs, allRefs, field);
                    }
                } else {
                    allDefs.forEach(df => df.classList.add('config-field-showing-tooltip'));
                    const hasMultiConnectedDef = groupContiguousDefFields(allDefs).some(r => r.length > 1);
                    if (allDefs.length > 0 && allRefs.length > 0) {
                        allRefs.forEach(rf => rf.classList.add('config-field-def-target'));
                        drawRefToDefConnectors(routerSec, allDefs, allRefs, allDefs[0]);
                    } else if (hasMultiConnectedDef) {
                        drawRefToDefConnectors(routerSec, allDefs, [], allDefs[0]);
                    }
                }
            } else {
                field.classList.add('config-field-showing-tooltip');
            }

            if (scope === 'config' && layoutEl && !layoutEl.getAttribute('data-pinned-obj-id') && !layoutEl.getAttribute('data-active-prefix')) {
                const topoSvg = layoutEl.querySelector('.topo-svg-inline');
                const objMeta = task && task.objects ? task.objects[oid] : null;
                if (topoSvg) {
                    if (objMeta) {
                        const pDirs = new Map((objMeta.policyLinks || []).map(k => [k, 'policy']));
                        applyTopologyLinkHighlights(topoSvg, { dirToneMap: pDirs, hostRouter: objMeta.hostRouter || '' });
                    } else if (isNewTransparent) {
                        const pLinks = (field.getAttribute('data-policy-links') || '').split(',').map(s => s.trim()).filter(Boolean);
                        const hRouter = field.getAttribute('data-host-router') || '';
                        const pDirs = new Map(pLinks.map(k => [k, 'policy']));
                        applyTopologyLinkHighlights(topoSvg, { dirToneMap: pDirs, hostRouter: hRouter });
                    }
                }
            }

            if (isControl || isNewTransparent) {
                if (globalTooltip) {
                    globalTooltip.classList.remove('show', 'tooltip-pinned-draggable', 'tooltip-manually-moved', 'tooltip-dragging');
                    globalTooltip.style.visibility = 'hidden';
                    globalTooltip.style.opacity = '0';
                }
                return;
            }

            const tp = ensureTooltip();
            const isPinnedTarget = Boolean(pinnedSubspecField && field === pinnedSubspecField);
            tp.innerHTML = subspecHtml;
            tp.style.display = 'block';
            tp.classList.toggle('tooltip-pinned-draggable', isPinnedTarget);
            if (!isPinnedTarget) {
                tp.classList.remove('tooltip-manually-moved');
            }

            requestAnimationFrame(() => {
                if (currentHoveredField !== field || !field.isConnected) return;
                if (isPinnedTarget && pinnedTooltipManualPos) {
                    applyManualTooltipPos(tp, pinnedTooltipManualPos);
                } else {
                    tp.classList.remove('tooltip-manually-moved');
                    const fieldRect = field.getBoundingClientRect();
                    const avoidCtx = collectTooltipAvoidContext(field, task, layoutEl, routerSec, routerName, scope, anchorRole, oid, defId, jointId);
                    positionTooltipAvoidingBlock(tp, fieldRect, avoidCtx, scope);
                }
                tp.style.visibility = 'visible';
                tp.style.opacity = '1';
                tp.classList.add('show');
            });
        }

        function toggleFixedBar() {
            fixedBarEnabled = !fixedBarEnabled;
            document.getElementById('fixedBarToggleBtn').classList.toggle('active', fixedBarEnabled);
            document.getElementById('fixedBarToggleText').textContent = fixedBarEnabled ? texts.hideFixedBar : texts.showFixedBar;
            const sizerShow = document.getElementById('fixedBarToggleSizerShow');
            const sizerHide = document.getElementById('fixedBarToggleSizerHide');
            if (sizerShow) sizerShow.textContent = texts.showFixedBar;
            if (sizerHide) sizerHide.textContent = texts.hideFixedBar;
            checkScrollStickyBar();
        }

        function clearRightDockState() {
            const bar = document.getElementById('fixedTopBar');
            if (bar) {
                bar.classList.remove('visible');
                bar.style.removeProperty('top');
            }
            document.querySelectorAll('#testContent .panel-questions').forEach(q => {
                q.style.removeProperty('margin-top');
            });
        }

        function checkScrollStickyBar() {
            const bar = document.getElementById('fixedTopBar');
            if (!bar) return;
            if (!fixedBarEnabled || !document.querySelector('#testContent > .question-layout')) {
                clearRightDockState();
                return;
            }
            const layoutEl = document.querySelector('#testContent .question-layout');
            const topo = layoutEl ? layoutEl.querySelector('.panel-topology') : null;
            const qPanel = layoutEl ? layoutEl.querySelector('.panel-questions') : null;
            if (!layoutEl || !topo) {
                clearRightDockState();
                return;
            }
            const headerEl = document.querySelector('header.bar');
            const topBoundary = Math.max(0, headerEl ? headerEl.getBoundingClientRect().bottom : 0);
            const rect = topo.getBoundingClientRect();
            const visibleBelowTop = Math.max(0, rect.bottom - topBoundary);
            const occludedRatio = rect.height > 0 ? (1 - visibleBelowTop / rect.height) : 0;
            const wasVisible = bar.classList.contains('visible');
            const shouldShow = wasVisible ? (occludedRatio >= 0.48) : (occludedRatio >= 0.50);

            if (!shouldShow) {
                clearRightDockState();
                return;
            }

            bar.style.top = `${Math.round(topBoundary)}px`;
            bar.classList.add('visible');
            const mainSvg = topo.querySelector('.topology-image svg.topo-svg-inline');
            const fixedSvg = bar.querySelector('#fixedTopologyMini svg.topo-svg-inline');
            if (mainSvg && fixedSvg) {
                if (window.innerWidth > 1200) {
                    const mainW = mainSvg.getBoundingClientRect().width;
                    if (mainW > 0) {
                        fixedSvg.style.width = `${Math.round(mainW * 0.95)}px`;
                    }
                } else {
                    fixedSvg.style.removeProperty('width');
                }
            }
            if (qPanel) {
                if (window.innerWidth > 1200) {
                    const pushPx = Math.max(0, Math.round(bar.offsetHeight - rect.height * 0.5 - 7));
                    qPanel.style.marginTop = `${pushPx}px`;
                } else {
                    qPanel.style.removeProperty('margin-top');
                }
            }
        }

        function refreshPinnedTooltipPosition() {
            const field = pinnedSubspecField;
            if (!field || !globalTooltip) return;
            if (!document.body.contains(field) || field.offsetParent === null) {
                hideTooltip(true);
                return;
            }
            if (currentHoveredField && currentHoveredField !== field) return;
            if (pinnedTooltipManualPos) {
                if (globalTooltip.classList.contains('show')) {
                    applyManualTooltipPos(globalTooltip, pinnedTooltipManualPos);
                }
                return;
            }
            if (!globalTooltip.classList.contains('show')) return;
            const fieldRect = field.getBoundingClientRect();
            const headerEl = document.querySelector('header.bar');
            const topLimit = Math.max(4, headerEl ? headerEl.getBoundingClientRect().bottom : 4);
            if (fieldRect.bottom < topLimit || fieldRect.top > window.innerHeight) {
                globalTooltip.classList.remove('show');
                globalTooltip.style.visibility = 'hidden';
                globalTooltip.style.opacity = '0';
                return;
            }
            const layoutEl = field.closest('.question-layout');
            const taskIdx = layoutEl ? parseInt(layoutEl.getAttribute('data-task-idx') || '0', 10) : 0;
            const task = PANELS[taskIdx];
            const routerSec = field.closest('.config-collapsible');
            const routerName = routerSec ? routerSec.getAttribute('data-router') : '';
            const scope = field.getAttribute('data-scope') || 'config';
            const anchorRole = field.getAttribute('data-anchor-role') || 'def';
            const jointId = field.getAttribute('data-joint-id');
            const oid = field.getAttribute('data-obj-id');
            const defId = field.getAttribute('data-def-id') || (oid && oid.includes('@') ? oid.split('@')[0] : oid);
            const avoidCtx = collectTooltipAvoidContext(field, task, layoutEl, routerSec, routerName, scope, anchorRole, oid, defId, jointId);
            positionTooltipAvoidingBlock(globalTooltip, fieldRect, avoidCtx, scope);
        }

        window.addEventListener('scroll', () => {
            checkScrollStickyBar();
            refreshPinnedTooltipPosition();
        }, { passive: true });
        window.addEventListener('resize', () => {
            checkScrollStickyBar();
            refreshPinnedTooltipPosition();
            syncConfigLegends();
            document.querySelectorAll('.question-layout').forEach(el => {
                drawJointConnectors(el);
                refreshPinnedDefGroupBoxes(el);
            });
        }, { passive: true });

        function openConfirmNextModal() {
            let message = texts.confirmText;
            if (sampleIndex === SAMPLES.length - 1) message = texts.confirmPractice;
            else if (currentQuestionIndex === TASKS.length - 1) message = texts.confirmLast;
            document.getElementById('confirm-text').textContent = message;
            document.getElementById('confirmModal').showModal();
        }
        function closeConfirmModal() { document.getElementById('confirmModal').close(); }
        function closeSusValidationModal() { document.getElementById('susValidationModal').style.display = 'none'; }

        function confirmSelection() {
            if (!document.getElementById('confirmModal').open) return;
            closeConfirmModal();
            if (sampleIndex >= 0) {
                advanceSample();
                return;
            }
            if (currentQuestionIndex < 0 || currentQuestionIndex >= TASKS.length) return;
            const selected = Array.from(document.querySelectorAll('#testContent input[name="options"]:checked')).map(cb => cb.value);
            const noteEl = document.getElementById('userNotesInput');
            answers.push(selected);
            userNotes.push(noteEl ? noteEl.value.trim() : '');
            questionTimes.push(Date.now() - questionStartTime);
            showQuestion(currentQuestionIndex + 1);
        }

        function checkTaskCorrect(selectedValues, taskIdx) {
            const opts = PANELS[taskIdx][currentLanguage].question.options;
            const expected = opts.filter(o => o.correct).map(o => o.value).sort();
            const actual = [...(selectedValues || [])].sort();
            return expected.length === actual.length && expected.every((v, i) => v === actual[i]);
        }

        let currentAnswerReviewIdx = 0;

        function showCompletionScreen() {
            currentQuestionIndex = TASKS.length;
            stopTimer();
            clearPinnedSubspecInLayout(null);
            clearRightDockState();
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
                            <div style="font-family:var(--ui-font);font-weight:650;color:#182942;font-size:14.5px;">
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
            clearPinnedSubspecInLayout(null);
            document.getElementById('completionMainView').style.display = 'none';
            document.getElementById('answerPagesContainer').style.display = 'block';
            showAnswerReviewPage(0);
        }

        function closeAnswerReview() {
            clearPinnedSubspecInLayout(null);
            document.getElementById('answerPagesContainer').style.display = 'none';
            document.getElementById('completionMainView').style.display = 'block';
            window.scrollTo(0, 0);
        }

        function stepAnswerReview(delta) {
            const next = currentAnswerReviewIdx + delta;
            if (next >= 0 && next < TASKS.length) showAnswerReviewPage(next);
        }

        function showAnswerReviewPage(idx) {
            clearPinnedSubspecInLayout(null);
            currentAnswerReviewIdx = idx;
            TASKS.forEach((t, i) => {
                const el = document.getElementById(`answerPage${i}`);
                if (el) {
                    el.classList.toggle('active', i === idx);
                    if (i === idx) {
                        const layoutEl = el.querySelector('.question-layout');
                        applyRibPrefixSelection(layoutEl, '');
                        syncConfigFieldHighlights(layoutEl);
                        observeConfigLegends(layoutEl || el);
                        requestAnimationFrame(() => {
                            syncConfigLegends(layoutEl || el);
                            drawJointConnectors(layoutEl);
                        });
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
    for number in (3, 4):
        if not (INTERFACE_DIR / f"question{number}" / "3_object_subspecs.json").exists():
            break
        tasks.append(load_task_bundle(number))
    samples = [load_task_bundle("01")]
    samples_json = json.dumps(samples, ensure_ascii=False).replace("</", "<\\/")
    tasks_json = json.dumps(tasks, ensure_ascii=False).replace("</", "<\\/")

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.html").write_text(INDEX_TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")

    for grp in ("A", "B"):
        for lang in ("en", "zh"):
            page = (
                HTML_TEMPLATE
                .replace("__INIT_LANG__", lang)
                .replace("__TASKS_JSON__", tasks_json)
                .replace("__SAMPLES_JSON__", samples_json)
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
