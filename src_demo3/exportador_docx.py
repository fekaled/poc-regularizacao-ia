"""
Exportador institucional para Microsoft Word (.docx) da Frente 3.

Gera o relatório executivo em `data/Relatorio_IMOVEL-PB-0042.docx` com cabeçalho
e rodapé institucionais, grade de KPIs, conversão Markdown -> DOCX das 6 seções,
tabelas estilizadas (Inconsistências, Checklist, EAP, Grounding) e Quadro de
Assinaturas sincronizado com os status Human-in-the-Loop (OAB, CREA/CAU, PMP).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from schemas import (
    AuditoriaPlanoOutput,
    ExtracaoOutput,
    FILE_03_DOCX,
    MinutaAuditadaOutput,
)
from src_demo3.grounding import formatar_numero_br

# Paleta corporativa
_NAVY_HEX = "1B365D"
_SLATE_HEX = "4A607A"
_BORDER_HEX = "CBD5E1"
_ZEBRA_HEX = "F8FAFC"
_CALLOUT_HEX = "F1F5F9"
_RED_BG_HEX = "FDE8E8"
_AMBER_BG_HEX = "FEF3C7"
_GREEN_BG_HEX = "DEF7EC"

_NAVY_RGB = RGBColor(0x1B, 0x36, 0x5D)
_SLATE_RGB = RGBColor(0x4A, 0x60, 0x7A)
_TEXT_RGB = RGBColor(0x1E, 0x29, 0x3B)
_MUTED_RGB = RGBColor(0x64, 0x74, 0x8B)
_WHITE_RGB = RGBColor(0xFF, 0xFF, 0xFF)
_RED_RGB = RGBColor(0x99, 0x1B, 0x1B)
_AMBER_RGB = RGBColor(0x92, 0x40, 0x0E)
_GREEN_RGB = RGBColor(0x06, 0x5F, 0x46)

_FONT_NAME = "Calibri"


def _set_cell_shading(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for existing in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(existing)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    tc_pr.append(shd)


def _set_cell_margins(cell, top: int = 90, bottom: int = 90, left: int = 120, right: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for existing in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(existing)
    tc_mar = OxmlElement("w:tcMar")
    for lado, valor in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{lado}")
        node.set(qn("w:w"), str(valor))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _set_table_borders(table, color: str = _BORDER_HEX) -> None:
    tbl_pr = table._tbl.tblPr
    for existing in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(existing)
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        "</w:tblBorders>"
    )
    tbl_pr.append(borders)


def _set_row_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))
    tr_pr.append(OxmlElement("w:cantSplit"))


def _set_row_cant_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:cantSplit"))


def _add_field_run(paragraph, field_name: str, font_size: int = 8) -> None:
    run = paragraph.add_run()
    run.font.name = _FONT_NAME
    run.font.size = Pt(font_size)
    run.font.color.rgb = _MUTED_RGB

    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    fld_separate = OxmlElement("w:fldChar")
    fld_separate.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")

    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_separate)
    run._r.append(fld_end)


def _formatar_run(
    run,
    size: int = 10,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor = _TEXT_RGB,
) -> None:
    run.font.name = _FONT_NAME
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = color


def _adicionar_runs_inline_markdown(paragraph, texto: str, size: int = 10, color: RGBColor = _TEXT_RGB) -> None:
    """Converte trechos **negrito**, *itálico* e `código` em runs nativos do Word."""
    padrao = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)")
    pos = 0
    for match in padrao.finditer(texto):
        if match.start() > pos:
            r = paragraph.add_run(texto[pos:match.start()])
            _formatar_run(r, size=size, color=color)

        token = match.group(0)
        if token.startswith("**") and token.endswith("**"):
            r = paragraph.add_run(token[2:-2])
            _formatar_run(r, size=size, bold=True, color=color)
        elif token.startswith("`") and token.endswith("`"):
            r = paragraph.add_run(token[1:-1])
            _formatar_run(r, size=size, bold=True, color=_NAVY_RGB)
        elif token.startswith("*") and token.endswith("*"):
            r = paragraph.add_run(token[1:-1])
            _formatar_run(r, size=size, italic=True, color=color)
        pos = match.end()

    if pos < len(texto):
        r = paragraph.add_run(texto[pos:])
        _formatar_run(r, size=size, color=color)


def _adicionar_cabecalho_secao(doc: Document, titulo: str, nivel: int = 2) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12 if nivel == 2 else 8)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True

    if nivel == 1:
        r = p.add_run(titulo)
        _formatar_run(r, size=15, bold=True, color=_NAVY_RGB)
    elif nivel == 2:
        p_pr = p._p.get_or_add_pPr()
        p_bdr = parse_xml(
            f'<w:pBdr {nsdecls("w")}>'
            f'<w:bottom w:val="single" w:sz="8" w:space="3" w:color="{_NAVY_HEX}"/>'
            "</w:pBdr>"
        )
        p_pr.append(p_bdr)
        r = p.add_run(titulo)
        _formatar_run(r, size=12, bold=True, color=_NAVY_RGB)
    else:
        r = p.add_run(titulo)
        _formatar_run(r, size=10, bold=True, color=_SLATE_RGB)


def _adicionar_tabela_estilizada(
    doc: Document,
    cabecalhos: list[str],
    linhas: list[list[str]],
    larguras_cm: Optional[list[float]] = None,
    cores_celulas: Optional[dict[tuple[int, int], tuple[str, RGBColor]]] = None,
) -> None:
    tabela = doc.add_table(rows=1 + len(linhas), cols=len(cabecalhos))
    tabela.alignment = WD_TABLE_ALIGNMENT.CENTER
    tabela.autofit = False
    _set_table_borders(tabela, _BORDER_HEX)

    hdr_row = tabela.rows[0]
    _set_row_header(hdr_row)
    for col_idx, titulo in enumerate(cabecalhos):
        cell = hdr_row.cells[col_idx]
        if larguras_cm and col_idx < len(larguras_cm):
            cell.width = Cm(larguras_cm[col_idx])
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_shading(cell, _NAVY_HEX)
        _set_cell_margins(cell, top=100, bottom=100, left=100, right=100)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(titulo)
        _formatar_run(r, size=9, bold=True, color=_WHITE_RGB)

    for row_idx, dados in enumerate(linhas):
        row = tabela.rows[row_idx + 1]
        _set_row_cant_split(row)
        bg_padrao = _ZEBRA_HEX if row_idx % 2 == 1 else "FFFFFF"
        for col_idx, valor in enumerate(dados):
            cell = row.cells[col_idx]
            if larguras_cm and col_idx < len(larguras_cm):
                cell.width = Cm(larguras_cm[col_idx])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_margins(cell, top=80, bottom=80, left=100, right=100)

            bg_celula = bg_padrao
            cor_texto = _TEXT_RGB
            negrito = False
            if cores_celulas and (row_idx, col_idx) in cores_celulas:
                bg_celula, cor_texto = cores_celulas[(row_idx, col_idx)]
                negrito = True

            _set_cell_shading(cell, bg_celula)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(valor)
            _formatar_run(r, size=9, bold=negrito, color=cor_texto)

    espaco = doc.add_paragraph()
    espaco.paragraph_format.space_before = Pt(0)
    espaco.paragraph_format.space_after = Pt(4)


def _eh_linha_separadora_tabela_md(linha: str) -> bool:
    limpa = linha.strip().strip("|").strip()
    if not limpa:
        return False
    partes = [p.strip() for p in limpa.split("|")]
    return all(bool(re.fullmatch(r":?-{2,}:?", p)) for p in partes)


def _parse_linha_tabela_md(linha: str) -> list[str]:
    return [c.strip() for c in linha.strip().strip("|").split("|")]


def _renderizar_markdown_para_docx(doc: Document, markdown_texto: str) -> None:
    linhas = (markdown_texto or "").splitlines()
    idx = 0
    total = len(linhas)
    primeiro_h1_consumido = False

    while idx < total:
        linha = linhas[idx]
        limpa = linha.strip()

        if not limpa or limpa == "---":
            idx += 1
            continue

        # Bloco de tabela Markdown
        if limpa.startswith("|") and "|" in limpa[1:]:
            bloco_tabela: list[str] = []
            while idx < total and linhas[idx].strip().startswith("|"):
                bloco_tabela.append(linhas[idx].strip())
                idx += 1

            linhas_dados = [
                _parse_linha_tabela_md(ln)
                for ln in bloco_tabela
                if not _eh_linha_separadora_tabela_md(ln)
            ]
            if len(linhas_dados) >= 2:
                cabecalho = linhas_dados[0]
                corpo = [
                    row + [""] * max(0, len(cabecalho) - len(row))
                    for row in linhas_dados[1:]
                ]
                corpo = [row[: len(cabecalho)] for row in corpo]
                _adicionar_tabela_estilizada(doc, cabecalho, corpo)
            continue

        # Títulos (#, ##, ###)
        if limpa.startswith("### "):
            _adicionar_cabecalho_secao(doc, limpa[4:].strip(), nivel=3)
            idx += 1
            continue
        if limpa.startswith("## "):
            _adicionar_cabecalho_secao(doc, limpa[3:].strip(), nivel=2)
            idx += 1
            continue
        if limpa.startswith("# "):
            if not primeiro_h1_consumido:
                # O banner inicial já apresenta o título principal do documento
                primeiro_h1_consumido = True
            else:
                _adicionar_cabecalho_secao(doc, limpa[2:].strip(), nivel=1)
            idx += 1
            continue

        # Blockquote (> ...)
        if limpa.startswith(">"):
            texto_quote = limpa.lstrip(">").strip()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.5)
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(4)
            p_pr = p._p.get_or_add_pPr()
            p_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{_CALLOUT_HEX}"/>'))
            p_pr.append(
                parse_xml(
                    f'<w:pBdr {nsdecls("w")}>'
                    f'<w:left w:val="single" w:sz="18" w:space="8" w:color="{_SLATE_HEX}"/>'
                    "</w:pBdr>"
                )
            )
            _adicionar_runs_inline_markdown(p, texto_quote, size=9, color=_TEXT_RGB)
            idx += 1
            continue

        # Listas com marcador (- / *)
        if re.match(r"^[-*]\s+", limpa):
            texto_item = re.sub(r"^[-*]\s+", "", limpa)
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            _adicionar_runs_inline_markdown(p, texto_item, size=10, color=_TEXT_RGB)
            idx += 1
            continue

        # Listas numeradas (1. ...)
        if re.match(r"^\d+\.\s+", limpa):
            texto_item = re.sub(r"^\d+\.\s+", "", limpa)
            p = doc.add_paragraph(style="List Number")
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            _adicionar_runs_inline_markdown(p, texto_item, size=10, color=_TEXT_RGB)
            idx += 1
            continue

        # Parágrafo comum
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(4)
        _adicionar_runs_inline_markdown(p, limpa, size=10, color=_TEXT_RGB)
        idx += 1


def _cor_gravidade(gravidade: str) -> tuple[str, RGBColor]:
    if gravidade == "ALTA":
        return (_RED_BG_HEX, _RED_RGB)
    if gravidade == "MEDIA":
        return (_AMBER_BG_HEX, _AMBER_RGB)
    return (_GREEN_BG_HEX, _GREEN_RGB)


def _cor_status_hitl(status: str) -> tuple[str, RGBColor]:
    if status == "APROVADO":
        return (_GREEN_BG_HEX, _GREEN_RGB)
    if status == "AJUSTE_SOLICITADO":
        return (_RED_BG_HEX, _RED_RGB)
    return (_AMBER_BG_HEX, _AMBER_RGB)


def _configurar_cabecalho_e_rodape(
    doc: Document,
    minuta: MinutaAuditadaOutput,
    extracao: ExtracaoOutput,
) -> None:
    secao = doc.sections[0]
    secao.top_margin = Cm(2.0)
    secao.bottom_margin = Cm(2.0)
    secao.left_margin = Cm(1.8)
    secao.right_margin = Cm(1.8)

    # Cabeçalho institucional
    header = secao.header
    p_hdr = header.paragraphs[0]
    p_hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r_hdr = p_hdr.add_run(
        "GERÊNCIA DE REGULARIZAÇÃO FUNDIÁRIA — RELATÓRIO TÉCNICO VALIDADO POR IA  |  "
        f"{extracao.imovel_id} (Matrícula nº {extracao.matricula.numero})"
    )
    _formatar_run(r_hdr, size=8, bold=True, color=_SLATE_RGB)

    # Rodapé institucional com paginação dinâmica
    footer = secao.footer
    p_ftr = footer.paragraphs[0]
    p_ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    taxa = minuta.relatorio_grounding.taxa_lastro_pct
    data_str = minuta.gerado_em.strftime("%d/%m/%Y %H:%M")
    r_ftr1 = p_ftr.add_run(
        f"Auditoria de Grounding: {taxa:.1f}% lastreado | Modo: {minuta.modo_execucao} | "
        f"Gerado em {data_str} | Página "
    )
    _formatar_run(r_ftr1, size=8, color=_MUTED_RGB)
    _add_field_run(p_ftr, "PAGE", font_size=8)
    r_ftr2 = p_ftr.add_run(" de ")
    _formatar_run(r_ftr2, size=8, color=_MUTED_RGB)
    _add_field_run(p_ftr, "NUMPAGES", font_size=8)


def _adicionar_banner_e_kpis(
    doc: Document,
    minuta: MinutaAuditadaOutput,
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
) -> None:
    # Banner institucional de título
    banner = doc.add_table(rows=1, cols=1)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = banner.rows[0].cells[0]
    cell.width = Cm(17.4)
    _set_cell_shading(cell, _NAVY_HEX)
    _set_cell_margins(cell, top=160, bottom=160, left=180, right=180)

    p1 = cell.paragraphs[0]
    p1.paragraph_format.space_before = Pt(0)
    p1.paragraph_format.space_after = Pt(3)
    r_tag = p1.add_run("REGULARIZAÇÃO FUNDIÁRIA • DOCUMENTO AUDITADO POR MULTI-AGENTE IA")
    _formatar_run(r_tag, size=8, bold=True, color=RGBColor(0xBF, 0xDB, 0xFE))

    p2 = cell.add_paragraph()
    p2.paragraph_format.space_before = Pt(0)
    p2.paragraph_format.space_after = Pt(2)
    r_title = p2.add_run(minuta.titulo)
    _formatar_run(r_title, size=15, bold=True, color=_WHITE_RGB)

    p3 = cell.add_paragraph()
    p3.paragraph_format.space_before = Pt(0)
    p3.paragraph_format.space_after = Pt(0)
    r_sub = p3.add_run(
        f"{minuta.tipo_relatorio} — {extracao.nome_ativo} ({extracao.municipio_uf})"
    )
    _formatar_run(r_sub, size=9, color=RGBColor(0xE2, 0xE8, 0xF0))

    esp = doc.add_paragraph()
    esp.paragraph_format.space_before = Pt(0)
    esp.paragraph_format.space_after = Pt(4)

    # Grid de 4 KPIs executivos
    rel = minuta.relatorio_grounding
    selo_grounding = (
        f"APROVADO ({rel.taxa_lastro_pct:.1f}% lastreado)"
        if rel.aprovado_auditoria_automatica
        else f"BLOQUEADO ({len(rel.itens_sem_lastro)} falha(s))"
    )
    cores_kpi = {
        (0, 1): (_RED_BG_HEX, _RED_RGB) if auditoria.status_parecer == "BLOQUEADO" else (_GREEN_BG_HEX, _GREEN_RGB),
        (0, 3): (_GREEN_BG_HEX, _GREEN_RGB) if rel.aprovado_auditoria_automatica else (_RED_BG_HEX, _RED_RGB),
    }
    _adicionar_tabela_estilizada(
        doc,
        cabecalhos=[
            "Ativo / Matrícula",
            "Parecer & Nível de Risco",
            "Divergência Cartográfica",
            "Auditoria de Grounding",
        ],
        linhas=[
            [
                f"{extracao.imovel_id}\nMatrícula nº {extracao.matricula.numero}",
                f"{auditoria.status_parecer}\nRisco: {auditoria.nivel_risco}",
                (
                    f"{auditoria.divergencia_area_pct:+.2f}% "
                    f"({formatar_numero_br(auditoria.divergencia_area_m2)} m²)\n"
                    f"Retificação: {'Sim' if auditoria.exige_retificacao_area else 'Não'}"
                ),
                f"{selo_grounding}\n({rel.afirmacoes_lastreadas}/{rel.total_afirmacoes} afirmações)",
            ]
        ],
        larguras_cm=[4.35, 4.35, 4.35, 4.35],
        cores_celulas=cores_kpi,
    )


def exportar_docx(
    minuta: MinutaAuditadaOutput,
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
    destino: Path = FILE_03_DOCX,
) -> Path:
    """
    Exporta a minuta auditada e seus quadros estruturados para um arquivo Word (.docx)
    institucional no caminho especificado em `destino`.
    """
    doc = Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = _FONT_NAME
    normal_style.font.size = Pt(10)

    _configurar_cabecalho_e_rodape(doc, minuta, extracao)
    _adicionar_banner_e_kpis(doc, minuta, extracao, auditoria)

    # Corpo técnico em Markdown (6 seções)
    _renderizar_markdown_para_docx(doc, minuta.conteudo_markdown)

    # Quadro Estruturado: Inconsistências Críticas
    _adicionar_cabecalho_secao(doc, "Anexo I — Tabela Estruturada de Inconsistências Críticas", nivel=2)
    linhas_inc: list[list[str]] = []
    cores_inc: dict[tuple[int, int], tuple[str, RGBColor]] = {}
    for idx, inc in enumerate(auditoria.inconsistencias):
        linhas_inc.append(
            [
                inc.id,
                inc.eixo,
                inc.gravidade,
                f"{inc.titulo}\n{inc.descricao}",
                inc.evidencia,
                inc.regra_violada,
            ]
        )
        cores_inc[(idx, 2)] = _cor_gravidade(inc.gravidade)
    _adicionar_tabela_estilizada(
        doc,
        cabecalhos=["ID", "Eixo", "Gravidade", "Inconsistência", "Evidência", "Regra Violada"],
        linhas=linhas_inc or [["—", "—", "—", "Nenhuma inconsistência registrada.", "—", "—"]],
        larguras_cm=[1.5, 2.3, 1.8, 4.6, 3.6, 3.6],
        cores_celulas=cores_inc,
    )

    # Quadro Estruturado: Checklist Documental Faltante
    _adicionar_cabecalho_secao(doc, "Anexo II — Checklist Documental e Providências Faltantes", nivel=2)
    linhas_chk = [
        [
            item.eixo,
            item.documento_ou_acao,
            item.motivo,
            "Obrigatório" if item.obrigatorio_para_protocolo else "Recomendado",
        ]
        for item in auditoria.checklist_faltante
    ]
    _adicionar_tabela_estilizada(
        doc,
        cabecalhos=["Eixo", "Documento / Ação Requerida", "Motivo", "Protocolo"],
        linhas=linhas_chk or [["—", "Sem pendências no checklist.", "—", "—"]],
        larguras_cm=[2.6, 5.8, 6.6, 2.4],
    )

    # Quadro Estruturado: Tabela da EAP
    _adicionar_cabecalho_secao(doc, "Anexo III — Tabela da EAP (Plano de Ação Sequenciado)", nivel=2)
    linhas_eap = [
        [
            acao.codigo_wbs,
            str(acao.ordem),
            acao.tarefa,
            acao.responsavel,
            ", ".join(acao.dependencias) if acao.dependencias else "—",
            f"{acao.prazo_estimado_dias}d",
            acao.entregavel,
        ]
        for acao in sorted(auditoria.eap_acoes, key=lambda a: a.ordem)
    ]
    _adicionar_tabela_estilizada(
        doc,
        cabecalhos=["WBS", "Ordem", "Tarefa", "Responsável", "Dep.", "Prazo", "Entregável"],
        linhas=linhas_eap or [["—", "—", "Nenhuma ação na EAP.", "—", "—", "—", "—"]],
        larguras_cm=[1.3, 1.2, 5.4, 2.1, 1.6, 1.4, 4.4],
    )

    # Resumo da Auditoria de Grounding
    _adicionar_cabecalho_secao(doc, "Anexo IV — Relatório de Auditoria de Grounding", nivel=2)
    rel = minuta.relatorio_grounding
    p_grd = doc.add_paragraph()
    p_grd.paragraph_format.space_after = Pt(4)
    _adicionar_runs_inline_markdown(
        p_grd,
        (
            f"**Resultado Automático:** {'APROVADO (100% lastreado)' if rel.aprovado_auditoria_automatica else 'BLOQUEADO'} | "
            f"**Afirmações verificadas:** {rel.afirmacoes_lastreadas}/{rel.total_afirmacoes} "
            f"({rel.taxa_lastro_pct:.2f}%)."
        ),
        size=10,
    )
    linhas_grd: list[list[str]] = []
    cores_grd: dict[tuple[int, int], tuple[str, RGBColor]] = {}
    for idx, item in enumerate(rel.itens_verificados):
        status_txt = "LASTREADO" if item.lastreado else "SEM LASTRO"
        detalhe = item.origem_comprovada or item.motivo_falha or "—"
        linhas_grd.append([status_txt, item.afirmacao, detalhe])
        cores_grd[(idx, 0)] = (_GREEN_BG_HEX, _GREEN_RGB) if item.lastreado else (_RED_BG_HEX, _RED_RGB)
    _adicionar_tabela_estilizada(
        doc,
        cabecalhos=["Status", "Afirmação Auditada", "Origem Comprovada / Motivo da Falha"],
        linhas=linhas_grd or [["—", "Nenhuma afirmação registrada.", "—"]],
        larguras_cm=[2.6, 7.6, 7.2],
        cores_celulas=cores_grd,
    )

    # Quadro de Assinaturas e Aprovações Human-in-the-Loop
    _adicionar_cabecalho_secao(
        doc,
        "Quadro de Aprovações Obrigatórias e Assinaturas (Human-in-the-Loop)",
        nivel=2,
    )
    linhas_hitl: list[list[str]] = []
    cores_hitl: dict[tuple[int, int], tuple[str, RGBColor]] = {}
    for idx, ponto in enumerate(minuta.pontos_revisao_humana):
        linhas_hitl.append(
            [
                ponto.perfil_revisor,
                ponto.secao,
                ponto.motivo_revisao,
                ponto.status,
                "___________________________\nNome / Registro / Data",
            ]
        )
        cores_hitl[(idx, 3)] = _cor_status_hitl(ponto.status)

    _adicionar_tabela_estilizada(
        doc,
        cabecalhos=[
            "Perfil Revisor",
            "Seção Auditada",
            "Escopo da Validação Humana",
            "Status HITL",
            "Assinatura / Registro / Data",
        ],
        linhas=linhas_hitl or [["—", "—", "Nenhum ponto de revisão configurado.", "—", "—"]],
        larguras_cm=[2.3, 3.2, 5.2, 2.7, 4.0],
        cores_celulas=cores_hitl,
    )

    destino_path = Path(destino)
    destino_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(destino_path))
    return destino_path
