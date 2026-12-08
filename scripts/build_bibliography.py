"""Fetch CrossRef-verified metadata for 2021-2026 QAOA/MaxCut references and emit RIS, BibTeX, and CSL-JSON."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ARTICLE_DIR = ROOT / "article"
ARTICLE_DIR.mkdir(parents=True, exist_ok=True)

# 39 candidate DOIs strictly within 2021-2026 (verified against CrossRef API)
CANDIDATE_DOIS: list[tuple[str, str]] = [
    ("shaydulin2023transfer", "10.1145/3584706"),
    ("apte2026iterative", "10.1145/3815778"),
    ("an2022adiabatic", "10.1145/3498331"),
    ("bremner2025weighted", "10.1145/3759156"),
    ("lubinski2024benchmarks", "10.1145/3678184"),
    ("tate2023sdp", "10.1145/3549554"),
    ("willsch2022gpu", "10.1016/j.cpc.2022.108411"),
    ("brown2026multigpu", "10.1016/j.cpc.2026.110126"),
    ("wu2024bridge", "10.1016/j.cpc.2024.109117"),
    ("xu2024mpsvqe", "10.1016/j.cpc.2023.108897"),
    ("hao2025endtoend", "10.1103/24gg-7p8z"),
    ("sureshbabu2024weighted", "10.22331/q-2024-01-18-1231"),
    ("galda2023similarity", "10.3389/frqst.2023.1200975"),
    ("blekos2024review", "10.1016/j.physrep.2024.03.002"),
    ("abbas2024challenges", "10.1038/s42254-024-00770-9"),
    ("cerezo2021variational", "10.1038/s42254-021-00348-9"),
    ("shaydulin2024evidence", "10.1126/sciadv.adm6761"),
    ("egger2021warmstart", "10.22331/q-2021-06-17-479"),
    ("tate2023warmstart", "10.22331/q-2023-09-26-1121"),
    ("wurtz2021fixedangle", "10.1103/PhysRevA.104.052419"),
    ("akshay2021concentration", "10.1103/PhysRevA.104.L010401"),
    ("harrigan2021nonplanar", "10.1038/s41567-020-01105-y"),
    ("lotshaw2021empirical", "10.1007/s11128-021-03342-3"),
    ("sack2021annealing", "10.22331/q-2021-07-01-491"),
    ("herrman2022ma_qaoa", "10.1038/s41598-022-10555-8"),
    ("gaidai2024maqaoa", "10.1038/s41598-024-69643-6"),
    ("mohammad2024meta", "10.1038/s41598-024-59618-y"),
    ("optimizer2024scirep", "10.1038/s41598-024-66625-6"),
    ("warmstart2024scirep", "10.1038/s41598-023-50406-8"),
    ("he2025qrao", "10.1038/s41598-025-13543-w"),
    ("otaru2026autoclave", "10.1038/s41598-026-75912-3"),
    ("azfar2026linearchain", "10.1038/s41598-026-70696-y"),
    ("takabayashi2026qubo", "10.1038/s41598-026-73188-1"),
    ("almaguer2026crosstalk", "10.1038/s41598-026-70466-w"),
    ("oleary2025surrogate", "10.1038/s42005-025-02423-4"),
    ("montanez2025linearramp", "10.1038/s41534-025-01082-1"),
    ("barron2024cvar", "10.1038/s43588-024-00709-1"),
    ("larocca2025barren", "10.1038/s42254-025-00813-9"),
    ("stilck2021limitations", "10.1038/s41567-021-01356-3"),
    ("arrasmith2021frugal", "10.22331/q-2021-10-05-558"),
    ("boulebnane2024sat", "10.1103/PRXQuantum.5.030348"),
    ("bravyi2022coloring", "10.22331/q-2022-03-30-678"),
    ("qst2024maxcut", "10.1088/2058-9565/ad200a"),
]


def fetch_crossref(doi: str) -> dict[str, Any] | None:
    url = f"https://api.crossref.org/works/{urllib.parse.quote(doi, safe='')}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Article13Research/1.0 (mailto:fajriyanuar1@gmail.com)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload.get("message")
    except Exception as exc:
        print(f"[WARN] CrossRef failed for {doi}: {exc!r}", file=sys.stderr)
        return None


def _extract_year(msg: dict[str, Any]) -> int:
    for key in ("published-print", "published-online", "issued", "created"):
        part = msg.get(key, {})
        parts = part.get("date-parts", [])
        if parts and parts[0]:
            return int(parts[0][0])
    return 0


def _clean_text(s: str) -> str:
    return " ".join(s.replace("\n", " ").split())


def main() -> None:
    verified: list[dict[str, Any]] = []
    for citekey, doi in CANDIDATE_DOIS:
        msg = fetch_crossref(doi)
        if not msg:
            continue
        year = _extract_year(msg)
        if not (2021 <= year <= 2026):
            print(f"[SKIP] {doi} outside 2021-2026 (year={year})", file=sys.stderr)
            continue

        authors_raw = msg.get("author", [])
        authors = []
        csl_authors = []
        for a in authors_raw:
            family = _clean_text(a.get("family", ""))
            given = _clean_text(a.get("given", ""))
            if not family:
                continue
            authors.append({"family": family, "given": given})
            csl_authors.append({"family": family, "given": given})

        titles = msg.get("title", [])
        title = _clean_text(titles[0]) if titles else ""
        journals = msg.get("container-title", [])
        journal = _clean_text(journals[0]) if journals else ""
        volume = _clean_text(str(msg.get("volume", "")))
        issue = _clean_text(str(msg.get("issue", "")))
        page = _clean_text(str(msg.get("page", "") or msg.get("article-number", "")))

        if not title or not authors:
            print(f"[SKIP] {doi} incomplete metadata", file=sys.stderr)
            continue

        verified.append(
            {
                "id": citekey,
                "doi": doi,
                "year": year,
                "title": title,
                "journal": journal,
                "volume": volume,
                "issue": issue,
                "page": page,
                "authors": authors,
                "csl_authors": csl_authors,
            }
        )
        print(f"[OK] ({year}) {citekey}: {authors[0]['family']} - {journal}")

    if len(verified) < 30:
        raise RuntimeError(f"Only {len(verified)} verified 2021-2026 references found; minimum 30 required.")

    (ARTICLE_DIR / "references_verified.json").write_text(
        json.dumps(verified, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Emit RIS for Mendeley Reference Manager / Mendeley Web
    ris_lines: list[str] = []
    for ref in verified:
        ris_lines.append("TY  - JOUR")
        for a in ref["authors"]:
            ris_lines.append(f"AU  - {a['family']}, {a['given']}")
        ris_lines.append(f"PY  - {ref['year']}")
        ris_lines.append(f"TI  - {ref['title']}")
        if ref["journal"]:
            ris_lines.append(f"JO  - {ref['journal']}")
        if ref["volume"]:
            ris_lines.append(f"VL  - {ref['volume']}")
        if ref["issue"]:
            ris_lines.append(f"IS  - {ref['issue']}")
        if ref["page"]:
            ris_lines.append(f"SP  - {ref['page']}")
        ris_lines.append(f"DO  - {ref['doi']}")
        ris_lines.append(f"UR  - https://doi.org/{ref['doi']}")
        ris_lines.append("ER  -")
        ris_lines.append("")
    (ARTICLE_DIR / "references_article13.ris").write_text("\n".join(ris_lines), encoding="utf-8")

    # Emit BibTeX
    bib_lines: list[str] = []
    for ref in verified:
        au_str = " and ".join(f"{a['family']}, {a['given']}" for a in ref["authors"])
        bib_lines.append(f"@article{{{ref['id']},")
        bib_lines.append(f"  author = {{{au_str}}},")
        bib_lines.append(f"  title = {{{{{ref['title']}}}}},")
        bib_lines.append(f"  journal = {{{ref['journal']}}},")
        bib_lines.append(f"  year = {{{ref['year']}}},")
        if ref["volume"]:
            bib_lines.append(f"  volume = {{{ref['volume']}}},")
        if ref["issue"]:
            bib_lines.append(f"  number = {{{ref['issue']}}},")
        if ref["page"]:
            bib_lines.append(f"  pages = {{{ref['page']}}},")
        bib_lines.append(f"  doi = {{{ref['doi']}}},")
        bib_lines.append("}")
        bib_lines.append("")
    (ARTICLE_DIR / "references_article13.bib").write_text("\n".join(bib_lines), encoding="utf-8")

    # Emit CSL-JSON (Mendeley Cite native format)
    csl_items = []
    for ref in verified:
        item: dict[str, Any] = {
            "id": ref["id"],
            "type": "article-journal",
            "title": ref["title"],
            "container-title": ref["journal"],
            "author": ref["csl_authors"],
            "issued": {"date-parts": [[ref["year"]]]},
            "DOI": ref["doi"],
        }
        if ref["volume"]:
            item["volume"] = ref["volume"]
        if ref["issue"]:
            item["issue"] = ref["issue"]
        if ref["page"]:
            item["page"] = ref["page"]
        csl_items.append(item)
    (ARTICLE_DIR / "references_article13_csl.json").write_text(
        json.dumps(csl_items, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print(f"Verified references written: {len(verified)} (all 2021-2026)")


if __name__ == "__main__":
    main()
