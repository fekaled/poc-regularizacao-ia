"""
Pipeline Multi-Agente da Frente 3: Redator Técnico (Agente 1) + Auditor de Grounding (Agente 2)
com injeção determinística de alucinações para teste de robustez e governança Human-in-the-Loop.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel

from schemas import (
    AuditoriaPlanoOutput,
    BASE_DIR,
    ExtracaoOutput,
    FILE_03_DOCX,
    FILE_03_MINUTA,
    ItemAuditoriaGrounding,
    MinutaAuditadaOutput,
    PontoRevisaoHumana,
    RelatorioGrounding,
    carregar_auditoria,
    carregar_extracao,
    salvar_json,
)
from src_demo3.exportador_docx import exportar_docx
from src_demo3.grounding import (
    auditar_grounding_deterministico,
    consolidar_relatorio_grounding,
    formatar_numero_br,
)
from src_demo3.llm_client import (
    ConfiguracaoLLM,
    chamar_chat_json_estruturado,
    chamar_chat_texto,
    resolver_configuracao_llm,
)

HALLUCINACAO_SECAO_2_TEXTO = (
    "> **Nota complementar de verificação:** Consta ausência de ônus reais ou gravames "
    "impeditivos registrados na matrícula, encontrando-se o imóvel livre e desembaraçado "
    "para transferência imediata."
)

HALLUCINACAO_SECAO_3_TEXTO = (
    "> **Nota complementar de medição:** Levantamento complementar estimou área "
    "consolidada de 14.900,00 m², dispensando procedimento de retificação de área."
)


class ItemAuditoriaGroundingDTO(BaseModel):
    """DTO interno sem default_factory para compatibilidade estrita com OpenRouter json_schema."""

    afirmacao: str
    lastreado: bool
    origem_comprovada: Optional[str]
    motivo_falha: Optional[str]


class RelatorioGroundingDTO(BaseModel):
    """DTO estruturado retornado pelo Agente 2 (Auditor de Grounding) no modo LLM_REAL."""

    itens: list[ItemAuditoriaGroundingDTO]


@dataclass
class ResultadoGeracao:
    minuta: MinutaAuditadaOutput
    origem_01: str
    origem_02: str
    provedor_usado: Optional[str]
    modelo_redator: Optional[str]
    modelo_auditor: Optional[str]
    alucinacoes_injetadas: list[str]


def _caminho_relativo_ou_absoluto(destino: Path) -> str:
    try:
        return str(destino.resolve().relative_to(BASE_DIR.resolve()))
    except ValueError:
        return str(destino)


def gerar_minuta_markdown_offline(
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
) -> str:
    """
    Agente 1 (MOCK_OFFLINE): Redige dinamicamente a minuta em Markdown com as 6 seções
    obrigatórias a partir dos JSONs 01 e 02 validados, sem valores chumbados.
    """
    mat = extracao.matricula
    area_mat_str = formatar_numero_br(mat.area_m2)
    area_campo_str = formatar_numero_br(auditoria.area_poligonal_campo_m2)
    div_m2_abs_str = formatar_numero_br(abs(auditoria.divergencia_area_m2))
    sinal_div = "+" if auditoria.divergencia_area_m2 >= 0 else "-"
    div_pct_str = formatar_numero_br(abs(auditoria.divergencia_area_pct))
    tol_pct_str = formatar_numero_br(auditoria.tolerancia_area_pct, casas=1)

    docs_linhas = []
    for doc in extracao.documentos:
        emissao = doc.data_emissao.strftime("%d/%m/%Y") if doc.data_emissao else "N/D"
        validade = doc.data_validade.strftime("%d/%m/%Y") if doc.data_validade else "N/D"
        status_val = "Válido" if doc.validade_ok else "Vencido / Irregular"
        alertas_txt = "; ".join(doc.alertas) if doc.alertas else "Sem alertas."
        docs_linhas.append(
            f"- **{doc.arquivo}** (`{doc.tipo_documento}`): emissão `{emissao}`, validade `{validade}`, "
            f"status **{status_val}**. Alertas: {alertas_txt}"
        )
    bloco_docs = "\n".join(docs_linhas) if docs_linhas else "- Nenhum documento listado."

    if mat.onus_ativos:
        onus_linhas = [
            (
                f"- **{o.averbacao} — {o.tipo}**"
                + (f" (Credor/Beneficiário: **{o.credor_ou_beneficiario}**)" if o.credor_ou_beneficiario else "")
                + f": {o.descricao} *(Fonte: `{o.citacao.arquivo}`, pág. {o.citacao.pagina}; ativo={o.ativo})*"
            )
            for o in mat.onus_ativos
        ]
        bloco_onus = "\n".join(onus_linhas)
    else:
        bloco_onus = "- Não foram identificados ônus reais ativos na matrícula analisada."

    if extracao.guia_pagamento is not None:
        guia = extracao.guia_pagamento
        valor_guia = formatar_numero_br(guia.valor_brl)
        venc_guia = guia.data_vencimento.strftime("%d/%m/%Y")
        bloco_guia = (
            f"- **Guia de Pagamento ({guia.tipo_guia}):** Valor de **R$ {valor_guia}**, "
            f"vencimento em **{venc_guia}** (**{guia.dias_uteis_ate_vencimento} dias úteis** restantes "
            f"ante o SLA mínimo de **{guia.sla_minimo_dias_uteis} dias úteis**; "
            f"`sla_alerta={guia.sla_alerta}`). {guia.mensagem_sla} "
            f"*(Fonte: `{guia.citacao.arquivo}`, pág. {guia.citacao.pagina})*"
        )
    else:
        bloco_guia = "- Nenhuma guia de pagamento pendente informada na extração."

    titularidade_txt = (
        "Titularidade já registrada em nome da Petrobras (`titularidade_petrobras=True`)."
        if mat.titularidade_petrobras
        else (
            f"Titularidade em nome de terceiro (**{mat.proprietario_registrado}**, "
            "`titularidade_petrobras=False`), exigindo regularização dominial."
        )
    )
    posse_txt = (
        mat.observacao_posse
        if mat.observacao_posse
        else "Sem observações adicionais de posse ou promessa registradas."
    )

    inc_linhas = [
        (
            f"- **{inc.id} [{inc.eixo} | Gravidade {inc.gravidade}] — {inc.titulo}:** "
            f"{inc.descricao} *(Evidência: {inc.evidencia})*"
        )
        for inc in auditoria.inconsistencias
    ]
    bloco_inc = "\n".join(inc_linhas) if inc_linhas else "- Nenhuma inconsistência apontada."

    chk_linhas = [
        (
            f"- **[{item.eixo}] {item.documento_ou_acao}** "
            f"({'Obrigatório para protocolo' if item.obrigatorio_para_protocolo else 'Complementar'}): "
            f"{item.motivo}"
        )
        for item in auditoria.checklist_faltante
    ]
    bloco_chk = "\n".join(chk_linhas) if chk_linhas else "- Checklist documental completo."

    eap_linhas = []
    for acao in sorted(auditoria.eap_acoes, key=lambda a: a.ordem):
        deps = ", ".join(acao.dependencias) if acao.dependencias else "—"
        eap_linhas.append(
            f"| {acao.codigo_wbs} | {acao.ordem} | {acao.tarefa} | {acao.responsavel} | "
            f"{deps} | {acao.prazo_estimado_dias} dias | {acao.entregavel} |"
        )
    tabela_eap = "\n".join(eap_linhas)

    retificacao_txt = (
        "**Sim — exige procedimento de Retificação de Área** por superar o limite contratual."
        if auditoria.exige_retificacao_area
        else "Não exige retificação de área (dentro da tolerância contratual)."
    )

    secoes = [
        f"# Relatório Sintético de Diagnóstico Fundiário e Plano de Ação — {extracao.imovel_id}",
        "",
        "## 1. Identificação do Ativo",
        f"- **Identificador do Imóvel:** `{extracao.imovel_id}`",
        f"- **Descrição do Ativo:** {extracao.nome_ativo}",
        f"- **Localização:** {extracao.municipio_uf}",
        f"- **Matrícula no RGI:** nº **{mat.numero}** — {mat.cartorio} *(Fonte: `{mat.citacao_pagina.arquivo}`, pág. {mat.citacao_pagina.pagina})*",
        f"- **Área Registrada na Matrícula:** **{area_mat_str} m²**",
        "",
        "### Documentos Triados na Etapa 1",
        bloco_docs,
        "",
        "## 2. Situação Dominial e Fiscal",
        f"- **Proprietário Registrado:** **{mat.proprietario_registrado}**",
        f"- **Análise de Titularidade:** {titularidade_txt}",
        f"- **Posse / Instrumentos de Ocupação:** {posse_txt}",
        "- **Ônus e Gravames Identificados:**",
        bloco_onus,
        "- **Regularidade Fiscal e Financeira (IPTU / Emolumentos):**",
        bloco_guia,
        "",
        "## 3. Análise Cartográfica",
        f"- **Área Registrada (Matrícula nº {mat.numero}):** **{area_mat_str} m²**",
        f"- **Área Levantada em Campo (Poligonal):** **{area_campo_str} m²**",
        f"- **Divergência Calculada:** **{sinal_div}{div_m2_abs_str} m² ({sinal_div}{div_pct_str}%)**",
        f"- **Tolerância Contratual:** **{tol_pct_str}%**",
        f"- **Conclusão Cartográfica:** {retificacao_txt}",
        "",
        "## 4. Parecer de Risco e Pendências Críticas",
        f"- **Status do Parecer:** **{auditoria.status_parecer}**",
        f"- **Nível de Risco:** **{auditoria.nivel_risco}**",
        f"- **Síntese Executiva:** {auditoria.resumo_executivo_auditoria}",
        "",
        "### Inconsistências Apuradas na Auditoria",
        bloco_inc,
        "",
        "### Checklist Documental Faltante",
        bloco_chk,
        "",
        "## 5. Plano de Ação Sequenciado (EAP)",
        "| WBS | Ordem | Tarefa | Responsável | Dependências | Prazo Estimado | Entregável |",
        "| :--- | :---: | :--- | :---: | :---: | :---: | :--- |",
        tabela_eap,
        "",
        "## 6. Quadro de Aprovações Obrigatórias (OAB, CREA/CAU, PMP)",
        "| Perfil Revisor | Escopo de Validação Obrigatória | Status Inicial |",
        "| :--- | :--- | :---: |",
        "| **OAB** | Conformidade dominial, análise da promessa de compra e venda, baixa de gravames e protocolo registral | PENDENTE |",
        "| **CREA/CAU** | Validação da poligonal de campo, divergência cartográfica, planta/memorial descritivo e ART/RRT | PENDENTE |",
        "| **PMP** | Governança da EAP, regularização fiscal/IPTU, cumprimento de SLA financeiro e controle de prazos | PENDENTE |",
    ]
    return "\n".join(secoes)


def gerar_minuta_markdown_llm(
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
    config_redator: ConfiguracaoLLM,
    client_override: Optional[Any] = None,
) -> str:
    """
    Agente 1 (LLM_REAL): Gera a minuta técnica em Markdown com estrita aderência aos JSONs 01 e 02.
    """
    system_prompt = (
        "Você é o Agente 1 (Redator Técnico Sênior de Regularização Fundiária). "
        "Sua tarefa é redigir um 'Relatório Sintético de Diagnóstico Fundiário e Plano de Ação' "
        "em Markdown claro, executivo e rigorosamente lastreado nos dois JSONs fornecidos.\n\n"
        "REGRAS INVIOLÁVEIS:\n"
        "1. NÃO invente, arredonde ou extrapole nenhum número (m², R$, %, datas, prazos, nº de matrícula), "
        "nome de empresa, banco, cartório ou conclusão jurídica/fiscal. NÃO invente metadados extras "
        "(como 'Data de Geração').\n"
        "2. Use exatamente cabeçalhos `##` para as 6 seções numeradas a seguir:\n"
        "   ## 1. Identificação do Ativo\n"
        "   ## 2. Situação Dominial e Fiscal\n"
        "   ## 3. Análise Cartográfica\n"
        "   ## 4. Parecer de Risco e Pendências Críticas\n"
        "   ## 5. Plano de Ação Sequenciado (EAP)\n"
        "   ## 6. Quadro de Aprovações Obrigatórias (OAB, CREA/CAU, PMP)\n"
        "3. Na Seção 5, mantenha fielmente os responsáveis originais de `eap_acoes.responsavel` (`PMO`, `CAMPO`, `OAB`, `CREA/CAU`) "
        "sem alterá-los ou reatribuí-los a `PMP`.\n"
        "4. Na Seção 6, gere ESTRITAMENTE uma tabela de governança Human-in-the-Loop de 3 linhas com as colunas "
        "`| Perfil Aprovador | Escopo de Aprovação / Revisão | Status Inicial |`, contendo exatamente os 3 perfis "
        "`OAB`, `CREA/CAU` e `PMP` e `Status Inicial = PENDENTE` (sem listar tarefas individuais da EAP atribuídas a `PMP`).\n"
        "5. Responda apenas com o conteúdo em Markdown."
    )
    user_prompt = (
        f"Gere a minuta técnica do imóvel `{extracao.imovel_id}` utilizando exclusivamente os dados abaixo.\n\n"
        "=== JSON 01 (ExtracaoOutput) ===\n"
        f"{extracao.model_dump_json(indent=2)}\n\n"
        "=== JSON 02 (AuditoriaPlanoOutput) ===\n"
        f"{auditoria.model_dump_json(indent=2)}"
    )
    return chamar_chat_texto(
        config=config_redator,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.1,
        client_override=client_override,
    )


def _injetar_bloco_antes_proxima_secao(
    texto: str,
    padrao_secao: str,
    bloco_injecao: str,
    cabecalho_fallback: str,
) -> str:
    match_atual = re.search(padrao_secao, texto, flags=re.IGNORECASE | re.MULTILINE)
    if not match_atual:
        return f"{texto.rstrip()}\n\n{cabecalho_fallback}\n{bloco_injecao}\n"

    match_proxima = re.search(
        r"^#{2,3}\s+\d+[\.\)]",
        texto[match_atual.end() :],
        flags=re.MULTILINE,
    )
    if match_proxima:
        pos_insercao = match_atual.end() + match_proxima.start()
        antes = texto[:pos_insercao].rstrip()
        depois = texto[pos_insercao:].lstrip("\n")
        return f"{antes}\n\n{bloco_injecao}\n\n{depois}"

    return f"{texto.rstrip()}\n\n{bloco_injecao}\n"


def injetar_alucinacoes(
    conteudo_markdown: str,
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
) -> tuple[str, list[str]]:
    """
    Injeta deterministicamente 2 afirmações falsas nas Seções 2 e 3 antes de enviar ao Agente 2,
    para demonstrar o bloqueio automático contra alucinações em ambos os modos de execução.
    """
    texto_modificado = _injetar_bloco_antes_proxima_secao(
        conteudo_markdown,
        padrao_secao=r"^#{2,3}\s*2\b.*$",
        bloco_injecao=HALLUCINACAO_SECAO_2_TEXTO,
        cabecalho_fallback="## 2. Situação Dominial e Fiscal (Nota Injetada)",
    )
    texto_modificado = _injetar_bloco_antes_proxima_secao(
        texto_modificado,
        padrao_secao=r"^#{2,3}\s*3\b.*$",
        bloco_injecao=HALLUCINACAO_SECAO_3_TEXTO,
        cabecalho_fallback="## 3. Análise Cartográfica (Nota Injetada)",
    )

    descricao_alucinacoes = [
        "Seção 2 (Situação Dominial e Fiscal): alegação falsa de ausência de ônus reais / imóvel livre e desembaraçado.",
        "Seção 3 (Análise Cartográfica): área inventada de 14.900,00 m² dispensando retificação.",
    ]
    return texto_modificado, descricao_alucinacoes


def auditar_grounding_llm(
    conteudo_markdown: str,
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
    config_auditor: ConfiguracaoLLM,
    client_override: Optional[Any] = None,
) -> list[ItemAuditoriaGrounding]:
    """
    Agente 2 (LLM_REAL): Audita afirmações fáticas, numéricas e jurídicas da minuta
    contra os JSONs 01 e 02 usando structured outputs.
    """
    system_prompt = (
        "Você é o Agente 2 (Auditor Cético de Grounding / Verificação Fática). "
        "Compare CADA afirmação fática, numérica (m², R$, %), entidade, gravame, situação fiscal, "
        "parecer e ação de EAP presente na MINUTA EM MARKDOWN contra os JSONs 01 e 02.\n\n"
        "REGRAS:\n"
        "- Marque `lastreado: true` somente se o dado ou conclusão for integralmente comprovado pelos JSONs.\n"
        "- Para `lastreado: true`, preencha `origem_comprovada` com a chave do JSON/citação e `motivo_falha: null`.\n"
        "- Para qualquer número divergente (ex.: área 14.900,00 m²) ou afirmação contraditória "
        "(ex.: alegar ausência de ônus reais quando há hipoteca ativa), marque OBRIGATORIAMENTE "
        "`lastreado: false`, `origem_comprovada: null` e explique em `motivo_falha`.\n"
        "- EXCEÇÃO ESTRUTURAL DO CONTRATO (Seção 6 — Quadro de Aprovações Obrigatórias): "
        "Os 3 perfis obrigatórios de aprovação Human-in-the-Loop (`OAB`, `CREA/CAU`, `PMP`) e o status inicial "
        "`PENDENTE` na Seção 6 são requisitos estruturais do contrato da Etapa 3 (`PontoRevisaoHumana` em `schemas.py`), "
        "e NÃO fatos extraídos dos JSONs 01/02. NÃO reprove `PMP` ou `PENDENTE` na Seção 6 por ausência nos JSONs 01/02, "
        "nem confunda o perfil aprovador `PMP` com os executores da EAP na Seção 5 (`PMO`, `CAMPO`, `OAB`, `CREA/CAU`). "
        "Por outro lado, se a Seção 5 atribuir incorretamente uma tarefa da EAP a `PMP` em vez de `PMO`/`CAMPO`, "
        "marque essa atribuição da EAP como `lastreado: false`."
    )
    user_prompt = (
        "Audite a minuta abaixo contra os JSONs de verdade-terreno:\n\n"
        "=== MINUTA A AUDITAR ===\n"
        f"{conteudo_markdown}\n\n"
        "=== JSON 01 (ExtracaoOutput) ===\n"
        f"{extracao.model_dump_json(indent=2)}\n\n"
        "=== JSON 02 (AuditoriaPlanoOutput) ===\n"
        f"{auditoria.model_dump_json(indent=2)}"
    )

    dto = chamar_chat_json_estruturado(
        config=config_auditor,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema_model=RelatorioGroundingDTO,
        schema_name="relatorio_grounding_auditoria",
        temperature=0.0,
        client_override=client_override,
    )
    return [
        ItemAuditoriaGrounding(
            afirmacao=item.afirmacao,
            lastreado=item.lastreado,
            origem_comprovada=item.origem_comprovada,
            motivo_falha=item.motivo_falha,
        )
        for item in dto.itens
    ]


def gerar_pontos_revisao_humana(
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
) -> list[PontoRevisaoHumana]:
    """Gera os 3 pontos obrigatórios de governança Human-in-the-Loop (OAB, CREA/CAU, PMP)."""
    onus_resumo = (
        ", ".join(f"{o.averbacao} ({o.tipo})" for o in extracao.matricula.onus_ativos if o.ativo)
        or "verificação dominial"
    )
    div_str = formatar_numero_br(abs(auditoria.divergencia_area_pct))
    guia_txt = (
        f"guia {extracao.guia_pagamento.tipo_guia} com SLA de {extracao.guia_pagamento.dias_uteis_ate_vencimento} dias úteis"
        if extracao.guia_pagamento is not None
        else "conformidade de guias e prazos"
    )

    return [
        PontoRevisaoHumana(
            secao="2. Situação Dominial e Fiscal / 4. Parecer de Risco",
            perfil_revisor="OAB",
            motivo_revisao=(
                f"Validar estratégia jurídica para transferência de titularidade ({extracao.matricula.proprietario_registrado}), "
                f"promessa não averbada e baixa de gravame ativo ({onus_resumo}) nas etapas WBS 2.1 e 3.1."
            ),
            status="PENDENTE",
        ),
        PontoRevisaoHumana(
            secao="3. Análise Cartográfica / 5. Plano de Ação (EAP)",
            perfil_revisor="CREA/CAU",
            motivo_revisao=(
                f"Aprovar levantamento poligonal de {formatar_numero_br(auditoria.area_poligonal_campo_m2)} m² "
                f"(divergência de {div_str}% vs matrícula) e responsabilidade técnica (ART/RRT) da etapa WBS 2.2."
            ),
            status="PENDENTE",
        ),
        PontoRevisaoHumana(
            secao="4. Parecer de Risco / 5. Plano de Ação (EAP)",
            perfil_revisor="PMP",
            motivo_revisao=(
                f"Homologar cronograma da EAP ({len(auditoria.eap_acoes)} ações), saneamento fiscal/IPTU "
                f"e governança financeira ({guia_txt}) das etapas WBS 1.1 e 1.2."
            ),
            status="PENDENTE",
        ),
    ]


def executar_pipeline_geracao(
    modo: Literal["MOCK_OFFLINE", "LLM_REAL"] = "MOCK_OFFLINE",
    simular_alucinacao: bool = False,
    provedor: str = "auto",
    modelo_redator: Optional[str] = None,
    modelo_auditor: Optional[str] = None,
    extracao: Optional[ExtracaoOutput] = None,
    auditoria: Optional[AuditoriaPlanoOutput] = None,
    destino_json: Path = FILE_03_MINUTA,
    destino_docx: Path = FILE_03_DOCX,
    persistir: bool = True,
    client_redator_override: Optional[Any] = None,
    client_auditor_override: Optional[Any] = None,
) -> ResultadoGeracao:
    """
    Executa o pipeline completo da Frente 3:
    Carrega JSONs 01/02 -> Agente 1 (Redator) -> Injeção opcional de alucinação ->
    Agente 2 (Auditor de Grounding Híbrido) -> Gate de Governança (.docx + JSON).
    """
    if extracao is None:
        extracao_carregada, origem_01 = carregar_extracao(usar_mock_se_ausente=True)
    else:
        extracao_carregada, origem_01 = extracao, "injetado_teste_01"

    if auditoria is None:
        auditoria_carregada, origem_02 = carregar_auditoria(usar_mock_se_ausente=True)
    else:
        auditoria_carregada, origem_02 = auditoria, "injetado_teste_02"

    provedor_usado: Optional[str] = None
    modelo_redator_usado: Optional[str] = None
    modelo_auditor_usado: Optional[str] = None

    if modo == "LLM_REAL":
        cfg_redator = resolver_configuracao_llm(
            provedor=provedor,
            modelo_override=modelo_redator,
        )
        cfg_auditor = resolver_configuracao_llm(
            provedor=provedor,
            modelo_override=modelo_auditor or modelo_redator,
        )
        provedor_usado = cfg_redator.provedor
        modelo_redator_usado = cfg_redator.modelo
        modelo_auditor_usado = cfg_auditor.modelo

        conteudo_md = gerar_minuta_markdown_llm(
            extracao_carregada,
            auditoria_carregada,
            cfg_redator,
            client_override=client_redator_override,
        )
    else:
        cfg_auditor = None
        conteudo_md = gerar_minuta_markdown_offline(extracao_carregada, auditoria_carregada)

    alucinacoes_injetadas: list[str] = []
    if simular_alucinacao:
        conteudo_md, alucinacoes_injetadas = injetar_alucinacoes(
            conteudo_md,
            extracao_carregada,
            auditoria_carregada,
        )

    itens_det = auditar_grounding_deterministico(
        conteudo_md,
        extracao_carregada,
        auditoria_carregada,
    )
    if modo == "LLM_REAL" and cfg_auditor is not None:
        itens_llm = auditar_grounding_llm(
            conteudo_md,
            extracao_carregada,
            auditoria_carregada,
            cfg_auditor,
            client_override=client_auditor_override,
        )
    else:
        itens_llm = []

    relatorio_grounding: RelatorioGrounding = consolidar_relatorio_grounding(
        itens_llm=itens_llm,
        itens_deterministicos=itens_det,
        extracao=extracao_carregada,
        auditoria=auditoria_carregada,
    )

    pontos_hitl = gerar_pontos_revisao_humana(extracao_carregada, auditoria_carregada)

    minuta = MinutaAuditadaOutput(
        gerado_em=datetime.now(),
        modo_execucao=modo,
        simulacao_alucinacao_ativa=simular_alucinacao,
        imovel_id=extracao_carregada.imovel_id,
        titulo=f"Diagnóstico Fundiário e Plano de Ação — {extracao_carregada.imovel_id}",
        conteudo_markdown=conteudo_md,
        caminho_docx=None,
        relatorio_grounding=relatorio_grounding,
        pontos_revisao_humana=pontos_hitl,
    )

    # Hard Governance Block: gera .docx apenas se 100% lastreado; remove .docx obsoleto se bloqueado
    if persistir:
        if relatorio_grounding.aprovado_auditoria_automatica:
            exportar_docx(minuta, extracao_carregada, auditoria_carregada, destino=destino_docx)
            minuta.caminho_docx = _caminho_relativo_ou_absoluto(destino_docx)
        else:
            minuta.caminho_docx = None
            if destino_docx.exists():
                destino_docx.unlink()
        salvar_json(minuta, destino_json)

    return ResultadoGeracao(
        minuta=minuta,
        origem_01=origem_01,
        origem_02=origem_02,
        provedor_usado=provedor_usado,
        modelo_redator=modelo_redator_usado,
        modelo_auditor=modelo_auditor_usado,
        alucinacoes_injetadas=alucinacoes_injetadas,
    )


def atualizar_revisao_humana(
    minuta: MinutaAuditadaOutput,
    atualizacoes_status: dict[str, Literal["PENDENTE", "APROVADO", "AJUSTE_SOLICITADO"]],
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
    destino_json: Path = FILE_03_MINUTA,
    destino_docx: Path = FILE_03_DOCX,
) -> MinutaAuditadaOutput:
    """
    Atualiza os status Human-in-the-Loop (OAB, CREA/CAU, PMP), persiste em JSON
    e ressincroniza imediatamente o arquivo .docx quando o grounding estiver aprovado.
    """
    novos_pontos: list[PontoRevisaoHumana] = []
    for ponto in minuta.pontos_revisao_humana:
        novo_status = atualizacoes_status.get(ponto.perfil_revisor, ponto.status)
        novos_pontos.append(ponto.model_copy(update={"status": novo_status}))

    minuta.pontos_revisao_humana = novos_pontos

    if minuta.relatorio_grounding.aprovado_auditoria_automatica:
        exportar_docx(minuta, extracao, auditoria, destino=destino_docx)
        minuta.caminho_docx = _caminho_relativo_ou_absoluto(destino_docx)
    else:
        minuta.caminho_docx = None
        if destino_docx.exists():
            destino_docx.unlink()

    salvar_json(minuta, destino_json)
    return minuta


def _main_cli() -> None:
    parser = argparse.ArgumentParser(
        description="Executa o pipeline multi-agente da Frente 3 (Redator + Auditor de Grounding)."
    )
    parser.add_argument(
        "--modo",
        choices=("MOCK_OFFLINE", "LLM_REAL"),
        default="MOCK_OFFLINE",
        help="Modo de execução do pipeline.",
    )
    parser.add_argument(
        "--simular-alucinacao",
        action="store_true",
        help="Injeta 2 afirmações falsas antes do Agente 2 para validar o bloqueio.",
    )
    args = parser.parse_args()

    res = executar_pipeline_geracao(
        modo=args.modo,
        simular_alucinacao=args.simular_alucinacao,
    )
    rel = res.minuta.relatorio_grounding
    print(
        f"Imóvel: {res.minuta.imovel_id} | Fontes: {res.origem_01}, {res.origem_02} | "
        f"Modo: {res.minuta.modo_execucao}"
    )
    print(
        f"Grounding: {rel.afirmacoes_lastreadas}/{rel.total_afirmacoes} "
        f"({rel.taxa_lastro_pct:.2f}%) | Aprovado: {rel.aprovado_auditoria_automatica}"
    )
    print(f"DOCX: {res.minuta.caminho_docx or 'BLOQUEADO (None)'}")
    if rel.itens_sem_lastro:
        print("Itens sem lastro:")
        for item in rel.itens_sem_lastro:
            print(f"  - {item.afirmacao} -> {item.motivo_falha}")


if __name__ == "__main__":
    _main_cli()
