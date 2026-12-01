"""
Tools determinísticas de auditoria fundiária, regras contratuais e validação/CPM da Mini-EAP.

Nenhuma conta matemática, avaliação normativa ou validação de precedência WBS
é delegada ao LLM: todas as funções deste módulo executam em Python puro.
"""

from __future__ import annotations

import unicodedata
from collections import deque
from typing import Any, Iterable, Optional

from schemas import (
    AcaoEAP,
    ExtracaoOutput,
    Inconsistencia,
    ItemChecklistFaltante,
)


def formatar_numero_br(valor: float, casas: int = 2) -> str:
    """Formata um número no padrão brasileiro (separador de milhar '.' e decimal ',')."""
    fmt = f"{valor:,.{casas}f}"
    return fmt.replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_brl(valor: float) -> str:
    """Formata um valor monetário em reais (R$)."""
    return f"R$ {formatar_numero_br(valor, 2)}"


def _fmt_formula_num(valor: float) -> str:
    """Formata número para expressão de fórmula mantendo '.1f' quando aplicável."""
    if abs(valor - round(valor, 1)) < 1e-9:
        return f"{valor:.1f}"
    return f"{valor:.2f}"


def _normalizar_texto(texto: str) -> str:
    """Remove acentos e converte para minúsculas para comparação determinística."""
    nfkd = unicodedata.normalize("NFKD", texto or "")
    sem_acentos = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return " ".join(sem_acentos.lower().split())


def calcular_divergencia_area(
    area_matricula_m2: float,
    area_campo_m2: float,
    tolerancia_pct: float = 5.0,
) -> dict[str, Any]:
    """
    Calcula de forma determinística a divergência entre área registrada e área de campo.

    Retorna divergência absoluta (m²), percentual exato, direção e flag `exige_retificacao_area`.
    """
    area_mat = float(area_matricula_m2)
    area_campo = float(area_campo_m2)
    tol = float(tolerancia_pct)

    if area_mat <= 0:
        raise ValueError("area_matricula_m2 deve ser maior que zero.")
    if area_campo <= 0:
        raise ValueError("area_campo_m2 deve ser maior que zero.")
    if tol < 0:
        raise ValueError("tolerancia_pct não pode ser negativa.")

    divergencia_m2 = round(area_campo - area_mat, 2)
    divergencia_pct = round(((area_campo - area_mat) / area_mat) * 100.0, 2)
    exige_retificacao = abs(divergencia_pct) > tol

    if divergencia_m2 > 0:
        direcao = "ACRESCIMO"
    elif divergencia_m2 < 0:
        direcao = "REDUCAO"
    else:
        direcao = "EXATA"

    sinal = "+" if divergencia_pct > 0 else ""
    comparador = ">" if exige_retificacao else "<="
    formula_evidencia = (
        f"Cálculo determinístico: ({_fmt_formula_num(area_campo)} - {_fmt_formula_num(area_mat)}) "
        f"/ {_fmt_formula_num(area_mat)} = {sinal}{formatar_numero_br(divergencia_pct)}% "
        f"({comparador} {formatar_numero_br(tol, 1)}%). Fonte: Matrícula pág. 1 vs. Poligonal de Campo."
    )

    return {
        "area_matricula_m2": round(area_mat, 2),
        "area_poligonal_campo_m2": round(area_campo, 2),
        "divergencia_area_m2": divergencia_m2,
        "divergencia_area_pct": divergencia_pct,
        "tolerancia_area_pct": round(tol, 2),
        "exige_retificacao_area": exige_retificacao,
        "direcao": direcao,
        "formula_evidencia": formula_evidencia,
    }


def _garantir_divergencia_completa(
    extracao: ExtracaoOutput,
    divergencia: dict[str, Any],
) -> dict[str, Any]:
    """Normaliza o dicionário de divergência caso venha com campos parciais."""
    if {
        "area_matricula_m2",
        "area_poligonal_campo_m2",
        "divergencia_area_m2",
        "divergencia_area_pct",
        "tolerancia_area_pct",
        "exige_retificacao_area",
        "formula_evidencia",
    }.issubset(divergencia.keys()):
        return divergencia

    area_mat = float(divergencia.get("area_matricula_m2") or extracao.matricula.area_m2)
    area_campo = float(divergencia.get("area_poligonal_campo_m2") or area_mat)
    tol = float(divergencia.get("tolerancia_area_pct", 5.0))
    return calcular_divergencia_area(area_mat, area_campo, tol)


def _doc_iptu_com_debito(doc: Any) -> bool:
    """Detecta indicação explícita de débito tributário em aberto na certidão IPTU."""
    termos_debito = (
        "consta debito",
        "debito de iptu",
        "debito fiscal",
        "debito tributario",
        "em aberto",
        "debitos em aberto",
        "certidao positiva",
    )
    textos = list(doc.alertas) + [c.trecho_literal for c in doc.citacoes]
    for texto in textos:
        norm = _normalizar_texto(texto)
        if any(termo in norm for termo in termos_debito):
            return True
    return False


def _avaliar_eixo_cartografico(
    extracao: ExtracaoOutput,
    div: dict[str, Any],
    inconsistencias: list[dict[str, Any]],
    checklist: list[dict[str, Any]],
) -> None:
    """Regra determinística cartográfica: divergência > tolerância exige retificação."""
    if not div["exige_retificacao_area"]:
        return

    pct = float(div["divergencia_area_pct"])
    div_m2 = float(div["divergencia_area_m2"])
    area_mat = float(div["area_matricula_m2"])
    area_campo = float(div["area_poligonal_campo_m2"])
    tol = float(div["tolerancia_area_pct"])
    sinal = "+" if pct > 0 else ""

    if div_m2 >= 0:
        relacao = f"excede em {formatar_numero_br(abs(div_m2))} m²"
    else:
        relacao = f"é inferior em {formatar_numero_br(abs(div_m2))} m² à"

    inconsistencias.append(
        {
            "eixo": "CARTOGRAFICO",
            "gravidade": "ALTA",
            "titulo": f"Divergência de área acima da tolerância ({sinal}{formatar_numero_br(pct)}%)",
            "descricao": (
                f"Área levantada em campo ({formatar_numero_br(area_campo)} m²) {relacao} "
                f"({sinal}{formatar_numero_br(pct)}%) a área registrada na Matrícula "
                f"{extracao.matricula.numero} ({formatar_numero_br(area_mat)} m²)."
            ),
            "evidencia": div["formula_evidencia"],
            "regra_violada": (
                f"Tolerância de divergência de área ({formatar_numero_br(tol, 1)}%) "
                "— exige procedimento de Retificação de Área."
            ),
        }
    )

    checklist.append(
        {
            "eixo": "CARTOGRAFICO",
            "documento_ou_acao": (
                "Planta, Memorial Descritivo retificado (N-1041 / NBR-17047), "
                "ART/RRT e anuência dos confrontantes"
            ),
            "motivo": (
                f"Obrigatório para retificação administrativa de área "
                f"({sinal}{formatar_numero_br(pct)}%)."
            ),
            "obrigatorio_para_protocolo": True,
        }
    )


def _avaliar_eixo_dominial(
    extracao: ExtracaoOutput,
    inconsistencias: list[dict[str, Any]],
    checklist: list[dict[str, Any]],
) -> tuple[bool, bool]:
    """Regra determinística dominial: titularidade registrada e ônus reais ativos."""
    mat = extracao.matricula
    onus_ativos = [o for o in mat.onus_ativos if o.ativo]
    titularidade_terceiro = not mat.titularidade_petrobras
    tem_onus_ativo = len(onus_ativos) > 0

    if not titularidade_terceiro and not tem_onus_ativo:
        return False, False

    arq_mat = mat.citacao_pagina.arquivo
    paginas = sorted({mat.citacao_pagina.pagina, *[o.citacao.pagina for o in onus_ativos]})
    pags_fmt = " e ".join(str(p) for p in paginas) if len(paginas) <= 2 else ", ".join(str(p) for p in paginas)
    averbacoes = ", ".join(o.averbacao for o in onus_ativos)

    if titularidade_terceiro and tem_onus_ativo:
        if len(onus_ativos) == 1:
            onus0 = onus_ativos[0]
            titulo = (
                f"Titularidade em nome de terceiro e {onus0.tipo.lower()} ativa ({onus0.averbacao})"
            )
            credor_txt = f" em favor do {onus0.credor_ou_beneficiario}" if onus0.credor_ou_beneficiario else ""
            base_desc = (
                f"Imóvel permanece registrado em nome de {mat.proprietario_registrado} "
                f"com {onus0.tipo.lower()} ativa{credor_txt}"
            )
            descricao = base_desc if base_desc.endswith(".") else f"{base_desc}."
        else:
            titulo = f"Titularidade em nome de terceiro e {len(onus_ativos)} ônus reais ativos ({averbacoes})"
            descricao = (
                f"Imóvel registrado em nome de {mat.proprietario_registrado} com gravames ativos "
                f"sem averbação de baixa ({averbacoes})."
            )
        evidencia = f"{arq_mat} (págs. {pags_fmt}, {averbacoes})."
    elif tem_onus_ativo:
        titulo = f"Ônus real ativo sem baixa na matrícula ({averbacoes})"
        descricao = (
            f"Matrícula {mat.numero} apresenta gravame(s) ativo(s) sem cancelamento ({averbacoes})."
        )
        evidencia = f"{arq_mat} (págs. {pags_fmt}, {averbacoes})."
    else:
        posse_txt = f" Observação: {mat.observacao_posse}" if mat.observacao_posse else ""
        titulo = "Titularidade em nome de terceiro sem transferência registrada"
        descricao = (
            f"Imóvel permanece registrado em nome de {mat.proprietario_registrado}, "
            f"sem registro definitivo em favor da contratante.{posse_txt}"
        )
        evidencia = f"{arq_mat} (pág. {mat.citacao_pagina.pagina})."

    inconsistencias.append(
        {
            "eixo": "DOMINIAL",
            "gravidade": "ALTA",
            "titulo": titulo,
            "descricao": descricao,
            "evidencia": evidencia,
            "regra_violada": (
                "Conformidade dominial e inexistência de gravames impeditivos "
                "para transferência/registro."
            ),
        }
    )

    for onus in onus_ativos:
        checklist.append(
            {
                "eixo": "DOMINIAL",
                "documento_ou_acao": (
                    f"Termo de Quitação / Autorização de Baixa da {onus.tipo} ({onus.averbacao})"
                ),
                "motivo": "Necessário para cancelar gravame ativo antes da transferência definitiva.",
                "obrigatorio_para_protocolo": True,
            }
        )

    if titularidade_terceiro and not tem_onus_ativo:
        checklist.append(
            {
                "eixo": "DOMINIAL",
                "documento_ou_acao": (
                    "Escritura Pública de Compra e Venda / Instrumento definitivo "
                    "para transferência dominial"
                ),
                "motivo": "Necessário para transferir a titularidade registrada para a contratante.",
                "obrigatorio_para_protocolo": True,
            }
        )

    return titularidade_terceiro, tem_onus_ativo


def _avaliar_eixo_fiscal(
    extracao: ExtracaoOutput,
    inconsistencias: list[dict[str, Any]],
    checklist: list[dict[str, Any]],
) -> bool:
    """Regra determinística fiscal: certidão IPTU presente, legível, válida e sem débitos."""
    docs_iptu = [d for d in extracao.documentos if d.tipo_documento == "CERTIDAO_FISCAL_IPTU"]

    if not docs_iptu:
        inconsistencias.append(
            {
                "eixo": "FISCAL",
                "gravidade": "ALTA",
                "titulo": "Certidão fiscal/IPTU ausente do dossiê",
                "descricao": "Não foi apresentada certidão fiscal/IPTU válida vinculada ao imóvel.",
                "evidencia": "Lista de documentos triados sem registro de CERTIDAO_FISCAL_IPTU.",
                "regra_violada": "Regularidade fiscal obrigatória para lavratura de escritura e registro.",
            }
        )
        checklist.append(
            {
                "eixo": "FISCAL",
                "documento_ou_acao": "Certidão Negativa de Débitos Municipais (CND/IPTU) atualizada",
                "motivo": "Comprovar regularidade fiscal municipal antes do protocolo registral.",
                "obrigatorio_para_protocolo": True,
            }
        )
        return True

    pendencia_fiscal = False
    for doc in docs_iptu:
        vencida = not doc.validade_ok
        ilegivel = not doc.legivel
        com_debito = _doc_iptu_com_debito(doc)
        if not (vencida or ilegivel or com_debito):
            continue

        pendencia_fiscal = True
        pag = doc.citacoes[0].pagina if doc.citacoes else 1
        emissao_str = doc.data_emissao.strftime("%d/%m/%Y") if doc.data_emissao else "data não informada"
        idade_str = ""
        if doc.data_emissao and doc.data_validade:
            prazo_dias = (doc.data_validade - doc.data_emissao).days
            idade_str = f" após {prazo_dias} dias"

        if ilegivel:
            titulo = "Certidão fiscal/IPTU ilegível para validação"
            descricao = f"Documento {doc.arquivo} encontra-se ilegível e não comprova regularidade fiscal."
        elif vencida and com_debito:
            titulo = "Certidão fiscal/IPTU vencida e com débito em aberto"
            descricao = (
                f"Certidão emitida em {emissao_str} expirou{idade_str} e aponta débito tributário municipal pendente."
            )
        elif vencida:
            titulo = "Certidão fiscal/IPTU vencida"
            descricao = f"Certidão emitida em {emissao_str} está fora do prazo de validade aceito."
        else:
            titulo = "Certidão fiscal/IPTU aponta débito em aberto"
            descricao = f"Certidão {doc.arquivo} registra pendência fiscal/débito municipal em aberto."

        inconsistencias.append(
            {
                "eixo": "FISCAL",
                "gravidade": "ALTA",
                "titulo": titulo,
                "descricao": descricao,
                "evidencia": f"{doc.arquivo} (pág. {pag}).",
                "regra_violada": "Regularidade fiscal obrigatória para lavratura de escritura e registro.",
            }
        )

    if pendencia_fiscal:
        checklist.append(
            {
                "eixo": "FISCAL",
                "documento_ou_acao": "Certidão Negativa de Débitos Municipais (CND/IPTU) atualizada",
                "motivo": "Substituir certidão vencida/irregular e comprovar quitação do débito.",
                "obrigatorio_para_protocolo": True,
            }
        )

    return pendencia_fiscal


def _avaliar_eixo_financeiro_sla(
    extracao: ExtracaoOutput,
    inconsistencias: list[dict[str, Any]],
    checklist: list[dict[str, Any]],
) -> bool:
    """Regra determinística financeira: SLA mínimo de envio de guias (>= 5 dias úteis)."""
    guia = extracao.guia_pagamento
    if guia is None:
        return False

    quebra_sla = bool(guia.sla_alerta or guia.dias_uteis_ate_vencimento < guia.sla_minimo_dias_uteis)
    if not quebra_sla:
        return False

    tipo_curto = guia.tipo_guia.split("-")[0].strip() if "-" in guia.tipo_guia else guia.tipo_guia.strip()
    venc_fmt = guia.data_vencimento.strftime("%d/%m/%Y")

    inconsistencias.append(
        {
            "eixo": "FINANCEIRO_SLA",
            "gravidade": "MEDIA",
            "titulo": f"Quebra de SLA no prazo de envio da guia {tipo_curto}",
            "descricao": (
                f"Guia de {formatar_brl(guia.valor_brl)} vence em {guia.dias_uteis_ate_vencimento} dias úteis, "
                f"descumprindo a antecedência mínima de {guia.sla_minimo_dias_uteis} dias úteis."
            ),
            "evidencia": (
                f"{guia.citacao.arquivo} (pág. {guia.citacao.pagina}) — Vencimento {venc_fmt}."
            ),
            "regra_violada": (
                f"Prazo mínimo de {guia.sla_minimo_dias_uteis} dias úteis para envio de guias/boletos à contratante."
            ),
        }
    )

    checklist.append(
        {
            "eixo": "OPERACIONAL",
            "documento_ou_acao": (
                f"Reemissão de guia {tipo_curto} com novo vencimento (>= {guia.sla_minimo_dias_uteis} dias úteis)"
            ),
            "motivo": "Atender SLA financeiro contratual e evitar perda de prazo ou glosa.",
            "obrigatorio_para_protocolo": True,
        }
    )
    return True


def _avaliar_integridade_documentos(
    extracao: ExtracaoOutput,
    inconsistencias: list[dict[str, Any]],
    checklist: list[dict[str, Any]],
) -> bool:
    """Detecta documentos ilegíveis (não-IPTU) ou não pertencentes ao imóvel."""
    houve_pendencia = False
    for doc in extracao.documentos:
        pag = doc.citacoes[0].pagina if doc.citacoes else 1
        if not doc.pertence_ao_imovel:
            houve_pendencia = True
            gravidade = "ALTA" if doc.tipo_documento == "MATRICULA" else "MEDIA"
            inconsistencias.append(
                {
                    "eixo": "DOMINIAL",
                    "gravidade": gravidade,
                    "titulo": f"Documento divergente do ativo ({doc.arquivo})",
                    "descricao": f"O arquivo {doc.arquivo} não pertence ao imóvel {extracao.imovel_id}.",
                    "evidencia": f"{doc.arquivo} (pág. {pag}).",
                    "regra_violada": "Consistência de identificação do imóvel no dossiê documental.",
                }
            )
            checklist.append(
                {
                    "eixo": "OPERACIONAL",
                    "documento_ou_acao": f"Substituir arquivo incorreto ({doc.arquivo}) por via vinculada ao {extracao.imovel_id}",
                    "motivo": "Documento anexado refere-se a outro imóvel ou cadastro.",
                    "obrigatorio_para_protocolo": gravidade == "ALTA",
                }
            )
        elif not doc.legivel and doc.tipo_documento != "CERTIDAO_FISCAL_IPTU":
            houve_pendencia = True
            gravidade = "ALTA" if doc.tipo_documento == "MATRICULA" else "MEDIA"
            inconsistencias.append(
                {
                    "eixo": "DOMINIAL",
                    "gravidade": gravidade,
                    "titulo": f"Documento ilegível para auditoria ({doc.arquivo})",
                    "descricao": f"Não foi possível ler conteúdo textual suficiente de {doc.arquivo}.",
                    "evidencia": f"{doc.arquivo} (legivel=False).",
                    "regra_violada": "Exigência de documentos legíveis e íntegros para análise técnica/jurídica.",
                }
            )
            checklist.append(
                {
                    "eixo": "OPERACIONAL",
                    "documento_ou_acao": f"Reenviar cópia digital legível de {doc.arquivo}",
                    "motivo": "Garantir rastreabilidade e leitura integral antes do protocolo.",
                    "obrigatorio_para_protocolo": True,
                }
            )
    return houve_pendencia


def _construir_eap_deterministica(
    extracao: ExtracaoOutput,
    div: dict[str, Any],
    flags_regras: dict[str, bool],
) -> list[dict[str, Any]]:
    """Sintetiza a Mini-EAP sequenciada adaptada às pendências reais identificadas."""
    acoes: list[dict[str, Any]] = []
    deps_protocolo: list[str] = []

    municipio_curto = extracao.municipio_uf.split("-")[0].strip()
    area_campo_fmt = formatar_numero_br(float(div["area_poligonal_campo_m2"]))

    if flags_regras["quebra_sla_guia"] and extracao.guia_pagamento is not None:
        guia = extracao.guia_pagamento
        tipo_curto = guia.tipo_guia.split("-")[0].strip() if "-" in guia.tipo_guia else guia.tipo_guia.strip()
        acoes.append(
            {
                "ordem": len(acoes) + 1,
                "codigo_wbs": "1.1",
                "tarefa": (
                    f"Solicitar reemissão da guia {tipo_curto} com vencimento >= "
                    f"{guia.sla_minimo_dias_uteis} dias úteis e atualizar controle de reembolso"
                ),
                "responsavel": "PMO",
                "dependencias": [],
                "prazo_estimado_dias": 2,
                "entregavel": f"Guia {tipo_curto} reemitida dentro do SLA",
            }
        )

    if flags_regras["pendencia_fiscal_iptu"]:
        wbs_iptu = "1.2"
        acoes.append(
            {
                "ordem": len(acoes) + 1,
                "codigo_wbs": wbs_iptu,
                "tarefa": (
                    f"Levantar saldo devedor de IPTU junto à Prefeitura de {municipio_curto} "
                    "e emitir CND atualizada"
                ),
                "responsavel": "CAMPO",
                "dependencias": [],
                "prazo_estimado_dias": 10,
                "entregavel": "CND Municipal válida (180 dias)",
            }
        )
        deps_protocolo.append(wbs_iptu)

    if flags_regras["pendencia_integridade_doc"]:
        wbs_int = "1.3"
        acoes.append(
            {
                "ordem": len(acoes) + 1,
                "codigo_wbs": wbs_int,
                "tarefa": "Saneamento e reenvio de documentos ilegíveis ou divergentes do dossiê",
                "responsavel": "CAMPO",
                "dependencias": [],
                "prazo_estimado_dias": 5,
                "entregavel": "Dossiê documental íntegro e legível",
            }
        )
        deps_protocolo.append(wbs_int)

    onus_ativos = [o for o in extracao.matricula.onus_ativos if o.ativo]
    if flags_regras["tem_onus_ativo"]:
        wbs_onus = "2.1"
        onus0 = onus_ativos[0]
        credor = onus0.credor_ou_beneficiario or "credor registrado"
        av_lista = ", ".join(o.averbacao for o in onus_ativos)
        acoes.append(
            {
                "ordem": len(acoes) + 1,
                "codigo_wbs": wbs_onus,
                "tarefa": (
                    f"Obter termo de quitação junto ao {credor} e requerer baixa da "
                    f"{onus0.tipo.lower()} ({av_lista})"
                ),
                "responsavel": "OAB",
                "dependencias": [],
                "prazo_estimado_dias": 25,
                "entregavel": f"Matrícula atualizada com cancelamento da {av_lista}",
            }
        )
        deps_protocolo.append(wbs_onus)
    elif flags_regras["titularidade_terceiro"]:
        wbs_dom = "2.1"
        acoes.append(
            {
                "ordem": len(acoes) + 1,
                "codigo_wbs": wbs_dom,
                "tarefa": (
                    f"Validar cadeia dominial junto a {extracao.matricula.proprietario_registrado} "
                    "e preparar escritura de transferência"
                ),
                "responsavel": "OAB",
                "dependencias": [],
                "prazo_estimado_dias": 15,
                "entregavel": "Minuta e documentação societária para transferência definitiva",
            }
        )
        deps_protocolo.append(wbs_dom)

    if flags_regras["exige_retificacao_area"]:
        wbs_cart = "2.2"
        acoes.append(
            {
                "ordem": len(acoes) + 1,
                "codigo_wbs": wbs_cart,
                "tarefa": (
                    f"Elaborar Planta e Memorial Descritivo de retificação ({area_campo_fmt} m²) "
                    "com ART/RRT e colher anuência de confrontantes"
                ),
                "responsavel": "CREA/CAU",
                "dependencias": [],
                "prazo_estimado_dias": 20,
                "entregavel": "Dossiê técnico de retificação assinado com ART/RRT",
            }
        )
        deps_protocolo.append(wbs_cart)

    if deps_protocolo:
        partes_acao = []
        if flags_regras["exige_retificacao_area"]:
            partes_acao.append("retificação de área")
        if flags_regras["titularidade_terceiro"] or flags_regras["tem_onus_ativo"]:
            partes_acao.append("averbação/escritura de transferência definitiva")
        if not partes_acao:
            partes_acao.append("regularização documental")

        objeto_protocolo = " e ".join(partes_acao)
        wbs_final = "3.1"
        acoes.append(
            {
                "ordem": len(acoes) + 1,
                "codigo_wbs": wbs_final,
                "tarefa": (
                    f"Protocolar {objeto_protocolo} no {extracao.matricula.cartorio}"
                ),
                "responsavel": "OAB",
                "dependencias": deps_protocolo,
                "prazo_estimado_dias": 30,
                "entregavel": (
                    f"Matrícula {extracao.matricula.numero} regularizada e registrada em nome da contratante"
                ),
            }
        )
    elif acoes:
        # Apenas pendência operacional/SLA (PENDENTE) sem bloqueios registrais
        acoes.append(
            {
                "ordem": len(acoes) + 1,
                "codigo_wbs": "2.1",
                "tarefa": (
                    f"Confirmar compensação da guia e protocolar dossiê no {extracao.matricula.cartorio}"
                ),
                "responsavel": "OAB",
                "dependencias": [acoes[0]["codigo_wbs"]],
                "prazo_estimado_dias": 5,
                "entregavel": f"Protocolo registral efetivado para {extracao.imovel_id}",
            }
        )
    else:
        # Cenário totalmente APROVADO (sem inconsistências)
        acoes.append(
            {
                "ordem": 1,
                "codigo_wbs": "1.1",
                "tarefa": (
                    f"Conferir dossiê aprovado e concluir arquivamento/protocolo no {extracao.matricula.cartorio}"
                ),
                "responsavel": "PMO",
                "dependencias": [],
                "prazo_estimado_dias": 5,
                "entregavel": f"Dossiê fundiário consolidado para {extracao.imovel_id}",
            }
        )

    return acoes


def avaliar_checklist_e_regras(
    extracao: ExtracaoOutput | dict[str, Any],
    divergencia: dict[str, Any],
) -> dict[str, Any]:
    """
    Aplica determinísticamente as regras contratuais e técnicas sobre a extração
    e o resultado da divergência de área, gerando parecer, inconsistências,
    checklist faltante e Mini-EAP sugerida.
    """
    ext = (
        extracao
        if isinstance(extracao, ExtracaoOutput)
        else ExtracaoOutput.model_validate(extracao)
    )
    div = _garantir_divergencia_completa(ext, divergencia)

    inconsistencias_raw: list[dict[str, Any]] = []
    checklist_raw: list[dict[str, Any]] = []

    _avaliar_eixo_cartografico(ext, div, inconsistencias_raw, checklist_raw)
    titularidade_terceiro, tem_onus_ativo = _avaliar_eixo_dominial(
        ext, inconsistencias_raw, checklist_raw
    )
    pendencia_fiscal_iptu = _avaliar_eixo_fiscal(ext, inconsistencias_raw, checklist_raw)
    quebra_sla_guia = _avaliar_eixo_financeiro_sla(ext, inconsistencias_raw, checklist_raw)
    pendencia_integridade_doc = _avaliar_integridade_documentos(
        ext, inconsistencias_raw, checklist_raw
    )

    inconsistencias: list[dict[str, Any]] = []
    for idx, item in enumerate(inconsistencias_raw, start=1):
        modelo_inc = Inconsistencia(id=f"INC-{idx:02d}", **item)
        inconsistencias.append(modelo_inc.model_dump(mode="json"))

    checklist = [
        ItemChecklistFaltante(**item).model_dump(mode="json") for item in checklist_raw
    ]

    gravidades = [inc["gravidade"] for inc in inconsistencias]
    contagem_gravidade = {
        "ALTA": gravidades.count("ALTA"),
        "MEDIA": gravidades.count("MEDIA"),
        "BAIXA": gravidades.count("BAIXA"),
    }

    if contagem_gravidade["ALTA"] > 0:
        status_parecer = "BLOQUEADO"
        nivel_risco = "ALTO"
    elif contagem_gravidade["MEDIA"] > 0 or contagem_gravidade["BAIXA"] > 0:
        status_parecer = "PENDENTE"
        nivel_risco = "MEDIO"
    else:
        status_parecer = "APROVADO"
        nivel_risco = "BAIXO"

    flags_regras = {
        "exige_retificacao_area": bool(div["exige_retificacao_area"]),
        "titularidade_terceiro": titularidade_terceiro,
        "tem_onus_ativo": tem_onus_ativo,
        "pendencia_fiscal_iptu": pendencia_fiscal_iptu,
        "quebra_sla_guia": quebra_sla_guia,
        "pendencia_integridade_doc": pendencia_integridade_doc,
    }

    eap_raw = _construir_eap_deterministica(ext, div, flags_regras)
    eap_acoes = [AcaoEAP(**a).model_dump(mode="json") for a in eap_raw]

    return {
        "status_parecer": status_parecer,
        "nivel_risco": nivel_risco,
        "inconsistencias": inconsistencias,
        "checklist_faltante": checklist,
        "eap_acoes_sugeridas": eap_acoes,
        "flags_regras": flags_regras,
        "contagem_por_gravidade": contagem_gravidade,
    }


def _classificar_papel_tarefa(acao: AcaoEAP) -> str:
    """Classifica o papel de domínio de uma tarefa da EAP para validação de pré-requisitos."""
    texto = _normalizar_texto(f"{acao.tarefa} {acao.entregavel}")

    eh_protocolo = any(
        k in texto
        for k in (
            "protocolar",
            "registro definitivo",
            "transferencia definitiva",
            "escritura de transferencia",
            "averbacao/escritura",
            "protocolo definitivo",
            "protocolo final",
        )
    )
    eh_retificacao_tecnica = (
        acao.responsavel == "CREA/CAU"
        or (
            not eh_protocolo
            and any(
                k in texto
                for k in (
                    "retificacao",
                    "planta",
                    "memorial descritivo",
                    "confrontantes",
                    "art/rrt",
                    "poligonal",
                )
            )
        )
    )

    if eh_protocolo and not eh_retificacao_tecnica:
        return "protocolo_final"
    if any(
        k in texto
        for k in ("hipoteca", "baixa", "onus", "gravame", "quitacao", "cancelamento")
    ):
        return "baixa_onus"
    if any(
        k in texto
        for k in ("iptu", "cnd", "certidao negativa", "debito municipal", "fiscal")
    ):
        return "cnd_iptu"
    if eh_retificacao_tecnica:
        return "retificacao_area"
    if any(k in texto for k in ("guia", "grerj", "dare", "reemissao", "sla")):
        return "reemissao_guia"
    return "outro"


def _coletar_ancestrais(wbs: str, mapa_deps: dict[str, list[str]]) -> set[str]:
    """Retorna todos os códigos WBS pré-requisitos transitivos de um nó em DAG acíclico."""
    visitados: set[str] = set()
    pilha = list(mapa_deps.get(wbs, []))
    while pilha:
        atual = pilha.pop()
        if atual not in visitados:
            visitados.add(atual)
            pilha.extend(mapa_deps.get(atual, []))
    return visitados


def validar_precedencia_eap(
    acoes: Iterable[AcaoEAP | dict[str, Any]],
    flags_regras: Optional[dict[str, bool]] = None,
) -> dict[str, Any]:
    """
    Validador determinístico 3-em-1 da Mini-EAP:
      1. Integridade estrutural do DAG, ordem topológica e ausência de ciclos;
      2. Regras de pré-requisitos de domínio (baixa de ônus, CND/IPTU e retificação antes do registro final);
      3. Cálculo determinístico de cronograma CPM e caminho crítico.
    """
    erros: list[str] = []
    avisos: list[str] = []
    lista_acoes: list[AcaoEAP] = []

    for idx, item in enumerate(acoes):
        try:
            modelo = item if isinstance(item, AcaoEAP) else AcaoEAP.model_validate(item)
            lista_acoes.append(modelo)
        except Exception as exc:  # noqa: BLE001
            erros.append(f"Item {idx + 1} da EAP inválido para AcaoEAP: {exc}")

    if not lista_acoes:
        if not erros:
            erros.append("A Mini-EAP deve conter ao menos uma ação.")
        return {
            "valido": False,
            "erros": erros,
            "avisos": avisos,
            "duracao_total_dias": 0,
            "caminho_critico_wbs": [],
            "cronograma": [],
        }

    # 1. Unicidade de codigo_wbs e sequência de ordem
    ordens = [a.ordem for a in lista_acoes]
    expected_ordens = list(range(1, len(lista_acoes) + 1))
    if sorted(ordens) != expected_ordens:
        erros.append(
            f"O campo 'ordem' deve ser sequencial de 1 a {len(lista_acoes)} sem duplicatas (recebido: {ordens})."
        )

    mapa_acoes: dict[str, AcaoEAP] = {}
    for acao in lista_acoes:
        if acao.codigo_wbs in mapa_acoes:
            erros.append(f"Código WBS duplicado encontrado: '{acao.codigo_wbs}'.")
        else:
            mapa_acoes[acao.codigo_wbs] = acao

    # 2. Referências válidas e ordem topológica
    for acao in lista_acoes:
        for dep in acao.dependencias:
            if dep == acao.codigo_wbs:
                erros.append(f"Ação '{acao.codigo_wbs}' possui autodependência.")
            elif dep not in mapa_acoes:
                erros.append(
                    f"Ação '{acao.codigo_wbs}' referencia dependência inexistente '{dep}'."
                )
            elif acao.ordem <= mapa_acoes[dep].ordem:
                erros.append(
                    f"Ordem topológica violada: '{acao.codigo_wbs}' (ordem {acao.ordem}) "
                    f"depende de '{dep}' (ordem {mapa_acoes[dep].ordem})."
                )

    # 3. Detecção de ciclos via algoritmo de Kahn
    in_degree: dict[str, int] = {wbs: 0 for wbs in mapa_acoes}
    adj: dict[str, list[str]] = {wbs: [] for wbs in mapa_acoes}
    deps_validas: dict[str, list[str]] = {wbs: [] for wbs in mapa_acoes}

    for wbs, acao in mapa_acoes.items():
        for dep in acao.dependencias:
            if dep in mapa_acoes and dep != wbs:
                deps_validas[wbs].append(dep)
                adj[dep].append(wbs)
                in_degree[wbs] += 1

    fila = deque(wbs for wbs, deg in in_degree.items() if deg == 0)
    ordem_topo: list[str] = []
    while fila:
        atual = fila.popleft()
        ordem_topo.append(atual)
        for nxt in adj[atual]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                fila.append(nxt)

    aciclico = len(ordem_topo) == len(mapa_acoes) and len(mapa_acoes) > 0
    if not aciclico:
        nos_ciclo = sorted(wbs for wbs, deg in in_degree.items() if deg > 0)
        erros.append(
            f"Ciclo de dependências detectado na EAP envolvendo WBS: {', '.join(nos_ciclo)}."
        )

    # 4. Regras de pré-requisitos de domínio
    papeis: dict[str, list[str]] = {
        "baixa_onus": [],
        "cnd_iptu": [],
        "retificacao_area": [],
        "reemissao_guia": [],
        "protocolo_final": [],
        "outro": [],
    }
    for acao in lista_acoes:
        papel = _classificar_papel_tarefa(acao)
        papeis[papel].append(acao.codigo_wbs)

    if aciclico and papeis["protocolo_final"]:
        obrigatorios_antes = (
            papeis["baixa_onus"] + papeis["cnd_iptu"] + papeis["retificacao_area"]
        )
        for wbs_final in papeis["protocolo_final"]:
            ancestrais = _coletar_ancestrais(wbs_final, deps_validas)
            for req in obrigatorios_antes:
                if req != wbs_final and req not in ancestrais:
                    erros.append(
                        f"Pré-requisito de domínio violado: ação final '{wbs_final}' "
                        f"deve depender (direta ou transitivamente) de '{req}' ({mapa_acoes[req].tarefa})."
                    )
            for guia_wbs in papeis["reemissao_guia"]:
                if guia_wbs not in ancestrais:
                    avisos.append(
                        f"Tarefa financeira '{guia_wbs}' executa em paralelo sem bloquear '{wbs_final}'."
                    )

    if flags_regras:
        if flags_regras.get("tem_onus_ativo") and not papeis["baixa_onus"]:
            erros.append(
                "EAP não contempla tarefa de baixa/quitação de ônus real ativo exigida pelas regras."
            )
        if flags_regras.get("pendencia_fiscal_iptu") and not papeis["cnd_iptu"]:
            erros.append(
                "EAP não contempla tarefa de regularização fiscal / emissão de CND IPTU."
            )
        if flags_regras.get("exige_retificacao_area") and not papeis["retificacao_area"]:
            erros.append(
                "EAP não contempla tarefa técnica de retificação de área (CREA/CAU)."
            )

    # 5. Cronograma determinístico CPM e Caminho Crítico
    cronograma: list[dict[str, Any]] = []
    duracao_total_dias = 0
    caminho_critico_wbs: list[str] = []

    if aciclico:
        inicio_cedo: dict[str, int] = {}
        fim_cedo: dict[str, int] = {}
        for wbs in ordem_topo:
            deps = deps_validas[wbs]
            es = max((fim_cedo[d] for d in deps), default=0)
            inicio_cedo[wbs] = es
            fim_cedo[wbs] = es + mapa_acoes[wbs].prazo_estimado_dias

        duracao_total_dias = max(fim_cedo.values(), default=0)

        inicio_tardio: dict[str, int] = {}
        fim_tardio: dict[str, int] = {}
        for wbs in reversed(ordem_topo):
            sucessores = adj[wbs]
            lf = (
                min((inicio_tardio[s] for s in sucessores), default=duracao_total_dias)
                if sucessores
                else duracao_total_dias
            )
            fim_tardio[wbs] = lf
            inicio_tardio[wbs] = lf - mapa_acoes[wbs].prazo_estimado_dias

        acoes_ordenadas = sorted(lista_acoes, key=lambda a: (a.ordem, a.codigo_wbs))
        for acao in acoes_ordenadas:
            wbs = acao.codigo_wbs
            folga = inicio_tardio[wbs] - inicio_cedo[wbs]
            critico = folga == 0
            if critico:
                caminho_critico_wbs.append(wbs)
            cronograma.append(
                {
                    "ordem": acao.ordem,
                    "codigo_wbs": wbs,
                    "tarefa": acao.tarefa,
                    "responsavel": acao.responsavel,
                    "dependencias": list(acao.dependencias),
                    "prazo_estimado_dias": acao.prazo_estimado_dias,
                    "inicio_dia": inicio_cedo[wbs],
                    "fim_dia": fim_cedo[wbs],
                    "folga_dias": folga,
                    "critico": critico,
                    "entregavel": acao.entregavel,
                }
            )

    return {
        "valido": len(erros) == 0,
        "erros": erros,
        "avisos": avisos,
        "duracao_total_dias": duracao_total_dias,
        "caminho_critico_wbs": caminho_critico_wbs,
        "cronograma": cronograma,
    }


def _reordenar_topologicamente(acoes: list[AcaoEAP]) -> Optional[list[AcaoEAP]]:
    """Reordena topologicamente uma lista de AcaoEAP e renumera `ordem` de 1..N."""
    mapa = {a.codigo_wbs: a for a in acoes}
    in_degree = {a.codigo_wbs: 0 for a in acoes}
    adj: dict[str, list[str]] = {a.codigo_wbs: [] for a in acoes}

    for a in acoes:
        for d in a.dependencias:
            if d in mapa and d != a.codigo_wbs:
                adj[d].append(a.codigo_wbs)
                in_degree[a.codigo_wbs] += 1

    prontos = sorted(
        (wbs for wbs, deg in in_degree.items() if deg == 0),
        key=lambda w: (mapa[w].ordem, w),
    )
    resultado: list[AcaoEAP] = []
    while prontos:
        atual = prontos.pop(0)
        resultado.append(mapa[atual])
        for nxt in adj[atual]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                prontos.append(nxt)
        prontos.sort(key=lambda w: (mapa[w].ordem, w))

    if len(resultado) != len(acoes):
        return None

    return [
        a.model_copy(update={"ordem": idx})
        for idx, a in enumerate(resultado, start=1)
    ]


def reparar_precedencia_eap(
    acoes: Iterable[AcaoEAP | dict[str, Any]],
    flags_regras: dict[str, bool],
    baseline_acoes: Iterable[AcaoEAP | dict[str, Any]],
) -> tuple[list[AcaoEAP], list[str]]:
    """
    Rede de segurança determinística para a Mini-EAP caso o LLM falhe mesmo após auto-correção.
    Tenta reparo estrutural/topológico preservando as ações; se ainda inválido, aplica o baseline determinístico.
    """
    baseline = [
        b if isinstance(b, AcaoEAP) else AcaoEAP.model_validate(b)
        for b in baseline_acoes
    ]

    coerced: list[AcaoEAP] = []
    vistos: set[str] = set()
    for item in acoes:
        try:
            modelo = item if isinstance(item, AcaoEAP) else AcaoEAP.model_validate(item)
            if modelo.codigo_wbs not in vistos:
                vistos.add(modelo.codigo_wbs)
                coerced.append(modelo)
        except Exception:  # noqa: BLE001
            continue

    val_inicial = validar_precedencia_eap(coerced, flags_regras=flags_regras)
    if val_inicial["valido"]:
        return coerced, []

    # Tentativa de reparo: limpar refs inválidas, injetar pré-requisitos na tarefa final e ordenar topologicamente
    if coerced:
        codigos = {a.codigo_wbs for a in coerced}
        limpos = [
            a.model_copy(
                update={
                    "dependencias": [
                        d for d in dict.fromkeys(a.dependencias) if d in codigos and d != a.codigo_wbs
                    ]
                }
            )
            for a in coerced
        ]
        papeis_por_wbs = {a.codigo_wbs: _classificar_papel_tarefa(a) for a in limpos}
        reqs = [
            wbs
            for wbs, papel in papeis_por_wbs.items()
            if papel in ("baixa_onus", "cnd_iptu", "retificacao_area")
        ]
        finais = [wbs for wbs, papel in papeis_por_wbs.items() if papel == "protocolo_final"]

        ajustados: list[AcaoEAP] = []
        for a in limpos:
            if a.codigo_wbs in finais:
                novas_deps = list(dict.fromkeys([*a.dependencias, *[r for r in reqs if r != a.codigo_wbs]]))
                ajustados.append(a.model_copy(update={"dependencias": novas_deps}))
            else:
                ajustados.append(a)

        reordenados = _reordenar_topologicamente(ajustados)
        if reordenados is not None:
            val_reparo = validar_precedencia_eap(reordenados, flags_regras=flags_regras)
            if val_reparo["valido"]:
                return reordenados, [
                    "Guardrail determinístico ajustou dependências e ordem topológica da Mini-EAP gerada pelo LLM."
                ]

    return baseline, [
        "Guardrail determinístico aplicou a Mini-EAP padrão validada após inconsistência persistente na precedência gerada pelo LLM."
    ]
