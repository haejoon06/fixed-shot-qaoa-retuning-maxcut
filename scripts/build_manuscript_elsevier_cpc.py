"""Build Elsevier Computer Physics Communications (CPC) submission package:
- Article13_Elsevier_CPC_Manuscript.{docx,pdf,tex}
- Article13_Elsevier_CPC_Highlights.{docx,pdf}
- Article13_Elsevier_CPC_Declaration_of_Interest.{docx,pdf}
- Article13_Elsevier_CPC_Cover_Letter.{docx,pdf}
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pandas as pd
from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
ARTICLE_DIR = ROOT / "article"
FIG_DIR = ARTICLE_DIR / "figures"
CPC_DIR = ARTICLE_DIR / "elsevier_cpc"
CPC_DIR.mkdir(parents=True, exist_ok=True)

OUT_DOCX = CPC_DIR / "Article13_Elsevier_CPC_Manuscript.docx"
OUT_PDF = CPC_DIR / "Article13_Elsevier_CPC_Manuscript.pdf"
OUT_TEX = CPC_DIR / "Article13_Elsevier_CPC_Manuscript.tex"
HI_DOCX = CPC_DIR / "Article13_Elsevier_CPC_Highlights.docx"
HI_PDF = CPC_DIR / "Article13_Elsevier_CPC_Highlights.pdf"
DOI_DOCX = CPC_DIR / "Article13_Elsevier_CPC_Declaration_of_Interest.docx"
DOI_PDF = CPC_DIR / "Article13_Elsevier_CPC_Declaration_of_Interest.pdf"
COVER_DOCX = CPC_DIR / "Article13_Elsevier_CPC_Cover_Letter.docx"
COVER_PDF = CPC_DIR / "Article13_Elsevier_CPC_Cover_Letter.pdf"

TITLE = "When Is It Worth Retuning QAOA? A Fixed-Shot Benchmark for Weighted MaxCut Under Weight Distribution Shift"
GITHUB_URL = "https://github.com/haejoon06/fixed-shot-qaoa-retuning-maxcut"
KEYWORDS_LIST = "QAOA; Weighted MaxCut; Parameter transfer; Finite-shot budgeting; Weight distribution shift; RMS scaling; GPU quantum simulation"

HIGHLIGHTS_BULLETS = [
    "Preregistered 38,500-run fixed-shot MaxCut QAOA benchmark with 240 20-qubit oracles",
    "All probe and tuning shots count fairly toward the running best-of-B MaxCut value",
    "Shaydulin RMS scaling shrinks retuning headroom <= 0.032 pp across weight shifts",
    "Retuning saves +0.77 to +4.42 pp only under mean-scaled or unscaled heavy shifts",
    "Zero-shot CV(w) selector & scale probe beat generic +-0.1 rad adaptive probing",
]

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _load_data() -> dict[str, Any]:
    return {
        "conf_sum": pd.read_csv(ROOT / "artifacts" / "tables" / "confirmation" / "policy_summary.csv"),
        "conf_boot": pd.read_csv(ROOT / "artifacts" / "tables" / "confirmation" / "paired_bootstrap_effects.csv"),
        "ss_dec": pd.read_csv(ROOT / "artifacts" / "tables" / "scaling_shift_study" / "oracle_headroom_decomposition.csv"),
        "ss_boot": pd.read_csv(ROOT / "artifacts" / "tables" / "scaling_shift_study" / "paired_bootstrap_effects.csv"),
        "sens_sum": pd.read_csv(ROOT / "artifacts" / "tables" / "sensitivity" / "policy_summary.csv"),
        "ro_sum": pd.read_csv(ROOT / "artifacts" / "tables" / "sensitivity_readout" / "policy_summary.csv"),
        "ro_boot": pd.read_csv(ROOT / "artifacts" / "tables" / "sensitivity_readout" / "paired_bootstrap_effects.csv"),
        "lit": json.loads((ROOT / "reports" / "literature_reproduction.json").read_text(encoding="utf-8")),
        "refs": json.loads((ARTICLE_DIR / "references_verified.json").read_text(encoding="utf-8")),
    }


def _row_lookup(df: pd.DataFrame, **conds) -> pd.Series:
    mask = pd.Series(True, index=df.index)
    for k, v in conds.items():
        mask &= df[k] == v
    sub = df[mask]
    if len(sub) != 1:
        raise KeyError(f"Expected 1 row for {conds}, found {len(sub)}")
    return sub.iloc[0]


def _font_run(run, size: float = 11.0, bold: bool | None = None, italic: bool | None = None, color: str = "0F172A") -> None:
    run.font.name = "Times New Roman"
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.get_or_add_rFonts()
    for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fonts.attrib.pop(qn(f"w:{attr}"), None)
    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{key}"), "Times New Roman")
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)


def _add_page_field(paragraph) -> None:
    run = paragraph.add_run()
    for fld_type, instr_txt in (("begin", None), (None, " PAGE "), ("separate", None), ("end", None)):
        if fld_type:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), fld_type)
            run._r.append(el)
        if instr_txt:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = instr_txt
            run._r.append(el)
    _font_run(run, size=9.5, color="475569")


# --- Native Word OMML Equation helpers ---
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
    if italic:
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


def _omml_nary(chr_val: str, sub_elems: list[etree._Element], sup_elems: list[etree._Element] | None, expr_elems: list[etree._Element]) -> etree._Element:
    nary = _m_el("nary")
    nary_pr = _m_el("naryPr")
    ch = _m_el("chr")
    ch.set(f"{{{M_NS}}}val", chr_val)
    ll = _m_el("limLoc")
    ll.set(f"{{{M_NS}}}val", "subSup")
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


def _set_cell_margins(cell, top: int = 50, start: int = 60, bottom: int = 50, end: int = 60) -> None:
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


def _set_cell_booktabs_borders(cell, top: tuple[str, str] | None = None, bottom: tuple[str, str] | None = None) -> None:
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


def _add_omml_equation(doc: Document, omath_children: list[etree._Element], number: int) -> None:
    # Borderless 2-column equation row (width=6.50 in) so equation is centered and number right-aligned cleanly
    tbl = doc.add_table(rows=1, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl.columns[0].width = Inches(5.90)
    tbl.columns[1].width = Inches(0.60)
    for cell in tbl.rows[0].cells:
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_margins(cell, 40, 10, 40, 10)
        _set_cell_booktabs_borders(cell)
    _prevent_row_split(tbl.rows[0])

    p0 = tbl.cell(0, 0).paragraphs[0]
    p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p0.paragraph_format.space_before = Pt(2)
    p0.paragraph_format.space_after = Pt(2)
    omath = _m_el("oMath")
    for ch in omath_children:
        omath.append(ch)
    p0._p.append(omath)

    p1 = tbl.cell(0, 1).paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p1.paragraph_format.space_before = Pt(2)
    p1.paragraph_format.space_after = Pt(2)
    _font_run(p1.add_run(f"({number})"), size=10.5)


def _add_heading(doc: Document, text: str, level: int = 1):
    p = doc.add_paragraph(text, style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(12 if level == 1 else 9)
    p.paragraph_format.space_after = Pt(4 if level == 1 else 3)
    sz = 12.5 if level == 1 else 11.2
    for r in p.runs:
        _font_run(r, size=sz, bold=True, color="0F172A")
    return p


def _add_body(doc: Document, text: str, first_after_head: bool = False):
    p = doc.add_paragraph(text, style="Body Text")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.space_after = Pt(5)
    if not first_after_head:
        p.paragraph_format.first_line_indent = Inches(0.20)
    for r in p.runs:
        _font_run(r, size=10.5, color="0F172A")
    return p


def _add_figure(doc: Document, filename: str, fig_num: int, caption_text: str, alt_text: str, width: float = 6.20) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    shape = p.add_run().add_picture(str(FIG_DIR / filename), width=Inches(width))
    doc_pr = shape._inline.find(qn("wp:docPr"))
    if doc_pr is not None:
        doc_pr.set("descr", alt_text)
        doc_pr.set("title", f"Fig. {fig_num}")

    cap = doc.add_paragraph(style="Caption")
    cap.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    cap.paragraph_format.space_after = Pt(7)
    _font_run(cap.add_run(f"Fig. {fig_num}. "), size=9.2, bold=True, color="0F172A")
    _font_run(cap.add_run(caption_text), size=9.2, bold=False, color="1E293B")


def _add_booktabs_table(
    doc: Document,
    table_num: int,
    title: str,
    headers: list[str],
    rows: list[list[str]],
    widths: list[float],
    left_cols: tuple[int, ...] = (0,),
    font_size: float = 8.2,
    footnote: str | None = None,
) -> None:
    assert sum(widths) <= 6.50, f"Table {table_num} width {sum(widths):.2f} exceeds 6.50 in"
    cap = doc.add_paragraph(style="Caption")
    cap.alignment = WD_ALIGN_PARAGRAPH.LEFT
    cap.paragraph_format.keep_with_next = True
    cap.paragraph_format.space_before = Pt(6)
    cap.paragraph_format.space_after = Pt(3)
    _font_run(cap.add_run(f"Table {table_num}\n"), size=9.2, bold=True, color="0F172A")
    _font_run(cap.add_run(title), size=9.2, bold=False, color="1E293B")

    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _repeat_header(table.rows[0])

    for j, (cell, text, width) in enumerate(zip(table.rows[0].cells, headers, widths)):
        cell.width = Inches(width)
        _shade_cell(cell, "F1F5F9")
        _set_cell_booktabs_borders(cell, top=("12", "1E293B"), bottom=("8", "334155"))
        _set_cell_margins(cell, top=50, start=55, bottom=50, end=55)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j in left_cols else WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        _font_run(p.add_run(str(text)), size=font_size, bold=True, color="0F172A")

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
            _set_cell_margins(cell, top=44, start=55, bottom=44, end=55)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j in left_cols else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(0)
            _font_run(p.add_run(str(val)), size=font_size, color="0F172A")

    if footnote:
        fn = doc.add_paragraph()
        fn.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        fn.paragraph_format.space_before = Pt(3)
        fn.paragraph_format.space_after = Pt(6)
        _font_run(fn.add_run(footnote), size=8.4, italic=True, color="334155")
    else:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_after = Pt(5)


def _resolve_citations_by_appearance(doc: Document, refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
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

    for p in doc.paragraphs:
        for r in p.runs:
            if "[cite:" in r.text:
                r.text = pattern.sub(repl, r.text)
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    for r in p.runs:
                        if "[cite:" in r.text:
                            r.text = pattern.sub(repl, r.text)

    missing = [r["id"] for r in refs if r["id"] not in order]
    if missing:
        raise RuntimeError(f"Uncited verified references: {missing}")
    return ordered_list


def _format_elsevier_ref(num: int, ref: dict[str, Any]) -> str:
    authors = ref["authors"]
    au_parts = []
    for a in authors[:6]:
        initials = ". ".join(tok[0] for tok in a["given"].split() if tok)
        if initials:
            initials += "."
        au_parts.append(f"{initials} {a['family']}".strip())
    if len(authors) > 6:
        au_str = f"{', '.join(au_parts)}, et al."
    else:
        au_str = ", ".join(au_parts)
    vol_str = f" {ref['volume']}" if ref.get("volume") else ""
    page_str = f" {ref['page']}" if ref.get("page") else ""
    return f"[{num}] {au_str}, {ref['title']}, {ref['journal']}{vol_str} ({ref['year']}){page_str}, https://doi.org/{ref['doi']}."


def _build_payload(data: dict[str, Any]) -> dict[str, Any]:
    conf_sum = data["conf_sum"]
    conf_boot = data["conf_boot"]
    ss_dec = data["ss_dec"]
    ss_boot = data["ss_boot"]
    sens_sum = data["sens_sum"]
    ro_sum = data["ro_sum"]
    ro_boot = data["ro_boot"]
    lit = data["lit"]

    t1_pols = [
        ("A_transfer", "A. Direct transfer (θ₀)"),
        ("B_retune", "B. Always retune (25% coord_search)"),
        ("C_adaptive", "C. Adaptive probe (τ = 2.0)"),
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
        "c_f_ts": _row_lookup(conf_sum, weight_dist="target_shift", policy="C_feature_selector"),
        "c_pri": _row_lookup(conf_boot, weight_dist="target_shift", baseline_policy="B_retune"),
        "c_fc": _row_lookup(conf_boot, weight_dist="target_shift", baseline_policy="C_feature_selector"),
        "p_16_none": lit["shaydulin_2023_rescaling_reproduction"]["results"][2]["mean_approx_ratio_none"],
        "p_16_mean": lit["shaydulin_2023_rescaling_reproduction"]["results"][2]["mean_approx_ratio_mean"],
        "p_16_rms": lit["shaydulin_2023_rescaling_reproduction"]["results"][2]["mean_approx_ratio_rms"],
        "n16_256_a": _row_lookup(sens_sum, n_nodes=16, budget=256, weight_dist="target_shift", policy="A_transfer"),
        "n16_256_c": _row_lookup(sens_sum, n_nodes=16, budget=256, weight_dist="target_shift", policy="C_adaptive"),
        "id_20_a": _row_lookup(sens_sum, n_nodes=20, budget=1024, weight_dist="target_shift", policy="A_transfer"),
        "id_20_c": _row_lookup(sens_sum, n_nodes=20, budget=1024, weight_dist="target_shift", policy="C_adaptive"),
        "ro_20_a": _row_lookup(ro_sum, n_nodes=20, budget=1024, weight_dist="target_shift", policy="A_transfer"),
        "ro_20_c": _row_lookup(ro_sum, n_nodes=20, budget=1024, weight_dist="target_shift", policy="C_adaptive"),
        "ro_20_b": _row_lookup(ro_boot, regime="n20_p2_B1024", weight_dist="target_shift", baseline_policy="A_transfer"),
        "t1_rows": t1_rows,
        "t2_rows": t2_rows,
    }


def build_cpc_docx(data: dict[str, Any], payload: dict[str, Any]) -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Inches(8.5)
    sec.page_height = Inches(11.0)
    sec.top_margin = Inches(1.0)
    sec.bottom_margin = Inches(1.0)
    sec.left_margin = Inches(1.0)
    sec.right_margin = Inches(1.0)
    sec.footer_distance = Inches(0.45)

    doc.core_properties.title = TITLE
    doc.core_properties.author = "Fajri Yanuar Shiddiq Juanda; Kiki Ahmad Baihaqi"
    doc.core_properties.keywords = KEYWORDS_LIST
    doc.core_properties.comments = "Prepared for Computer Physics Communications (Elsevier)"
    doc.core_properties.language = "en-US"

    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_page_field(footer)

    # Elsevier Title Block
    p_venue = doc.add_paragraph()
    p_venue.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_venue.paragraph_format.space_after = Pt(4)
    _font_run(p_venue.add_run("Manuscript prepared for Computer Physics Communications (Elsevier)"), size=9.0, italic=True, color="475569")

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_title.paragraph_format.space_after = Pt(8)
    _font_run(p_title.add_run(TITLE), size=14.5, bold=True)

    p_au = doc.add_paragraph()
    p_au.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_au.paragraph_format.space_after = Pt(3)
    _font_run(p_au.add_run("Fajri Yanuar Shiddiq Juanda"), size=11.0, bold=True)
    r_s1 = p_au.add_run("a,*")
    r_s1.font.superscript = True
    _font_run(r_s1, size=10.5, bold=True)
    _font_run(p_au.add_run(", Kiki Ahmad Baihaqi"), size=11.0, bold=True)
    r_s2 = p_au.add_run("a")
    r_s2.font.superscript = True
    _font_run(r_s2, size=10.5, bold=True)

    p_aff = doc.add_paragraph()
    p_aff.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_aff.paragraph_format.space_after = Pt(2)
    r_sa = p_aff.add_run("a")
    r_sa.font.superscript = True
    _font_run(r_sa, size=9.5, italic=True, color="334155")
    _font_run(
        p_aff.add_run(" Informatics Engineering Study Program, Faculty of Computer Science, Universitas Buana Perjuangan Karawang, Karawang, Indonesia"),
        size=9.5,
        italic=True,
        color="334155",
    )

    p_cor = doc.add_paragraph()
    p_cor.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_cor.paragraph_format.space_after = Pt(10)
    _font_run(
        p_cor.add_run("*Corresponding author: fajriyanuar1@gmail.com | ORCID: 0009-0007-8894-0265 (F.Y.S.J.); 0000-0002-2430-9235 (K.A.B.)"),
        size=9.0,
        color="334155",
    )

    c_pri, c_fc, c_f_ts = payload["c_pri"], payload["c_fc"], payload["c_f_ts"]

    # Abstract
    p_abs_h = doc.add_paragraph()
    p_abs_h.paragraph_format.space_after = Pt(3)
    _font_run(p_abs_h.add_run("Abstract"), size=11.5, bold=True)

    p_abs = doc.add_paragraph()
    p_abs.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_abs.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    p_abs.paragraph_format.line_spacing = 1.15
    p_abs.paragraph_format.space_after = Pt(6)
    abstract_txt = (
        "Parameter transfer reduces the classical optimization cost of the Quantum Approximate Optimization Algorithm (QAOA), "
        "yet practitioners facing a new weighted MaxCut instance under a strict measurement budget B = 1,024 must decide whether to spend "
        "all shots sampling at transferred angles or reserve part of the budget for per-instance angle retuning. Here we present a "
        "preregistered, zero-leakage computational benchmark across connected 3-regular graphs under four edge-weight shift regimes (source uniform {1..5}, "
        "bimodal {1, 9}, heavy-tail {0.5, 25.5}, and combined scale-plus-heavy lognormal) and three cost-operator scaling conventions "
        "(unscaled, mean-normalized, and Shaydulin root-mean-square [RMS] normalized), totaling more than 38,500 audited GPU/CPU simulation runs "
        "and 240 post-hoc exact 20-qubit per-graph QAOA oracles. Every purchased bitstring—including tuning and probe evaluations—is eligible "
        "for the user's running best cut. Following a seven-day pilot that revealed optimum saturation (≥97.2%) at 16 qubits under B = 1,024, "
        "the primary confirmation was promoted to 20 qubits (60 unseen topologies, 5 replicates). Under mean scaling on bimodal {1, 9} shift, "
        f"an adaptive per-graph probe policy yielded a paired relative-gap difference of {c_pri['mean_diff_pp']:+.3f} percentage points (pp) "
        f"(95% bootstrap CI [{c_pri['ci_low_pp']:+.3f}, {c_pri['ci_high_pp']:+.3f}] pp) against validation-selected retuning, ruling out any "
        "practical ≥1.0 pp advantage for generic online probing. Extending the analysis via exact per-graph oracles and a 3×4 scaling-by-shift "
        "matrix reveals precisely when retuning pays off: on unscaled heavy-tail shifts, retuning cuts relative gap by +3.13 pp "
        "(+4.42 pp with a physics-informed scale probe); under mean scaling on heavy-tail {0.5, 25.5} shifts, fixed retuning recovers +0.773 pp "
        "(95% CI [+0.510, +1.057] pp). Crucially, adopting Shaydulin RMS weight normalization shrinks per-graph landscape headroom to ≤0.032 pp "
        "across all weight shifts, so the finite-shot tuning tax consistently exceeds recoverable gains and direct transfer remains optimal."
    )
    _font_run(p_abs.add_run(abstract_txt), size=10.0)

    p_kw = doc.add_paragraph()
    p_kw.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_kw.paragraph_format.space_after = Pt(10)
    _font_run(p_kw.add_run("Keywords: "), size=9.5, bold=True)
    _font_run(p_kw.add_run(KEYWORDS_LIST), size=9.5, italic=True)

    # Section 1
    _add_heading(doc, "1. Introduction", level=1)
    _add_body(
        doc,
        "Variational quantum algorithms such as the Quantum Approximate Optimization Algorithm (QAOA) offer a shallow-depth candidate "
        "heuristic for combinatorial optimization on near-term quantum processors [cite:cerezo2021variational,abbas2024challenges,blekos2024review,lubinski2024benchmarks]. "
        "Early experimental demonstrations on planar hardware highlighted circuit-depth limits and compilation overhead [cite:harrigan2021nonplanar], "
        "while subsequent theoretical, empirical, and high-performance GPU simulation studies established parameter concentration and fixed-angle "
        "conjectures on regular graphs [cite:wurtz2021fixedangle,akshay2021concentration,lotshaw2021empirical,willsch2022gpu,brown2026multigpu] alongside evidence "
        "of favorable scaling on structured problems [cite:shaydulin2024evidence]. For unweighted 3-regular MaxCut, angles learned on small training "
        "ensembles transfer reliably across unseen topologies [cite:galda2023similarity,qst2024maxcut]. However, practical combinatorial optimization "
        "instances carry heterogeneous, non-uniform edge weights that alter the phase-operator spectrum and deform the variational energy landscape "
        "[cite:shaydulin2023transfer,sureshbabu2024weighted,bremner2025weighted].",
        first_after_head=True,
    )
    _add_body(
        doc,
        "A persistent gap in finite-shot QAOA benchmarking is incomplete measurement accounting. Studies frequently report expectation values "
        "or approximation ratios after offline or per-instance classical optimization while separating optimization overhead from final solution sampling "
        "[cite:arrasmith2021frugal,mohammad2024meta,optimizer2024scirep]. Yet in Weighted MaxCut, every bitstring measured from the quantum circuit—whether "
        "drawn during initial probing, COBYLA or coordinate-search tuning, or final sampling—is immediately a feasible binary partition whose exact cut "
        "value is classically computable [cite:hao2025endtoend,takabayashi2026qubo]. When a user receives a new weighted graph and has a fixed total budget "
        "of B = 1,024 circuit shots, the operationally relevant question is stark: should all B shots be spent sampling directly at transferred angles, "
        "should a fixed fraction be invested in per-instance retuning, or can a cheap two-batch probe decide on a per-graph basis?",
    )
    _add_body(
        doc,
        "Recent literature approaches adjacent pieces of this question from complementary directions. Shaydulin et al. [cite:shaydulin2023transfer] and "
        "Sureshbabu et al. [cite:sureshbabu2024weighted] proved that root-mean-square (RMS) edge-weight rescaling aligns weighted MaxCut landscapes with "
        "unweighted centers. Hao et al. [cite:hao2025endtoend] combined rescaled parameter initialization with shot-limited COBYLA fine-tuning. In the "
        "scheduling domain, Otaru et al. [cite:otaru2026autoclave] evaluated frozen depth-2 transfer parameters under fixed sample counts relative to uniform "
        "sampling, while Azfar and Ke [cite:azfar2026linearchain] introduced linear-ramp schedules alongside iterative interpolation and CVaR objectives "
        "[cite:montanez2025linearramp,apte2026iterative,barron2024cvar]. Multi-angle ansatzes, gradient-filtering circuits, and tensor-network variational "
        "simulators [cite:herrman2022ma_qaoa,gaidai2024maqaoa,wu2024bridge,xu2024mpsvqe], non-variational QRAO encodings [cite:he2025qrao], warm-start "
        "initializations [cite:egger2021warmstart,tate2023sdp,tate2023warmstart,warmstart2024scirep], adiabatic and annealing schedules "
        "[cite:sack2021annealing,an2022adiabatic], recursive variable elimination [cite:bravyi2022coloring], surrogate online learning [cite:oleary2025surrogate], "
        "and barren-plateau or noise limits [cite:stilck2021limitations,larocca2025barren,almaguer2026crosstalk,boulebnane2024sat] further map the design space. "
        "Nevertheless, no prior benchmark has simultaneously evaluated per-graph retune-or-reuse decisions, full inclusion of intermediate tuning shots in the "
        "best-cut objective, systematic weight-distribution shifts, zero-shot classical feature selectors, and exact per-graph oracle bounds under an identical shot budget.",
    )
    _add_body(
        doc,
        "This paper addresses that gap through three concrete contributions. First, we establish a preregistered, leakage-free fixed-shot benchmark "
        "protocol with strict atomic shot ledgers and topology-clustered bootstrap inference across 12, 16, and 20 qubits. Second, via a locked 20-qubit "
        "confirmation study (60 unseen topologies, 5 replicates, 10,000 bootstrap resamples), we show that generic ±0.1 rad online probing fails to beat "
        "validation-selected fixed policies (mean paired difference -0.007 pp, 95% CI [-0.119, +0.107] pp) and is outperformed by a zero-shot edge-weight "
        "coefficient-of-variation selector. Third, through a 3×4 scaling-by-shift phase diagram backed by 240 exact per-graph 20-qubit QAOA oracles, we "
        "identify the exact physical boundary separating retuning gains from finite-shot tuning losses: retuning succeeds when scaling fails to absorb "
        "heavy-tailed or unscaled shifts (+0.773 pp under mean scaling; +3.13 to +4.42 pp unscaled), whereas Shaydulin RMS scaling collapses per-graph "
        "landscape headroom below 0.032 pp so direct transfer wins across every weight shift tested.",
    )

    # Section 2
    _add_heading(doc, "2. Problem formulation and preregistered protocol", level=1)
    _add_heading(doc, "2.1. Weighted MaxCut objective and circuit convention", level=2)
    _add_body(
        doc,
        "For an undirected weighted graph G = (V, E, w) with |V| = n vertices and positive edge weights w_ij > 0, each binary assignment "
        "z ∈ {0, 1}^n defines a partition with cut value (Eq. 1):",
        first_after_head=True,
    )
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
            ),
        ],
        1,
    )
    _add_body(
        doc,
        "Starting from the uniform superposition |+⟩^{⊗n}, a depth-p QAOA circuit applies p alternating layers of cost and mixer unitaries "
        "using the negative-exponent convention on both operators (Eq. 2):",
        first_after_head=True,
    )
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
                    ),
                ]
            ),
        ],
        2,
    )
    _add_body(
        doc,
        "where H̃_C is the diagonal cost Hamiltonian constructed from scaled weights w̃_ij. We evaluate three explicit scaling conventions: "
        "unscaled (`none`: w̃_ij = w_ij), mean-normalized, and Shaydulin RMS-normalized (Eq. 3) [cite:shaydulin2023transfer,sureshbabu2024weighted]:",
        first_after_head=True,
    )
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
    _add_body(
        doc,
        "Regardless of the circuit scaling convention, every measured bitstring z_t is scored strictly with the original unscaled weights w_ij. "
        "All shots t = 1, ..., B purchased by a policy—including initial probes and rejected optimization steps—update the running best cut. "
        "The primary per-graph, per-replicate outcome is the relative optimality gap (Eq. 4):",
        first_after_head=True,
    )
    _add_omml_equation(
        doc,
        [
            _omml_r("g"),
            _omml_r(" = "),
            _omml_frac(
                [
                    _omml_subsup([_omml_r("C")], [_omml_r("G")], [_omml_r("*")]),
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
    _add_body(
        doc,
        "where C_G* is computed independently via complement-reduced 2^(n−1) exact enumeration (fixing bit 0 to zero) and stored in an isolated "
        "evaluation table inaccessible to all policies and optimizers. During enumeration we also record k, the number of distinct optimal partitions "
        "in reduced space, yielding the exact uniform random-sampling optimum attainment probability (Eq. 5) [cite:otaru2026autoclave] "
        "as a saturation diagnostic alongside the first shot reaching 99% of C_G* (censored at B) [cite:takabayashi2026qubo]:",
        first_after_head=True,
    )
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

    _add_heading(doc, "2.2. Graph ensembles, split isolation, and weight-shift regimes", level=2)
    _add_body(
        doc,
        "All topologies are connected, simple, 3-regular graphs deduplicated across train, validation, and test splits via Weisfeiler-Lehman hashing "
        "verified by exact graph isomorphism checks. Source weights are drawn uniformly from {1, 2, 3, 4, 5} (theoretical mean 3.0, RMS 3.317, "
        "coefficient of variation CV ≈ 0.43). To isolate heterogeneity shift from mean shift, our primary shift (`target_shift`) samples weights "
        "from {1, 9} with probabilities (0.75, 0.25), preserving the exact theoretical mean 3.0 while raising RMS to 4.583 and CV to ≈1.15. In the "
        "extended scaling-and-shift study, we add two stronger shifts on the identical 60 test topologies: `heavy_tail_shift` ({0.5, 25.5} with "
        "probabilities (0.90, 0.10); theoretical mean 3.0, RMS 8.078, CV ≈ 2.50) and `scale_and_heavy_shift` (lognormal exp(N(1.5, 1.1)), varying "
        "both scale and tail weight). Fig. 1 illustrates the complete four-stage computational architecture.",
        first_after_head=True,
    )
    _add_figure(
        doc,
        "fig1_experimental_architecture.png",
        1,
        "Preregistered experimental architecture rendered in draw.io (vector SVG and 300 DPI PNG). Split-isolated 3-regular topologies and four "
        "weight-shift distributions feed three cost-scaling conventions calibrated strictly on source training graphs before atomic execution and "
        "exact per-graph oracle decomposition.",
        "Four-stage experimental pipeline diagram showing split-isolated 3-regular graphs, four weight-shift regimes, three scaling conventions, atomic GPU/CPU shot execution, and exact 20-qubit oracle evaluation.",
        width=6.20,
    )

    _add_heading(doc, "2.3. Policies compared under fixed budget B", level=2)
    _add_body(
        doc,
        "Every quantum policy consumes exactly B measurements logged by a deterministic ShotBuyer enforcing Σ shots = B (Fig. 2).",
        first_after_head=True,
    )
    _add_figure(
        doc,
        "fig2_shot_budget_policies.png",
        2,
        "Fixed-shot policy accounting architecture (B = 1,024, drawn in draw.io). Every intermediate probe and local-search measurement is eligible to "
        "contribute the user's running best cut max_{t≤B} C_G(z_t).",
        "Shot allocation diagram comparing direct transfer, fixed retune, adaptive probe, probe controls, zero-shot CV selector, exact oracle, and classical baselines under B = 1,024.",
        width=6.20,
    )
    _add_body(
        doc,
        "Policy A (`A_transfer`) spends all B shots at frozen source angles θ₀ (comparing source-calibrated transfer angles against a two-parameter "
        "linear-ramp schedule [cite:azfar2026linearchain,montanez2025linearramp] during validation). Policy B (`B_retune`) allocates a validation-selected "
        "tuning share (25% or 50% of B) to shot-limited COBYLA [cite:hao2025endtoend] or deterministic coordinate search in batches of 16 shots, picks "
        "the evaluated angle with the highest sample mean, and spends the remaining budget there. Policy C (`C_adaptive`) invests m = B/16 = 64 shots at "
        "θ₀ and 64 at a train-selected ±0.1 rad perturbation θ_cand, evaluates the normalized two-sample probe statistic (Eq. 6), "
        "and continues local refinement (128 remaining tuning shots + 768 final shots) iff T > τ (τ ∈ {0, 1, 2}); otherwise it spends all 896 remaining shots at θ₀:",
    )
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
    _add_body(
        doc,
        "We also evaluate explicit operating-curve variants (`τ ∈ {0, 1, 2}`) and a physics-informed scale probe (`C_adaptive_scale_probe`) "
        "that rescales γ analytically by mean(w)/rms(w) (under mean scaling), 3.0/mean(w) (unscaled), or 0.85 (RMS). Control policies D (`D_probe_reuse`, "
        "`D_probe_retune`) reuse Policy C's exact probe RNG seeds to isolate decision value from probe exposure. Zero-shot selector `C_feature_selector` checks "
        "whether graph CV(w) exceeds a validation-locked threshold at zero shot cost using Common Random Numbers (CRN) matched bit-for-bit to A or B. "
        "Post-hoc `O_oracle_retune` samples all B shots at exact per-graph depth-p optimal angles computed on dual RTX 3080 Ti GPUs, while classical baselines E "
        "record uniform sampling (B draws) and multi-start 1-flip local search at 1× and 4× evaluation caps separately from quantum shots.",
        first_after_head=True,
    )

    _add_heading(doc, "2.4. Computational implementation, solver verification, and Day-7 gate", level=2)
    _add_body(
        doc,
        "In line with GPU-accelerated QAOA and multi-GPU circuit simulator designs [cite:willsch2022gpu,brown2026multigpu], simulations executed on an "
        "AMD Ryzen Threadripper PRO 5955WX (16 cores, 128 GB RAM) paired with two NVIDIA GeForce RTX 3080 Ti GPUs (12 GB VRAM each). "
        "Our hybrid scheduler dispatches 14 CPU workers for n ≤ 12, two GPUs + 10 CPU workers for n = 16, and both GPUs concurrently (`cuda:0`, `cuda:1`) "
        "for n = 20. A PyTorch float64/complex128 statevector engine was cross-validated against independent Qiskit Statevector circuits on 16-node "
        "3-regular graphs, matching probabilities to 4.34 × 10⁻¹⁸ (8/8 unit and CRN-parity tests passed). Every stage used atomic JSON checkpoints "
        "(`fsync` + `os.replace`) with Blake2b stream-isolated seeds. Following our preregistered seven-day pilot (n ∈ {12, 16}, p ∈ {1, 2}, B ∈ {256, 1,024}, "
        "4,608 validation + 5,184 test runs), both A_transfer and B_retune exceeded 97.2% optimum attainment at n = 16, p = 2, B = 1,024—triggering the "
        "Day-7 saturation gate. We therefore ran a 20-qubit follow-up pilot (`pilot_n20`: 1,224 runs in 2.2 min on dual GPUs), confirming non-saturated "
        "headroom (75.0% for A_transfer and 83.3% for B_retune on target_shift) before locking confirmation at n = 20, p = 2, B = 1,024.",
        first_after_head=True,
    )

    # Section 3
    _add_heading(doc, "3. Results", level=1)
    _add_heading(doc, "3.1. External literature baselines and objective mismatch", level=2)
    _add_body(
        doc,
        f"Before opening locked test splits, we verified consistency with external baselines. Reproducing Shaydulin et al. [cite:shaydulin2023transfer] "
        f"at 16 qubits (p = 2) under heavy-tail shift raised the exact expected approximation ratio from {payload['p_16_none']:.4f} (unscaled) and "
        f"{payload['p_16_mean']:.4f} (mean-scaled) to {payload['p_16_rms']:.4f} (RMS-scaled). Reproducing shot-limited COBYLA tuning following Hao et al. "
        "[cite:hao2025endtoend] (adapted to fixed B = 1,024 with all tuning shots eligible for best-cut tracking) improved exact expected approximation ratios "
        "on all five tested scale-and-heavy instances (+0.0013 to +0.0201), yet best-of-1,024 cut gaps were unchanged on four instances and 0.067 pp worse on "
        "the fifth, directly illustrating the divergence between expected-energy optimization and best-shot tail selection.",
        first_after_head=True,
    )

    _add_heading(doc, "3.2. Locked 20-qubit confirmation under mean scaling", level=2)
    _add_body(
        doc,
        "Table 1 summarizes the locked confirmation study (60 unseen 20-node topologies × 2 distributions × 5 replicates = 300 runs per policy per "
        "distribution; 3,200 validation + 5,400 test runs executed across cuda:0 and cuda:1 in 8.0 min total). On source graphs, validation-selected "
        "transfer (`transfer_scaled` beat `linear_ramp` in ties) and all adaptive policies achieved 98.7%–100.0% optimum attainment. Under target_shift "
        "{1, 9}, direct transfer yielded a mean gap of 0.422% (74.0% optimum hit), validation-selected B_retune (coord_search, 25% tuning share) yielded "
        "0.416% (70.7% hit), and C_adaptive (τ = 2.0 locked on source validation) triggered retuning on only 2.7% of runs, yielding 0.423% (72.3% hit).",
        first_after_head=True,
    )
    _add_booktabs_table(
        doc,
        1,
        "Locked 20-qubit confirmation results (n = 20, p = 2, B = 1,024, mean scaling; 300 runs per policy per distribution). Exact uniform optimum hit bounds are 0.37% (source) and 0.53% (target_shift).",
        ["Policy", "Source Gap (%)", "Source Hit", "Target Gap (%)", "Target Hit", "Retune Rate", "Shots to 99%"],
        payload["t1_rows"],
        [2.20, 0.70, 0.68, 0.72, 0.68, 0.70, 0.72],
        left_cols=(0,),
        font_size=8.1,
    )
    _add_body(
        doc,
        f"Topology-clustered paired bootstrap (10,000 resamples over 60 topologies) establishes a narrow null effect for generic online probing: "
        f"relative to the validation-selected fixed baseline (B_retune), C_adaptive changed mean gap by {c_pri['mean_diff_pp']:+.3f} pp "
        f"(95% CI [{c_pri['ci_low_pp']:+.3f}, {c_pri['ci_high_pp']:+.3f}] pp; half-width {c_pri['half_width_pp']:.3f} pp, far tighter than the 0.50 pp design "
        f"precision target). Against A_transfer, the paired difference was -0.002 pp (95% CI [-0.091, +0.090] pp). By contrast, the zero-shot classical "
        f"CV selector (`C_feature_selector`) achieved {c_f_ts['mean_gap_pct']:.3f}% gap ({c_f_ts['hit_opt_rate']*100:.1f}% hit), outperforming C_adaptive by "
        f"{abs(c_fc['mean_diff_pp']):.3f} pp (95% CI [{c_fc['ci_low_pp']:+.3f}, {c_fc['ci_high_pp']:+.3f}] pp) without spending any probe shots. "
        "Across deployment horizons H ∈ {1, 10, 100} graphs, offline bank calibration (3,520 graph evaluations; 36.43 s wall time) amortizes to "
        "352.0 evaluations/graph at H = 10 and 35.2 evaluations/graph at H = 100. Notably, in 7.7% of target_shift runs (7.3% source), the ±0.1 rad "
        "probe candidate exhibited a higher sample mean than θ₀ while yielding a strictly worse best-of-batch cut, confirming mean-vs-tail inversion.",
    )

    _add_heading(doc, "3.3. Phase diagram across scaling conventions and heavy-tail shifts", level=2)
    _add_body(
        doc,
        "Why did retuning fail to improve over direct transfer in the locked confirmation under {1, 9} weight shift? To separate insufficient landscape "
        "mismatch from finite-shot optimizer noise—and to eliminate random-seed variance in C_feature_selector via Common Random Numbers—we executed the "
        "extended 3×4 scaling-by-shift matrix (`scaling_shift_study`: 60 paired 20-qubit topologies, 15,300 test runs plus 240 exact per-graph 20-qubit "
        "oracles). Fig. 3 and Table 2 present the complete phase diagram and oracle decomposition.",
        first_after_head=True,
    )
    _add_figure(
        doc,
        "fig3_phase_diagram_scaling_vs_shift.png",
        3,
        "Phase diagram of mean relative MaxCut gap g (%) across three cost-operator scaling conventions (`mean`, `rms`, `none`) and four edge-weight "
        "distributions at 20 qubits (B = 1,024, 180 runs per bar). Retuning helps only when weight scaling leaves residual spectral mismatch (`none` or "
        "`mean` under heavy-tail shifts), whereas Shaydulin `rms` scaling equalizes transfer across all shifts.",
        "Three-panel grouped bar chart comparing mean relative gap across mean, rms, and unscaled circuits under source, target_shift, heavy_tail_shift, and scale_and_heavy_shift.",
        width=6.20,
    )
    _add_booktabs_table(
        doc,
        2,
        "Exact per-graph oracle decomposition across scaling conventions and weight shifts (20 qubits, B = 1,024, 60 paired topologies).",
        ["Scale", "Weight Shift", "A Gap (%)", "B Gap (%)", "Oracle (%)", "Headroom (pp)", "Shot Tax (pp)", "A − B (pp, 95% CI)"],
        payload["t2_rows"],
        [0.48, 1.32, 0.62, 0.62, 0.64, 0.76, 0.72, 1.24],
        left_cols=(0, 1),
        font_size=7.8,
        footnote="Note: Landscape Headroom = g(A) − g(Oracle); Finite-Shot Tuning Tax = g(B) − g(Oracle); Net Retune Gain = A − B (95% topology-clustered bootstrap CI).",
    )
    _add_figure(
        doc,
        "fig4_oracle_headroom_vs_tuning_tax.png",
        4,
        "Exact per-graph oracle decomposition comparing observed transfer (`A`) and finite-shot retuning (`B`) against exact per-graph depth-2 optimal "
        "angles (`O`, Panel A) and contrasting recoverable landscape headroom against finite-shot tuning tax (Panel B).",
        "Two-panel oracle decomposition chart contrasting recoverable landscape headroom versus finite-shot tuning tax across scaling conventions and shift regimes.",
        width=6.20,
    )
    _add_body(
        doc,
        "Three regimes emerge cleanly from Table 2 and Fig. 4. First, on unscaled circuits (`none`, positive control), scale-and-heavy lognormal shift "
        "causes direct transfer to collapse to 6.100% gap (2.8% optimum hit) against an oracle gap of 0.371% (+5.729 pp headroom); fixed retuning recovers "
        "+3.129 pp (95% CI [+2.353, +3.898] pp), and physics-informed `C_adaptive_scale_probe` cuts gap all the way to 1.682% (+4.418 pp, 95% CI "
        "[+3.580, +5.258] pp, improving 93.3% of topologies). Second, under `mean` scaling on `heavy_tail_shift` ({0.5, 25.5}, identical mean 3.0 to "
        "source), RMS rises from 3.32 to 8.08, raising transfer gap to 1.663%; B_retune and CRN-matched `C_feature_selector` (95.0% trigger rate) reduce "
        "gap to 0.890% (+0.773 pp, 95% CI [+0.510, +1.057] pp). Third, switching to Shaydulin `rms` scaling collapses landscape headroom to ≤0.032 pp "
        "across every shift (`+0.032 pp` on target_shift, `+0.019 pp` on heavy_tail_shift, `-0.053 pp` on scale_and_heavy_shift), so the finite-shot "
        "tuning tax consistently turns net retuning negative (-0.065 to -0.088 pp).",
    )

    _add_heading(doc, "3.4. Probe threshold operating curve, size/budget sensitivity, and readout noise", level=2)
    _add_figure(
        doc,
        "fig5_tau_and_probe_operating_curve.png",
        5,
        "Operating curve across probe decision thresholds τ ∈ {0, 1, 2}, physics-informed `C_adaptive_scale_probe`, and CRN-matched `C_feature_selector` "
        "under `mean` scaling (Panel A: mean gap; Panel B: retune trigger rate).",
        "Two-panel operating curve of mean relative gap and retune trigger rate across probe decision thresholds tau = 0, 1, 2, scale probe, and CV feature selector.",
        width=6.20,
    )
    _add_body(
        doc,
        "Fig. 5 resolves why generic ±0.1 rad probing underperformed even under heavy-tail shift: lowering τ from 2 to 0 raised the generic probe "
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
        width=6.20,
    )
    n16_256_a, n16_256_c = payload["n16_256_a"], payload["n16_256_c"]
    id_20_a, id_20_c = payload["id_20_a"], payload["id_20_c"]
    ro_20_a, ro_20_c, ro_20_b = payload["ro_20_a"], payload["ro_20_c"], payload["ro_20_b"]
    _add_body(
        doc,
        f"Across the broader size/budget sensitivity matrix (3,456 validation + 7,560 ideal + 7,560 readout-noise runs), generic `C_adaptive` again "
        f"failed to clear +1.0 pp over fixed baselines at n = 12 (B = 256, 1,024, 4,096), n = 16 (B = 256: A = {n16_256_a['mean_gap_pct']:.3f}% vs "
        f"C = {n16_256_c['mean_gap_pct']:.3f}%; B = 4,096: 100.0% saturation), and n = 20 (B = 1,024). Under a separate 2% independent readout bit-flip "
        f"sensitivity model at n = 20, B = 1,024 on target_shift (Fig. 6B), optimum attainment dropped from {id_20_a['hit_opt_rate']*100:.1f}% to "
        f"{ro_20_a['hit_opt_rate']*100:.1f}% for A_transfer and from {id_20_c['hit_opt_rate']*100:.1f}% to {ro_20_c['hit_opt_rate']*100:.1f}% for "
        f"C_adaptive (A − C = {ro_20_b['mean_diff_pp']:+.3f} pp, 95% CI [{ro_20_b['ci_low_pp']:+.3f}, {ro_20_b['ci_high_pp']:+.3f}] pp), showing that "
        "measurement noise further penalizes small-batch probe decisions.",
    )

    # Section 4
    _add_heading(doc, "4. Discussion and practical decision rules", level=1)
    _add_body(
        doc,
        "Our results align with recent evidence that adaptive measurement-allocation rules seldom repay their own sampling tax when a problem already "
        "possesses a strong fixed policy or free classical diagnostics. Extending strict train-and-test shot accounting from kernel classification to "
        "combinatorial QAOA optimization reveals two actionable engineering rules. First, practitioners should always apply Shaydulin RMS weight "
        "rescaling [cite:shaydulin2023transfer,sureshbabu2024weighted] before considering online retuning: RMS scaling collapses recoverable landscape "
        "headroom to ≤0.032 pp even under extreme {0.5, 25.5} and lognormal shifts, making direct transfer strictly superior to paying a 256-shot "
        "tuning tax under B = 1,024. Second, when only mean normalization or unscaled hardware Hamiltonians are used, per-instance retuning should be "
        "triggered either from zero-shot classical edge-weight statistics (CV(w)) or via a physics-informed scale probe rather than generic coordinate "
        "perturbations. We also note why `B_retune` (0.890%) slightly outperformed `O_oracle_retune` (1.158%) on `mean` + `heavy_tail_shift`: the oracle "
        "optimizes expected cut E[C_G(z)], whereas finite-shot exploration samples adjacent slightly broader distributions that occasionally yield higher "
        "best-of-B extreme cuts—reinforcing that expected energy and best-shot tail quality are distinct objectives.",
        first_after_head=True,
    )
    _add_body(
        doc,
        "Several limitations bound generalization. Our experiments cover ideal and independent-readout-noise simulations on 3-regular graphs up to "
        "20 qubits and depth p = 2; correlated two-qubit crosstalk [cite:almaguer2026crosstalk] or deeper multi-angle circuits [cite:herrman2022ma_qaoa,gaidai2024maqaoa] "
        "on hardware could alter the finite-shot tuning tax. Classical 1-flip local search at 1,024 evaluations also outperforms shallow depth-2 QAOA on "
        "20-node instances (0.173% vs 0.318%–0.422%), underscoring that small-qubit studies benchmark QAOA shot-allocation decisions rather than quantum "
        "speedup. Within that operational scope, strict fixed-shot accounting paired with exact per-graph oracles cleanly settles when QAOA retuning is worth its cost.",
    )

    # Mandatory Elsevier Back Matter Statements
    _add_heading(doc, "CRediT authorship contribution statement", level=1)
    _add_body(
        doc,
        "Fajri Yanuar Shiddiq Juanda: Conceptualization, Methodology, Software, Validation, Formal analysis, Investigation, Data curation, Visualization, "
        "Writing – original draft. Kiki Ahmad Baihaqi: Conceptualization, Supervision, Validation, Writing – review & editing.",
        first_after_head=True,
    )

    _add_heading(doc, "Declaration of competing interest", level=1)
    _add_body(
        doc,
        "The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.",
        first_after_head=True,
    )

    _add_heading(doc, "Data and code availability", level=1)
    _add_body(
        doc,
        f"All graph manifests, locked configurations, atomic measurement ledgers, exact 20-qubit oracle tables, analysis scripts, draw.io figure sources, "
        f"and reproducible Jupyter notebooks are publicly archived under the MIT License at {GITHUB_URL} (Release v1.0.0).",
        first_after_head=True,
    )

    # References ordered sequentially [1]..[43] by first appearance
    ordered_refs = _resolve_citations_by_appearance(doc, data["refs"])
    _add_heading(doc, "References", level=1)
    for idx, ref in enumerate(ordered_refs, 1):
        rp = doc.add_paragraph(_format_elsevier_ref(idx, ref), style="Body Text")
        rp.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        rp.paragraph_format.left_indent = Inches(0.30)
        rp.paragraph_format.first_line_indent = Inches(-0.30)
        rp.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        rp.paragraph_format.space_after = Pt(2.8)
        for r in rp.runs:
            _font_run(r, size=9.2, color="1E293B")

    all_txt = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
    assert "[cite:" not in all_txt, "Unresolved [cite:...] marker in CPC DOCX"
    assert "q1" not in all_txt.lower(), "Forbidden 'q1' label in CPC DOCX"
    doc.save(str(OUT_DOCX))
    print(f"Saved Elsevier CPC DOCX: {OUT_DOCX} ({len(ordered_refs)} sequentially cited references)")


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


def build_cpc_tex(payload: dict[str, Any]) -> None:
    c_pri, c_fc, c_f_ts = payload["c_pri"], payload["c_fc"], payload["c_f_ts"]
    n16_256_a, n16_256_c = payload["n16_256_a"], payload["n16_256_c"]
    id_20_a, id_20_c = payload["id_20_a"], payload["id_20_c"]
    ro_20_a, ro_20_c, ro_20_b = payload["ro_20_a"], payload["ro_20_c"], payload["ro_20_b"]

    t1_tex_rows = "\n".join(
        f"    {_tex_escape(r[0].replace('θ₀', r'$\\theta_0$').replace('τ', r'$\\tau$'))} & {r[1]} & {r[2].replace('%', r'\%')} & {r[3]} & {r[4].replace('%', r'\%')} & {r[5].replace('%', r'\%')} & {r[6]} \\\\"
        for r in payload["t1_rows"]
    )
    t2_tex_rows = "\n".join(
        f"    \\texttt{{{_tex_escape(r[0])}}} & \\texttt{{{_tex_escape(r[1])}}} & {r[2]} & {r[3]} & {r[4]} & {r[5]} & {r[6]} & {r[7].replace('−', '-')} \\\\"
        for r in payload["t2_rows"]
    )

    tex_tpl = r"""\documentclass[preprint,12pt]{elsarticle}

\usepackage{amssymb,amsmath}
\usepackage{booktabs}
\usepackage{graphicx}
\usepackage{hyperref}

\journal{Computer Physics Communications}

\begin{document}

\begin{frontmatter}

\title{<<TITLE>>}

\author[ubp]{Fajri Yanuar Shiddiq Juanda\corref{cor1}}
\ead{fajriyanuar1@gmail.com}
\cortext[cor1]{Corresponding author. ORCID: 0009-0007-8894-0265}

\author[ubp]{Kiki Ahmad Baihaqi}

\affiliation[ubp]{organization={Informatics Engineering Study Program, Faculty of Computer Science, Universitas Buana Perjuangan Karawang},
            city={Karawang},
            country={Indonesia}}

\begin{abstract}
Parameter transfer reduces the classical optimization cost of the Quantum Approximate Optimization Algorithm (QAOA), yet practitioners facing a new weighted MaxCut instance under a strict measurement budget $B = 1{,}024$ must decide whether to spend all shots sampling at transferred angles or reserve part of the budget for per-instance angle retuning. Here we present a preregistered, zero-leakage computational benchmark across connected 3-regular graphs under four edge-weight shift regimes (source uniform $\{1\dots 5\}$, bimodal $\{1, 9\}$, heavy-tail $\{0.5, 25.5\}$, and combined scale-plus-heavy lognormal) and three cost-operator scaling conventions (unscaled, mean-normalized, and Shaydulin root-mean-square [RMS] normalized), totaling more than 38,500 audited GPU/CPU simulation runs and 240 post-hoc exact 20-qubit per-graph QAOA oracles. Every purchased bitstring---including tuning and probe evaluations---is eligible for the user's running best cut. Following a seven-day pilot that revealed optimum saturation ($\ge 97.2\%$) at 16 qubits under $B = 1{,}024$, the primary confirmation was promoted to 20 qubits (60 unseen topologies, 5 replicates). Under mean scaling on bimodal $\{1, 9\}$ shift, an adaptive per-graph probe policy yielded a paired relative-gap difference of <<C_PRI_MEAN>> percentage points (pp) (95\% bootstrap CI [<<C_PRI_LOW>>, <<C_PRI_HIGH>>] pp) against validation-selected retuning, ruling out any practical $\ge 1.0$ pp advantage for generic online probing. Extending the analysis via exact per-graph oracles and a $3\times 4$ scaling-by-shift matrix reveals precisely when retuning pays off: on unscaled heavy-tail shifts, retuning cuts relative gap by $+3.13$ pp ($+4.42$ pp with a physics-informed scale probe); under mean scaling on heavy-tail $\{0.5, 25.5\}$ shifts, fixed retuning recovers $+0.773$ pp (95\% CI [$+0.510$, $+1.057$] pp). Crucially, adopting Shaydulin RMS weight normalization shrinks per-graph landscape headroom to $\le 0.032$ pp across all weight shifts, so the finite-shot tuning tax consistently exceeds recoverable gains and direct transfer remains optimal.
\end{abstract}

\begin{highlights}
\item Preregistered 38,500-run fixed-shot MaxCut QAOA benchmark with 240 20-qubit oracles
\item All probe and tuning shots count fairly toward the running best-of-B MaxCut value
\item Shaydulin RMS scaling shrinks retuning headroom $\le 0.032$ pp across weight shifts
\item Retuning saves $+0.77$ to $+4.42$ pp only under mean-scaled or unscaled heavy shifts
\item Zero-shot CV(w) selector \& scale probe beat generic $\pm 0.1$ rad adaptive probing
\end{highlights}

\begin{keyword}
QAOA \sep Weighted MaxCut \sep Parameter transfer \sep Finite-shot budgeting \sep Weight distribution shift \sep RMS scaling \sep GPU quantum simulation
\end{keyword}

\end{frontmatter}

\section{Introduction}
Variational quantum algorithms such as the Quantum Approximate Optimization Algorithm (QAOA) offer a shallow-depth candidate heuristic for combinatorial optimization on near-term quantum processors \cite{cerezo2021variational,abbas2024challenges,blekos2024review,lubinski2024benchmarks}. Early experimental demonstrations on planar hardware highlighted circuit-depth limits and compilation overhead \cite{harrigan2021nonplanar}, while subsequent theoretical, empirical, and high-performance GPU simulation studies established parameter concentration and fixed-angle conjectures on regular graphs \cite{wurtz2021fixedangle,akshay2021concentration,lotshaw2021empirical,willsch2022gpu,brown2026multigpu} alongside evidence of favorable scaling on structured problems \cite{shaydulin2024evidence}. For unweighted 3-regular MaxCut, angles learned on small training ensembles transfer reliably across unseen topologies \cite{galda2023similarity,qst2024maxcut}. However, practical combinatorial optimization instances carry heterogeneous, non-uniform edge weights that alter the phase-operator spectrum and deform the variational energy landscape \cite{shaydulin2023transfer,sureshbabu2024weighted,bremner2025weighted}.

A persistent gap in finite-shot QAOA benchmarking is incomplete measurement accounting. Studies frequently report expectation values or approximation ratios after offline or per-instance classical optimization while separating optimization overhead from final solution sampling \cite{arrasmith2021frugal,mohammad2024meta,optimizer2024scirep}. Yet in Weighted MaxCut, every bitstring measured from the quantum circuit---whether drawn during initial probing, COBYLA or coordinate-search tuning, or final sampling---is immediately a feasible binary partition whose exact cut value is classically computable \cite{hao2025endtoend,takabayashi2026qubo}. When a user receives a new weighted graph and has a fixed total budget of $B = 1{,}024$ circuit shots, the operationally relevant question is stark: should all $B$ shots be spent sampling directly at transferred angles, should a fixed fraction be invested in per-instance retuning, or can a cheap two-batch probe decide on a per-graph basis?

Recent literature approaches adjacent pieces of this question from complementary directions. Shaydulin et al. \cite{shaydulin2023transfer} and Sureshbabu et al. \cite{sureshbabu2024weighted} proved that root-mean-square (RMS) edge-weight rescaling aligns weighted MaxCut landscapes with unweighted centers. Hao et al. \cite{hao2025endtoend} combined rescaled parameter initialization with shot-limited COBYLA fine-tuning. In the scheduling domain, Otaru et al. \cite{otaru2026autoclave} evaluated frozen depth-2 transfer parameters under fixed sample counts relative to uniform sampling, while Azfar and Ke \cite{azfar2026linearchain} introduced linear-ramp schedules alongside iterative interpolation and CVaR objectives \cite{montanez2025linearramp,apte2026iterative,barron2024cvar}. Multi-angle ansatzes, gradient-filtering circuits, and tensor-network variational simulators \cite{herrman2022ma_qaoa,gaidai2024maqaoa,wu2024bridge,xu2024mpsvqe}, non-variational QRAO encodings \cite{he2025qrao}, warm-start initializations \cite{egger2021warmstart,tate2023sdp,tate2023warmstart,warmstart2024scirep}, adiabatic and annealing schedules \cite{sack2021annealing,an2022adiabatic}, recursive variable elimination \cite{bravyi2022coloring}, surrogate online learning \cite{oleary2025surrogate}, and barren-plateau or noise limits \cite{stilck2021limitations,larocca2025barren,almaguer2026crosstalk,boulebnane2024sat} further map the design space. Nevertheless, no prior benchmark has simultaneously evaluated per-graph retune-or-reuse decisions, full inclusion of intermediate tuning shots in the best-cut objective, systematic weight-distribution shifts, zero-shot classical feature selectors, and exact per-graph oracle bounds under an identical shot budget.

This paper addresses that gap through three concrete contributions. First, we establish a preregistered, leakage-free fixed-shot benchmark protocol with strict atomic shot ledgers and topology-clustered bootstrap inference across 12, 16, and 20 qubits. Second, via a locked 20-qubit confirmation study (60 unseen topologies, 5 replicates, 10,000 bootstrap resamples), we show that generic $\pm 0.1$~rad online probing fails to beat validation-selected fixed policies (mean paired difference $-0.007$ pp, 95\% CI [$-0.119$, $+0.107$] pp) and is outperformed by a zero-shot edge-weight coefficient-of-variation selector. Third, through a $3\times 4$ scaling-by-shift phase diagram backed by 240 exact per-graph 20-qubit QAOA oracles, we identify the exact physical boundary separating retuning gains from finite-shot tuning losses: retuning succeeds when scaling fails to absorb heavy-tailed or unscaled shifts ($+0.773$ pp under mean scaling; $+3.13$ to $+4.42$ pp unscaled), whereas Shaydulin RMS scaling collapses per-graph landscape headroom below $0.032$ pp so direct transfer wins across every weight shift tested.

\section{Problem formulation and preregistered protocol}
\subsection{Weighted MaxCut objective and circuit convention}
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

\subsection{Graph ensembles, split isolation, and weight-shift regimes}
All topologies are connected, simple, 3-regular graphs deduplicated across train, validation, and test splits via Weisfeiler-Lehman hashing verified by exact graph isomorphism checks. Source weights are drawn uniformly from $\{1, 2, 3, 4, 5\}$ (theoretical mean $3.0$, RMS $3.317$, CV $\approx 0.43$). To isolate heterogeneity shift from mean shift, our primary shift (\texttt{target\_shift}) samples weights from $\{1, 9\}$ with probabilities $(0.75, 0.25)$, preserving exact mean $3.0$ while raising RMS to $4.583$ and CV to $\approx 1.15$. In the extended scaling-and-shift study, we add \texttt{heavy\_tail\_shift} ($\{0.5, 25.5\}$ with probabilities $(0.90, 0.10)$; mean $3.0$, RMS $8.078$, CV $\approx 2.50$) and \texttt{scale\_and\_heavy\_shift} (lognormal $\exp(\mathcal{N}(1.5, 1.1))$). Fig.~\ref{fig:arch} illustrates the complete architecture.

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{../figures/fig1_experimental_architecture.png}
  \caption{Preregistered experimental architecture rendered in draw.io (vector SVG and 300 DPI PNG).}
  \label{fig:arch}
\end{figure}

\subsection{Policies compared under fixed budget $B$}
Every quantum policy consumes exactly $B$ measurements logged by a deterministic \texttt{ShotBuyer} enforcing $\sum \text{shots} = B$ (Fig.~\ref{fig:policies}). Policy A (\texttt{A\_transfer}) spends all $B$ shots at frozen source angles $\theta_0$ (comparing source-calibrated transfer angles against a two-parameter linear-ramp schedule \cite{azfar2026linearchain,montanez2025linearramp} during validation). Policy B (\texttt{B\_retune}) allocates a validation-selected tuning share (25\% or 50\% of $B$) to shot-limited COBYLA \cite{hao2025endtoend} or deterministic coordinate search in batches of 16 shots. Policy C (\texttt{C\_adaptive}) invests $m = B/16 = 64$ shots at $\theta_0$ and 64 at a train-selected $\pm 0.1$~rad perturbation $\theta_{\text{cand}}$, continuing local refinement (128 tuning shots + 768 final shots) iff $T > \tau$ ($\tau \in \{0, 1, 2\}$):
\begin{equation}
T = \frac{\bar{y}_1 - \bar{y}_0}{\mathrm{SE}}.
\end{equation}
We also evaluate \texttt{C\_adaptive\_scale\_probe}, control policies D (\texttt{D\_probe\_reuse}, \texttt{D\_probe\_retune}), zero-shot selector \texttt{C\_feature\_selector} based on classical $\mathrm{CV}(w)$ under Common Random Numbers (CRN), post-hoc \texttt{O\_oracle\_retune}, and classical uniform and 1-flip local search baselines.

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{../figures/fig2_shot_budget_policies.png}
  \caption{Fixed-shot policy accounting architecture ($B = 1{,}024$, drawn in draw.io).}
  \label{fig:policies}
\end{figure}

\subsection{Computational implementation, solver verification, and Day-7 gate}
In line with GPU-accelerated QAOA and multi-GPU circuit simulator designs \cite{willsch2022gpu,brown2026multigpu}, simulations executed on an AMD Ryzen Threadripper PRO 5955WX and dual NVIDIA GeForce RTX 3080 Ti GPUs, with our PyTorch \texttt{complex128} statevector engine verified against Qiskit to $4.34 \times 10^{-18}$ (8/8 unit tests passed). After our seven-day pilot revealed $>97.2\%$ optimum saturation at $n = 16, p = 2, B = 1{,}024$, a 20-qubit follow-up pilot confirmed non-saturated headroom (75.0\% vs.\ 83.3\% on \texttt{target\_shift}) before locking confirmation at $n = 20, p = 2, B = 1{,}024$.

\section{Results}
\subsection{External literature baselines and objective mismatch}
Reproducing Shaydulin et al. \cite{shaydulin2023transfer} at 16 qubits ($p=2$) under heavy-tail shift raised the exact expected approximation ratio from <<P16_NONE>> (unscaled) and <<P16_MEAN>> (mean-scaled) to <<P16_RMS>> (RMS-scaled). Reproducing shot-limited COBYLA tuning following Hao et al. \cite{hao2025endtoend} under fixed $B = 1{,}024$ improved expected approximation ratios on all five tested scale-and-heavy instances ($+0.0013$ to $+0.0201$), yet best-of-1,024 cut gaps were unchanged on four instances and $0.067$ pp worse on the fifth.

\subsection{Locked 20-qubit confirmation under mean scaling}
Table~\ref{tab:conf} summarizes the locked 20-qubit confirmation study (60 unseen topologies $\times$ 2 distributions $\times$ 5 replicates). Under \texttt{target\_shift} $\{1, 9\}$, \texttt{C\_adaptive} ($\tau = 2.0$) triggered retuning on only 2.7\% of runs and yielded a paired gap difference of <<C_PRI_MEAN>> pp (95\% CI [<<C_PRI_LOW>>, <<C_PRI_HIGH>>] pp) vs.\ \texttt{B\_retune} (and $-0.002$ pp vs.\ \texttt{A\_transfer}). By contrast, zero-shot \texttt{C\_feature\_selector} achieved <<CF_GAP>>\% gap (<<CF_HIT>>\% hit), outperforming \texttt{C\_adaptive} by <<CFC_ABS>> pp (95\% CI [<<CFC_LOW>>, <<CFC_HIGH>>] pp) without probe shots.

\begin{table}[t]
  \caption{Locked 20-qubit confirmation results ($n = 20, p = 2, B = 1{,}024$, mean scaling; 300 runs per policy per distribution).}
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

\subsection{Phase diagram across scaling conventions and heavy-tail shifts}
Across the extended $3\times 4$ scaling-by-shift matrix (60 paired 20-qubit topologies, 15,300 test runs plus 240 exact per-graph 20-qubit oracles; Fig.~\ref{fig:phase}, Table~\ref{tab:oracle}, Fig.~\ref{fig:oracle}), three regimes emerge: (i) on unscaled \texttt{scale\_and\_heavy\_shift}, \texttt{B\_retune} recovers $+3.129$ pp and \texttt{C\_adaptive\_scale\_probe} recovers $+4.418$ pp (95\% CI [$+3.580$, $+5.258$] pp); (ii) under \texttt{mean} scaling on \texttt{heavy\_tail\_shift}, fixed retuning and CRN-matched \texttt{C\_feature\_selector} recover $+0.773$ pp (95\% CI [$+0.510$, $+1.057$] pp); (iii) under Shaydulin \texttt{rms} scaling, landscape headroom shrinks to $\le 0.032$ pp across all shifts so finite-shot tuning tax renders net retuning negative ($-0.065$ to $-0.088$ pp).

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{../figures/fig3_phase_diagram_scaling_vs_shift.png}
  \caption{Phase diagram of mean relative MaxCut gap $g$ (\%) across three cost-operator scaling conventions and four edge-weight distributions at 20 qubits.}
  \label{fig:phase}
\end{figure}

\begin{table}[t]
  \caption{Exact per-graph oracle decomposition across scaling conventions and weight shifts (20 qubits, $B = 1{,}024$, 60 paired topologies).}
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
  \includegraphics[width=\linewidth]{../figures/fig4_oracle_headroom_vs_tuning_tax.png}
  \caption{Exact per-graph oracle decomposition contrasting recoverable landscape headroom against finite-shot tuning tax.}
  \label{fig:oracle}
\end{figure}

\subsection{Probe threshold operating curve, size/budget sensitivity, and readout noise}
Lowering $\tau$ from 2 to 0 raised the generic probe trigger rate under \texttt{mean} + \texttt{heavy\_tail\_shift} only from 7.8\% to 23.3\%, whereas \texttt{C\_adaptive\_scale\_probe} triggered 87.2\% of runs ($+0.504$ pp, 95\% CI [$+0.191$, $+0.817$] pp; Fig.~\ref{fig:tau}). Across the broader size/budget sensitivity matrix and an isolated 2\% readout bit-flip noise model at $n=20, B=1{,}024$ (Fig.~\ref{fig:boot}), generic probing consistently failed to gain $+1.0$ pp ($n=16, B=256$: $A = <<N16_A>>\%$ vs.\ $C = <<N16_C>>\%$; readout noise hit rate fell from <<ID20_A_HIT>>\% to <<RO20_A_HIT>>\% for $A$ and <<ID20_C_HIT>>\% to <<RO20_C_HIT>>\% for $C$, $A-C = <<RO20_DIFF>>$ pp).

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{../figures/fig5_tau_and_probe_operating_curve.png}
  \caption{Operating curve across probe decision thresholds $\tau \in \{0, 1, 2\}$, physics-informed \texttt{C\_adaptive\_scale\_probe}, and CRN-matched \texttt{C\_feature\_selector}.}
  \label{fig:tau}
\end{figure}

\begin{figure}[t]
  \centering
  \includegraphics[width=\linewidth]{../figures/fig6_paired_bootstrap_and_readout.png}
  \caption{Paired topology-level bootstrap CIs across scaling conventions and shifts (Panel A) and isolated 2\% readout noise sensitivity (Panel B).}
  \label{fig:boot}
\end{figure}

\section{Discussion and practical decision rules}
Our findings yield two practical rules for fixed-shot weighted MaxCut QAOA. First, always apply Shaydulin RMS weight rescaling \cite{shaydulin2023transfer,sureshbabu2024weighted} before considering online retuning: RMS scaling shrinks per-graph landscape headroom to $\le 0.032$ pp, making direct transfer strictly optimal under $B = 1{,}024$. Second, when unscaled or mean-normalized circuits are mandated, trigger retuning via zero-shot classical $\mathrm{CV}(w)$ diagnostics or a physics-informed scale probe rather than generic coordinate perturbations. Limitations include restriction to 3-regular graphs up to $n = 20$ at $p = 2$, uncorrelated readout noise rather than full two-qubit crosstalk \cite{almaguer2026crosstalk}, and the fact that multi-angle circuits \cite{herrman2022ma_qaoa,gaidai2024maqaoa} could change finite-shot tuning costs.

\section*{CRediT authorship contribution statement}
\textbf{Fajri Yanuar Shiddiq Juanda}: Conceptualization, Methodology, Software, Validation, Formal analysis, Investigation, Data curation, Visualization, Writing -- original draft.
\textbf{Kiki Ahmad Baihaqi}: Conceptualization, Supervision, Validation, Writing -- review \& editing.

\section*{Declaration of competing interest}
The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.

\section*{Data and code availability}
All graph manifests, locked configurations, atomic measurement ledgers, exact 20-qubit oracle tables, analysis scripts, draw.io figure sources, and reproducible Jupyter notebooks are publicly archived under the MIT License at \url{<<GITHUB_URL>>} (Release v1.0.0).

\bibliographystyle{elsarticle-num}
\bibliography{../references_article13}

\end{document}
"""
    replacements = {
        "<<TITLE>>": TITLE,
        "<<GITHUB_URL>>": GITHUB_URL,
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
    print(f"Saved Elsevier CPC LaTeX: {OUT_TEX}")


def build_highlights_docx() -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11.0)
    for m in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
        setattr(sec, m, Inches(1.0))

    p_h = doc.add_paragraph()
    p_h.paragraph_format.space_after = Pt(8)
    _font_run(p_h.add_run("Highlights"), size=13.0, bold=True)

    p_t = doc.add_paragraph()
    p_t.paragraph_format.space_after = Pt(10)
    _font_run(p_t.add_run(f"Manuscript: {TITLE}\nTarget Journal: Computer Physics Communications (Elsevier)"), size=10.0, italic=True, color="334155")

    for i, bullet in enumerate(HIGHLIGHTS_BULLETS, 1):
        assert len(bullet) <= 85, f"Highlight #{i} exceeds 85 chars ({len(bullet)}): {bullet}"
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(6)
        _font_run(p.add_run(bullet), size=11.0)

    doc.save(str(HI_DOCX))
    print(f"Saved Highlights DOCX: {HI_DOCX} (max len={max(len(b) for b in HIGHLIGHTS_BULLETS)} chars)")


def build_declaration_docx() -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11.0)
    for m in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
        setattr(sec, m, Inches(1.0))

    p_h = doc.add_paragraph()
    p_h.paragraph_format.space_after = Pt(10)
    _font_run(p_h.add_run("Declaration of Interests"), size=13.0, bold=True)

    for txt, bold, sa in [
        (f"Manuscript Title: {TITLE}", True, 8),
        ("Authors: Fajri Yanuar Shiddiq Juanda; Kiki Ahmad Baihaqi", False, 12),
        (
            "☒ The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.",
            False,
            12,
        ),
        ("☐ The authors declare the following financial interests/personal relationships which may be considered as potential competing interests:", False, 18),
        ("Corresponding Author: Fajri Yanuar Shiddiq Juanda (fajriyanuar1@gmail.com)\nDate: December 8, 2026", False, 4),
    ]:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY if len(txt) > 100 else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after = Pt(sa)
        _font_run(p.add_run(txt), size=10.5, bold=bold)

    doc.save(str(DOI_DOCX))
    print(f"Saved Declaration DOCX: {DOI_DOCX}")


def build_cover_letter_docx() -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11.0)
    sec.top_margin, sec.bottom_margin = Inches(0.85), Inches(0.85)
    sec.left_margin, sec.right_margin = Inches(0.95), Inches(0.95)

    for line, bold, sa in [
        ("December 8, 2026", False, 10),
        ("Editorial Office\nComputer Physics Communications (Elsevier)", True, 12),
        (f"Subject: Submission of Original Research Article — \"{TITLE}\"", True, 10),
        ("Dear Editors,", False, 8),
        (
            "Please consider our original research manuscript, \"When Is It Worth Retuning QAOA? A Fixed-Shot Benchmark for Weighted MaxCut Under "
            "Weight Distribution Shift,\" by Fajri Yanuar Shiddiq Juanda and Kiki Ahmad Baihaqi, for publication in Computer Physics Communications "
            "under the traditional Subscription (zero-APC) publishing model.",
            False,
            8,
        ),
        (
            "In shot-limited variational quantum algorithms, practitioners running QAOA on a new weighted graph under a fixed shot budget (B = 1,024) must "
            "decide whether to spend all shots sampling at transferred angles or reserve shots for per-instance retuning. Using a preregistered hybrid "
            "dual-GPU and Threadripper CPU simulator cross-validated against Qiskit to 4.34 x 10^-18, 38,500+ atomic-checkpointed runs, and 240 exact "
            "20-qubit per-graph oracles, we decompose recoverable landscape headroom from finite-shot tuning tax across three weight-scaling conventions "
            "and four distribution shifts. We prove that Shaydulin RMS rescaling compresses landscape headroom below 0.032 percentage points, rendering "
            "direct transfer optimal, whereas unscaled or mean-normalized heavy-tail shifts benefit substantially from zero-shot CV(w) selection or physics-informed scale probing.",
            False,
            8,
        ),
        (
            "This package includes the manuscript (.docx, .pdf, and elsarticle .tex), Highlights (<=85 characters per bullet), Declaration of Interests, "
            "CRediT authorship statement, 43 CrossRef-verified references (2021–2026, sequentially ordered by citation appearance), and vector SVG / 300 DPI PNG figures "
            f"(including draw.io sources). Complete reproducible software, manifests, exact oracle tables, and notebooks are publicly archived at {GITHUB_URL} "
            "(Release v1.0.0). This manuscript is original and is not under consideration elsewhere.",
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
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY if len(line) > 120 else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after = Pt(sa)
        _font_run(p.add_run(line), size=10.5, bold=bold)

    doc.save(str(COVER_DOCX))
    print(f"Saved Cover Letter DOCX: {COVER_DOCX}")


def export_pdfs_via_word() -> None:
    pairs = [
        (OUT_DOCX, OUT_PDF),
        (HI_DOCX, HI_PDF),
        (DOI_DOCX, DOI_PDF),
        (COVER_DOCX, COVER_PDF),
    ]
    pair_literals = ",\n        ".join(f"@('{d}', '{p}')" for d, p in pairs)
    ps_script = f"""
$ErrorActionPreference = 'Stop'
$Word = New-Object -ComObject Word.Application
$Word.DisplayAlerts = 0
$Word.AutomationSecurity = 3
try {{
    foreach ($pair in @(
        {pair_literals}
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
    subprocess.check_call(["powershell", "-NoProfile", "-Command", ps_script], timeout=180)


def main() -> None:
    data = _load_data()
    payload = _build_payload(data)
    build_cpc_docx(data, payload)
    build_cpc_tex(payload)
    build_highlights_docx()
    build_declaration_docx()
    build_cover_letter_docx()
    export_pdfs_via_word()


if __name__ == "__main__":
    main()
