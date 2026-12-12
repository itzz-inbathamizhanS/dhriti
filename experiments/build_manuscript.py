"""Build the complete Quantum Machine Intelligence (Springer Nature) manuscript
in both editable Microsoft Word (.docx) and LaTeX (.tex) formats directly from
verified experimental JSON artifacts.

Formatting standards enforced:
- Justification (WD_ALIGN_PARAGRAPH.JUSTIFY) across Abstract, Keywords,
  Acknowledgments, all body paragraphs, list items, table/figure captions,
  Statements and Declarations, and References.
- Times New Roman 10 pt body font (explicit rFonts across ascii/hAnsi/cs),
  1.15 line spacing, tab stops/indents via paragraph XML (zero leading spaces).
- Native Word OOXML Equations (<m:oMathPara>/<m:oMath>) for Eqs. (1)-(3) and
  proper mathematical Unicode symbols (no raw ASCII <=, >=, +/-, ->, Delta_F).
- Fixed-width proportional Word tables fitting within 6.7 in printable width,
  w:cantSplit row protection, and repeating w:tblHeader headers.
- Exact Springer figure caption syntax: bold 'Fig. N' with no punctuation after
  the figure number and no trailing period at the end of the caption.
- Compilable Springer Nature sn-jnl LaTeX (.tex) with native math, booktabs
  tables, \begin{itemize} lists, and 1:1 verified BibTeX citations.
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt
from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
RESULTS_PATH = ROOT / "experiments" / "results_kfold.json"
BUGS4Q_PATH = ROOT / "experiments" / "bugs4q_results.json"
FIG_DIR = ROOT / "paper" / "figures"
DOCX_OUT = ROOT / "paper" / "DHRITI_QMI_Manuscript.docx"
TEX_OUT = ROOT / "paper" / "manuscript_qmi.tex"

M_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _set_run_font(run, name: str = "Times New Roman", size_pt: float = 10.0, bold: bool | None = None, italic: bool | None = None) -> None:
    run.font.name = name
    run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = parse_xml(f'<w:rFonts {W_NS}/>')
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), name)
    rFonts.set(qn("w:hAnsi"), name)
    rFonts.set(qn("w:cs"), name)
    rFonts.set(qn("w:eastAsia"), name)


def _add_page_number_footer(section) -> None:
    """Automatic footer page numbering per Springer formatting rules."""
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = p.add_run()
    _set_run_font(run, "Times New Roman", 9.0)
    run._r.append(parse_xml(f'<w:fldChar {W_NS} w:fldCharType="begin"/>'))
    run._r.append(parse_xml(f'<w:instrText {W_NS} xml:space="preserve"> PAGE </w:instrText>'))
    run._r.append(parse_xml(f'<w:fldChar {W_NS} w:fldCharType="separate"/>'))
    run._r.append(parse_xml(f'<w:fldChar {W_NS} w:fldCharType="end"/>'))


def _set_cell_shading(cell, fill_hex: str) -> None:
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {W_NS} w:fill="{fill_hex}"/>'))


def _set_cell_margins(cell, top_dxa: int = 60, bottom_dxa: int = 60, left_dxa: int = 80, right_dxa: int = 80) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = parse_xml(
        f'<w:tcMar {W_NS}>'
        f'<w:top w:w="{top_dxa}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom_dxa}" w:type="dxa"/>'
        f'<w:left w:w="{left_dxa}" w:type="dxa"/>'
        f'<w:right w:w="{right_dxa}" w:type="dxa"/>'
        '</w:tcMar>'
    )
    tcPr.append(tcMar)


def _set_table_borders_and_layout(table, col_widths_in: list[float]) -> None:
    total_dxa = int(round(sum(col_widths_in) * 1440))
    tblPr = table._tbl.tblPr
    tblPr.append(parse_xml(f'<w:tblW {W_NS} w:w="{total_dxa}" w:type="dxa"/>'))
    tblPr.append(parse_xml(f'<w:tblLayout {W_NS} w:type="fixed"/>'))
    tblPr.append(
        parse_xml(
            f'<w:tblBorders {W_NS}>'
            '<w:top w:val="single" w:sz="8" w:space="0" w:color="1F2937"/>'
            '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="1F2937"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="D1D5DB"/>'
            '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
            '</w:tblBorders>'
        )
    )
    table.autofit = False


def _m_run(text: str, italic: bool = True) -> str:
    sty = "" if italic else '<m:rPr><m:sty m:val="p"/></m:rPr>'
    return f'<m:r>{sty}<w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/></w:rPr><m:t xml:space="preserve">{text}</m:t></m:r>'


def _m_sub(base_xml: str, sub_xml: str) -> str:
    return f'<m:sSub><m:e>{base_xml}</m:e><m:sub>{sub_xml}</m:sub></m:sSub>'


def _m_sup(base_xml: str, sup_xml: str) -> str:
    return f'<m:sSup><m:e>{base_xml}</m:e><m:sup>{sup_xml}</m:sup></m:sSup>'


def _m_delim(inner_xml: str, beg: str = "(", end: str = ")") -> str:
    return f'<m:d><m:dPr><m:begChr m:val="{beg}"/><m:endChr m:val="{end}"/></m:dPr><m:e>{inner_xml}</m:e></m:d>'


def _m_rad(inner_xml: str) -> str:
    return f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>{inner_xml}</m:e></m:rad>'


def _m_sum(sub_xml: str, body_xml: str) -> str:
    return f'<m:nary><m:naryPr><m:chr m:val="∑"/><m:limLoc m:val="subSup"/><m:supHide m:val="1"/></m:naryPr><m:sub>{sub_xml}</m:sub><m:sup/><m:e>{body_xml}</m:e></m:nary>'


def _add_omml_equation(doc: Document, omath_inner_xml: str, eq_num: str) -> None:
    """Insert a native Word OMML equation centered via tab stop with right-aligned numbering."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = False
    p.paragraph_format.tab_stops.add_tab_stop(Inches(3.35), WD_TAB_ALIGNMENT.CENTER)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(6.70), WD_TAB_ALIGNMENT.RIGHT)
    _set_run_font(p.add_run("\t"), "Times New Roman", 10.0)
    omath_inline = parse_xml(
        f'<m:oMath {M_NS} {W_NS}>{omath_inner_xml}</m:oMath>'
    )
    p._p.append(omath_inline)
    r_num = p.add_run(f"\t({eq_num})")
    _set_run_font(r_num, "Times New Roman", 10.0, bold=False)


def _add_styled_table(
    doc: Document,
    caption_num: int,
    caption_text: str,
    headers: list[str],
    rows: list[list[str]],
    col_widths_in: list[float],
    center_cols: set[int] | None = None,
    footnote: str | None = None,
) -> None:
    cap_p = doc.add_paragraph()
    cap_p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    cap_p.paragraph_format.space_before = Pt(8)
    cap_p.paragraph_format.space_after = Pt(4)
    cap_p.paragraph_format.keep_with_next = True
    r_b = cap_p.add_run(f"Table {caption_num} ")
    _set_run_font(r_b, "Times New Roman", 9.5, bold=True)
    r_t = cap_p.add_run(caption_text)
    _set_run_font(r_t, "Times New Roman", 9.5, bold=False)

    table = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders_and_layout(table, col_widths_in)

    center_cols = center_cols or set()

    # Header row repeat + no split
    hdr_trPr = table.rows[0]._tr.get_or_add_trPr()
    hdr_trPr.append(parse_xml(f'<w:tblHeader {W_NS}/>'))
    hdr_trPr.append(parse_xml(f'<w:cantSplit {W_NS}/>'))

    for j, h in enumerate(headers):
        cell = table.rows[0].cells[j]
        cell.width = Inches(col_widths_in[j])
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_shading(cell, "F3F4F6")
        _set_cell_margins(cell, 70, 70, 75, 75)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j in center_cols else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(h)
        _set_run_font(r, "Times New Roman", 8.5, bold=True)

    for i, row in enumerate(rows):
        trPr = table.rows[i + 1]._tr.get_or_add_trPr()
        trPr.append(parse_xml(f'<w:cantSplit {W_NS}/>'))
        is_summary = (i == len(rows) - 1 and row[0].startswith("Aggregate"))
        for j, val in enumerate(row):
            cell = table.rows[i + 1].cells[j]
            cell.width = Inches(col_widths_in[j])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            if is_summary:
                _set_cell_shading(cell, "E5E7EB")
            elif i % 2 == 1:
                _set_cell_shading(cell, "FAFAFA")
            _set_cell_margins(cell, 55, 55, 75, 75)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j in center_cols else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            r = p.add_run(str(val))
            _set_run_font(r, "Times New Roman", 8.5, bold=is_summary)

    if footnote:
        fp = doc.add_paragraph()
        fp.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        fp.paragraph_format.space_before = Pt(3)
        fp.paragraph_format.space_after = Pt(7)
        fr = fp.add_run(footnote)
        _set_run_font(fr, "Times New Roman", 8.5, italic=True)


def _add_figure(doc: Document, fig_num: int, img_name: str, caption_text: str) -> None:
    """Embed figure with Springer exact bold 'Fig. N' (no punctuation after N or end)."""
    clean_cap = caption_text.strip().rstrip(".")
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(10)
    p_img.paragraph_format.space_after = Pt(3)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(FIG_DIR / img_name), width=Inches(6.4))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_cap.paragraph_format.space_before = Pt(2)
    p_cap.paragraph_format.space_after = Pt(8)
    _set_run_font(p_cap.add_run("Fig."), "Times New Roman", 9.5, bold=True)
    _set_run_font(p_cap.add_run(" "), "Times New Roman", 9.5)
    _set_run_font(p_cap.add_run(str(fig_num)), "Times New Roman", 9.5, bold=True)
    _set_run_font(p_cap.add_run(" " + clean_cap), "Times New Roman", 9.5)


def _add_heading_dec(doc: Document, level: int, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.keep_with_next = True
    if level == 1:
        p.paragraph_format.space_before = Pt(12)
        p.paragraph_format.space_after = Pt(4)
        sz = 12.0
    elif level == 2:
        p.paragraph_format.space_before = Pt(9)
        p.paragraph_format.space_after = Pt(3)
        sz = 11.0
    else:
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        sz = 10.0
    r = p.add_run(text)
    _set_run_font(r, "Times New Roman", sz, bold=(level <= 2), italic=(level == 3))


def _add_body(
    doc: Document,
    text: str,
    bold_prefix: str | None = None,
    space_after: float = 5.0,
    font_size: float = 10.0,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
) -> None:
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        _set_run_font(rb, "Times New Roman", font_size, bold=True)
    r = p.add_run(text)
    _set_run_font(r, "Times New Roman", font_size)


def _add_hanging_item(doc: Document, bullet: str, bold_lead: str, text: str) -> None:
    """Use proper Word hanging indent & tab stop (never spacebar indentation)."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.left_indent = Inches(0.28)
    p.paragraph_format.first_line_indent = Inches(-0.18)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(0.28), WD_TAB_ALIGNMENT.LEFT)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    _set_run_font(p.add_run(bullet + "\t"), "Times New Roman", 10.0)
    if bold_lead:
        _set_run_font(p.add_run(bold_lead), "Times New Roman", 10.0, bold=True)
    _set_run_font(p.add_run(text), "Times New Roman", 10.0)


def main() -> None:
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    bugs4q = json.loads(BUGS4Q_PATH.read_text(encoding="utf-8"))

    ds = results["dataset_stats"]
    gkf = results["group_kfold"]["summary"]
    lofo = results["leave_one_family_out"]
    e2e = results["end_to_end"]
    b_sum = bugs4q["summary"]
    b_per = bugs4q["per_bug"]

    title = (
        "DHṚTI: Hybrid Machine-Learning and Bio-Inspired Adaptive Strategy Selection "
        "for Automated Quantum Circuit Repair"
    )

    abstract_text = (
        "Automated repair of quantum circuits remains difficult because quantum state measurement "
        "yields probabilistic shot distributions rather than deterministic stack traces, while naïve "
        "search over multi-qubit unitary gates incurs prohibitive simulator cost. Existing heuristic "
        "and solver-based repair tools focus predominantly on localizing faulty gates or applying "
        "uniform enumerative mutations, leaving operator selection under-explored. We introduce "
        "DHṚTI, a hybrid computational intelligence framework that frames quantum circuit repair "
        "strategy selection as a data-driven decision problem guided by biological DNA repair "
        "pathway principles and clonal immune memory. Starting from topology-preserving directed "
        "acyclic graph editing and spectrum-based fault localization using leave-one-gate-removal "
        "impact gain, DHṚTI extracts 32 strictly observable structural, neighborhood, and spectral "
        "features to rank eight quantum repair operators—including continuous parameter refinement "
        "via Constrained Optimization by Linear Approximations and classical measurement-mapping "
        "correction. Under circuit-grouped five-fold cross-validation across 479 non-equivalent "
        "mutants spanning eight quantum algorithm families (3–10 qubits), tree-ensemble selectors "
        "reach 64.9% Top-1 accuracy (Extra Trees) and 63.0% via bio-adaptive fusion, compared with "
        "8.6% random, 17.7% frequency, and 26.1% static biological triage. Across ten real-world "
        "circuit and measurement defects audited from the Bugs4Q benchmark, standalone supervised "
        "Random Forest solves 60% due to out-of-distribution measurement errors, whereas hybrid "
        "bio-adaptive selection solves 80% in single-round mode and 90% within four iterative "
        "rounds—outperforming the gate-prioritization baseline QRep (40%)."
    )
    abs_words = len(abstract_text.split())
    assert 150 <= abs_words <= 250, f"Abstract word count {abs_words} outside 150-250 range!"

    keywords = (
        "Quantum program repair; Quantum machine intelligence; Bio-inspired computing; "
        "Spectrum-based fault localization; Automated software debugging"
    )

    references = [
        ("Abreu R, Zoeteweij P, Golsteijn R, van Gemund AJC (2009) A practical evaluation of spectrum-based fault localization. J Syst Softw 82(11):1780–1792. https://doi.org/10.1016/j.jss.2009.06.035", "abreu2009practical"),
        ("Bouzenia I, Devanbu P, Pradel M (2025) RepairAgent: An autonomous, LLM-based agent for program repair. In: Proc 47th IEEE/ACM Int Conf Softw Eng (ICSE), pp 2188–2200. https://doi.org/10.1109/ICSE55347.2025.00157", "bouzenia2025repairagent"),
        ("Brahmbhatt S, Hukkeri M, Kim D, Panduranga Rao MV, Zhang L (2026) Benchmarking large language models on repairing Qiskit programs using Bugs4Q. arXiv preprint arXiv:2607.09007. https://arxiv.org/abs/2607.09007", "brahmbhatt2026benchmarking"),
        ("Breiman L (2001) Random forests. Mach Learn 45(1):5–32. https://doi.org/10.1023/A:1010933404324", "breiman2001random"),
        ("Ceccaldi R, Rondinelli B, D'Andrea AD (2016) Repair pathway choices and consequences at the double-strand break. Trends Cell Biol 26(1):52–64. https://doi.org/10.1016/j.tcb.2015.07.009", "ceccaldi2016repair"),
        ("Fortunato D, Campos J, Abreu R (2022) Mutation testing of quantum programs: A case study with Qiskit. IEEE Trans Quantum Eng 3:1–17. https://doi.org/10.1109/TQE.2022.3195061", "fortunato2022mutation"),
        ("Guo X, Zhao J, Zhao P (2024) On repairing quantum programs using ChatGPT. In: Proc 5th Int Workshop Quantum Softw Eng (Q-SE), pp 9–16. https://doi.org/10.1145/3643667.3648223", "guo2024repairing"),
        ("Huang Y, Martonosi M (2019) Statistical assertions for validating patterns and finding bugs in quantum programs. In: Proc 46th Annu Int Symp Comput Archit (ISCA), pp 541–553. https://doi.org/10.1145/3307650.3322213", "huang2019statistical"),
        ("Javadi-Abhari A, Treinish M, Krsulich K et al (2024) Quantum computing with Qiskit. arXiv preprint arXiv:2405.08810. https://doi.org/10.48550/arXiv.2405.08810", "javadi2024qiskit"),
        ("Jiricny J (2006) The multifaceted mismatch-repair system. Nat Rev Mol Cell Biol 7(5):335–346. https://doi.org/10.1038/nrm1907", "jiricny2006multifaceted"),
        ("Le Goues C, Nguyen T, Forrest S, Weimer W (2012) GenProg: A generic method for automatic software repair. IEEE Trans Softw Eng 38(1):54–72. https://doi.org/10.1109/TSE.2011.104", "legoues2012genprog"),
        ("Li G, Zhou L, Yu N, Ding Y, Ying M, Xie Y (2020) Projection-based runtime assertions for testing and debugging quantum programs. Proc ACM Program Lang 4(OOPSLA):1–29. https://doi.org/10.1145/3428218", "li2020projection"),
        ("Li Y, Pei H, Huang L, Yin B, Cai KY (2024) Automatic repair of quantum programs via unitary operation. ACM Trans Softw Eng Methodol 33(6):1–43. https://doi.org/10.1145/3664604", "li2024unitar"),
        ("Mendiluze E, Ali S, Arcaini P, Yue T (2021) Muskit: A mutation analysis tool for quantum software testing. In: Proc 36th IEEE/ACM Int Conf Autom Softw Eng (ASE), pp 1266–1270. https://doi.org/10.1109/ASE51524.2021.9678563", "mendiluze2021muskit"),
        ("Mendiluze Usandizaga E, Laurent T, Arcaini P, Ali S (2026) QRep: Quantum circuit repair by gate prioritisation. In: Proc IEEE Int Conf Softw Test Verif Valid (ICST). https://doi.org/10.1109/ICST69053.2026.00095", "mendiluze2026qrep"),
        ("Naqvi MA, Astekin M, Malik S, Moonen L (2021) Adaptive immunity for software: Towards autonomous self-healing systems. In: Proc IEEE Int Conf Softw Anal Evol Reeng (SANER), pp 521–525. https://doi.org/10.1109/SANER50967.2021.00058", "naqvi2021adaptive"),
        ("Pedregosa F, Varoquaux G, Gramfort A et al (2011) Scikit-learn: Machine learning in Python. J Mach Learn Res 12:2825–2830. https://jmlr.org/papers/v12/pedregosa11a.html", "pedregosa2011scikit"),
        ("Pham ABB, Nguyen HT, Usman M (2026) QBugLM: An agentic benchmarking framework for LLM-based quantum software debugging. arXiv preprint arXiv:2606.07314. https://arxiv.org/abs/2606.07314", "pham2026qbuglm"),
        ("Powell MJD (1994) A direct search optimization method that models the objective and constraint functions by linear interpolation. In: Gomez S, Hennart JP (eds) Advances in Optimization and Numerical Analysis. Springer, Dordrecht, pp 51–67. https://doi.org/10.1007/978-94-015-8330-5_4", "powell1994cobyla"),
        ("Saleh A, Donta PK, Morabito R et al (2026) ReCiSt: Bio-inspired agentic self-healing framework for resilient distributed computing continuum systems. arXiv preprint arXiv:2601.00339. https://arxiv.org/abs/2601.00339", "saleh2026recist"),
        ("Tan S, Lu L, Xiang D et al (2025) HornBro: Homotopy-like method for automated quantum program repair. Proc ACM Softw Eng 2(FSE):734–756. https://doi.org/10.1145/3715751", "tan2025hornbro"),
        ("Valueian M, Vahidi-Asl M, Khalilian A (2022) SituRepair: Incorporating machine-learning fault class prediction to inform situational multiple fault automatic program repair. Int J Crit Infrastruct Prot 37:100527. https://doi.org/10.1016/j.ijcip.2022.100527", "valueian2022siturepair"),
        ("Yoshida C, Ishimoto Y, Nourry O et al (2026) Leveraging mutation analysis for LLM-based repair of quantum programs. arXiv preprint arXiv:2601.12273. https://doi.org/10.48550/arXiv.2601.12273", "yoshida2026leveraging"),
        ("Zhao P, Miao Z, Lan S, Zhao J (2023) Bugs4Q: A benchmark of existing bugs to enable controlled testing and debugging studies for quantum programs. J Syst Softw 205:111805. https://doi.org/10.1016/j.jss.2023.111805", "zhao2023bugs4q"),
    ]

    # Clean Unicode prose (zero raw ASCII >=, <=, +/-, ->, in, Delta_F)
    s1_paras = [
        (
            "Quantum computing frameworks such as Qiskit (Javadi-Abhari et al. 2024) enable developers to express "
            "superposition, entanglement, and parameterized variational circuits across heterogeneous algorithms. "
            "However, debugging defective quantum circuits differs sharply from classical software debugging: quantum states "
            "cannot be copied due to no-cloning, runtime inspection collapses coherence unless executed through statistical "
            "or projective assertions (Huang and Martonosi 2019; Li et al. 2020), and small syntactic gate errors—such as a "
            "swapped control-target pair, a mis-signed rotation angle, a missing uncomputation gate, or a permuted classical "
            "measurement register—can invert global output probabilities (Zhao et al. 2023)."
        ),
        (
            "Automated Program Repair (APR) in classical software evolved from genetic programming such as GenProg "
            "(Le Goues et al. 2012) to machine-learning fault-class prediction in SituRepair (Valueian et al. 2022) and "
            "agentic strategy selection in RepairAgent (Bouzenia et al. 2025). By contrast, quantum automated repair remains "
            "in an early stage and has focused on two orthogonal directions: (1) formal or algebraic synthesis methods—such "
            "as unitary-matrix patch synthesis in UnitAR (Li et al. 2024) and homotopy-like symbolic-differentiable switching "
            "in HornBro (Tan et al. 2025)—and (2) generate-and-validate gate prioritization such as QRep (Mendiluze Usandizaga "
            "et al. 2026), or Large Language Model (LLM) prompting studies (Guo et al. 2024; Pham et al. 2026; Yoshida et al. "
            "2026). While QRep systematically addresses where to repair using single-gate removal suspiciousness (the WHERE "
            "question), its candidate generator enumerates uniformly distributed gate additions and replacements without "
            "continuous parameter tuning, control-target inversion, or classical measurement rewiring, and without learning "
            "which repair operator best matches a given fault signature (the HOW question)."
        ),
        (
            "To bridge Quantum Computation and Artificial Intelligence (QCAI) for software dependability, we present DHṚTI, "
            "a closed-loop quantum circuit repair architecture combining Spectrum-Based Fault Localization (SBFL) with a "
            "bio-adaptive operator selection policy. Biological genomes maintain stability across diverse lesions by routing "
            "damage to specialized repair pathways—Base Excision Repair (BER) for localized point lesions, Nucleotide "
            "Excision Repair (NER) for bulky insertions or deletions, Homologous Recombination (HR) for structural strand "
            "rearrangements (Ceccaldi et al. 2016), and Mismatch Repair (MMR) for sequence-alignment errors (Jiricny 2006)—while "
            "adaptive immunity retains clonal memory of recurring pathogens (Naqvi et al. 2021). DHṚTI translates this paradigm "
            "into an actionable hybrid QCAI selector: structural feasibility masking eliminates inapplicable edits, tree-based "
            "classifiers infer repair operators from 32 observable topological and SBFL spectral features, biological pathway "
            "priors preserve recall on unseen fault classes outside training distributions, and online clonal memory reinforces "
            "verified repairs over sequential invocations."
        ),
    ]
    rq_items = [
        ("RQ1 (Selector Efficacy Without Data Leakage): ", "How accurately do learned and bio-adaptive selectors rank the true repair operator under strict circuit-grouped cross-validation?"),
        ("RQ2 (Cross-Algorithm Transfer & End-to-End Oracle Cost): ", "Do trained selectors generalize zero-shot to unseen quantum circuit families, and how do closed-loop repair rates and simulator oracle calls compare against QRep?"),
        ("RQ3 (Real-World Bugs4Q Validation): ", "How effective are learned, bio-adaptive, iterative, and baseline repair pipelines on genuine Qiskit circuit and measurement defects after version-pinned validation?"),
        ("RQ4 (Ablations & Failure Boundaries): ", "How sensitive is bio-adaptive selection to predicted SBFL suspect indices, fusion weights, and multi-gate structural limits such as missing ancilla uncomputation?"),
    ]

    s2_1_paras = [
        (
            "Early quantum debugging established statistical assertions (Huang and Martonosi 2019) and projection-based "
            "subspace assertions (Li et al. 2020) alongside quantum mutation analysis frameworks including Muskit "
            "(Mendiluze et al. 2021) and QMutPy (Fortunato et al. 2022). Building upon mutation test adequacy, UnitAR "
            "(Li et al. 2024) formulates repair over unitary matrix blocks via generate-and-validate search on circuits up "
            "to five qubits. HornBro (Tan et al. 2025) integrates stabilizer and Satisfiability Modulo Theories (SMT) symbolic "
            "localization with differentiable gate-parameter tuning. Most recently, QRep (Mendiluze Usandizaga et al. 2026) "
            "computes per-gate suspiciousness via single-gate removal and Hellinger distance, pruning low-impact gates "
            "iteratively while applying uniformly sampled gate additions and replacements."
        ),
        (
            "Concurrently, LLM-assisted quantum repair emerged through conversational prompting on Bugs4Q (Guo et al. 2024), "
            "QMutPy mutation-enriched prompting (Yoshida et al. 2026), and agentic OpenQASM 3.0 debugging in QBugLM (Pham et "
            "al. 2026). However, Brahmbhatt et al. (2026) demonstrated that benchmark validity in Bugs4Q (Zhao et al. 2023) is "
            "highly sensitive to Qiskit API evolution across releases and emphasized strict fail-before-pass oracle validation. "
            "Unlike generative LLM tools that require external foundation models and developer descriptions, DHṚTI operates "
            "autonomously via lightweight classical machine learning, executable shot-based simulation, and in-place Directed "
            "Acyclic Graph (DAG) synthesis."
        ),
    ]

    s2_2 = (
        "Biological analogies have enriched software engineering since evolutionary patch search in GenProg "
        "(Le Goues et al. 2012). More recently, Artificial Immune System (AIS) self-healing paradigms (Naqvi et al. 2021) "
        "and wound-healing agentic hierarchies such as ReCiSt (Saleh et al. 2026) have targeted runtime containment, "
        "diagnosis, and knowledge remodeling in distributed systems. In classical APR, SituRepair (Valueian et al. 2022) "
        "showed that classifying fault categories before operator selection improves multi-fault repair on C programs, and "
        "RepairAgent (Bouzenia et al. 2025) demonstrated adaptive strategy selection in automated tool loops. DHṚTI "
        "transfers situational fault-to-operator mapping into the quantum circuit domain—where non-clonability precludes "
        "conventional execution traces—and shows empirically why pairing machine learning posteriors with biological pathway "
        "priors protects real-world generalization when new defect classes (such as classical readout rewiring) appear at test time."
    )

    s3_1 = (
        "DHṚTI parses Qiskit QuantumCircuit and OpenQASM 2.0 artifacts (loaded using Qiskit’s LEGACY_CUSTOM_INSTRUCTIONS "
        "registry so parameterized u, p, and cu gates resolve uniformly) into an ordered intermediate representation "
        "(CircuitIR) backed by a topological DAG traversal. Metadata instructions—barriers, resets, and explicit "
        "qubit-to-classical-bit measurements—are indexed separately in sequence from mutable unitary gates. Earlier "
        "quantum mutation and patch scripts often removed gates from the DAG and appended replacement instructions to the "
        "circuit tail, corrupting gate topology and triggering index-out-of-bounds failures after measure_all(). DHṚTI "
        "eliminates this flaw by reconstructing every mutated or repaired circuit in-place across its exact topological "
        "slots while preserving registers, mid-circuit resets, and non-trivial classical measurement mappings (such as "
        "measure([1, 0, 2], [1, 0, 2])). Fig. 1 illustrates the closed-loop architecture."
    )

    s3_2_p1 = (
        "To avoid unrealistic reliance on noiseless statevector tomography, TestOracle executes circuits on Qiskit’s "
        "StatevectorSampler with S = 4096 shots, preserving explicit terminal classical registers via "
        "join_data().get_counts(). Given reference output distribution E and candidate circuit distribution C, DHṚTI "
        "computes classical output fidelity F(C, E) according to Eq. (1), alongside Kullback–Leibler (KL) divergence, L₁ "
        "deviation, and Hellinger distance, flagging a defect whenever F(C, E) < τ (with τ = 0.95) and recording every "
        "simulator execution in an auditable oracle-call counter."
    )
    s3_2_p2 = (
        "Following SBFL principles (Abreu et al. 2009), SpectrumLocalizer removes each unitary gate gᵢ (0 ≤ i < L) "
        "in-place and measures mutant fidelity F(C₋ᵢ, E). Scoring raw mutant fidelity alone over-ranks benign removals in "
        "nearly-passing circuits. We therefore define the combined impact-gain suspiciousness score s(i) in Eq. (2), where "
        "ΔF(i) = F(C₋ᵢ, E) − F(C, E) measures direct recovery and |ΔF(i)| captures unsigned causal sensitivity, yielding "
        "the top-K suspect gates (K = 5)."
    )

    s3_3 = (
        "A central methodological vulnerability in ML-assisted debugging is oracle feature leakage, such as feeding "
        "ground-truth fault locations or hardcoded suspiciousness labels into classifiers. Every feature vector x ∈ ℝ³² "
        "computed by FaultCharacterizer contains strictly circuit-observable telemetry across three groups: "
        "(1) Global topology and gate histogram (16 features: qubit count, circuit depth, total gate count, parameterized gate "
        "count, measurement count, CX/H/X/RZ/RY/RX/T/S/other counts, entangling gate ratio, and single-qubit gate ratio); "
        "(2) Local suspect-gate neighborhood (10 features: encoded gate identity, normalized topological position, DAG layer "
        "ratio, local gate density within a ±2 window, operand qubit count, parameterized/controlled/entangling flags, "
        "adjacent same-qubit gate encodings, and normalized rotation angle); and "
        "(3) Dynamic oracle and SBFL spectra (6 features: baseline fidelity, output L₁ deviation, KL divergence, Hellinger "
        "distance, ΔF(i), |ΔF(i)|, and combined suspiciousness s(i)). All 32 features are identically computable at inference "
        "without ground-truth fault labels."
    )

    s3_4_p1 = (
        "DHṚTI supports eight mutually complementary repair operators spanning point, structural, continuous-parameter, "
        "and classical-readout defects: gate_replacement, gate_deletion, gate_insertion, parameter_modification, "
        "qubit_reassignment, control_target_swap (covering both two-qubit controlled gates and three-qubit Toffoli ccx "
        "permutations), gate_order_swap, and measurement_correction (classical register reversal and adjacent bit-pair swaps)."
    )
    s3_4_p2 = (
        "To prioritize operators at a suspect gate x, BioAdaptiveSelector computes the normalized policy score defined in "
        "Eq. (3), where M(op | x) ∈ {0.0, 0.05, 1.0} applies a hard biological feasibility mask (zeroing "
        "parameter_modification on non-parameterized gates, control_target_swap on non-controlled or single-qubit gates, "
        "qubit_reassignment when n < 2, and gate_deletion or gate_order_swap when L < 2, while down-weighting "
        "measurement_correction to 0.05 when fewer than two measurements exist); P_ML(op | x) denotes the posterior "
        "from a scikit-learn classifier such as Random Forest (Breiman 2001), Extra Trees, HistGradientBoosting, MLP, or "
        "Logistic Regression (Pedregosa et al. 2011); P_bio(op | x) encodes DNA repair pathway priors (BER for "
        "single-qubit point/angle lesions, NER for excision/insertion via ΔF(i) > 0.02 and output deviation, HR for "
        "entangling control/order lesions, and MMR for readout alignment); and M_hist(op | x) computes cosine-similarity "
        "clonal recall from verified RepairHistory records exceeding similarity 0.50 (default weights w_b = 0.15 and "
        "w_m = 0.15 when immune matches exist, otherwise w_m = 0)."
    )

    s3_5 = (
        "Given top-K suspect locations, RepairGenerator iterates operators in descending Score(op | x) order, enumerating "
        "candidates deduplicated by canonical OpenQASM 2.0 signatures so topologically identical circuits never trigger "
        "redundant simulator calls. For parameterized rotations, a discrete phase-offset grid is augmented with continuous "
        "derivative-free Constrained Optimization by Linear Approximations (COBYLA) local refinement (Powell 1994) up to "
        "15 evaluations whenever discrete angles fail to reach threshold. Single-round evaluation terminates immediately "
        "upon verifying a candidate with F ≥ 0.95 or exhausting the candidate budget (60 in synthetic end-to-end runs, 80 on "
        "Bugs4Q). For multi-gate faults, a bounded multi-round greedy wrapper (up to 4 rounds) commits any best "
        "intermediate patch gaining ΔF > 0.01 and re-runs SBFL localization on the residual circuit."
    )

    s3_6 = (
        "In accordance with Springer Nature authorship and artificial intelligence disclosure policies, large language model "
        "assistance was utilized during codebase refactoring, test scaffolding, and manuscript drafting/copy-editing under "
        "continuous human oversight. All software modules (src/dhriti/), unit tests (pytest), synthetic and Bugs4Q evaluation "
        "scripts, cross-validation runs, statistical computations, and visual inspection of all rendered figures were directly "
        "executed and verified by the author, who assumes full scientific accountability for the work."
    )

    s4_1 = (
        "Using generate_dataset, we synthesized 128 base quantum circuits across eight distinct algorithmic families spanning "
        "3 to 10 qubits (two variants per qubit–family configuration): Bell/GHZ entanglement (bell_ghz), uniform superposition "
        "(superposition), nearest-neighbor entangled chains (entangled_chain), parameterized single-qubit rotations "
        "(rotation), QFT-like phase networks (qft_like), hardware-efficient VQE ansätze (vqe_ansatz), QAOA-like mixer/cost "
        "layers (qaoa_like), and deep randomized unitary blocks (random_deep). Seven gate-level mutation operators "
        "(wrong_gate, wrong_qubit, missing_gate, wrong_control, extra_gate, wrong_gate_order, wrong_parameter) were "
        "injected in-place. Equivalent mutants whose output fidelity remained ≥ 0.95 were automatically filtered, discarding "
        "321 equivalent mutants and yielding 479 verified faulty records across 127 unique circuits (0 errors). Table 1 "
        "summarizes the dataset composition alongside observed SBFL recall (18.8% Top-1, 54.5% Top-5 across all 479 records)."
    )

    s4_2 = (
        "Auditing all 42 Qiskit entries in Bugs4Q-Framework (Zhao et al. 2023) confirms that 32 represent API/syntax migrations, "
        "missing imports, runtime exceptions, circuit diagram rendering issues, or hardware/noise configurations rather than "
        "repairable quantum-gate or measurement semantics—consistent with version fragility reported by Brahmbhatt et al. "
        "(2026). The remaining 10 genuine circuit and measurement defects comprise five single-edit and five multi-edit cases "
        "across distinct bug categories: Bugs4Q-id8 (wrong controlled-RZ control binding; wrapped with X(0)+H(1, 2) basis "
        "rotation so phase defects manifest in computational measurement counts), id17 (measurement register permutation swap), "
        "id25 (Toffoli ccx control/target reversal), id26 (H instead of X state preparation before CX), id27 (3-qubit inverse "
        "QFT order/sign error; legacy cu1 lowered identically to cp), id29 (4-qubit QPE inverse-QFT loop bug; cu1 lowered to cp), "
        "id30 (8-qubit, 72-gate Grover circuit missing 12 ancilla uncomputation gates before mid-circuit reset), id31 (reversed "
        "classical measurement endianness), id34 (initial qubit state preparation swap |01⟩ vs. |10⟩), and id39 (missing 4-qubit "
        "initial Hadamard layer). Every ported buggy circuit was confirmed to fail the fixed-reference oracle (F₀ ≤ 0.858) "
        "while every reference fix passed (self-fidelity ≥ 0.99)."
    )

    s4_3 = (
        "All cross-validation experiments enforce strict circuit-level grouping via GroupKFold partitioned on circuit_id "
        "so mutually derived mutants of any base circuit never straddle training and test folds (disjointness explicitly "
        "asserted on every fold and split). For operator ranking (RQ1–RQ2), we report Top-1 Accuracy, Top-3 Accuracy, Mean "
        "Reciprocal Rank (MRR = mean 1/rank), and Mean Rank across k = 5 folds and all eight Leave-One-Family-Out (LOFO) "
        "partitions. For closed-loop repair (RQ2–RQ3), we evaluate a held-out test slice of 38 stratified circuits (from 86 "
        "test records isolated from 328 training and 65 validation records) plus all 10 Bugs4Q circuits, tracking repair rate "
        "(F ≥ 0.95), mean final fidelity, candidate evaluations, and total simulator oracle calls (fairly summing SBFL "
        "localization and repair validation calls for DHṚTI alongside QRep’s Phase-1 and Phase-3 calls)."
    )

    s5_1_p1 = (
        "Table 2 and Fig. 2(a) summarize 5-fold GroupKFold operator-ranking performance across nine strategies. Non-learned "
        "heuristics perform near or modestly above chance: Random achieves 8.6% Top-1 (MRR 0.308), Frequency reaches 17.7% "
        "(MRR 0.425), and static biological pathway triage (PathwaySelector) improves substantially to 26.1% Top-1 and 68.7% "
        "Top-3 (MRR 0.507)—confirming that deterministic DNA-pathway rules encode genuine structural signal without training data."
    )
    s5_1_p2 = (
        "Replacing static rules with ML over the 32 observable features raises performance sharply. Logistic Regression "
        "attains 47.8% Top-1 (MRR 0.663), whereas MLP exhibits optimization instability across small grouped folds (35.5% "
        "± 15.6%). Tree ensembles dominate: Random Forest achieves 62.4% Top-1 (88.9% Top-3, MRR 0.766), BioAdaptive (RF + "
        "DNA-pathway priors + feasibility mask) edges higher to 63.0% Top-1 (± 4.2%, MRR 0.767), HistGradientBoosting "
        "reaches 63.7% (MRR 0.774), and Extra Trees leads static in-distribution ranking at 64.9% Top-1 and 90.6% Top-3 "
        "(MRR 0.781)—a 7.5× gain in Top-1 accuracy over Random and 2.5× over static biological rules."
    )

    s5_2_p1 = (
        "Table 3 and Fig. 3(a) evaluate zero-shot transfer when holding out each entire quantum algorithm family in LOFO "
        "cross-validation. Frequency drops near zero on distinct algorithmic topologies such as superposition (0.0%), "
        "vqe_ansatz (12.8%), and qaoa_like (15.9%). By contrast, RF maintains 38.5%–61.2% Top-1 (MRR 0.598–0.772) across "
        "all eight unseen families, while Extra Trees spans 36.2%–65.3%. BioAdaptive outperforms base RF zero-shot on "
        "complex structured phase and deep families—lifting qft_like from 46.3% to 48.8% (MRR 0.655 vs. 0.641) and random_deep "
        "from 43.5% to 45.7% (MRR 0.659 vs. 0.651)—while trailing RF slightly by 1.5–4.1 percentage points on vqe_ansatz, "
        "entangled_chain, and superposition."
    )
    s5_2_p2 = (
        "Fig. 2(b) displays the top-12 Gini feature importances from the trained full Random Forest. Crucially, importance "
        "distributes evenly across all four observable telemetry groups rather than collapsing onto any spurious cue: "
        "suspect gate type (0.069), KL divergence (0.062), relative topological position (0.058), SBFL ΔF (0.053), "
        "output L₁ deviation (0.049), combined impact gain (0.049), Hellinger distance (0.049), SBFL |ΔF| (0.048), "
        "previous same-qubit gate (0.044), and entangling gate ratio (0.041)."
    )

    s5_3_p1 = (
        "Table 4 and Fig. 4(b) report full closed-loop sequential repair results on the 38 held-out test circuits (disjoint "
        "from all 328 training records) under a 60-candidate budget. Static and learned DHṚTI policies (bio_pathway_triage, "
        "ml_random_forest, dhriti_bio_adaptive) match QRep’s end-to-end solve rate at 26/38 (68.4%), outperforming Random and "
        "Frequency (25/38, 65.8%) while achieving higher mean final fidelity (0.909–0.911 vs. 0.892 for QRep). Within the "
        "DHṚTI pipeline, Random Forest requires the fewest repair-phase candidate evaluations (23.9 vs. 26.7 for Random, "
        "a 10.5% search reduction)."
    )
    s5_3_p2 = (
        "Notably, QRep consumes fewer total simulator oracle calls on the synthetic suite (40.6 vs. 55.0–55.3 for DHṚTI). "
        "Inspection of per-fault breakdowns reveals two mechanistic causes: (1) DHṚTI counts SBFL deletion screening calls "
        "plus duplicate gate_deletion verification calls during repair, whereas QRep accepts passing single-gate removals "
        "immediately during Phase-1 screening; and (2) all methods share an empirical ceiling near 68.4% when SBFL Top-5 recall "
        "is 54.5%, meaning faults missed by Top-5 localization cannot be reached regardless of operator ordering. Conversely, "
        "QRep fails wrong_parameter (0/1) and 2/8 wrong_control faults that DHṚTI solves completely (1/1 and 8/8) via COBYLA "
        "parameter tuning and control_target_swap."
    )

    s5_4_p1 = (
        "Real-world Bugs4Q evaluation exposes a stark divergence between supervised-only ML, enumerative baselines, and hybrid "
        "bio-adaptive reasoning (Table 5 and Fig. 4(a)). Across all 10 verified circuit and measurement bugs (where initial "
        "fidelities range from 0.000 to 0.858), QRep solves only 4/10 (40.0%, mean F = 0.681): it repairs id8, id25, id26, and "
        "id34, but fails both measurement-mapping bugs (id17 and id31 remain at F = 0.000) as well as id27 (0.712), id29 (0.885), "
        "id30 (0.871), and id39 (0.358) due to lacking measurement rewiring and continuous angle search."
    )
    s5_4_p2 = (
        "More remarkably, standalone ML (ml_random_forest) and Frequency solve only 6/10 (60.0%, mean F = 0.802)—solving all "
        "gate-level single-edit faults and id29 via COBYLA (0.952), yet failing Bugs4Q-id27 and id31 because the synthetic "
        "7-class gate-mutation dataset contained zero measurement_correction training labels. In contrast, BioAdaptive (both "
        "1-round BioAdaptive and static Bio-Pathway) preserves MMR pathway priors when multiple measurements exist, lifting "
        "single-round solve rate to 8/10 (80.0%, mean F = 0.916) while trimming mean oracle calls below static triage and RF "
        "(48.6 vs. 49.5 and 54.0). Allowing up to four iterative greedy SBFL+BioAdaptive rounds (BioAdaptive-4R) sequentially "
        "inserts four missing Hadamard gates on Bugs4Q-id39 (0.248 → 1.000), reaching 9/10 (90.0%, mean F = 0.983) at 99.5 "
        "mean oracle calls. Only the 8-qubit, 72-gate Grover circuit Bugs4Q-id30—missing 12 coordinated uncomputation gates "
        "across two iterations—exceeds greedy local repair, still improving fidelity from 0.707 to 0.897."
    )

    s5_5 = (
        "Fig. 3(b) summarizes two critical sensitivity ablations under 5-fold GroupKFold. First, replacing ground-truth gate "
        "indices with the noisy gate chosen by SBFL Top-1 prediction (whose Top-1 localization rate is only 18.8%) lowers "
        "5-fold operator Top-1 accuracy by just 9.2 percentage points for RF (0.624 → 0.532, MRR 0.766 → 0.689) and to 0.493 "
        "(MRR 0.649) for BioAdaptive—demonstrating that circuit-level and spectral context carry predictive signal even when "
        "local gate localization is imperfect. Second, sweeping biological pathway weight w_b ∈ {0.00, 0.10, 0.15, 0.25, 0.35} "
        "shows a broad accuracy plateau: Top-1 peaks slightly at w_b = 0.25 (0.635 ± 0.037) vs. pure RF (0.620 ± 0.043) while "
        "MRR peaks at w_b = 0.10–0.25 (0.768–0.769 vs. 0.764), confirming that small biological regularization improves "
        "calibration without degrading in-distribution ensemble performance."
    )

    s6_paras = [
        "Four principal insights and validity boundaries emerge from our experiments.",
        (
            "First, Circuit-Grouped Validation Matters: Before enforcing GroupKFold by circuit_id and real SBFL impact gain, "
            "naive stratified evaluation inflated Top-1 accuracy above 90% by memorizing shared circuit skeletons across "
            "siblings. Circuit-level grouping establishes a realistic 62.4%–64.9% Top-1 and 88.3%–90.6% Top-3 baseline."
        ),
        (
            "Second, Hybrid QCAI Overcomes Closed-World ML Blindness: Even high-accuracy tree ensembles fail catastrophically "
            "on unseen repair classes such as classical measurement swaps (id27, id31) when absent from synthetic mutations. "
            "Biological DNA-pathway triage acts as a structural safety net, yielding a +20 percentage-point solve-rate gain on Bugs4Q."
        ),
        (
            "Third, Plausible Patches vs. Exact Intent (Construct Validity): Consistent with classical APR and quantum repair "
            "observations by Li et al. (2024) and Brahmbhatt et al. (2026), single-input projective oracles allow alternative "
            "plausible patches. For instance, on Bugs4Q-id25 (x(0); x(1); ccx(0, 1, 2) vs. ccx(2, 1, 0)), deleting the Toffoli gate "
            "(used by QRep and Bio-Pathway) satisfies the |011⟩ single-input distribution identically to swapping controls "
            "(used by Random), and on Bugs4Q-id27 reversing bit-order measurements matches bitstring fidelity 1.000 without "
            "rewriting the internal IQFT angles. Future multi-input test ensembles (such as orthogonal state probes) can harden "
            "oracle discrimination at the expense of linear shot scaling."
        ),
        (
            "Fourth, Localization & Multi-Block Synthesis Bottlenecks (External and Scalability Validity): Synthetic end-to-end "
            "repair saturates at 68.4% because single-gate removal SBFL misses 45.5% of injected faults within Top-5 (particularly "
            "missing gates whose absence cannot be excised). Furthermore, coherent uncomputation omission (Bugs4Q-id30) requires "
            "paired multi-gate block synthesis beyond greedy local search. Reusing passing Phase-1 removal evaluations directly "
            "inside DHṚTI will also eliminate redundant verification calls and close QRep’s oracle-count advantage on simple faults."
        ),
    ]

    s7 = (
        "We presented DHṚTI, a hybrid computational intelligence architecture for automated quantum circuit repair that couples "
        "slot-preserving DAG repair synthesis and leave-one-gate-removal SBFL with 32-feature fault characterization, tree "
        "ensemble classification, DNA-pathway biological priors, clonal immune memory, and COBYLA continuous angle tuning. "
        "Across 479 non-equivalent mutants spanning eight algorithm families up to 10 qubits, leak-free GroupKFold confirms "
        "strong operator-ranking gains (64.9% Extra Trees, 63.0% BioAdaptive vs. 8.6% random and 26.1% rule-based triage). "
        "On ten audited real-world Qiskit circuit/measurement defects from Bugs4Q, hybrid bio-adaptive selection rescues "
        "out-of-distribution measurement repairs where pure supervised ML stalls, elevating repair success from 40.0% (QRep) "
        "and 60.0% (ML-RF) to 80.0% in one round and 90.0% in four iterative rounds."
    )

    # Tables Data Prep with proper Unicode symbols (±, –, etc.)
    t1_headers = ["Dimension", "Category / Metric", "Count / Rate", "Share / Scope"]
    t1_rows = [
        ["Corpus Scale", "Base circuits generated (8 families, 3–10 qubits)", "128 (127 valid faulty)", "100%"],
        ["Mutant Filtering", "Non-equivalent kept / Equivalent skipped / Errors", f"{ds['total_records']} / 321 / 0", "59.9% valid"],
        ["SBFL Recall", "Top-1 suspect gate / Top-5 suspect recall", f"{ds['sbfl_top1_localization_rate']:.3f} / {ds['sbfl_topk_localization_rate']:.3f}", "Real SBFL"],
        ["Circuit Families", "bell_ghz / vqe_ansatz / qaoa_like / rotation", f"{ds['families']['bell_ghz']} / {ds['families']['vqe_ansatz']} / {ds['families']['qaoa_like']} / {ds['families']['rotation']}", "304 records"],
        ["Circuit Families", "superposition / random_deep / qft_like / entangled_chain", f"{ds['families']['superposition']} / {ds['families']['random_deep']} / {ds['families']['qft_like']} / {ds['families']['entangled_chain']}", "175 records"],
        ["Fault Classes", "wrong_gate / wrong_qubit / missing_gate / wrong_control", f"{ds['fault_types']['wrong_gate']} / {ds['fault_types']['wrong_qubit']} / {ds['fault_types']['missing_gate']} / {ds['fault_types']['wrong_control']}", "345 records"],
        ["Fault Classes", "extra_gate / wrong_gate_order / wrong_parameter", f"{ds['fault_types']['extra_gate']} / {ds['fault_types']['wrong_gate_order']} / {ds['fault_types']['wrong_parameter']}", "134 records"],
        ["Group Split", "Train / Validation / Test Pool (Stratified E2E)", f"{ds['split_sizes']['train']} / {ds['split_sizes']['val']} / {ds['split_sizes']['test']} ({ds['split_sizes']['e2e_stratified_test']})", "0 circuit overlap"],
    ]

    gkf_names = [
        ("random", "Random Baseline"),
        ("frequency", "Frequency Baseline"),
        ("bio_pathway_triage", "Bio-Pathway Triage (Static Rules)"),
        ("ml_mlp", "MLP Neural Classifier"),
        ("ml_logistic", "Logistic Regression"),
        ("ml_random_forest", "Random Forest (200 trees)"),
        ("dhriti_bio_adaptive", "DHṚTI BioAdaptive (RF + Bio)"),
        ("ml_hist_gb", "HistGradientBoosting"),
        ("ml_extra_trees", "Extra Trees (200 trees)"),
    ]
    t2_headers = ["Selector Strategy", "Top-1 Acc. (Mean ± SD)", "Top-3 Acc. (Mean ± SD)", "MRR (Mean ± SD)", "Mean Rank"]
    t2_rows = [
        [
            lbl,
            f"{gkf[k]['top1_mean']:.3f} ± {gkf[k]['top1_std']:.3f}",
            f"{gkf[k]['top3_mean']:.3f} ± {gkf[k]['top3_std']:.3f}",
            f"{gkf[k]['mrr_mean']:.3f} ± {gkf[k]['mrr_std']:.3f}",
            f"{gkf[k]['rank_mean']:.2f}",
        ]
        for k, lbl in gkf_names
    ]

    t3_headers = ["Held-Out Family (n)", "Freq. Top-1", "Bio-Path Top-1", "ML-RF Top-1 / MRR", "ExtraTrees Top-1", "BioAdaptive Top-1 / MRR"]
    t3_rows = []
    for fam in sorted(lofo.keys()):
        d = lofo[fam]
        t3_rows.append([
            f"{fam} ({d['ml_random_forest']['n_test']})",
            f"{d['frequency']['top1']:.3f}",
            f"{d['bio_pathway_triage']['top1']:.3f}",
            f"{d['ml_random_forest']['top1']:.3f} / {d['ml_random_forest']['mrr']:.3f}",
            f"{d['ml_extra_trees']['top1']:.3f}",
            f"{d['dhriti_bio_adaptive']['top1']:.3f} / {d['dhriti_bio_adaptive']['mrr']:.3f}",
        ])

    e2e_names = [
        ("random", "Random Selector"),
        ("frequency", "Frequency Selector"),
        ("bio_pathway_triage", "Bio-Pathway Triage"),
        ("ml_random_forest", "ML Random Forest"),
        ("dhriti_bio_adaptive", "DHṚTI BioAdaptive"),
        ("qrep_baseline", "QRep (Mendiluze et al. 2026)"),
    ]
    t4_headers = ["End-to-End Strategy", "Repaired", "Repair Rate", "Mean Fidelity", "Cand. Eval", "Oracle Calls", "Wall Time (s)"]
    t4_rows = [
        [
            lbl,
            f"{e2e[k]['n_repaired']}/{e2e[k]['n_circuits']}",
            f"{e2e[k]['repair_rate']*100:.1f}%",
            f"{e2e[k]['mean_final_fidelity']:.3f}",
            f"{e2e[k]['mean_candidates_eval']:.1f}",
            f"{e2e[k]['mean_total_oracle_calls']:.1f}",
            f"{e2e[k]['mean_wall_seconds']:.2f}",
        ]
        for k, lbl in e2e_names
    ]

    def _compact_ops(ops_list: list[str]) -> str:
        if not ops_list:
            return "—"
        if len(ops_list) == 1:
            return ops_list[0]
        if len(set(ops_list)) == 1:
            return f"{ops_list[0]} (×{len(ops_list)})"
        return ", ".join(ops_list)

    t5_headers = ["Bugs4Q ID", "Defect Category", "F₀", "QRep", "ML-RF", "BioAd-1R", "BioAd-4R", "Calls / Applied Operator"]
    t5_rows = []
    for row in b_per:
        tier = "1E" if row["edit_complexity"] == "single_edit" else "ME"
        qr = row["strategies"]["qrep_baseline"]
        rf = row["strategies"]["ml_random_forest"]
        b1 = row["strategies"]["dhriti_bio_adaptive"]
        b4 = row["strategies"]["dhriti_iterative_4round"]
        t5_rows.append([
            f"{row['bug_id'].replace('Bugs4Q-', '')} ({tier})",
            row["category"],
            f"{row['initial_fidelity']:.3f}",
            f"{qr['final_fidelity']:.3f} ({'P' if qr['repaired'] else 'F'})",
            f"{rf['final_fidelity']:.3f} ({'P' if rf['repaired'] else 'F'})",
            f"{b1['final_fidelity']:.3f} ({'P' if b1['repaired'] else 'F'})",
            f"{b4['final_fidelity']:.3f} ({'P' if b4['repaired'] else 'F'})",
            f"{b4['total_oracle_calls']} / {_compact_ops(b4['operators_applied'])}",
        ])
    t5_rows.append([
        "Aggregate (n=10)",
        "5 Single-Edit + 5 Multi-Edit",
        f"{sum(r['initial_fidelity'] for r in b_per)/10:.3f}",
        f"{b_sum['qrep_baseline']['mean_final_fidelity']:.3f} ({b_sum['qrep_baseline']['repaired_all']}/10)",
        f"{b_sum['ml_random_forest']['mean_final_fidelity']:.3f} ({b_sum['ml_random_forest']['repaired_all']}/10)",
        f"{b_sum['dhriti_bio_adaptive']['mean_final_fidelity']:.3f} ({b_sum['dhriti_bio_adaptive']['repaired_all']}/10)",
        f"{b_sum['dhriti_iterative_4round']['mean_final_fidelity']:.3f} ({b_sum['dhriti_iterative_4round']['repaired_all']}/10)",
        f"{b_sum['dhriti_iterative_4round']['mean_total_oracle_calls']:.1f} mean",
    ])

    # ================= 1. BUILD WORD (.DOCX) =================
    doc = Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(10)
    normal_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal_style.paragraph_format.line_spacing = 1.15
    # Enforce Times New Roman on style XML too
    ns_rPr = normal_style.element.get_or_add_rPr()
    ns_rPr.insert(0, parse_xml(f'<w:rFonts {W_NS} w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman" w:eastAsia="Times New Roman"/>'))

    for sec in doc.sections:
        sec.page_width = Inches(8.5)
        sec.page_height = Inches(11.0)
        sec.top_margin = Inches(0.85)
        sec.bottom_margin = Inches(0.85)
        sec.left_margin = Inches(0.9)
        sec.right_margin = Inches(0.9)
        _add_page_number_footer(sec)

    # Title Page (Justified consistently per user request)
    tp = doc.add_paragraph()
    tp.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    tp.paragraph_format.space_before = Pt(4)
    tp.paragraph_format.space_after = Pt(10)
    tp.paragraph_format.line_spacing = 1.15
    _set_run_font(tp.add_run(title), "Times New Roman", 14.0, bold=True)

    # Author line with proper superscript 1*
    pa = doc.add_paragraph()
    pa.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pa.paragraph_format.space_before = Pt(0)
    pa.paragraph_format.space_after = Pt(3)
    _set_run_font(pa.add_run("Author: "), "Times New Roman", 10.0, bold=True)
    _set_run_font(pa.add_run("Inbathamizhan S"), "Times New Roman", 10.0)
    r_sup1 = pa.add_run("1*")
    r_sup1.font.superscript = True
    _set_run_font(r_sup1, "Times New Roman", 10.0)

    # Affiliation line with proper superscript 1
    paff = doc.add_paragraph()
    paff.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paff.paragraph_format.space_before = Pt(0)
    paff.paragraph_format.space_after = Pt(3)
    _set_run_font(paff.add_run("Affiliation: "), "Times New Roman", 10.0, bold=True)
    r_sup2 = paff.add_run("1")
    r_sup2.font.superscript = True
    _set_run_font(r_sup2, "Times New Roman", 10.0)
    _set_run_font(
        paff.add_run("Department of Computer Science and Engineering, Kalasalingam Academy of Research and Education, Virudhunagar, Tamil Nadu, India"),
        "Times New Roman",
        10.0,
    )

    _add_body(doc, "https://orcid.org/0009-0008-3813-4772", bold_prefix="ORCID: ", space_after=3)
    _add_body(doc, "Inbathamizhan S | Email: itzz.inba05@gmail.com | Madurai, Tamil Nadu, India", bold_prefix="Corresponding Author: ", space_after=8)

    _add_heading_dec(doc, 1, "Abstract")
    _add_body(doc, abstract_text)
    _add_body(doc, keywords, bold_prefix="Keywords: ", space_after=8)

    _add_heading_dec(doc, 1, "Acknowledgments")
    _add_body(
        doc,
        "The author acknowledges Kalasalingam Academy of Research and Education for computational research support "
        "and the open-source Qiskit, scikit-learn, and Bugs4Q communities.",
        space_after=10,
    )
    doc.add_page_break()

    # Main Text Sections
    _add_heading_dec(doc, 1, "1 Introduction")
    for para in s1_paras:
        _add_body(doc, para)
    for lead, body in rq_items:
        _add_hanging_item(doc, "•", lead, body)

    _add_heading_dec(doc, 1, "2 Related Work")
    _add_heading_dec(doc, 2, "2.1 Quantum Program Debugging and Repair")
    for para in s2_1_paras:
        _add_body(doc, para)
    _add_heading_dec(doc, 2, "2.2 Machine Learning and Bio-Inspired Strategy Selection")
    _add_body(doc, s2_2)

    _add_heading_dec(doc, 1, "3 The DHṚTI Framework")
    _add_heading_dec(doc, 2, "3.1 Intermediate Representation and Measurement Preservation")
    _add_body(doc, s3_1)
    _add_figure(
        doc,
        1,
        "Fig1.png",
        "Architecture and closed-loop bio-adaptive repair workflow of DHṚTI illustrating slot-preserving DAG parsing, shot-based oracle comparison, SBFL localization, 32-feature characterization, four-signal biological–ML fusion, in-place repair synthesis, and online clonal memory feedback",
    )

    _add_heading_dec(doc, 2, "3.2 Projective Oracle and Spectrum-Based Fault Localization")
    _add_body(doc, s3_2_p1)
    # Eq (1): F(C, E) = ( Sum_x sqrt(p_C(x) p_E(x)) )^2
    eq1_xml = (
        _m_run("F")
        + _m_delim(_m_run("C") + _m_run(", ", italic=False) + _m_run("E"))
        + _m_run(" = ", italic=False)
        + _m_sup(
            _m_delim(
                _m_sum(
                    _m_run("x"),
                    _m_rad(
                        _m_sub(_m_run("p"), _m_run("C"))
                        + _m_delim(_m_run("x"))
                        + _m_sub(_m_run("p"), _m_run("E"))
                        + _m_delim(_m_run("x"))
                    ),
                )
            ),
            _m_run("2", italic=False),
        )
    )
    _add_omml_equation(doc, eq1_xml, "1")

    _add_body(doc, s3_2_p2)
    # Eq (2): s(i) = 0.65 * max(0, Delta F(i)) + 0.35 * |Delta F(i)|
    eq2_xml = (
        _m_run("s")
        + _m_delim(_m_run("i"))
        + _m_run(" = 0.65 · ", italic=False)
        + _m_run("max", italic=False)
        + _m_delim(_m_run("0, ", italic=False) + _m_run("ΔF", italic=False) + _m_delim(_m_run("i")))
        + _m_run(" + 0.35 · ", italic=False)
        + _m_delim(_m_run("ΔF", italic=False) + _m_delim(_m_run("i")), "|", "|")
    )
    _add_omml_equation(doc, eq2_xml, "2")

    _add_heading_dec(doc, 2, "3.3 Leak-Free 32-Dimensional Fault Characterization")
    _add_body(doc, s3_3)

    _add_heading_dec(doc, 2, "3.4 Bio-Adaptive Strategy Selection and Immune Memory")
    _add_body(doc, s3_4_p1)
    _add_body(doc, s3_4_p2)
    # Eq (3): Score(op | x) = Norm( M(op|x) [ (1 - w_b - w_m) P_ML(op|x) + w_b P_bio(op|x) + w_m M_hist(op|x) ] )
    op_x = _m_delim(_m_run("op", italic=False) + _m_run(" | ", italic=False) + _m_run("x"))
    eq3_xml = (
        _m_run("Score", italic=False)
        + op_x
        + _m_run(" = Norm", italic=False)
        + _m_delim(
            _m_run("M")
            + op_x
            + _m_delim(
                _m_delim(
                    _m_run("1 − ", italic=False)
                    + _m_sub(_m_run("w"), _m_run("b"))
                    + _m_run(" − ", italic=False)
                    + _m_sub(_m_run("w"), _m_run("m"))
                )
                + _m_sub(_m_run("P"), _m_run("ML", italic=False))
                + op_x
                + _m_run(" + ", italic=False)
                + _m_sub(_m_run("w"), _m_run("b"))
                + _m_sub(_m_run("P"), _m_run("bio", italic=False))
                + op_x
                + _m_run(" + ", italic=False)
                + _m_sub(_m_run("w"), _m_run("m"))
                + _m_sub(_m_run("M"), _m_run("hist", italic=False))
                + op_x,
                "[",
                "]",
            )
        )
    )
    _add_omml_equation(doc, eq3_xml, "3")

    _add_heading_dec(doc, 2, "3.5 In-Place Repair Synthesis and Multi-Round Continuation")
    _add_body(doc, s3_5)
    _add_heading_dec(doc, 2, "3.6 Disclosure of AI and Large Language Model Usage")
    _add_body(doc, s3_6)

    _add_heading_dec(doc, 1, "4 Experimental Design and Benchmarks")
    _add_heading_dec(doc, 2, "4.1 Synthetic Eight-Family Mutated Corpus")
    _add_body(doc, s4_1)
    _add_styled_table(
        doc,
        1,
        "Composition of the non-equivalent quantum benchmark corpus spanning eight families and seven fault classes",
        t1_headers,
        t1_rows,
        col_widths_in=[1.15, 2.55, 1.85, 1.15],
        center_cols={2, 3},
    )
    _add_heading_dec(doc, 2, "4.2 Real-World Bugs4Q Audit and Validation Protocol")
    _add_body(doc, s4_2)
    _add_heading_dec(doc, 2, "4.3 Evaluation Metrics and Leak-Free Grouping")
    _add_body(doc, s4_3)

    _add_heading_dec(doc, 1, "5 Results and Analysis")
    _add_heading_dec(doc, 2, "5.1 Operator Ranking Across Selectors Under GroupKFold")
    _add_body(doc, s5_1_p1)
    _add_body(doc, s5_1_p2)
    _add_styled_table(
        doc,
        2,
        "Five-fold circuit-grouped cross-validation comparison across nine repair operator selection strategies",
        t2_headers,
        t2_rows,
        col_widths_in=[2.15, 1.25, 1.25, 1.25, 0.80],
        center_cols={1, 2, 3, 4},
    )
    _add_figure(
        doc,
        2,
        "Fig2.png",
        "Five-fold GroupKFold operator-ranking metrics across nine strategies (a) and top-12 Random Forest Gini feature importances grouped across suspect gate context, oracle divergence, SBFL spectrum, and global circuit topology (b)",
    )
    _add_heading_dec(doc, 2, "5.2 Cross-Algorithm Generalization and Feature Contributions")
    _add_body(doc, s5_2_p1)
    _add_body(doc, s5_2_p2)
    _add_styled_table(
        doc,
        3,
        "Zero-shot Leave-One-Family-Out (LOFO) generalization across all eight held-out quantum algorithm families",
        t3_headers,
        t3_rows,
        col_widths_in=[1.45, 0.85, 0.90, 1.25, 0.95, 1.30],
        center_cols={1, 2, 3, 4, 5},
    )
    _add_figure(
        doc,
        3,
        "Fig3.png",
        "Leave-One-Family-Out zero-shot Top-1 operator prediction accuracy across eight quantum algorithm families (a) and sensitivity ablation over biological fusion weights alongside predicted SBFL Top-1 suspect-gate evaluation (b)",
    )
    _add_heading_dec(doc, 2, "5.3 End-to-End Closed-Loop Repair Versus QRep")
    _add_body(doc, s5_3_p1)
    _add_body(doc, s5_3_p2)
    _add_styled_table(
        doc,
        4,
        "Held-out closed-loop sequential repair benchmark (n = 38 stratified test circuits, budget = 60 candidates) including QRep baseline",
        t4_headers,
        t4_rows,
        col_widths_in=[1.85, 0.75, 0.85, 0.85, 0.80, 0.80, 0.80],
        center_cols={1, 2, 3, 4, 5, 6},
    )
    _add_heading_dec(doc, 2, "5.4 Real-World Bugs4Q Case-by-Case Validation")
    _add_body(doc, s5_4_p1)
    _add_body(doc, s5_4_p2)
    _add_styled_table(
        doc,
        5,
        "Case-by-case validation across all ten genuine circuit and measurement defects audited from Bugs4Q (Qiskit 2.5.2)",
        t5_headers,
        t5_rows,
        col_widths_in=[0.85, 1.35, 0.45, 0.65, 0.65, 0.65, 0.65, 1.45],
        center_cols={2, 3, 4, 5, 6},
        footnote="1E: single-edit defect tier; ME: multi-edit defect tier; P: passed (fidelity ≥ 0.95); F: failed within budget.",
    )
    _add_figure(
        doc,
        4,
        "Fig4.png",
        "Per-case fidelity progression across initial state, QRep, Random Forest, single-round BioAdaptive, and four-round iterative BioAdaptive on ten Bugs4Q defects (a) and Pareto trade-off between repair rate and mean total simulator oracle calls across synthetic and Bugs4Q suites (b)",
    )
    _add_heading_dec(doc, 2, "5.5 Ablation Studies")
    _add_body(doc, s5_5)

    _add_heading_dec(doc, 1, "6 Discussion and Threats to Validity")
    for para in s6_paras:
        _add_body(doc, para)

    _add_heading_dec(doc, 1, "7 Conclusion")
    _add_body(doc, s7)

    _add_heading_dec(doc, 1, "Statements and Declarations")
    decl_items = [
        ("Funding: ", "The author did not receive support from any organization for the submitted work."),
        ("Competing interests: ", "The author has no relevant financial or non-financial interests to disclose."),
        ("Ethics approval and consent: ", "Not applicable. This study does not involve human participants, biological samples, or animal subjects."),
        (
            "Data availability: ",
            "All synthetic quantum-circuit datasets (experiments/dataset.json), raw JSON evaluation logs "
            "(experiments/results_kfold.json, experiments/bugs4q_results.json), and ported benchmark definitions supporting "
            "the findings of this study are openly available at https://github.com/itzz-inbathamizhanS/dhriti. The upstream "
            "Bugs4Q benchmark is publicly archived at https://github.com/Z-928/Bugs4Q-Framework.",
        ),
        ("Code availability: ", "The full DHṚTI implementation, test suite, and figure generation scripts are publicly available at https://github.com/itzz-inbathamizhanS/dhriti."),
        ("Author contributions: ", "Inbathamizhan S conceived the study, designed and implemented the architecture and experiments, analyzed the data, and wrote and approved the final manuscript."),
    ]
    for lbl, txt in decl_items:
        _add_hanging_item(doc, "•", lbl, txt)

    _add_heading_dec(doc, 1, "References")
    for ref_txt, _ in references:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.left_indent = Inches(0.3)
        p.paragraph_format.first_line_indent = Inches(-0.3)
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.1
        _set_run_font(p.add_run(ref_txt), "Times New Roman", 9.5)

    DOCX_OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(DOCX_OUT))
    print(f"Wrote formatted Word manuscript: {DOCX_OUT}")

    # ================= 2. BUILD LATEX (.TEX) =================
    def _apply_math_tokens(s: str, ordered_rules: list[tuple[str, str, bool]]) -> tuple[str, list[str]]:
        """Replace math expressions with protected tokens so escaping never touches math mode."""
        tokens: list[str] = []

        def _stash(tex_math: str) -> str:
            idx = len(tokens)
            tokens.append(tex_math)
            return f"@@MATHTK{idx}@@"

        out = s
        for pattern, repl, is_regex in ordered_rules:
            if is_regex:
                def _sub_fn(m: re.Match[str], tmpl: str = repl) -> str:
                    res = tmpl
                    for gi, gv in enumerate(m.groups(), 1):
                        res = res.replace(f"<<{gi}>>", gv)
                    return _stash(res)

                out = re.sub(pattern, _sub_fn, out)
            else:
                if pattern in out:
                    out = out.replace(pattern, _stash(repl))
        return out, tokens

    def _restore_math_tokens(s: str, tokens: list[str]) -> str:
        for idx, val in enumerate(tokens):
            s = s.replace(f"@@MATHTK{idx}@@", val)
        return s

    def _tex_cell(s: str) -> str:
        rules = [
            (r"fidelity\s*≥\s*0\.95", r"fidelity $\ge 0.95$", True),
            (r"\(×(\d+)\)", r"($\times <<1>>$)", True),
            (r"\bn\s*=\s*(\d+)\b", r"$n = <<1>>$", True),
            (r"\bn=(\d+)\b", r"$n=<<1>>$", True),
            ("F₀", r"$F_0$", False),
            ("±", r"$\pm$", False),
            ("×", r"$\times$", False),
            ("≥", r"$\ge$", False),
            ("≤", r"$\le$", False),
        ]
        t, toks = _apply_math_tokens(str(s), rules)
        t = (
            t.replace("Ṛ", r"\d{R}")
            .replace("—", "---")
            .replace("–", "--")
            .replace("’", "'")
            .replace("_", r"\_")
            .replace("%", r"\%")
            .replace("&", r"\&")
            .replace("#", r"\#")
        )
        return _restore_math_tokens(t, toks)

    def _to_tex(s: str) -> str:
        # Step 1: Convert citations BEFORE math/escaping so underscores or years stay intact
        cite_tokens: list[str] = []

        def _stash_cite(cmd: str) -> str:
            idx = len(cite_tokens)
            cite_tokens.append(cmd)
            return f"@@CITETK{idx}@@"

        citations = [
            ("(Javadi-Abhari et al. 2024)", r"\citep{javadi2024qiskit}"),
            ("(Huang and Martonosi 2019; Li et al. 2020)", r"\citep{huang2019statistical,li2020projection}"),
            ("(Huang and Martonosi 2019)", r"\citep{huang2019statistical}"),
            ("(Li et al. 2020)", r"\citep{li2020projection}"),
            ("(Zhao et al. 2023)", r"\citep{zhao2023bugs4q}"),
            ("(Le Goues et al. 2012)", r"\citep{legoues2012genprog}"),
            ("(Valueian et al. 2022)", r"\citep{valueian2022siturepair}"),
            ("(Bouzenia et al. 2025)", r"\citep{bouzenia2025repairagent}"),
            ("(Li et al. 2024)", r"\citep{li2024unitar}"),
            ("(Tan et al. 2025)", r"\citep{tan2025hornbro}"),
            ("(Mendiluze Usandizaga et al. 2026)", r"\citep{mendiluze2026qrep}"),
            ("(Guo et al. 2024; Pham et al. 2026; Yoshida et al. 2026)", r"\citep{guo2024repairing,pham2026qbuglm,yoshida2026leveraging}"),
            ("(Ceccaldi et al. 2016)", r"\citep{ceccaldi2016repair}"),
            ("(Jiricny 2006)", r"\citep{jiricny2006multifaceted}"),
            ("(Naqvi et al. 2021)", r"\citep{naqvi2021adaptive}"),
            ("(Mendiluze et al. 2021)", r"\citep{mendiluze2021muskit}"),
            ("(Fortunato et al. 2022)", r"\citep{fortunato2022mutation}"),
            ("(Guo et al. 2024)", r"\citep{guo2024repairing}"),
            ("(Yoshida et al. 2026)", r"\citep{yoshida2026leveraging}"),
            ("(Pham et al. 2026)", r"\citep{pham2026qbuglm}"),
            ("Brahmbhatt et al. (2026)", r"\citet{brahmbhatt2026benchmarking}"),
            ("(Saleh et al. 2026)", r"\citep{saleh2026recist}"),
            ("(Abreu et al. 2009)", r"\citep{abreu2009practical}"),
            ("(Breiman 2001)", r"\citep{breiman2001random}"),
            ("(Pedregosa et al. 2011)", r"\citep{pedregosa2011scikit}"),
            ("(Powell 1994)", r"\citep{powell1994cobyla}"),
            ("Li et al. (2024)", r"\citet{li2024unitar}"),
        ]
        t = s
        for src, dst in citations:
            if src in t:
                t = t.replace(src, _stash_cite(dst))

        # Step 2: Longest-match math & symbol tokenization (prevents nested $ or partial collisions)
        math_rules = [
            ("ΔF(i) = F(C₋ᵢ, E) − F(C, E)", r"$\Delta F(i) = F(C_{-i}, E) - F(C, E)$", False),
            ("M(op | x) ∈ {0.0, 0.05, 1.0}", r"$M(\mathrm{op} \mid x) \in \{0.0, 0.05, 1.0\}$", False),
            ("w_b ∈ {0.00, 0.10, 0.15, 0.25, 0.35}", r"$w_b \in \{0.00, 0.10, 0.15, 0.25, 0.35\}$", False),
            ("w_b = 0.10–0.25", r"$w_b = 0.10\text{--}0.25$", False),
            ("F(C, E) < τ", r"$F(C, E) < \tau$", False),
            ("τ = 0.95", r"$\tau = 0.95$", False),
            ("F₀ ≤ 0.858", r"$F_0 \le 0.858$", False),
            ("x ∈ ℝ³²", r"$x \in \mathbb{R}^{32}$", False),
            ("0 ≤ i < L", r"$0 \le i < L$", False),
            ("P_ML(op | x)", r"$P_{\mathrm{ML}}(\mathrm{op} \mid x)$", False),
            ("P_bio(op | x)", r"$P_{\mathrm{bio}}(\mathrm{op} \mid x)$", False),
            ("M_hist(op | x)", r"$M_{\mathrm{hist}}(\mathrm{op} \mid x)$", False),
            ("Score(op | x)", r"$\mathrm{Score}(\mathrm{op} \mid x)$", False),
            ("|01⟩ vs. |10⟩", r"$\lvert 01\rangle$ vs.\ $\lvert 10\rangle$", False),
            ("|011⟩", r"$\lvert 011\rangle$", False),
            ("ΔF(i) > 0.02", r"$\Delta F(i) > 0.02$", False),
            ("ΔF > 0.01", r"$\Delta F > 0.01$", False),
            ("|ΔF(i)|", r"$\lvert \Delta F(i) \rvert$", False),
            ("|ΔF|", r"$\lvert \Delta F \rvert$", False),
            ("ΔF(i)", r"$\Delta F(i)$", False),
            ("ΔF", r"$\Delta F$", False),
            ("F(C₋ᵢ, E)", r"$F(C_{-i}, E)$", False),
            ("F(C, E)", r"$F(C, E)$", False),
            ("F ≥ 0.95", r"$F \ge 0.95$", False),
            ("≥ 0.99", r"$\ge 0.99$", False),
            ("≥ 0.95", r"$\ge 0.95$", False),
            ("mean F = 0.681", r"mean $F = 0.681$", False),
            ("mean F = 0.802", r"mean $F = 0.802$", False),
            ("mean F = 0.916", r"mean $F = 0.916$", False),
            ("mean F = 0.983", r"mean $F = 0.983$", False),
            ("F = 0.000", r"$F = 0.000$", False),
            ("w_b = 0.15", r"$w_b = 0.15$", False),
            ("w_b = 0.25", r"$w_b = 0.25$", False),
            ("w_m = 0.15", r"$w_m = 0.15$", False),
            ("w_m = 0", r"$w_m = 0$", False),
            ("n < 2", r"$n < 2$", False),
            ("L < 2", r"$L < 2$", False),
            ("S = 4096", r"$S = 4096$", False),
            ("K = 5", r"$K = 5$", False),
            ("k = 5", r"$k = 5$", False),
            ("top-K", r"top-$K$", False),
            ("1/rank", r"$1/\mathrm{rank}$", False),
            ("s(i)", r"$s(i)$", False),
            ("gᵢ", r"$g_i$", False),
            ("L₁", r"$L_1$", False),
            ("F₀", r"$F_0$", False),
            ("±2", r"$\pm 2$", False),
            (r"(\d+\.\d+)%\s*±\s*(\d+\.\d+)%", r"$<<1>>\% \pm <<2>>\%$", True),
            (r"±\s*(\d+\.\d+)%", r"$\pm <<1>>\%$", True),
            (r"(\d+\.\d+)\s*±\s*(\d+\.\d+)", r"$<<1>> \pm <<2>>$", True),
            (r"(\d+\.\d+)\s*→\s*(\d+\.\d+)", r"$<<1>> \rightarrow <<2>>$", True),
            (r"(\d+(?:\.\d+)?)×", r"$<<1>>\times$", True),
            ("±", r"$\pm$", False),
            ("×", r"$\times$", False),
            ("→", r"$\rightarrow$", False),
            ("≥", r"$\ge$", False),
            ("≤", r"$\le$", False),
            ("τ", r"$\tau$", False),
            ("∈", r"$\in$", False),
        ]
        t, math_tokens = _apply_math_tokens(t, math_rules)

        # Step 3: Normalize dashes/quotes and escape TeX special characters in prose only
        t = (
            t.replace("Ṛ", r"\d{R}")
            .replace("—", "---")
            .replace("–", "--")
            .replace("’", "'")
            .replace("‘", "`")
            .replace("“", "``")
            .replace("”", "''")
            .replace("_", r"\_")
            .replace("%", r"\%")
            .replace("&", r"\&")
            .replace("#", r"\#")
        )
        t = re.sub(r"\b(Fig\.|Eq\.|Table)\s+", r"\1~", t)

        # Step 4: Restore protected math & citation tokens
        t = _restore_math_tokens(t, math_tokens)
        for idx, val in enumerate(cite_tokens):
            t = t.replace(f"@@CITETK{idx}@@", val)
        return t

    def _make_tex_table(label: str, cap: str, headers: list[str], rows: list[list[str]], colspec: str, foot: str | None = None) -> str:
        lines = [
            r"\begin{table}[t]",
            f"\\caption{{{_tex_cell(cap)}}}",
            f"\\label{{tab:{label}}}",
            r"\resizebox{\textwidth}{!}{%",
            f"\\begin{{tabular}}{{{colspec}}}",
            r"\toprule",
            " & ".join(_tex_cell(h) for h in headers) + r" \\",
            r"\midrule",
        ]
        for idx_r, row in enumerate(rows):
            if idx_r == len(rows) - 1 and row[0].startswith("Aggregate"):
                lines.append(r"\midrule")
            lines.append(" & ".join(_tex_cell(c) for c in row) + r" \\")
        lines.extend([r"\botrule", r"\end{tabular}%", "}"])
        if foot:
            lines.append(f"\\par\\vspace{{2pt}}{{\\footnotesize\\emph{{{_tex_cell(foot)}}}}}")
        lines.append(r"\end{table}")
        return "\n".join(lines)

    rq_tex = "\n".join(f"\\item \\textbf{{{_to_tex(lead.rstrip())}}} {_to_tex(body)}" for lead, body in rq_items)

    tex_body = f"""\\documentclass[pdflatex,sn-basic]{{sn-jnl}}

\\usepackage[utf8]{{inputenc}}
\\usepackage[T1]{{fontenc}}
\\usepackage{{graphicx}}
\\usepackage{{multirow}}
\\usepackage{{amsmath,amssymb,amsfonts}}
\\usepackage{{booktabs}}
\\usepackage{{textcomp}}
\\usepackage{{hyperref}}

\\begin{{document}}

\\title[DH\\d{{R}}TI: Bio-Adaptive Quantum Circuit Repair]{{{_to_tex(title)}}}

\\author*[1]{{\\fnm{{Inbathamizhan}} \\sur{{S}}}}\\email{{itzz.inba05@gmail.com}}

\\affil*[1]{{\\orgdiv{{Department of Computer Science and Engineering}}, \\orgname{{Kalasalingam Academy of Research and Education}}, \\orgaddress{{\\city{{Virudhunagar}}, \\state{{Tamil Nadu}}, \\country{{India}}}}}}
\\affil{{\\orgaddress{{\\city{{Madurai}}, \\state{{Tamil Nadu}}, \\country{{India}}}} (Corresponding Author; ORCID: \\url{{https://orcid.org/0009-0008-3813-4772}})}}

\\abstract{{{_to_tex(abstract_text)}}}

\\keywords{{Quantum program repair, Quantum machine intelligence, Bio-inspired computing, Spectrum-based fault localization, Automated software debugging}}

\\maketitle

\\section{{Introduction}}\\label{{sec:intro}}
{chr(10).join(_to_tex(p) + chr(10) for p in s1_paras)}
Our empirical investigation is governed by four research questions:
\\begin{{itemize}}
{rq_tex}
\\end{{itemize}}

\\section{{Related Work}}\\label{{sec:related}}
\\subsection{{Quantum Program Debugging and Repair}}
{chr(10).join(_to_tex(p) + chr(10) for p in s2_1_paras)}

\\subsection{{Machine Learning and Bio-Inspired Strategy Selection}}
{_to_tex(s2_2)}

\\section{{The DH\\d{{R}}TI Framework}}\\label{{sec:method}}
\\subsection{{Intermediate Representation and Measurement Preservation}}
{_to_tex(s3_1)}

\\begin{{figure}}[t]
\\centering
\\includegraphics[width=0.96\\textwidth]{{figures/Fig1.eps}}
\\caption{{Architecture and closed-loop bio-adaptive repair workflow of DH\\d{{R}}TI illustrating slot-preserving DAG parsing, shot-based oracle comparison, SBFL localization, 32-feature characterization, four-signal biological--ML fusion, in-place repair synthesis, and online clonal memory feedback}}
\\label{{fig:arch}}
\\end{{figure}}

\\subsection{{Projective Oracle and Spectrum-Based Fault Localization}}
{_to_tex(s3_2_p1)}

\\begin{{equation}}
F(C, E) = \\left(\\sum_{{x}} \\sqrt{{p_C(x)\\,p_E(x)}}\\right)^{{2}}
\\label{{eq:fidelity}}
\\end{{equation}}

{_to_tex(s3_2_p2)}

\\begin{{equation}}
s(i) = 0.65 \\max\\bigl(0, \\Delta F(i)\\bigr) + 0.35\\,\\lvert \\Delta F(i)\\rvert
\\label{{eq:sbfl}}
\\end{{equation}}

\\subsection{{Leak-Free 32-Dimensional Fault Characterization}}
{_to_tex(s3_3)}

\\subsection{{Bio-Adaptive Strategy Selection and Immune Memory}}
{_to_tex(s3_4_p1)}

{_to_tex(s3_4_p2)}

\\begin{{equation}}
\\mathrm{{Score}}(\\mathrm{{op}} \\mid x) = \\mathrm{{Norm}}\\!\\left( M(\\mathrm{{op}} \\mid x)\\Bigl[(1 - w_b - w_m)P_{{\\mathrm{{ML}}}}(\\mathrm{{op}} \\mid x) + w_b P_{{\\mathrm{{bio}}}}(\\mathrm{{op}} \\mid x) + w_m M_{{\\mathrm{{hist}}}}(\\mathrm{{op}} \\mid x)\\Bigr] \\right)
\\label{{eq:score}}
\\end{{equation}}

\\subsection{{In-Place Repair Synthesis and Multi-Round Continuation}}
{_to_tex(s3_5)}

\\subsection{{Disclosure of AI and Large Language Model Usage}}
{_to_tex(s3_6)}

\\section{{Experimental Design and Benchmarks}}\\label{{sec:exp}}
\\subsection{{Synthetic Eight-Family Mutated Corpus}}
{_to_tex(s4_1)}

{_make_tex_table("corpus", "Composition of the non-equivalent quantum benchmark corpus spanning eight families and seven fault classes", t1_headers, t1_rows, "llcc")}

\\subsection{{Real-World Bugs4Q Audit and Validation Protocol}}
{_to_tex(s4_2)}

\\subsection{{Evaluation Metrics and Leak-Free Grouping}}
{_to_tex(s4_3)}

\\section{{Results and Analysis}}\\label{{sec:results}}
\\subsection{{Operator Ranking Across Selectors Under GroupKFold}}
{_to_tex(s5_1_p1)}

{_to_tex(s5_1_p2)}

{_make_tex_table("gkf", "Five-fold circuit-grouped cross-validation comparison across nine repair operator selection strategies", t2_headers, t2_rows, "lcccc")}

\\begin{{figure}}[t]
\\centering
\\includegraphics[width=0.96\\textwidth]{{figures/Fig2.eps}}
\\caption{{Five-fold GroupKFold operator-ranking metrics across nine strategies (a) and top-12 Random Forest Gini feature importances grouped across suspect gate context, oracle divergence, SBFL spectrum, and global circuit topology (b)}}
\\label{{fig:gkf}}
\\end{{figure}}

\\subsection{{Cross-Algorithm Generalization and Feature Contributions}}
{_to_tex(s5_2_p1)}

{_to_tex(s5_2_p2)}

{_make_tex_table("lofo", "Zero-shot Leave-One-Family-Out (LOFO) generalization across all eight held-out quantum algorithm families", t3_headers, t3_rows, "lccccc")}

\\begin{{figure}}[t]
\\centering
\\includegraphics[width=0.96\\textwidth]{{figures/Fig3.eps}}
\\caption{{Leave-One-Family-Out zero-shot Top-1 operator prediction accuracy across eight quantum algorithm families (a) and sensitivity ablation over biological fusion weights alongside predicted SBFL Top-1 suspect-gate evaluation (b)}}
\\label{{fig:lofo}}
\\end{{figure}}

\\subsection{{End-to-End Closed-Loop Repair Versus QRep}}
{_to_tex(s5_3_p1)}

{_to_tex(s5_3_p2)}

{_make_tex_table("e2e", "Held-out closed-loop sequential repair benchmark (n = 38 stratified test circuits, budget = 60 candidates) including QRep baseline", t4_headers, t4_rows, "lcccccc")}

\\subsection{{Real-World Bugs4Q Case-by-Case Validation}}
{_to_tex(s5_4_p1)}

{_to_tex(s5_4_p2)}

{_make_tex_table("bugs4q", "Case-by-case validation across all ten genuine circuit and measurement defects audited from Bugs4Q (Qiskit 2.5.2)", t5_headers, t5_rows, "llcccccl", foot="1E: single-edit defect tier; ME: multi-edit defect tier; P: passed (fidelity ≥ 0.95); F: failed within budget.")}

\\begin{{figure}}[t]
\\centering
\\includegraphics[width=0.96\\textwidth]{{figures/Fig4.eps}}
\\caption{{Per-case fidelity progression across initial state, QRep, Random Forest, single-round BioAdaptive, and four-round iterative BioAdaptive on ten Bugs4Q defects (a) and Pareto trade-off between repair rate and mean total simulator oracle calls across synthetic and Bugs4Q suites (b)}}
\\label{{fig:bugs4q}}
\\end{{figure}}

\\subsection{{Ablation Studies}}
{_to_tex(s5_5)}

\\section{{Discussion and Threats to Validity}}\\label{{sec:disc}}
{chr(10).join(_to_tex(p) + chr(10) for p in s6_paras)}

\\section{{Conclusion}}\\label{{sec:conc}}
{_to_tex(s7)}

\\backmatter

\\bmhead{{Acknowledgments}}
The author acknowledges Kalasalingam Academy of Research and Education for computational research support and the open-source Qiskit, scikit-learn, and Bugs4Q communities.

\\section*{{Statements and Declarations}}
\\begin{{itemize}}
\\item \\textbf{{Funding:}} The author did not receive support from any organization for the submitted work.
\\item \\textbf{{Competing interests:}} The author has no relevant financial or non-financial interests to disclose.
\\item \\textbf{{Ethics approval and consent:}} Not applicable. This study does not involve human participants, biological samples, or animal subjects.
\\item \\textbf{{Data availability:}} All synthetic datasets, experimental JSON logs, and benchmark ports are available at \\url{{https://github.com/itzz-inbathamizhanS/dhriti}}.
\\item \\textbf{{Code availability:}} Source code and reproducibility scripts are available at \\url{{https://github.com/itzz-inbathamizhanS/dhriti}}.
\\item \\textbf{{Author contributions:}} Inbathamizhan S conceived the study, designed and implemented the architecture and experiments, analyzed the data, and wrote and approved the final manuscript.
\\end{{itemize}}

\\bibliography{{references}}

\\end{{document}}
"""
    TEX_OUT.write_text(tex_body, encoding="utf-8")
    print(f"Wrote formatted LaTeX manuscript: {TEX_OUT}")

    # Strict XML + OOXML + Citation + Justification + LaTeX Hygiene Verification
    bib_keys = set(re.findall(r"@\w+\{([^,]+),", (ROOT / "paper" / "references.bib").read_text(encoding="utf-8")))
    cited_keys = set()
    for match in re.findall(r"\\cite[pt]?\{([^}]+)\}", tex_body):
        for k in match.split(","):
            cited_keys.add(k.strip())
    assert cited_keys == bib_keys, f"Mismatch cited vs bib: missing={cited_keys-bib_keys}, uncited={bib_keys-cited_keys}"
    assert "][" not in tex_body and "[insert" not in tex_body
    assert "$$" not in tex_body, "Double-dollar math delimiter leak found in LaTeX!"
    assert r"|\$" not in tex_body and r"\$|" not in tex_body, "Broken delimiter around $ found in LaTeX!"
    assert tex_body.count("$") % 2 == 0, "Unbalanced $ math delimiters in LaTeX!"
    for ascii_leak in (">=", "<=", "+/-", "->", "=>"):
        assert ascii_leak not in tex_body, f"Raw ASCII math leak {ascii_leak!r} in LaTeX!"
    for unicode_leak in ("−", "≥", "≤", "±", "×", "→", "∈", "τ", "Δ", "ℝ", "Ṛ", "₀", "ᵢ", "³", "²", "–", "—", "’", "‘", "“", "”"):
        assert unicode_leak not in tex_body, f"Unconverted Unicode symbol {unicode_leak!r} in LaTeX!"
    for fig_i in range(1, 5):
        assert (FIG_DIR / f"Fig{fig_i}.eps").exists(), f"Missing Fig{fig_i}.eps"
        assert (FIG_DIR / f"Fig{fig_i}.png").exists(), f"Missing Fig{fig_i}.png"

    with zipfile.ZipFile(DOCX_OUT) as zf:
        xml_bytes = zf.read("word/document.xml")
    tree = etree.fromstring(xml_bytes)
    omath_nodes = tree.findall(".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath")
    assert len(omath_nodes) == 3, f"Expected 3 native Word OMML equations, got {len(omath_nodes)}"

    reloaded = Document(str(DOCX_OUT))
    assert len(reloaded.tables) == 5
    assert len(reloaded.inline_shapes) == 4
    w_drawing_tag = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing"
    m_omath_tag = "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"
    non_justified = []
    leading_space_paras = []
    empty_paras = []
    for idx_p, p in enumerate(reloaded.paragraphs):
        has_drawing = p._p.find(f".//{w_drawing_tag}") is not None
        has_math = p._p.find(f".//{m_omath_tag}") is not None
        has_page_brk = any(b.get(qn("w:type")) == "page" for b in p._p.findall(f".//{qn('w:br')}"))
        if not p.text and not has_drawing and not has_math and not has_page_brk:
            empty_paras.append(idx_p)
        if p.text.startswith(" "):
            leading_space_paras.append((idx_p, p.text[:30]))
        # Check every non-heading, non-drawing, non-math, non-empty paragraph is JUSTIFY
        is_heading = (p.paragraph_format.keep_with_next is True) and not p.text.startswith("Table ")
        if p.text.strip() and not is_heading and not has_drawing and not has_math:
            if p.alignment != WD_ALIGN_PARAGRAPH.JUSTIFY:
                non_justified.append((idx_p, str(p.alignment), p.text[:40]))
    assert not empty_paras, f"Unexpected empty spacer paragraphs: {empty_paras}"
    assert not leading_space_paras, f"Space-bar indentation found: {leading_space_paras}"
    assert not non_justified, f"Non-justified paragraphs found: {non_justified}"

    print(
        f"Verification PASSED: Abstract={abs_words} words | Tables={len(reloaded.tables)} | "
        f"Figures={len(reloaded.inline_shapes)} | Native Word Equations={len(omath_nodes)} | "
        f"Non-Justified=0 | Citations={len(cited_keys)}/{len(bib_keys)}"
    )


if __name__ == "__main__":
    main()
