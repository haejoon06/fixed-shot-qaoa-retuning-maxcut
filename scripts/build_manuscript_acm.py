"""Build ACM Transactions on Quantum Computing (TQC) manuscript (.docx, .pdf, .tex) and cover letter (.docx, .pdf) using the official ACM submission template."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pandas as pd
from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from lxml import etree

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

ROOT = Path(__file__).resolve().parent.parent
ARTICLE_DIR = ROOT / "article"
FIG_DIR = ARTICLE_DIR / "figures"
TEMPLATE_PATH = ARTICLE_DIR / "templates" / "acm_submission_template.docx"

OUT_DOCX = ARTICLE_DIR / "Article13_ACM_TQC_Manuscript.docx"
OUT_PDF = ARTICLE_DIR / "Article13_ACM_TQC_Manuscript.pdf"
OUT_TEX = ARTICLE_DIR / "Article13_ACM_TQC_Manuscript.tex"
COVER_DOCX = ARTICLE_DIR / "Article13_ACM_TQC_Cover_Letter.docx"
COVER_PDF = ARTICLE_DIR / "Article13_ACM_TQC_Cover_Letter.pdf"

TITLE = "When Is It Worth Retuning QAOA? A Fixed-Shot Benchmark for Weighted MaxCut Under Weight Distribution Shift"
SHORT_TITLE = "When Is It Worth Retuning QAOA?"
AFFIL_TEXT = "Informatics Engineering Study Program, Faculty of Computer Science, Universitas Buana Perjuangan Karawang, Karawang, Indonesia"
KEYWORDS_LIST = "QAOA, weighted MaxCut, parameter transfer, finite-shot budgeting, weight distribution shift, RMS scaling, preregistered benchmark"

CCS_XML = (
    "<ccs2012>"
    "<concept>"
    "<concept_id>10003752.10003753.10003758</concept_id>"
    "<concept_desc>Theory of computation~Quantum computation theory</concept_desc>"
    "<concept_significance>500</concept_significance>"
    "</concept>"
    "<concept>"
    "<concept_id>10010583.10010786.10010813.10011726</concept_id>"
    "<concept_desc>Hardware~Quantum computation</concept_desc>"
    "<concept_significance>500</concept_significance>"
    "</concept>"
    "<concept>"
    "<concept_id>10002950.10003624.10003625.10003630</concept_id>"
    "<concept_desc>Mathematics of computing~Combinatorial optimization</concept_desc>"
    "<concept_significance>300</concept_significance>"
    "</concept>"
    "</ccs2012>"
)


def _load_data() -> dict[str, Any]:
    pilot_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "pilot" / "policy_summary.csv")
    pilot20_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "pilot_n20" / "policy_summary.csv")
    conf_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "confirmation" / "policy_summary.csv")
    conf_boot = pd.read_csv(ROOT / "artifacts" / "tables" / "confirmation" / "paired_bootstrap_effects.csv")
    conf_off = pd.read_csv(ROOT / "artifacts" / "tables" / "confirmation" / "amortized_offline_costs.csv")
    ss_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "scaling_shift_study" / "policy_summary.csv")
    ss_dec = pd.read_csv(ROOT / "artifacts" / "tables" / "scaling_shift_study" / "oracle_headroom_decomposition.csv")
    ss_boot = pd.read_csv(ROOT / "artifacts" / "tables" / "scaling_shift_study" / "paired_bootstrap_effects.csv")
    sens_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "sensitivity" / "policy_summary.csv")
    ro_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "sensitivity_readout" / "policy_summary.csv")
    ro_boot = pd.read_csv(ROOT / "artifacts" / "tables" / "sensitivity_readout" / "paired_bootstrap_effects.csv")
    lit = json.loads((ROOT / "reports" / "literature_reproduction.json").read_text(encoding="utf-8"))
    refs = json.loads((ARTICLE_DIR / "references_verified.json").read_text(encoding="utf-8"))
    conf_val = json.loads((ROOT / "state" / "confirmation_locked_validation.json").read_text(encoding="utf-8"))
    return {
        "pilot_sum": pilot_sum,
        "pilot20_sum": pilot20_sum,
        "conf_sum": conf_sum,
        "conf_boot": conf_boot,
        "conf_off": conf_off,
        "ss_sum": ss_sum,
        "ss_dec": ss_dec,
        "ss_boot": ss_boot,
        "sens_sum": sens_sum,
        "ro_sum": ro_sum,
        "ro_boot": ro_boot,
        "lit": lit,
        "refs": refs,
        "conf_val": conf_val,
    }


def _row_lookup(df: pd.DataFrame, **conds) -> pd.Series:
    mask = pd.Series(True, index=df.index)
    for k, v in conds.items():
        mask &= df[k] == v
    sub = df[mask]
    if len(sub) != 1:
        raise KeyError(f"Expected 1 row for {conds}, found {len(sub)}")
    return sub.iloc[0]


def _clear_body_preserving_sectpr(doc: Document) -> None:
    body = doc.element.body
    for child in list(body):
        if child.tag.split("}")[-1] != "sectPr":
            body.remove(child)


def _set_cell_margins(cell, top: int = 45, start: int = 55, bottom: int = 45, end: int = 55) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def _shade_cell(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def _set_cell_booktabs_borders(
    cell,
    top: tuple[str, str] | None = None,
    bottom: tuple[str, str] | None = None,
) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = borders.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders.append(node)
        spec = top if edge == "top" else (bottom if edge == "bottom" else None)
        if spec is None:
            node.set(qn("w:val"), "nil")
        else:
            val_sz, color = spec
            node.set(qn("w:val"), "single")
            node.set(qn("w:sz"), val_sz)
            node.set(qn("w:color"), color)


def _prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:tblHeader")) is None:
        node = OxmlElement("w:tblHeader")
        node.set(qn("w:val"), "true")
        tr_pr.append(node)
    _prevent_row_split(row)


def _add_styled(doc: Document, style_name: str, text: str = ""):
    return doc.add_paragraph(text, style=style_name)


def _m_el(tag: str) -> etree._Element:
    return etree.Element(f"{{{M_NS}}}{tag}")


def _w_el(tag: str) -> etree._Element:
    return etree.Element(f"{{{W_NS}}}{tag}")


def _cambria_rpr(italic: bool = False) -> etree._Element:
    rpr = _w_el("rPr")
    rfonts = _w_el("rFonts")
    rfonts.set(f"{{{W_NS}}}ascii", "Cambria Math")
    rfonts.set(f"{{{W_NS}}}hAnsi", "Cambria Math")
    rfonts.set(f"{{{W_NS}}}cs", "Cambria Math")
    rpr.append(rfonts)
    if not italic:
        # m:ctrlPr default expects explicit <w:i/> only when italic requested
        pass
    else:
        rpr.append(_w_el("i"))
    rpr.append(_w_el("noProof"))
    return rpr


def _omml_r(text: str, italic: bool = True, bold: bool = False) -> etree._Element:
    r = _m_el("r")
    if (not italic) or bold:
        mrpr = _m_el("rPr")
        sty = _m_el("sty")
        sty.set(f"{{{M_NS}}}val", "bi" if (bold and italic) else ("b" if bold else "p"))
        mrpr.append(sty)
        r.append(mrpr)
    r.append(_cambria_rpr(italic=italic))
    t = _m_el("t")
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    r.append(t)
    return r


def _omml_wrap(tag: str, children: list[etree._Element]) -> etree._Element:
    el = _m_el(tag)
    for ch in children:
        el.append(ch)
    return el


def _omml_sub(base: list[etree._Element], sub: list[etree._Element]) -> etree._Element:
    ssub = _m_el("sSub")
    ssub_pr = _m_el("sSubPr")
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=True))
    ssub_pr.append(ctrl)
    ssub.append(ssub_pr)
    ssub.append(_omml_wrap("e", base))
    ssub.append(_omml_wrap("sub", sub))
    return ssub


def _omml_sup(base: list[etree._Element], sup: list[etree._Element]) -> etree._Element:
    ssup = _m_el("sSup")
    ssup_pr = _m_el("sSupPr")
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=True))
    ssup_pr.append(ctrl)
    ssup.append(ssup_pr)
    ssup.append(_omml_wrap("e", base))
    ssup.append(_omml_wrap("sup", sup))
    return ssup


def _omml_subsup(base: list[etree._Element], sub: list[etree._Element], sup: list[etree._Element]) -> etree._Element:
    ss = _m_el("sSubSup")
    ss_pr = _m_el("sSubSupPr")
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=True))
    ss_pr.append(ctrl)
    ss.append(ss_pr)
    ss.append(_omml_wrap("e", base))
    ss.append(_omml_wrap("sub", sub))
    ss.append(_omml_wrap("sup", sup))
    return ss


def _omml_frac(num: list[etree._Element], den: list[etree._Element]) -> etree._Element:
    f = _m_el("f")
    f_pr = _m_el("fPr")
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=True))
    f_pr.append(ctrl)
    f.append(f_pr)
    f.append(_omml_wrap("num", num))
    f.append(_omml_wrap("den", den))
    return f


def _omml_rad(expr: list[etree._Element]) -> etree._Element:
    rad = _m_el("rad")
    rad_pr = _m_el("radPr")
    dh = _m_el("degHide")
    dh.set(f"{{{M_NS}}}val", "1")
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=True))
    rad_pr.append(dh)
    rad_pr.append(ctrl)
    rad.append(rad_pr)
    rad.append(_m_el("deg"))
    rad.append(_omml_wrap("e", expr))
    return rad


def _omml_acc(expr: list[etree._Element], accent_char: str = "\u0303") -> etree._Element:
    acc = _m_el("acc")
    acc_pr = _m_el("accPr")
    ch = _m_el("chr")
    ch.set(f"{{{M_NS}}}val", accent_char)
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=True))
    acc_pr.append(ch)
    acc_pr.append(ctrl)
    acc.append(acc_pr)
    acc.append(_omml_wrap("e", expr))
    return acc


def _omml_delim(expr: list[etree._Element], beg: str = "(", end: str = ")") -> etree._Element:
    d = _m_el("d")
    d_pr = _m_el("dPr")
    bch = _m_el("begChr")
    bch.set(f"{{{M_NS}}}val", beg)
    ech = _m_el("endChr")
    ech.set(f"{{{M_NS}}}val", end)
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=True))
    d_pr.append(bch)
    d_pr.append(ech)
    d_pr.append(ctrl)
    d.append(d_pr)
    d.append(_omml_wrap("e", expr))
    return d


def _omml_nary(
    chr_val: str,
    sub_elems: list[etree._Element],
    sup_elems: list[etree._Element] | None,
    expr_elems: list[etree._Element],
    lim_loc: str = "subSup",
) -> etree._Element:
    nary = _m_el("nary")
    nary_pr = _m_el("naryPr")
    ch = _m_el("chr")
    ch.set(f"{{{M_NS}}}val", chr_val)
    ll = _m_el("limLoc")
    ll.set(f"{{{M_NS}}}val", lim_loc)
    nary_pr.append(ch)
    nary_pr.append(ll)
    if sup_elems is None:
        sh = _m_el("supHide")
        sh.set(f"{{{M_NS}}}val", "1")
        nary_pr.append(sh)
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=True))
    nary_pr.append(ctrl)
    nary.append(nary_pr)
    nary.append(_omml_wrap("sub", sub_elems))
    nary.append(_omml_wrap("sup", sup_elems or []))
    nary.append(_omml_wrap("e", expr_elems))
    return nary


def _omml_limlow(base_elems: list[etree._Element], lim_elems: list[etree._Element]) -> etree._Element:
    ll = _m_el("limLow")
    ll_pr = _m_el("limLowPr")
    ctrl = _m_el("ctrlPr")
    ctrl.append(_cambria_rpr(italic=False))
    ll_pr.append(ctrl)
    ll.append(ll_pr)
    ll.append(_omml_wrap("e", base_elems))
    ll.append(_omml_wrap("lim", lim_elems))
    return ll


def _add_omml_equation(doc: Document, omath_children: list[etree._Element], number: int):
    p = doc.add_paragraph(style="DisplayFormula")
    omath = _m_el("oMath")
    for ch in omath_children:
        omath.append(ch)
    p._p.append(omath)
    r_num = p.add_run(f"\t({number})")
    r_num.italic = False
    return p


def _add_figure(doc: Document, filename: str, fig_num: int, caption_text: str, alt_text: str, width: float = 5.90) -> None:
    p = doc.add_paragraph(style="Image")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    run = p.add_run()
    shape = run.add_picture(str(FIG_DIR / filename), width=Inches(width))
    # Set descriptive accessibility alt-text on wp:docPr
    doc_pr = shape._inline.find(qn("wp:docPr"))
    if doc_pr is not None:
        doc_pr.set("descr", alt_text)
        doc_pr.set("title", f"Figure {fig_num}")

    cap = doc.add_paragraph(style="FigureCaption")
    r1 = cap.add_run(f"Figure {fig_num}: ")
    r1.bold = True
    cap.add_run(caption_text)


def _add_booktabs_table(
    doc: Document,
    table_num: int,
    title: str,
    headers: list[str],
    rows: list[list[str]],
    widths: list[float],
    left_cols: tuple[int, ...] = (0,),
    font_size: float = 8.0,
    footnote: str | None = None,
) -> None:
    assert sum(widths) <= 6.05, f"Table {table_num} width {sum(widths):.2f} exceeds 6.05 in"

    cap = doc.add_paragraph(style="TableCaption")
    r1 = cap.add_run(f"Table {table_num}: ")
    r1.bold = True
    cap.add_run(title)

    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _repeat_header(table.rows[0])

    for j, (cell, text, width) in enumerate(zip(table.rows[0].cells, headers, widths)):
        cell.width = Inches(width)
        _shade_cell(cell, "F1F5F9")
        _set_cell_booktabs_borders(cell, top=("12", "1E293B"), bottom=("8", "334155"))
        _set_cell_margins(cell, top=48, start=50, bottom=48, end=50)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.style = doc.styles["TableCell"]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j in left_cols else WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(str(text))
        run.bold = True
        run.font.size = Pt(font_size)

    n_rows = len(rows)
    for i, values in enumerate(rows):
        row = table.add_row()
        _prevent_row_split(row)
        is_last = i == n_rows - 1
        for j, (cell, val, width) in enumerate(zip(row.cells, values, widths)):
            cell.width = Inches(width)
            if i % 2 == 1:
                _shade_cell(cell, "F8FAFC")
            bot = ("12", "1E293B") if is_last else ("3", "CBD5E1")
            _set_cell_booktabs_borders(cell, top=None, bottom=bot)
            _set_cell_margins(cell, top=42, start=50, bottom=42, end=50)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.style = doc.styles["TableCell"]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j in left_cols else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(str(val))
            run.font.size = Pt(font_size)

    if footnote:
        fn = doc.add_paragraph(footnote, style="TableFootnote")
        fn.paragraph_format.space_before = Pt(3)
        fn.paragraph_format.space_after = Pt(6)
    else:
        sp = doc.add_paragraph(style="ParaContinue")
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(4)


def _resolve_citations_by_appearance(doc: Document, refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace [cite:key1,key2] tags strictly sequentially in order of first appearance [1]..[N] and verify 100% coverage."""
    ref_map = {r["id"]: r for r in refs}
    order: dict[str, int] = {}
    ordered_list: list[dict[str, Any]] = []
    pattern = re.compile(r"\[cite:([^\]]+)\]")

    def repl(match: re.Match[str]) -> str:
        keys = [k.strip() for k in match.group(1).split(",") if k.strip()]
        nums = []
        for k in keys:
            if k not in ref_map:
                raise KeyError(f"Unknown citation key: {k!r}")
            if k not in order:
                order[k] = len(order) + 1
                ordered_list.append(ref_map[k])
            nums.append(order[k])
        nums_sorted = sorted(set(nums))
        # Compress contiguous runs of >=3 numbers
        ranges: list[str] = []
        start = prev = nums_sorted[0]
        for n in nums_sorted[1:]:
            if n == prev + 1:
                prev = n
            else:
                if prev - start >= 2:
                    ranges.append(f"{start}–{prev}")
                elif prev - start == 1:
                    ranges.extend([str(start), str(prev)])
                else:
                    ranges.append(str(start))
                start = prev = n
        if prev - start >= 2:
            ranges.append(f"{start}–{prev}")
        elif prev - start == 1:
            ranges.extend([str(start), str(prev)])
        else:
            ranges.append(str(start))
        return "[" + ", ".join(ranges) + "]"

    def process_paragraphs(paragraphs) -> None:
        for p in paragraphs:
            for r in p.runs:
                if "[cite:" in r.text:
                    r.text = pattern.sub(repl, r.text)

    process_paragraphs(doc.paragraphs)
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                process_paragraphs(cell.paragraphs)

    missing = [r["id"] for r in refs if r["id"] not in order]
    if missing:
        raise RuntimeError(f"Uncited verified references: {missing}")
    return ordered_list


def _to_sentence_case(title: str) -> str:
    # Keep uppercase acronyms like QAOA, QUBO, QRAO, QPU, CVaR, NISQ, MaxCut while sentence-casing normal words
    words = title.strip().rstrip(".").split()
    out = []
    keep_upper = {"QAOA", "QUBO", "QRAO", "QPU", "CVaR", "NISQ", "MaxCut", "Max-Cut", "RMS", "2-SAT", "3-regular"}
    for i, w in enumerate(words):
        bare = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", w)
        if i == 0 or bare in keep_upper or (bare.isupper() and len(bare) >= 2):
            out.append(w)
        else:
            out.append(w.lower() if w[0].isupper() and not any(c.isupper() for c in w[1:]) else w)
    return " ".join(out)


def _add_acm_bib_entry(doc: Document, ref: dict[str, Any]) -> None:
    """Append one Bib_entry paragraph (numbering applied automatically by ACM Bib_entry style)."""
    p = doc.add_paragraph(style="Bib_entry")
    authors = ref["authors"]
    au_parts = [f"{a['given']} {a['family']}".strip() for a in authors[:6]]
    if len(authors) > 6:
        au_str = f"{', '.join(au_parts)}, et al."
    elif len(au_parts) > 1:
        au_str = ", ".join(au_parts[:-1]) + f", and {au_parts[-1]}"
    else:
        au_str = au_parts[0]

    sent_title = _to_sentence_case(ref["title"])
    p.add_run(f"{au_str}. {ref['year']}. {sent_title}. ")
    r_j = p.add_run(ref["journal"])
    r_j.italic = True

    details = []
    if ref.get("volume"):
        details.append(str(ref["volume"]))
    if ref.get("issue"):
        details.append(f"No. {ref['issue']}")
    vol_issue = f" {ref['volume']}" if ref.get("volume") else ""
    if ref.get("issue"):
        vol_issue += f", {ref['issue']}"
    page_str = f", {ref['page']}" if ref.get("page") else ""
    p.add_run(f"{vol_issue} ({ref['year']}){page_str}. https://doi.org/{ref['doi']}")


def _build_text_payload(data: dict[str, Any]) -> dict[str, Any]:
    conf_sum = data["conf_sum"]
    conf_boot = data["conf_boot"]
    ss_dec = data["ss_dec"]
    ss_boot = data["ss_boot"]
    sens_sum = data["sens_sum"]
    ro_sum = data["ro_sum"]
    ro_boot = data["ro_boot"]
    lit = data["lit"]

    c_f_ts = _row_lookup(conf_sum, weight_dist="target_shift", policy="C_feature_selector")
    c_pri = _row_lookup(conf_boot, weight_dist="target_shift", baseline_policy="B_retune")
    c_fc = _row_lookup(conf_boot, weight_dist="target_shift", baseline_policy="C_feature_selector")

    p_16_none = lit["shaydulin_2023_rescaling_reproduction"]["results"][2]["mean_approx_ratio_none"]
    p_16_mean = lit["shaydulin_2023_rescaling_reproduction"]["results"][2]["mean_approx_ratio_mean"]
    p_16_rms = lit["shaydulin_2023_rescaling_reproduction"]["results"][2]["mean_approx_ratio_rms"]

    n16_256_a = _row_lookup(sens_sum, n_nodes=16, budget=256, weight_dist="target_shift", policy="A_transfer")
    n16_256_c = _row_lookup(sens_sum, n_nodes=16, budget=256, weight_dist="target_shift", policy="C_adaptive")
    id_20_a = _row_lookup(sens_sum, n_nodes=20, budget=1024, weight_dist="target_shift", policy="A_transfer")
    id_20_c = _row_lookup(sens_sum, n_nodes=20, budget=1024, weight_dist="target_shift", policy="C_adaptive")
    ro_20_a = _row_lookup(ro_sum, n_nodes=20, budget=1024, weight_dist="target_shift", policy="A_transfer")
    ro_20_c = _row_lookup(ro_sum, n_nodes=20, budget=1024, weight_dist="target_shift", policy="C_adaptive")
    ro_20_b = _row_lookup(ro_boot, regime="n20_p2_B1024", weight_dist="target_shift", baseline_policy="A_transfer")

    t1_pols = [
        ("A_transfer", "A. Direct transfer (theta_0)"),
        ("B_retune", "B. Always retune (25% coord_search)"),
        ("C_adaptive", "C. Adaptive probe (tau = 2.0)"),
        ("D_probe_reuse", "D. Probe control (always reuse)"),
        ("D_probe_retune", "D. Probe control (always retune)"),
        ("C_feature_selector", "F. Zero-shot CV selector (0 probe)"),
        ("E_uniform", "E. Classical uniform (1,024 draws)"),
        ("E_local_search_1x", "E. Classical 1-flip LS (1,024 evals)"),
        ("E_local_search_4x", "E. Classical 1-flip LS (4,096 evals)"),
    ]
    t1_rows = []
    for pid, plabel in t1_pols:
        rs = _row_lookup(conf_sum, weight_dist="source", policy=pid)
        rt = _row_lookup(conf_sum, weight_dist="target_shift", policy=pid)
        t1_rows.append([
            plabel,
            f"{rs['mean_gap_pct']:.3f}",
            f"{rs['hit_opt_rate']*100:.1f}%",
            f"{rt['mean_gap_pct']:.3f}",
            f"{rt['hit_opt_rate']*100:.1f}%",
            f"{rt['retune_rate']*100:.1f}%",
            f"{rt['mean_first_shot_99pct']:.0f}",
        ])

    t2_order = [
        ("none", "source"),
        ("none", "target_shift"),
        ("none", "scale_and_heavy_shift"),
        ("mean", "source"),
        ("mean", "target_shift"),
        ("mean", "heavy_tail_shift"),
        ("mean", "scale_and_heavy_shift"),
        ("rms", "source"),
        ("rms", "target_shift"),
        ("rms", "heavy_tail_shift"),
        ("rms", "scale_and_heavy_shift"),
    ]
    t2_rows = []
    for sm, wd in t2_order:
        drow = _row_lookup(ss_dec, scale_mode=sm, weight_dist=wd)
        brow = _row_lookup(ss_boot, scale_mode=sm, weight_dist=wd, comparison_label="A_transfer - B_retune")
        t2_rows.append([
            sm,
            wd,
            f"{drow['gap_A_pct']:.3f}",
            f"{drow['gap_B_pct']:.3f}",
            f"{drow['gap_Oracle_pct']:.3f}",
            f"{drow['landscape_headroom_pp']:+.3f}",
            f"{drow['finite_shot_tuning_tax_pp']:+.3f}",
            f"{brow['mean_diff_pp']:+.3f} [{brow['ci_low_pp']:+.3f}, {brow['ci_high_pp']:+.3f}]",
        ])

    return {
        "c_f_ts": c_f_ts,
        "c_pri": c_pri,
        "c_fc": c_fc,
        "p_16_none": p_16_none,
        "p_16_mean": p_16_mean,
        "p_16_rms": p_16_rms,
        "n16_256_a": n16_256_a,
        "n16_256_c": n16_256_c,
        "id_20_a": id_20_a,
        "id_20_c": id_20_c,
        "ro_20_a": ro_20_a,
        "ro_20_c": ro_20_c,
        "ro_20_b": ro_20_b,
        "t1_rows": t1_rows,
        "t2_rows": t2_rows,
    }


def build_acm_docx(data: dict[str, Any], payload: dict[str, Any]) -> None:
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Missing official ACM template: {TEMPLATE_PATH}")

    doc = Document(str(TEMPLATE_PATH))
    _clear_body_preserving_sectpr(doc)

    # Set Word metadata properties including CCS XML in dc:subject (bypassing python-docx 255-char check)
    doc.core_properties.title = TITLE
    doc.core_properties.author = "Fajri Yanuar Shiddiq Juanda; Kiki Ahmad Baihaqi"
    doc.core_properties.keywords = KEYWORDS_LIST
    doc.core_properties.subject = "ACM CCS 2012"
    subj_el = doc.core_properties._element.find(qn("dc:subject"))
    if subj_el is not None:
        subj_el.text = CCS_XML
    doc.core_properties.comments = "Theory of computation~Quantum computation theory; Hardware~Quantum computation; Mathematics of computing~Combinatorial optimization"
    doc.core_properties.language = "en-US"

    # Front Matter using official ACM styles
    _add_styled(doc, "Title_document", TITLE)
    _add_styled(doc, "Short Title", SHORT_TITLE)

    _add_styled(doc, "Authors", "Fajri Yanuar Shiddiq Juanda*")
    _add_styled(doc, "Affiliation", f"{AFFIL_TEXT}, fajriyanuar1@gmail.com (ORCID: 0009-0007-8894-0265)")
    _add_styled(doc, "Authors", "Kiki Ahmad Baihaqi")
    _add_styled(doc, "Affiliation", f"{AFFIL_TEXT} (ORCID: 0000-0002-2430-9235)")

    c_pri = payload["c_pri"]
    c_fc = payload["c_fc"]
    c_f_ts = payload["c_f_ts"]
    abstract_txt = (
        "Parameter transfer reduces the classical optimization cost of the Quantum Approximate Optimization Algorithm (QAOA), "
        "yet practitioners facing a new weighted MaxCut instance under a strict measurement budget B = 1,024 must decide whether to spend "
        "all shots sampling at transferred angles or reserve part of the budget for per-instance angle retuning. Here we present a "
        "preregistered, zero-leakage benchmark across connected 3-regular graphs under four edge-weight shift regimes (source uniform {1..5}, "
        "bimodal {1, 9}, heavy-tail {0.5, 25.5}, and combined scale-plus-heavy lognormal) and three cost-operator scaling conventions "
        "(unscaled, mean-normalized, and Shaydulin root-mean-square [RMS] normalized), totaling more than 38,500 audited simulation runs "
        "and 240 post-hoc exact 20-qubit per-graph QAOA oracles. Every purchased bitstring—including tuning and probe evaluations—is eligible "
        "for the user's running best cut. Following a seven-day pilot that revealed optimum saturation (>=97.2%) at 16 qubits under B = 1,024, "
        "the primary confirmation was promoted to 20 qubits (60 unseen topologies, 5 replicates). Under mean scaling on bimodal {1, 9} shift, "
        f"an adaptive per-graph probe policy yielded a paired relative-gap difference of {c_pri['mean_diff_pp']:+.3f} percentage points (pp) "
        f"(95% bootstrap CI [{c_pri['ci_low_pp']:+.3f}, {c_pri['ci_high_pp']:+.3f}] pp) against validation-selected retuning, ruling out any "
        "practical >=1.0 pp advantage for generic online probing. Extending the analysis via exact per-graph oracles and a 3x4 scaling-by-shift "
        "matrix reveals precisely when retuning pays off: on unscaled heavy-tail shifts, retuning cuts relative gap by +3.13 pp "
        "(+4.42 pp with a physics-informed scale probe); under mean scaling on heavy-tail {0.5, 25.5} shifts, fixed retuning recovers +0.773 pp "
        "(95% CI [+0.510, +1.057] pp). Crucially, adopting Shaydulin RMS weight normalization shrinks per-graph landscape headroom to <=0.032 pp "
        "across all weight shifts, so the finite-shot tuning tax consistently exceeds recoverable gains and direct transfer remains optimal."
    )
    _add_styled(doc, "Abstract", abstract_txt)

    p_ccs = _add_styled(doc, "CCSDescription")
    r_ccs_h = p_ccs.add_run("CCS CONCEPTS ")
    r_ccs_h.style = doc.styles["CCSHeadchar"]
    r_ccs_b = p_ccs.add_run("• ")
    r_ccs_b.bold = False
    r_ccs_t = p_ccs.add_run(
        "Theory of computation → Quantum computation theory • Hardware → Quantum computation • "
        "Mathematics of computing → Combinatorial optimization"
    )
    r_ccs_t.bold = False

    p_kw = _add_styled(doc, "KeyWords")
    r_kw_h = p_kw.add_run("Additional Keywords and Phrases: ")
    r_kw_h.style = doc.styles["KeyWordHeadchar"]
    r_kw_h.bold = True
    r_kw_t = p_kw.add_run(KEYWORDS_LIST)
    r_kw_t.bold = False

    _add_styled(doc, "ACMRefHead", "ACM Reference Format:")
    p_acmref = _add_styled(doc, "ACMRef")
    p_acmref.add_run(
        "Fajri Yanuar Shiddiq Juanda and Kiki Ahmad Baihaqi. 2026. When Is It Worth Retuning QAOA? "
        "A Fixed-Shot Benchmark for Weighted MaxCut Under Weight Distribution Shift. "
    )
    r_j = p_acmref.add_run("ACM Trans. Quantum Comput.")
    r_j.italic = True
    p_acmref.add_run(" 1, 1, Article 1 (December 2026), 12 pages. https://doi.org/10.1145/nnnnnnn.nnnnnnn")

    # Section 1: Introduction (no manual numbers because Head1/Head2 auto-number!)
    _add_styled(doc, "Head1", "Introduction")
    _add_styled(
        doc,
        "PostHeadPara",
        "Variational quantum algorithms such as the Quantum Approximate Optimization Algorithm (QAOA) offer a shallow-depth candidate "
        "heuristic for combinatorial optimization on near-term quantum processors [cite:cerezo2021variational,abbas2024challenges,blekos2024review,lubinski2024benchmarks]. "
        "Early experimental demonstrations on planar hardware highlighted circuit-depth limits and compilation overhead [cite:harrigan2021nonplanar], "
        "while subsequent theoretical and empirical studies established parameter concentration and fixed-angle conjectures on regular graphs "
        "[cite:wurtz2021fixedangle,akshay2021concentration,lotshaw2021empirical] alongside evidence of favorable scaling on structured problems [cite:shaydulin2024evidence]. "
        "For unweighted 3-regular MaxCut, angles learned on small training ensembles transfer reliably across unseen topologies [cite:galda2023similarity,qst2024maxcut]. "
        "However, practical combinatorial optimization instances carry heterogeneous, non-uniform edge weights that alter the phase-operator spectrum "
        "and deform the variational energy landscape [cite:shaydulin2023transfer,sureshbabu2024weighted,bremner2025weighted].",
    )
    _add_styled(
        doc,
        "Para",
        "A persistent gap in finite-shot QAOA benchmarking is incomplete measurement accounting. Studies frequently report expectation values "
        "or approximation ratios after offline or per-instance classical optimization while separating optimization overhead from final solution sampling "
        "[cite:arrasmith2021frugal,mohammad2024meta,optimizer2024scirep]. Yet in Weighted MaxCut, every bitstring measured from the quantum circuit—whether "
        "drawn during initial probing, COBYLA or coordinate-search tuning, or final sampling—is immediately a feasible binary partition whose exact cut "
        "value is classically computable [cite:hao2025endtoend,takabayashi2026qubo]. When a user receives a new weighted graph and has a fixed total budget "
        "of B = 1,024 circuit shots, the operationally relevant question is stark: should all B shots be spent sampling directly at transferred angles, "
        "should a fixed fraction be invested in per-instance retuning, or can a cheap two-batch probe decide on a per-graph basis?",
    )
    _add_styled(
        doc,
        "Para",
        "Recent literature approaches adjacent pieces of this question from complementary directions. Shaydulin et al. [cite:shaydulin2023transfer] and "
        "Sureshbabu et al. [cite:sureshbabu2024weighted] proved that root-mean-square (RMS) edge-weight rescaling aligns weighted MaxCut landscapes with "
        "unweighted centers. Hao et al. [cite:hao2025endtoend] combined rescaled parameter initialization with shot-limited COBYLA fine-tuning. In the "
        "scheduling domain, Otaru et al. [cite:otaru2026autoclave] evaluated frozen depth-2 transfer parameters under fixed sample counts relative to uniform "
        "sampling, while Azfar and Ke [cite:azfar2026linearchain] introduced linear-ramp schedules alongside iterative interpolation and CVaR objectives "
        "[cite:montanez2025linearramp,apte2026iterative,barron2024cvar]. "
        "Multi-angle ansatzes [cite:herrman2022ma_qaoa,gaidai2024maqaoa], non-variational QRAO encodings [cite:he2025qrao], warm-start state initializations "
        "[cite:egger2021warmstart,tate2023sdp,tate2023warmstart,warmstart2024scirep], adiabatic and annealing-inspired schedules [cite:sack2021annealing,an2022adiabatic], "
        "recursive variable elimination [cite:bravyi2022coloring], surrogate online learning [cite:oleary2025surrogate], and barren-plateau or noise limits "
        "[cite:stilck2021limitations,larocca2025barren,almaguer2026crosstalk,boulebnane2024sat] further map the design space. Nevertheless, no prior benchmark "
        "has simultaneously evaluated per-graph retune-or-reuse decisions, full inclusion of intermediate tuning shots in the best-cut objective, "
        "systematic weight-distribution shifts, zero-shot classical feature selectors, and exact per-graph oracle bounds under an identical shot budget.",
    )
    _add_styled(
        doc,
        "Para",
        "This paper addresses that gap through three concrete contributions. First, we establish a preregistered, leakage-free fixed-shot benchmark "
        "protocol with strict atomic shot ledgers and topology-clustered bootstrap inference across 12, 16, and 20 qubits. Second, via a locked 20-qubit "
        "confirmation study (60 unseen topologies, 5 replicates, 10,000 bootstrap resamples), we show that generic +/-0.1 rad online probing fails to beat "
        "validation-selected fixed policies (mean paired difference -0.007 pp, 95% CI [-0.119, +0.107] pp) and is outperformed by a zero-shot edge-weight "
        "coefficient-of-variation selector. Third, through a 3x4 scaling-by-shift phase diagram backed by 240 exact per-graph 20-qubit QAOA oracles, we "
        "identify the exact physical boundary separating retuning gains from finite-shot tuning losses: retuning succeeds when scaling fails to absorb "
        "heavy-tailed or unscaled shifts (+0.773 pp under mean scaling; +3.13 to +4.42 pp unscaled), whereas Shaydulin RMS scaling collapses per-graph "
        "landscape headroom below 0.032 pp so direct transfer wins across every weight shift tested.",
    )

    # Section 2: Problem Formulation and Preregistered Protocol
    _add_styled(doc, "Head1", "Problem Formulation and Preregistered Protocol")
    _add_styled(doc, "Head2", "Weighted MaxCut Objective and Circuit Convention")
    _add_styled(
        doc,
        "PostHeadPara",
        "For an undirected weighted graph G = (V, E, w) with |V| = n vertices and positive edge weights w_ij > 0, each binary assignment "
        "z ∈ {0, 1}^n defines a partition with cut value (Equation 1):",
    )
    # Equation (1): C_G(z) = sum_{(i,j) in E} w_{ij} 1[z_i != z_j]
    _add_omml_equation(
        doc,
        [
            _omml_sub([_omml_r("C")], [_omml_r("G")]),
            _omml_delim([_omml_r("z")]),
            _omml_r(" = "),
            _omml_nary(
                "∑",
                [_omml_delim([_omml_r("i"), _omml_r(", "), _omml_r("j")]), _omml_r(" ∈ "), _omml_r("E")],
                None,
                [
                    _omml_sub([_omml_r("w")], [_omml_r("ij")]),
                    _omml_r(" ", italic=False),
                    _omml_r("1", italic=False, bold=True),
                    _omml_delim(
                        [_omml_sub([_omml_r("z")], [_omml_r("i")]), _omml_r(" ≠ "), _omml_sub([_omml_r("z")], [_omml_r("j")])],
                        beg="[",
                        end="]",
                    ),
                ],
                lim_loc="subSup",
            ),
        ],
        1,
    )
    _add_styled(
        doc,
        "ParaContinue",
        "Starting from the uniform superposition |+⟩^{⊗n}, a depth-p QAOA circuit applies p alternating layers of cost and mixer unitaries "
        "using the negative-exponent convention on both operators (Equation 2):",
    )
    # Equation (2): U_C(gamma_l) = exp(-i gamma_l H_tilde_C), U_M(beta_l) = exp(-i beta_l sum_{q=1}^n X_q)
    _add_omml_equation(
        doc,
        [
            _omml_sub([_omml_r("U")], [_omml_r("C")]),
            _omml_delim([_omml_sub([_omml_r("γ")], [_omml_r("ℓ")])]),
            _omml_r(" = "),
            _omml_r("exp", italic=False),
            _omml_delim(
                [
                    _omml_r("−i"),
                    _omml_sub([_omml_r("γ")], [_omml_r("ℓ")]),
                    _omml_sub([_omml_acc([_omml_r("H")], "\u0303")], [_omml_r("C")]),
                ]
            ),
            _omml_r(",   ", italic=False),
            _omml_sub([_omml_r("U")], [_omml_r("M")]),
            _omml_delim([_omml_sub([_omml_r("β")], [_omml_r("ℓ")])]),
            _omml_r(" = "),
            _omml_r("exp", italic=False),
            _omml_delim(
                [
                    _omml_r("−i"),
                    _omml_sub([_omml_r("β")], [_omml_r("ℓ")]),
                    _omml_nary(
                        "∑",
                        [_omml_r("q"), _omml_r(" = 1", italic=False)],
                        [_omml_r("n")],
                        [_omml_sub([_omml_r("X")], [_omml_r("q")])],
                        lim_loc="subSup",
                    ),
                ]
            ),
        ],
        2,
    )
    _add_styled(
        doc,
        "ParaContinue",
        "where H̃_C is the diagonal cost Hamiltonian constructed from scaled weights w̃_ij. We evaluate three explicit scaling conventions: "
        "unscaled (`none`: w̃_ij = w_ij), mean-normalized, and Shaydulin RMS-normalized (Equation 3) [cite:shaydulin2023transfer,sureshbabu2024weighted]:",
    )
    # Equation (3): w_tilde^{mean}_{ij} = w_{ij}/mean(w), w_tilde^{rms}_{ij} = w_{ij}/sqrt(mean(w^2))
    _add_omml_equation(
        doc,
        [
            _omml_subsup([_omml_acc([_omml_r("w")], "\u0303")], [_omml_r("ij")], [_omml_r("mean", italic=False)]),
            _omml_r(" = "),
            _omml_frac(
                [_omml_sub([_omml_r("w")], [_omml_r("ij")])],
                [_omml_r("mean", italic=False), _omml_delim([_omml_r("w")])],
            ),
            _omml_r(",   ", italic=False),
            _omml_subsup([_omml_acc([_omml_r("w")], "\u0303")], [_omml_r("ij")], [_omml_r("rms", italic=False)]),
            _omml_r(" = "),
            _omml_frac(
                [_omml_sub([_omml_r("w")], [_omml_r("ij")])],
                [_omml_rad([_omml_r("mean", italic=False), _omml_delim([_omml_sup([_omml_r("w")], [_omml_r("2", italic=False)])])])],
            ),
        ],
        3,
    )
    _add_styled(
        doc,
        "ParaContinue",
        "Regardless of the circuit scaling convention, every measured bitstring z_t is scored strictly with the original unscaled weights w_ij. "
        "All shots t = 1, ..., B purchased by a policy—including initial probes and rejected optimization steps—update the running best cut. "
        "The primary per-graph, per-replicate outcome is the relative optimality gap (Equation 4):",
    )
    # Equation (4): g = (C_G* - max_{t <= B} C_G(z_t)) / C_G*
    _add_omml_equation(
        doc,
        [
            _omml_r("g"),
            _omml_r(" = "),
            _omml_frac(
                [
                    _omml_subsup([_omml_r("C")], [_omml_r("G")], [_omml_r("*")]) ,
                    _omml_r(" − "),
                    _omml_limlow([_omml_r("max", italic=False)], [_omml_r("t"), _omml_r(" ≤ ", italic=False), _omml_r("B")]),
                    _omml_r(" ", italic=False),
                    _omml_sub([_omml_r("C")], [_omml_r("G")]),
                    _omml_delim([_omml_sub([_omml_r("z")], [_omml_r("t")])]),
                ],
                [_omml_subsup([_omml_r("C")], [_omml_r("G")], [_omml_r("*")])],
            ),
        ],
        4,
    )
    _add_styled(
        doc,
        "ParaContinue",
        "where C_G* is computed independently via complement-reduced 2^(n−1) exact enumeration (fixing bit 0 to zero) and stored in an isolated "
        "evaluation table inaccessible to all policies and optimizers. During enumeration we also record k, the number of distinct optimal partitions "
        "in reduced space, yielding the exact uniform random-sampling optimum attainment probability (Equation 5) [cite:otaru2026autoclave] "
        "as a saturation diagnostic alongside the first shot reaching 99% of C_G* (censored at B) [cite:takabayashi2026qubo]:",
    )
    # Equation (5): P_unif = 1 - (1 - k / 2^{n-1})^B
    _add_omml_equation(
        doc,
        [
            _omml_sub([_omml_r("P")], [_omml_r("unif", italic=False)]),
            _omml_r(" = 1 − "),
            _omml_sup(
                [
                    _omml_delim(
                        [
                            _omml_r("1 − "),
                            _omml_frac([_omml_r("k")], [_omml_sup([_omml_r("2", italic=False)], [_omml_r("n−1")])]),
                        ]
                    )
                ],
                [_omml_r("B")],
            ),
        ],
        5,
    )

    _add_styled(doc, "Head2", "Graph Ensembles, Split Isolation, and Weight-Shift Regimes")
    _add_styled(
        doc,
        "PostHeadPara",
        "All topologies are connected, simple, 3-regular graphs deduplicated across train, validation, and test splits via Weisfeiler-Lehman hashing "
        "verified by exact graph isomorphism checks. Source weights are drawn uniformly from {1, 2, 3, 4, 5} (theoretical mean 3.0, RMS 3.317, "
        "coefficient of variation CV approx 0.43). To isolate heterogeneity shift from mean shift, our primary shift (`target_shift`) samples weights "
        "from {1, 9} with probabilities (0.75, 0.25), preserving the exact theoretical mean 3.0 while raising RMS to 4.583 and CV to ~1.15. In the "
        "extended scaling-and-shift study, we add two stronger shifts on the identical 60 test topologies: `heavy_tail_shift` ({0.5, 25.5} with "
        "probabilities (0.90, 0.10); theoretical mean 3.0, RMS 8.078, CV ~2.50) and `scale_and_heavy_shift` (lognormal exp(N(1.5, 1.1)), varying "
        "both scale and tail weight). Figure 1 illustrates the complete four-stage architecture.",
    )
    _add_figure(
        doc,
        "fig1_experimental_architecture.png",
        1,
        "Preregistered experimental architecture rendered in draw.io (vector SVG and 300 DPI PNG). Split-isolated 3-regular topologies and four "
        "weight-shift distributions feed three cost-scaling conventions calibrated strictly on source training graphs before atomic execution and "
        "exact per-graph oracle decomposition.",
        "Four-stage experimental pipeline diagram showing split-isolated 3-regular graphs, four weight-shift regimes, three scaling conventions, atomic GPU/CPU shot execution, and exact 20-qubit oracle evaluation.",
        width=5.90,
    )

    _add_styled(doc, "Head2", "Policies Compared Under Fixed Budget B")
    _add_styled(
        doc,
        "PostHeadPara",
        "Every quantum policy consumes exactly B measurements (logged by a deterministic ShotBuyer that enforces sum(shots) = B). "
        "Figure 2 diagrams the budget flow across all policies:",
    )
    _add_figure(
        doc,
        "fig2_shot_budget_policies.png",
        2,
        "Fixed-shot policy accounting architecture (B = 1,024, drawn in draw.io). Every intermediate probe and local-search measurement is eligible to "
        "contribute the user's running best cut max_{t<=B} C_G(z_t).",
        "Shot allocation diagram for direct transfer (A), fixed retune (B), adaptive two-batch probe (C), probe controls (D), zero-shot CV selector, exact oracle, and classical baselines under B = 1,024.",
        width=5.90,
    )
    _add_styled(
        doc,
        "Para",
        "Policy A (`A_transfer`) spends all B shots at frozen source angles θ₀ (comparing source-calibrated transfer angles against a two-parameter "
        "linear-ramp schedule [cite:azfar2026linearchain,montanez2025linearramp] during validation). Policy B (`B_retune`) allocates a validation-selected "
        "tuning share (25% or 50% of B) to shot-limited COBYLA [cite:hao2025endtoend] or deterministic coordinate search in batches of 16 shots, picks "
        "the evaluated angle with the highest sample mean, and spends the remaining budget there. Policy C (`C_adaptive`) invests m = B/16 = 64 shots at "
        "θ₀ and 64 at a train-selected ±0.1 rad perturbation θ_cand, evaluates the normalized two-sample probe statistic (Equation 6), "
        "and continues local refinement (128 remaining tuning shots + 768 final shots) iff T > τ (τ ∈ {0, 1, 2}); otherwise it spends all 896 remaining "
        "shots at θ₀:",
    )
    # Equation (6): T = (y_bar_1 - y_bar_0) / SE
    _add_omml_equation(
        doc,
        [
            _omml_r("T"),
            _omml_r(" = "),
            _omml_frac(
                [
                    _omml_sub([_omml_acc([_omml_r("y")], "\u0304")], [_omml_r("1", italic=False)]),
                    _omml_r(" − "),
                    _omml_sub([_omml_acc([_omml_r("y")], "\u0304")], [_omml_r("0", italic=False)]),
                ],
                [_omml_r("SE", italic=False)],
            ),
        ],
        6,
    )
    _add_styled(
        doc,
        "ParaContinue",
        "We also evaluate explicit operating-curve variants (`τ ∈ {0, 1, 2}`) and a physics-informed scale probe (`C_adaptive_scale_probe`) "
        "that rescales γ analytically by mean(w)/rms(w) (under mean scaling), 3.0/mean(w) (unscaled), or 0.85 (RMS). Control policies D (`D_probe_reuse`, "
        "`D_probe_retune`) reuse Policy C's exact probe RNG seeds to isolate decision value from probe exposure. Zero-shot selector `C_feature_selector` checks "
        "whether graph CV(w) exceeds a validation-locked threshold at zero shot cost using Common Random Numbers (CRN) matched bit-for-bit to A or B. "
        "Post-hoc `O_oracle_retune` samples all B shots at exact per-graph depth-p optimal angles computed on dual RTX 3080 Ti GPUs, while classical baselines E "
        "record uniform sampling (B draws) and multi-start 1-flip local search at 1× and 4× evaluation caps separately from quantum shots.",
    )

    _add_styled(doc, "Head2", "Hardware Verification and Day-7 Saturation Gate")
    _add_styled(
        doc,
        "PostHeadPara",
        "Simulations executed on an AMD Ryzen Threadripper PRO 5955WX (16 cores, 128 GB RAM) paired with two NVIDIA GeForce RTX 3080 Ti GPUs (12 GB VRAM each). "
        "A PyTorch float64/complex128 statevector engine was cross-validated against independent Qiskit Statevector circuits on 16-node 3-regular graphs, "
        "matching probabilities to 4.34 x 10^-18 (8/8 unit and CRN-parity tests passed). Every stage used atomic JSON checkpoints (`fsync` + `os.replace`) "
        "with Blake2b stream-isolated seeds. Following our preregistered seven-day pilot (n in {12, 16}, p in {1, 2}, B in {256, 1,024}, 4,608 validation + "
        "5,184 test runs), both A_transfer and B_retune exceeded 97.2% optimum attainment at n = 16, p = 2, B = 1,024—triggering the Day-7 saturation gate. "
        "We therefore ran a 20-qubit follow-up pilot (`pilot_n20`: 1,224 runs in 2.2 min on dual GPUs), confirming non-saturated headroom (75.0% for A_transfer "
        "and 83.3% for B_retune on target_shift) before locking confirmation at n = 20, p = 2, B = 1,024.",
    )

    # Section 3: Results
    _add_styled(doc, "Head1", "Results")
    _add_styled(doc, "Head2", "External Literature Baselines and Objective Mismatch")
    _add_styled(
        doc,
        "PostHeadPara",
        f"Before opening locked test splits, we verified consistency with three external baselines. Reproducing Shaydulin et al. [cite:shaydulin2023transfer] "
        f"at 16 qubits (p = 2) under heavy-tail shift raised the exact expected approximation ratio from {payload['p_16_none']:.4f} (unscaled) and "
        f"{payload['p_16_mean']:.4f} (mean-scaled) to {payload['p_16_rms']:.4f} (RMS-scaled). Reproducing shot-limited COBYLA tuning following Hao et al. "
        "[cite:hao2025endtoend] (adapted to fixed B = 1,024 with all tuning shots eligible for best-cut tracking) improved exact expected approximation ratios "
        "on all five tested scale-and-heavy instances (+0.0013 to +0.0201), yet best-of-1,024 cut gaps were unchanged on four instances and 0.067 pp worse on "
        "the fifth, directly illustrating the divergence between expected-energy optimization and best-shot tail selection.",
    )

    _add_styled(doc, "Head2", "Locked 20-Qubit Confirmation Under Mean Scaling")
    _add_styled(
        doc,
        "PostHeadPara",
        "Table 1 summarizes the locked confirmation study (60 unseen 20-node topologies x 2 distributions x 5 replicates = 300 runs per policy per "
        "distribution; 3,200 validation + 5,400 test runs executed across cuda:0 and cuda:1 in 8.0 min total). On source graphs, validation-selected "
        "transfer (`transfer_scaled` beat `linear_ramp` in ties) and all adaptive policies achieved 98.7%–100.0% optimum attainment. Under target_shift "
        "{1, 9}, direct transfer yielded a mean gap of 0.422% (74.0% optimum hit), validation-selected B_retune (coord_search, 25% tuning share) yielded "
        "0.416% (70.7% hit), and C_adaptive (tau = 2.0 locked on source validation) triggered retuning on only 2.7% of runs, yielding 0.423% (72.3% hit).",
    )
    _add_booktabs_table(
        doc,
        1,
        "Locked 20-qubit confirmation results (n = 20, p = 2, B = 1,024, mean scaling; 300 runs per policy per distribution). Exact uniform optimum hit bounds are 0.37% (source) and 0.53% (target_shift).",
        ["Policy", "Source Gap (%)", "Source Hit", "Target Gap (%)", "Target Hit", "Retune Rate", "Shots to 99%"],
        payload["t1_rows"],
        [1.98, 0.66, 0.64, 0.68, 0.64, 0.66, 0.74],
        left_cols=(0,),
        font_size=7.8,
    )
    _add_styled(
        doc,
        "Para",
        f"Topology-clustered paired bootstrap (10,000 resamples over 60 topologies) establishes a narrow null effect for generic online probing: "
        f"relative to the validation-selected fixed baseline (B_retune), C_adaptive changed mean gap by {c_pri['mean_diff_pp']:+.3f} pp "
        f"(95% CI [{c_pri['ci_low_pp']:+.3f}, {c_pri['ci_high_pp']:+.3f}] pp; half-width {c_pri['half_width_pp']:.3f} pp, far tighter than the 0.50 pp design "
        f"precision target). Against A_transfer, the paired difference was -0.002 pp (95% CI [-0.091, +0.090] pp). By contrast, the zero-shot classical "
        f"CV selector (`C_feature_selector`) achieved {c_f_ts['mean_gap_pct']:.3f}% gap ({c_f_ts['hit_opt_rate']*100:.1f}% hit), outperforming C_adaptive by "
        f"{abs(c_fc['mean_diff_pp']):.3f} pp (95% CI [{c_fc['ci_low_pp']:+.3f}, {c_fc['ci_high_pp']:+.3f}] pp) without spending any probe shots. "
        "Across deployment horizons H in {1, 10, 100} graphs, offline bank calibration (3,520 graph evaluations; 36.43 s wall time) amortizes to "
        "352.0 evaluations/graph at H = 10 and 35.2 evaluations/graph at H = 100. Notably, in 7.7% of target_shift runs (7.3% source), the +/-0.1 rad "
        "probe candidate exhibited a higher sample mean than theta_0 while yielding a strictly worse best-of-batch cut, confirming mean-vs-tail inversion.",
    )

    _add_styled(doc, "Head2", "Phase Diagram Across Scaling Conventions and Heavy-Tail Shifts")
    _add_styled(
        doc,
        "PostHeadPara",
        "Why did retuning fail to improve over direct transfer in the locked confirmation under {1, 9} weight shift? To separate insufficient landscape "
        "mismatch from finite-shot optimizer noise—and to eliminate random-seed variance in C_feature_selector via Common Random Numbers—we executed the "
        "extended 3x4 scaling-by-shift matrix (`scaling_shift_study`: 60 paired 20-qubit topologies, 15,300 test runs plus 240 exact per-graph 20-qubit "
        "oracles). Figure 3 and Table 2 present the complete phase diagram and oracle decomposition.",
    )
    _add_figure(
        doc,
        "fig3_phase_diagram_scaling_vs_shift.png",
        3,
        "Phase diagram of mean relative MaxCut gap g (%) across three cost-operator scaling conventions (`mean`, `rms`, `none`) and four edge-weight "
        "distributions at 20 qubits (B = 1,024, 180 runs per bar). Retuning helps only when weight scaling leaves residual spectral mismatch (`none` or "
        "`mean` under heavy-tail shifts), whereas Shaydulin `rms` scaling equalizes transfer across all shifts.",
        "Three-panel grouped bar chart comparing mean relative gap across mean, rms, and unscaled circuits under source, target_shift, heavy_tail_shift, and scale_and_heavy_shift.",
        width=5.90,
    )
    _add_booktabs_table(
        doc,
        2,
        "Exact per-graph oracle decomposition across scaling conventions and weight shifts (20 qubits, B = 1,024, 60 paired topologies).",
        ["Scale", "Weight Shift", "A Gap (%)", "B Gap (%)", "Oracle (%)", "Headroom (pp)", "Shot Tax (pp)", "A - B (pp, 95% CI)"],
        payload["t2_rows"],
        [0.46, 1.24, 0.58, 0.58, 0.60, 0.72, 0.68, 1.14],
        left_cols=(0, 1),
        font_size=7.4,
        footnote="Note: Landscape Headroom = g(A) - g(Oracle); Finite-Shot Tuning Tax = g(B) - g(Oracle); Net Retune Gain = A - B (95% topology-clustered bootstrap CI).",
    )
    _add_figure(
        doc,
        "fig4_oracle_headroom_vs_tuning_tax.png",
        4,
        "Exact per-graph oracle decomposition comparing observed transfer (`A`) and finite-shot retuning (`B`) against exact per-graph depth-2 optimal "
        "angles (`O`, Panel A) and contrasting recoverable landscape headroom against finite-shot tuning tax (Panel B).",
        "Two-panel oracle decomposition chart contrasting recoverable landscape headroom versus finite-shot tuning tax across scaling conventions and shift regimes.",
        width=5.90,
    )
    _add_styled(
        doc,
        "Para",
        "Three regimes emerge cleanly from Table 2 and Figure 4. First, on unscaled circuits (`none`, positive control), scale-and-heavy lognormal shift "
        "causes direct transfer to collapse to 6.100% gap (2.8% optimum hit) against an oracle gap of 0.371% (+5.729 pp headroom); fixed retuning recovers "
        "+3.129 pp (95% CI [+2.353, +3.898] pp), and physics-informed `C_adaptive_scale_probe` cuts gap all the way to 1.682% (+4.418 pp, 95% CI "
        "[+3.580, +5.258] pp, improving 93.3% of topologies). Second, under `mean` scaling on `heavy_tail_shift` ({0.5, 25.5}, identical mean 3.0 to "
        "source), RMS rises from 3.32 to 8.08, raising transfer gap to 1.663%; B_retune and CRN-matched `C_feature_selector` (95.0% trigger rate) reduce "
        "gap to 0.890% (+0.773 pp, 95% CI [+0.510, +1.057] pp). Third, switching to Shaydulin `rms` scaling collapses landscape headroom to <=0.032 pp "
        "across every shift (`+0.032 pp` on target_shift, `+0.019 pp` on heavy_tail_shift, `-0.053 pp` on scale_and_heavy_shift), so the finite-shot "
        "tuning tax consistently turns net retuning negative (-0.065 to -0.088 pp).",
    )

    _add_styled(doc, "Head2", "Probe Threshold Operating Curve, Size/Budget Sensitivity, and Readout Noise")
    _add_figure(
        doc,
        "fig5_tau_and_probe_operating_curve.png",
        5,
        "Operating curve across probe decision thresholds tau in {0, 1, 2}, physics-informed `C_adaptive_scale_probe`, and CRN-matched `C_feature_selector` "
        "under `mean` scaling (Panel A: mean gap; Panel B: retune trigger rate).",
        "Two-panel operating curve of mean relative gap and retune trigger rate across probe decision thresholds tau = 0, 1, 2, scale probe, and CV feature selector.",
        width=5.90,
    )
    _add_styled(
        doc,
        "Para",
        "Figure 5 resolves why generic +/-0.1 rad probing underperformed even under heavy-tail shift: lowering tau from 2 to 0 raised the generic probe "
        "trigger rate under `mean` + `heavy_tail_shift` only from 7.8% to 23.3% (gap 1.670% to 1.585%), because a generic single-coordinate step from the "
        "source optimum rarely aligns with the spectral rescaling axis. By contrast, `C_adaptive_scale_probe` triggered 87.2% of runs and improved gap by "
        "+0.504 pp (95% CI [+0.191, +0.817] pp) over A_transfer. CRN-matched `C_feature_selector` achieved exact 0.0000 pp parity with B_retune whenever "
        "triggered (0.890% on heavy_tail_shift, 0.242% on scale_and_heavy_shift).",
    )
    _add_figure(
        doc,
        "fig6_paired_bootstrap_and_readout.png",
        6,
        "Paired topology-level bootstrap CIs across scaling conventions and shifts (Panel A, 60 topologies, 10,000 resamples) and isolated 2% "
        "independent readout bit-flip sensitivity at n = 20, B = 1,024 on target_shift (Panel B).",
        "Forest plot of paired topology-level bootstrap confidence intervals and comparison of ideal versus 2% readout bit-flip noise at 20 qubits.",
        width=5.90,
    )
    n16_256_a, n16_256_c = payload["n16_256_a"], payload["n16_256_c"]
    id_20_a, id_20_c = payload["id_20_a"], payload["id_20_c"]
    ro_20_a, ro_20_c, ro_20_b = payload["ro_20_a"], payload["ro_20_c"], payload["ro_20_b"]
    _add_styled(
        doc,
        "Para",
        f"Across the broader size/budget sensitivity matrix (3,456 validation + 7,560 ideal + 7,560 readout-noise runs), generic `C_adaptive` again "
        f"failed to clear +1.0 pp over fixed baselines at n = 12 (B = 256, 1,024, 4,096), n = 16 (B = 256: A = {n16_256_a['mean_gap_pct']:.3f}% vs "
        f"C = {n16_256_c['mean_gap_pct']:.3f}%; B = 4,096: 100.0% saturation), and n = 20 (B = 1,024). Under a separate 2% independent readout bit-flip "
        f"sensitivity model at n = 20, B = 1,024 on target_shift (Figure 6B), optimum attainment dropped from {id_20_a['hit_opt_rate']*100:.1f}% to "
        f"{ro_20_a['hit_opt_rate']*100:.1f}% for A_transfer and from {id_20_c['hit_opt_rate']*100:.1f}% to {ro_20_c['hit_opt_rate']*100:.1f}% for "
        f"C_adaptive (A - C = {ro_20_b['mean_diff_pp']:+.3f} pp, 95% CI [{ro_20_b['ci_low_pp']:+.3f}, {ro_20_b['ci_high_pp']:+.3f}] pp), showing that "
        "measurement noise further penalizes small-batch probe decisions.",
    )

    # Section 4: Discussion and Practical Decision Rules
    _add_styled(doc, "Head1", "Discussion and Practical Decision Rules")
    _add_styled(
        doc,
        "PostHeadPara",
        "Our results align with recent evidence that adaptive measurement-allocation rules seldom repay their own sampling tax when a problem already "
        "possesses a strong fixed policy or free classical diagnostics. Extending strict train-and-test shot accounting from kernel classification to "
        "combinatorial QAOA optimization reveals two actionable engineering rules. First, practitioners should always apply Shaydulin RMS weight "
        "rescaling [cite:shaydulin2023transfer,sureshbabu2024weighted] before considering online retuning: RMS scaling collapses recoverable landscape "
        "headroom to <=0.032 pp even under extreme {0.5, 25.5} and lognormal shifts, making direct transfer strictly superior to paying a 256-shot "
        "tuning tax under B = 1,024. Second, when only mean normalization or unscaled hardware Hamiltonians are used, per-instance retuning should be "
        "triggered either from zero-shot classical edge-weight statistics (CV(w)) or via a physics-informed scale probe rather than generic coordinate "
        "perturbations. We also note why `B_retune` (0.890%) slightly outperformed `O_oracle_retune` (1.158%) on `mean` + `heavy_tail_shift`: the oracle "
        "optimizes expected cut E[C_G(z)], whereas finite-shot exploration samples adjacent slightly broader distributions that occasionally yield higher "
        "best-of-B extreme cuts—reinforcing that expected energy and best-shot tail quality are distinct objectives.",
    )
    _add_styled(
        doc,
        "Para",
        "Several limitations bound generalization. Our experiments cover ideal and independent-readout-noise simulations on 3-regular graphs up to "
        "20 qubits and depth p = 2; correlated two-qubit crosstalk [cite:almaguer2026crosstalk] or deeper multi-angle circuits [cite:herrman2022ma_qaoa,gaidai2024maqaoa] "
        "on hardware could alter the finite-shot tuning tax. Classical 1-flip local search at 1,024 evaluations also outperforms shallow depth-2 QAOA on "
        "20-node instances (0.173% vs 0.318%–0.422%), underscoring that small-qubit studies benchmark QAOA shot-allocation decisions rather than quantum "
        "speedup. Within that operational scope, strict fixed-shot accounting paired with exact per-graph oracles cleanly settles when QAOA retuning is worth its cost.",
    )

    # Acknowledgments and References
    _add_styled(doc, "AckHead", "ACKNOWLEDGMENTS")
    _add_styled(
        doc,
        "AckPara",
        "All graph manifests, locked configurations, atomic measurement ledgers, exact 20-qubit oracle tables, analysis scripts, draw.io figure sources, "
        "and reproducible Jupyter notebooks are archived in the public repository https://github.com/haejoon06/fixed-shot-qaoa-retuning-maxcut "
        "(Release v1.0.0). The authors declare no competing interests.",
    )

    # Resolve inline [cite:...] tags strictly sequentially by order of first citation appearance
    ordered_refs = _resolve_citations_by_appearance(doc, data["refs"])

    _add_styled(doc, "ReferenceHead", "REFERENCES")
    for ref in ordered_refs:
        _add_acm_bib_entry(doc, ref)

    # Final cleanliness assertions
    all_txt = "\n".join(
        [p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells]
    )
    if "[cite:" in all_txt:
        raise AssertionError("Unresolved [cite:...] marker found in ACM DOCX")
    if "q1" in all_txt.lower():
        raise AssertionError("Forbidden 'q1' marker found in ACM DOCX")

    doc.save(str(OUT_DOCX))
    print(f"Saved ACM DOCX: {OUT_DOCX} ({len(ordered_refs)} sequentially cited references)")


def _tex_escape(s: str) -> str:
    return (
        s.replace("\\", r"\textbackslash{}")
        .replace("&", r"\&")
        .replace("%", r"\%")
        .replace("_", r"\_")
        .replace("#", r"\#")
        .replace("{", r"\{")
        .replace("}", r"\}")
    )


def build_acm_tex(data: dict[str, Any], payload: dict[str, Any]) -> None:
    """Emit an official acmart (acmsmall) LaTeX source matching references_article13.bib."""
    c_pri = payload["c_pri"]
    c_fc = payload["c_fc"]
    c_f_ts = payload["c_f_ts"]
    n16_256_a, n16_256_c = payload["n16_256_a"], payload["n16_256_c"]
    id_20_a, id_20_c = payload["id_20_a"], payload["id_20_c"]
    ro_20_a, ro_20_c, ro_20_b = payload["ro_20_a"], payload["ro_20_c"], payload["ro_20_b"]

    t1_tex_rows = "\n".join(
        f"    {_tex_escape(r[0])} & {r[1]} & {r[2].replace('%', r'\%')} & {r[3]} & {r[4].replace('%', r'\%')} & {r[5].replace('%', r'\%')} & {r[6]} \\\\"
        for r in payload["t1_rows"]
    )
    t2_tex_rows = "\n".join(
        f"    \\texttt{{{_tex_escape(r[0])}}} & \\texttt{{{_tex_escape(r[1])}}} & {r[2]} & {r[3]} & {r[4]} & {r[5]} & {r[6]} & {r[7]} \\\\"
        for r in payload["t2_rows"]
    )

    tex_tpl = r"""\documentclass[acmsmall,screen,review]{acmart}

\usepackage{booktabs}
\usepackage{graphicx}
\usepackage{amsmath}

\begin{document}

\title[<<SHORT_TITLE>>]{<<TITLE>>}

\author{Fajri Yanuar Shiddiq Juanda}
\authornote{Corresponding author.}
\orcid{0009-0007-8894-0265}
\email{fajriyanuar1@gmail.com}
\affiliation{%
  \institution{Informatics Engineering Study Program, Faculty of Computer Science, Universitas Buana Perjuangan Karawang}
  \city{Karawang}
  \country{Indonesia}
}

\author{Kiki Ahmad Baihaqi}
\orcid{0000-0002-2430-9235}
\affiliation{%
  \institution{Informatics Engineering Study Program, Faculty of Computer Science, Universitas Buana Perjuangan Karawang}
  \city{Karawang}
  \country{Indonesia}
}

\renewcommand{\shortauthors}{Juanda and Baihaqi}

\begin{abstract}
Parameter transfer reduces the classical optimization cost of the Quantum Approximate Optimization Algorithm (QAOA), yet practitioners facing a new weighted MaxCut instance under a strict measurement budget $B = 1{,}024$ must decide whether to spend all shots sampling at transferred angles or reserve part of the budget for per-instance angle retuning. Here we present a preregistered, zero-leakage benchmark across connected 3-regular graphs under four edge-weight shift regimes (source uniform $\{1\dots 5\}$, bimodal $\{1, 9\}$, heavy-tail $\{0.5, 25.5\}$, and combined scale-plus-heavy lognormal) and three cost-operator scaling conventions (unscaled, mean-normalized, and Shaydulin root-mean-square [RMS] normalized), totaling more than 38,500 audited simulation runs and 240 post-hoc exact 20-qubit per-graph QAOA oracles. Every purchased bitstring---including tuning and probe evaluations---is eligible for the user's running best cut. Following a seven-day pilot that revealed optimum saturation ($\ge 97.2\%$) at 16 qubits under $B = 1{,}024$, the primary confirmation was promoted to 20 qubits (60 unseen topologies, 5 replicates). Under mean scaling on bimodal $\{1, 9\}$ shift, an adaptive per-graph probe policy yielded a paired relative-gap difference of <<C_PRI_MEAN>> percentage points (pp) (95\% bootstrap CI [<<C_PRI_LOW>>, <<C_PRI_HIGH>>] pp) against validation-selected retuning, ruling out any practical $\ge 1.0$ pp advantage for generic online probing. Extending the analysis via exact per-graph oracles and a $3\times 4$ scaling-by-shift matrix reveals precisely when retuning pays off: on unscaled heavy-tail shifts, retuning cuts relative gap by $+3.13$ pp ($+4.42$ pp with a physics-informed scale probe); under mean scaling on heavy-tail $\{0.5, 25.5\}$ shifts, fixed retuning recovers $+0.773$ pp (95\% CI [$+0.510$, $+1.057$] pp). Crucially, adopting Shaydulin RMS weight normalization shrinks per-graph landscape headroom to $\le 0.032$ pp across all weight shifts, so the finite-shot tuning tax consistently exceeds recoverable gains and direct transfer remains optimal.
\end{abstract}

\begin{CCSXML}
<<CCS_XML>>
\end{CCSXML}

\ccsdesc[500]{Theory of computation~Quantum computation theory}
\ccsdesc[500]{Hardware~Quantum computation}
\ccsdesc[300]{Mathematics of computing~Combinatorial optimization}

\keywords{<<KEYWORDS_LIST>>}

\maketitle

\section{Introduction}
Variational quantum algorithms such as the Quantum Approximate Optimization Algorithm (QAOA) offer a shallow-depth candidate heuristic for combinatorial optimization on near-term quantum processors \cite{cerezo2021variational,abbas2024challenges,blekos2024review,lubinski2024benchmarks}. Early experimental demonstrations on planar hardware highlighted circuit-depth limits and compilation overhead \cite{harrigan2021nonplanar}, while subsequent theoretical and empirical studies established parameter concentration and fixed-angle conjectures on regular graphs \cite{wurtz2021fixedangle,akshay2021concentration,lotshaw2021empirical} alongside evidence of favorable scaling on structured problems \cite{shaydulin2024evidence}. For unweighted 3-regular MaxCut, angles learned on small training ensembles transfer reliably across unseen topologies \cite{galda2023similarity,qst2024maxcut}. However, practical combinatorial optimization instances carry heterogeneous, non-uniform edge weights that alter the phase-operator spectrum and deform the variational energy landscape \cite{shaydulin2023transfer,sureshbabu2024weighted,bremner2025weighted}.

A persistent gap in finite-shot QAOA benchmarking is incomplete measurement accounting. Studies frequently report expectation values or approximation ratios after offline or per-instance classical optimization while separating optimization overhead from final solution sampling \cite{arrasmith2021frugal,mohammad2024meta,optimizer2024scirep}. Yet in Weighted MaxCut, every bitstring measured from the quantum circuit---whether drawn during initial probing, COBYLA or coordinate-search tuning, or final sampling---is immediately a feasible binary partition whose exact cut value is classically computable \cite{hao2025endtoend,takabayashi2026qubo}. When a user receives a new weighted graph and has a fixed total budget of $B = 1{,}024$ circuit shots, the operationally relevant question is stark: should all $B$ shots be spent sampling directly at transferred angles, should a fixed fraction be invested in per-instance retuning, or can a cheap two-batch probe decide on a per-graph basis?

Recent literature approaches adjacent pieces of this question from complementary directions. Shaydulin et al. \cite{shaydulin2023transfer} and Sureshbabu et al. \cite{sureshbabu2024weighted} proved that root-mean-square (RMS) edge-weight rescaling aligns weighted MaxCut landscapes with unweighted centers. Hao et al. \cite{hao2025endtoend} combined rescaled parameter initialization with shot-limited COBYLA fine-tuning. In the scheduling domain, Otaru et al. \cite{otaru2026autoclave} evaluated frozen depth-2 transfer parameters under fixed sample counts relative to uniform sampling, while Azfar and Ke \cite{azfar2026linearchain} introduced linear-ramp schedules alongside iterative interpolation and CVaR objectives \cite{montanez2025linearramp,apte2026iterative,barron2024cvar}. Multi-angle ansatzes \cite{herrman2022ma_qaoa,gaidai2024maqaoa}, non-variational QRAO encodings \cite{he2025qrao}, warm-start state initializations \cite{egger2021warmstart,tate2023sdp,tate2023warmstart,warmstart2024scirep}, adiabatic and annealing-inspired schedules \cite{sack2021annealing,an2022adiabatic}, recursive variable elimination \cite{bravyi2022coloring}, surrogate online learning \cite{oleary2025surrogate}, and barren-plateau or noise limits \cite{stilck2021limitations,larocca2025barren,almaguer2026crosstalk,boulebnane2024sat} further map the design space. Nevertheless, no prior benchmark has simultaneously evaluated per-graph retune-or-reuse decisions, full inclusion of intermediate tuning shots in the best-cut objective, systematic weight-distribution shifts, zero-shot classical feature selectors, and exact per-graph oracle bounds under an identical shot budget.

This paper addresses that gap through three concrete contributions. First, we establish a preregistered, leakage-free fixed-shot benchmark protocol with strict atomic shot ledgers and topology-clustered bootstrap inference across 12, 16, and 20 qubits. Second, via a locked 20-qubit confirmation study (60 unseen topologies, 5 replicates, 10,000 bootstrap resamples), we show that generic $\pm 0.1$~rad online probing fails to beat validation-selected fixed policies (mean paired difference $-0.007$ pp, 95\% CI [$-0.119$, $+0.107$] pp) and is outperformed by a zero-shot edge-weight coefficient-of-variation selector. Third, through a $3\times 4$ scaling-by-shift phase diagram backed by 240 exact per-graph 20-qubit QAOA oracles, we identify the exact physical boundary separating retuning gains from finite-shot tuning losses: retuning succeeds when scaling fails to absorb heavy-tailed or unscaled shifts ($+0.773$ pp under mean scaling; $+3.13$ to $+4.42$ pp unscaled), whereas Shaydulin RMS scaling collapses per-graph landscape headroom below $0.032$ pp so direct transfer wins across every weight shift tested.

\section{Problem Formulation and Preregistered Protocol}
\subsection{Weighted MaxCut Objective and Circuit Convention}
For an undirected weighted graph $G = (V, E, w)$ with $|V| = n$ vertices and positive edge weights $w_{ij} > 0$, each binary assignment $z \in \{0, 1\}^n$ defines a partition with cut value:
\begin{equation}
C_G(z) = \sum_{(i,j) \in E} w_{ij} \, \mathbf{1}[z_i \ne z_j].
\end{equation}
Starting from the uniform superposition $|+\rangle^{\otimes n}$, a depth-$p$ QAOA circuit applies $p$ alternating layers of cost and mixer unitaries using the negative-exponent convention on both operators:
\begin{equation}
U_C(\gamma_\ell) = \exp\!\left(-i \gamma_\ell \tilde{H}_C\right), \quad U_M(\beta_\ell) = \exp\!\left(-i \beta_\ell \sum_{q=1}^n X_q\right),
\end{equation}
where $\tilde{H}_C$ is the diagonal cost Hamiltonian constructed from scaled weights $\tilde{w}_{ij}$. We evaluate three explicit scaling conventions: unscaled (\texttt{none}: $\tilde{w}_{ij} = w_{ij}$), mean-normalized, and Shaydulin RMS-normalized \cite{shaydulin2023transfer,sureshbabu2024weighted}:
\begin{equation}
\tilde{w}_{ij}^{\mathrm{mean}} = \frac{w_{ij}}{\mathrm{mean}(w)}, \quad \tilde{w}_{ij}^{\mathrm{rms}} = \frac{w_{ij}}{\sqrt{\mathrm{mean}(w^2)}}.
\end{equation}
Regardless of the circuit scaling convention, every measured bitstring $z_t$ is scored strictly with the original unscaled weights $w_{ij}$.

All shots $t = 1, \dots, B$ purchased by a policy---including initial probes and rejected optimization steps---update the running best cut. The primary per-graph, per-replicate outcome is the relative optimality gap:
\begin{equation}
g = \frac{C_G^* - \max_{t \le B} C_G(z_t)}{C_G^*},
\end{equation}
where $C_G^*$ is computed independently via complement-reduced $2^{n-1}$ exact enumeration (fixing bit 0 to zero) and stored in an isolated evaluation table inaccessible to all policies and optimizers. During enumeration we also record $k$, the number of distinct optimal partitions in reduced space, yielding the exact uniform random-sampling optimum attainment probability \cite{otaru2026autoclave} as a saturation diagnostic alongside the first shot reaching 99\% of $C_G^*$ (censored at $B$) \cite{takabayashi2026qubo}:
\begin{equation}
P_{\mathrm{unif}} = 1 - \left(1 - \frac{k}{2^{n-1}}\right)^B.
\end{equation}

\subsection{Graph Ensembles, Split Isolation, and Weight-Shift Regimes}
All topologies are connected, simple, 3-regular graphs deduplicated across train, validation, and test splits via Weisfeiler-Lehman hashing verified by exact graph isomorphism checks. Source weights are drawn uniformly from $\{1, 2, 3, 4, 5\}$ (theoretical mean $3.0$, RMS $3.317$, CV $\approx 0.43$). To isolate heterogeneity shift from mean shift, our primary shift (\texttt{target\_shift}) samples weights from $\{1, 9\}$ with probabilities $(0.75, 0.25)$, preserving exact mean $3.0$ while raising RMS to $4.583$ and CV to $\approx 1.15$. In the extended scaling-and-shift study, we add \texttt{heavy\_tail\_shift} ($\{0.5, 25.5\}$ with probabilities $(0.90, 0.10)$; mean $3.0$, RMS $8.078$, CV $\approx 2.50$) and \texttt{scale\_and\_heavy\_shift} (lognormal $\exp(\mathcal{N}(1.5, 1.1))$). Figure~\ref{fig:arch} illustrates the complete architecture.

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{figures/fig1_experimental_architecture.png}
  \caption{Preregistered experimental architecture rendered in draw.io (vector SVG and 300 DPI PNG). Split-isolated 3-regular topologies and four weight-shift distributions feed three cost-scaling conventions calibrated strictly on source training graphs before atomic execution and exact per-graph oracle decomposition.}
  \Description{Four-stage experimental pipeline diagram showing split-isolated 3-regular graphs, four weight-shift regimes, three scaling conventions, atomic GPU/CPU shot execution, and exact 20-qubit oracle evaluation.}
  \label{fig:arch}
\end{figure}

\subsection{Policies Compared Under Fixed Budget $B$}
Every quantum policy consumes exactly $B$ measurements logged by a deterministic \texttt{ShotBuyer} enforcing $\sum \text{shots} = B$ (Figure~\ref{fig:policies}). Policy A (\texttt{A\_transfer}) spends all $B$ shots at frozen source angles $\theta_0$ (comparing source-calibrated transfer angles against a two-parameter linear-ramp schedule \cite{azfar2026linearchain,montanez2025linearramp} during validation). Policy B (\texttt{B\_retune}) allocates a validation-selected tuning share (25\% or 50\% of $B$) to shot-limited COBYLA \cite{hao2025endtoend} or deterministic coordinate search in batches of 16 shots. Policy C (\texttt{C\_adaptive}) invests $m = B/16 = 64$ shots at $\theta_0$ and 64 at a train-selected $\pm 0.1$~rad perturbation $\theta_{\text{cand}}$, continuing local refinement (128 tuning shots + 768 final shots) iff $T > \tau$ ($\tau \in \{0, 1, 2\}$):
\begin{equation}
T = \frac{\bar{y}_1 - \bar{y}_0}{\mathrm{SE}}.
\end{equation}
We also evaluate \texttt{C\_adaptive\_scale\_probe}, control policies D (\texttt{D\_probe\_reuse}, \texttt{D\_probe\_retune}), zero-shot selector \texttt{C\_feature\_selector} based on classical $\mathrm{CV}(w)$ under Common Random Numbers (CRN), post-hoc \texttt{O\_oracle\_retune}, and classical uniform and 1-flip local search baselines.

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{figures/fig2_shot_budget_policies.png}
  \caption{Fixed-shot policy accounting architecture ($B = 1{,}024$, drawn in draw.io). Every intermediate probe and local-search measurement is eligible to contribute the user's running best cut $\max_{t \le B} C_G(z_t)$.}
  \Description{Shot allocation diagram comparing direct transfer, fixed retune, adaptive probe, probe controls, zero-shot CV selector, exact oracle, and classical baselines under B = 1,024.}
  \label{fig:policies}
\end{figure}

\subsection{Hardware Verification and Day-7 Saturation Gate}
Simulations executed on an AMD Ryzen Threadripper PRO 5955WX and dual NVIDIA GeForce RTX 3080 Ti GPUs, with our PyTorch \texttt{complex128} statevector engine verified against Qiskit to $4.34 \times 10^{-18}$ (8/8 unit tests passed). After our seven-day pilot revealed $>97.2\%$ optimum saturation at $n = 16, p = 2, B = 1{,}024$, a 20-qubit follow-up pilot confirmed non-saturated headroom (75.0\% vs.\ 83.3\% on \texttt{target\_shift}) before locking confirmation at $n = 20, p = 2, B = 1{,}024$.

\section{Results}
\subsection{External Literature Baselines and Objective Mismatch}
Reproducing Shaydulin et al. \cite{shaydulin2023transfer} at 16 qubits ($p=2$) under heavy-tail shift raised the exact expected approximation ratio from <<P16_NONE>> (unscaled) and <<P16_MEAN>> (mean-scaled) to <<P16_RMS>> (RMS-scaled). Reproducing shot-limited COBYLA tuning following Hao et al. \cite{hao2025endtoend} under fixed $B = 1{,}024$ improved expected approximation ratios on all five tested scale-and-heavy instances ($+0.0013$ to $+0.0201$), yet best-of-1,024 cut gaps were unchanged on four instances and $0.067$ pp worse on the fifth.

\subsection{Locked 20-Qubit Confirmation Under Mean Scaling}
Table~\ref{tab:conf} summarizes the locked 20-qubit confirmation study (60 unseen topologies $\times$ 2 distributions $\times$ 5 replicates). Under \texttt{target\_shift} $\{1, 9\}$, \texttt{C\_adaptive} ($\tau = 2.0$) triggered retuning on only 2.7\% of runs and yielded a paired gap difference of <<C_PRI_MEAN>> pp (95\% CI [<<C_PRI_LOW>>, <<C_PRI_HIGH>>] pp) vs.\ \texttt{B\_retune} (and $-0.002$ pp vs.\ \texttt{A\_transfer}). By contrast, zero-shot \texttt{C\_feature\_selector} achieved <<CF_GAP>>\% gap (<<CF_HIT>>\% hit), outperforming \texttt{C\_adaptive} by <<CFC_ABS>> pp (95\% CI [<<CFC_LOW>>, <<CFC_HIGH>>] pp) without probe shots.

\begin{table}[t]
  \caption{Locked 20-qubit confirmation results ($n = 20, p = 2, B = 1{,}024$, mean scaling; 300 runs per policy per distribution). Exact uniform optimum hit bounds are 0.37\% (source) and 0.53\% (target\_shift).}
  \label{tab:conf}
  \centering
  \scriptsize
  \begin{tabular}{lcccccc}
    \toprule
    Policy & Source Gap (\%) & Source Hit & Target Gap (\%) & Target Hit & Retune Rate & Shots to 99\% \\
    \midrule
<<T1_ROWS>>
    \bottomrule
  \end{tabular}
\end{table}

\subsection{Phase Diagram Across Scaling Conventions and Heavy-Tail Shifts}
Across the extended $3\times 4$ scaling-by-shift matrix (60 paired 20-qubit topologies, 15,300 test runs plus 240 exact per-graph 20-qubit oracles; Figure~\ref{fig:phase}, Table~\ref{tab:oracle}, Figure~\ref{fig:oracle}), three regimes emerge: (i) on unscaled \texttt{scale\_and\_heavy\_shift}, \texttt{B\_retune} recovers $+3.129$ pp and \texttt{C\_adaptive\_scale\_probe} recovers $+4.418$ pp (95\% CI [$+3.580$, $+5.258$] pp); (ii) under \texttt{mean} scaling on \texttt{heavy\_tail\_shift}, fixed retuning and CRN-matched \texttt{C\_feature\_selector} recover $+0.773$ pp (95\% CI [$+0.510$, $+1.057$] pp); (iii) under Shaydulin \texttt{rms} scaling, landscape headroom shrinks to $\le 0.032$ pp across all shifts so finite-shot tuning tax renders net retuning negative ($-0.065$ to $-0.088$ pp).

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{figures/fig3_phase_diagram_scaling_vs_shift.png}
  \caption{Phase diagram of mean relative MaxCut gap $g$ (\%) across three cost-operator scaling conventions (\texttt{mean}, \texttt{rms}, \texttt{none}) and four edge-weight distributions at 20 qubits ($B = 1{,}024$, 180 runs per bar).}
  \Description{Three-panel grouped bar chart showing relative MaxCut gap across scaling conventions and weight shifts.}
  \label{fig:phase}
\end{figure}

\begin{table}[t]
  \caption{Exact per-graph oracle decomposition across scaling conventions and weight shifts (20 qubits, $B = 1{,}024$, 60 paired topologies). Headroom $= g(A) - g(\text{Oracle})$; Shot Tax $= g(B) - g(\text{Oracle})$; Net Gain $= A - B$.}
  \label{tab:oracle}
  \centering
  \scriptsize
  \begin{tabular}{llcccccc}
    \toprule
    Scale & Weight Shift & A Gap (\%) & B Gap (\%) & Oracle (\%) & Headroom (pp) & Shot Tax (pp) & $A - B$ (pp, 95\% CI) \\
    \midrule
<<T2_ROWS>>
    \bottomrule
  \end{tabular}
\end{table}

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{figures/fig4_oracle_headroom_vs_tuning_tax.png}
  \caption{Exact per-graph oracle decomposition comparing observed transfer ($A$) and finite-shot retuning ($B$) against exact per-graph depth-2 optimal angles ($O$, Panel A) and contrasting recoverable landscape headroom against finite-shot tuning tax (Panel B).}
  \Description{Two-panel oracle decomposition chart comparing recoverable headroom and finite-shot tuning tax.}
  \label{fig:oracle}
\end{figure}

\subsection{Probe Threshold Operating Curve, Size/Budget Sensitivity, and Readout Noise}
Lowering $\tau$ from 2 to 0 raised the generic probe trigger rate under \texttt{mean} + \texttt{heavy\_tail\_shift} only from 7.8\% to 23.3\%, whereas \texttt{C\_adaptive\_scale\_probe} triggered 87.2\% of runs ($+0.504$ pp, 95\% CI [$+0.191$, $+0.817$] pp; Figure~\ref{fig:tau}). Across the broader size/budget sensitivity matrix and an isolated 2\% readout bit-flip noise model at $n=20, B=1{,}024$ (Figure~\ref{fig:boot}), generic probing consistently failed to gain $+1.0$ pp ($n=16, B=256$: $A = <<N16_A>>\%$ vs.\ $C = <<N16_C>>\%$; readout noise hit rate fell from <<ID20_A_HIT>>\% to <<RO20_A_HIT>>\% for $A$ and <<ID20_C_HIT>>\% to <<RO20_C_HIT>>\% for $C$, $A-C = <<RO20_DIFF>>$ pp).

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{figures/fig5_tau_and_probe_operating_curve.png}
  \caption{Operating curve across probe decision thresholds $\tau \in \{0, 1, 2\}$, physics-informed \texttt{C\_adaptive\_scale\_probe}, and CRN-matched \texttt{C\_feature\_selector} under \texttt{mean} scaling.}
  \Description{Two-panel operating curve of mean relative gap and retune trigger rate across tau thresholds and scale probe.}
  \label{fig:tau}
\end{figure}

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{figures/fig6_paired_bootstrap_and_readout.png}
  \caption{Paired topology-level bootstrap CIs across scaling conventions and shifts (Panel A) and isolated 2\% independent readout bit-flip sensitivity at $n = 20, B = 1{,}024$ on \texttt{target\_shift} (Panel B).}
  \Description{Forest plot of paired bootstrap CIs and 2\% readout noise sensitivity chart.}
  \label{fig:boot}
\end{figure}

\section{Discussion and Practical Decision Rules}
Our findings yield two practical rules for fixed-shot weighted MaxCut QAOA. First, always apply Shaydulin RMS weight rescaling \cite{shaydulin2023transfer,sureshbabu2024weighted} before considering online retuning: RMS scaling shrinks per-graph landscape headroom to $\le 0.032$ pp, making direct transfer strictly optimal under $B = 1{,}024$. Second, when unscaled or mean-normalized circuits are mandated, trigger retuning via zero-shot classical $\mathrm{CV}(w)$ diagnostics or a physics-informed scale probe rather than generic coordinate perturbations. Limitations include restriction to 3-regular graphs up to $n = 20$ at $p = 2$, uncorrelated readout noise rather than full two-qubit crosstalk \cite{almaguer2026crosstalk}, and the fact that multi-angle circuits \cite{herrman2022ma_qaoa,gaidai2024maqaoa} could change finite-shot tuning costs.

\begin{acks}
All graph manifests, locked configurations, atomic measurement ledgers, exact 20-qubit oracle tables, analysis scripts, draw.io figure sources, and reproducible Jupyter notebooks are archived in the public repository \url{https://github.com/haejoon06/fixed-shot-qaoa-retuning-maxcut} (Release v1.0.0). The authors declare no competing interests.
\end{acks}

% Sequential citation-order numbering (switch to ACM-Reference-Format if TAPS requires alphabetical at production)
\bibliographystyle{unsrt}
\bibliography{references_article13}

\end{document}
"""
    replacements = {
        "<<SHORT_TITLE>>": SHORT_TITLE,
        "<<TITLE>>": TITLE,
        "<<CCS_XML>>": CCS_XML,
        "<<KEYWORDS_LIST>>": KEYWORDS_LIST,
        "<<C_PRI_MEAN>>": f"{c_pri['mean_diff_pp']:+.3f}",
        "<<C_PRI_LOW>>": f"{c_pri['ci_low_pp']:+.3f}",
        "<<C_PRI_HIGH>>": f"{c_pri['ci_high_pp']:+.3f}",
        "<<P16_NONE>>": f"{payload['p_16_none']:.4f}",
        "<<P16_MEAN>>": f"{payload['p_16_mean']:.4f}",
        "<<P16_RMS>>": f"{payload['p_16_rms']:.4f}",
        "<<CF_GAP>>": f"{c_f_ts['mean_gap_pct']:.3f}",
        "<<CF_HIT>>": f"{c_f_ts['hit_opt_rate']*100:.1f}",
        "<<CFC_ABS>>": f"{abs(c_fc['mean_diff_pp']):.3f}",
        "<<CFC_LOW>>": f"{c_fc['ci_low_pp']:+.3f}",
        "<<CFC_HIGH>>": f"{c_fc['ci_high_pp']:+.3f}",
        "<<T1_ROWS>>": t1_tex_rows,
        "<<T2_ROWS>>": t2_tex_rows,
        "<<N16_A>>": f"{n16_256_a['mean_gap_pct']:.3f}",
        "<<N16_C>>": f"{n16_256_c['mean_gap_pct']:.3f}",
        "<<ID20_A_HIT>>": f"{id_20_a['hit_opt_rate']*100:.1f}",
        "<<RO20_A_HIT>>": f"{ro_20_a['hit_opt_rate']*100:.1f}",
        "<<ID20_C_HIT>>": f"{id_20_c['hit_opt_rate']*100:.1f}",
        "<<RO20_C_HIT>>": f"{ro_20_c['hit_opt_rate']*100:.1f}",
        "<<RO20_DIFF>>": f"{ro_20_b['mean_diff_pp']:+.3f}",
    }
    tex = tex_tpl
    for k, v in replacements.items():
        tex = tex.replace(k, v)
    OUT_TEX.write_text(tex, encoding="utf-8")
    print(f"Saved ACM LaTeX: {OUT_TEX}")


def build_acm_cover_letter() -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Inches(8.5)
    sec.page_height = Inches(11.0)
    sec.top_margin = Inches(0.85)
    sec.bottom_margin = Inches(0.85)
    sec.left_margin = Inches(0.95)
    sec.right_margin = Inches(0.95)

    for line, bold, sa in [
        ("December 8, 2026", False, 10),
        ("Editorial Office\nACM Transactions on Quantum Computing (ACM)", True, 12),
        (f"Subject: Submission of Original Research Article — \"{TITLE}\"", True, 10),
        ("Dear Editor,", False, 8),
        (
            "Please consider our original research manuscript, \"When Is It Worth Retuning QAOA? A Fixed-Shot Benchmark for Weighted MaxCut Under "
            "Weight Distribution Shift,\" by Fajri Yanuar Shiddiq Juanda and Kiki Ahmad Baihaqi, for publication in ACM Transactions on Quantum Computing "
            "(TQC) under the standard subscription (zero-APC) publishing track.",
            False,
            8,
        ),
        (
            "In shot-limited QAOA deployments, practitioners facing an unseen weighted graph under a fixed total shot budget (B = 1,024) must decide "
            "whether to spend all measurements sampling at transferred parameters or invest part of the budget in per-instance angle retuning. Unlike "
            "prior evaluations that separate optimization overhead from final sampling, our preregistered benchmark counts every purchased measurement—"
            "including probe and optimization shots—toward the user's running best cut. Across 12–20 qubits, four edge-weight shift distributions, three "
            "cost-operator scaling conventions, and 240 post-hoc exact per-graph 20-qubit oracles, we establish a sharp operational boundary: retuning "
            "yields substantial gains only under unscaled or mean-normalized heavy-tail shifts, whereas Shaydulin RMS weight rescaling shrinks recoverable "
            "landscape headroom below 0.032 percentage points, rendering direct transfer superior without online tuning.",
            False,
            8,
        ),
        (
            "The manuscript has been prepared in the official ACM primary article template (`acmsmall` single-column submission workflow) complete with "
            "ACM CCS Concepts metadata, sequentially numbered bibliography ordered by citation appearance (39 CrossRef-verified 2021–2026 references, including six from ACM Transactions on Quantum Computing), native Word OMML equations, booktabs tables, and "
            "vector SVG / 300 DPI PNG figures (including draw.io architecture diagrams). Complete reproducible code, manifests, exact oracle tables, and notebooks are publicly archived at https://github.com/haejoon06/fixed-shot-qaoa-retuning-maxcut. This work is original, has not been published elsewhere, and is not "
            "under consideration by any other venue. All authors approve the submission and declare no competing interests.",
            False,
            12,
        ),
        ("Sincerely,", False, 14),
        (
            "Fajri Yanuar Shiddiq Juanda (Corresponding Author)\n"
            "Informatics Engineering Study Program, Faculty of Computer Science\n"
            "Universitas Buana Perjuangan Karawang, Karawang, Indonesia\n"
            "ORCID: 0009-0007-8894-0265 | Email: fajriyanuar1@gmail.com",
            False,
            4,
        ),
    ]:
        p = doc.add_paragraph(line)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY if len(line) > 120 else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after = Pt(sa)
        for r in p.runs:
            r.font.name = "Times New Roman"
            r.font.size = Pt(10.5)
            r.bold = bold
            r.font.color.rgb = RGBColor.from_string("0F172A")

    doc.save(str(COVER_DOCX))
    print(f"Saved ACM Cover Letter DOCX: {COVER_DOCX}")


def export_pdfs_via_word() -> None:
    ps_script = f"""
$ErrorActionPreference = 'Stop'
$Word = New-Object -ComObject Word.Application
$Word.DisplayAlerts = 0
$Word.AutomationSecurity = 3
try {{
    foreach ($pair in @(
        @('{OUT_DOCX}', '{OUT_PDF}'),
        @('{COVER_DOCX}', '{COVER_PDF}')
    )) {{
        $doc = $Word.Documents.Open($pair[0], $false, $true, $false)
        $pages = $doc.ComputeStatistics(2)
        $omaths = $doc.OMaths.Count
        $doc.ExportAsFixedFormat($pair[1], 17)
        $doc.Close([ref]0)
        Write-Output "Exported PDF: $($pair[1]) | Pages=$pages | OMaths=$omaths"
    }}
}} finally {{
    $Word.Quit()
}}
"""
    subprocess.check_call(["powershell", "-NoProfile", "-Command", ps_script], timeout=120)


def main() -> None:
    data = _load_data()
    payload = _build_text_payload(data)
    build_acm_docx(data, payload)
    build_acm_tex(data, payload)
    build_acm_cover_letter()
    export_pdfs_via_word()


if __name__ == "__main__":
    main()
