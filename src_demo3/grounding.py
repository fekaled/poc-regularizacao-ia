"""
Motor determinístico e híbrido de Auditoria de Grounding para a Frente 3.

Compara os fatos, números, entidades e conclusões presentes na minuta em Markdown
contra os JSONs validados 01 (ExtracaoOutput) e 02 (AuditoriaPlanoOutput),
detectando alucinações numéricas e contradições jurídicas/fiscais/cartográficas.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Iterable, Optional

from schemas import (
    AuditoriaPlanoOutput,
    ExtracaoOutput,
    ItemAuditoriaGrounding,
    RelatorioGrounding,
)

# Regex para números no padrão BR ou US/ISO dentro de textos técnicos.
_PADRAO_AREA_M2 = re.compile(
    r"\b(\d{1,3}(?:\.\d{3})*(?:,\d+)?|\d+(?:[.,]\d+)?)\s*m(?:²|2)\b",
    flags=re.IGNORECASE,
)
_PADRAO_MOEDA_BRL = re.compile(
    r"R\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)",
    flags=re.IGNORECASE,
)
_PADRAO_PERCENTUAL = re.compile(
    r"[+-]?\s*(\d+(?:[.,]\d+)?)\s*%",
)

_PADROES_NEGACAO_ONUS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\baus[eê]ncia\s+de\s+[oô]nus(?:\s+reais)?\b", flags=re.IGNORECASE),
    re.compile(r"\bsem\s+[oô]nus\s+(?:reais|ativos|impeditivos)\b", flags=re.IGNORECASE),
    re.compile(r"\blivre\s+e\s+desembara[cç]ad[oa]\b", flags=re.IGNORECASE),
    re.compile(r"\bn[aã]o\s+(?:constam|h[aá]|existem)\s+[oô]nus(?:\s+(?:reais|ativos))?\b", flags=re.IGNORECASE),
    re.compile(r"\binexist[eê]ncia\s+de\s+[oô]nus\s+reais\b", flags=re.IGNORECASE),
    re.compile(r"\bisent[oa]\s+de\s+[oô]nus\b", flags=re.IGNORECASE),
)

_PADROES_TITULARIDADE_FALSA_PETROBRAS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:j[aá]\s+)?registrad[oa]\s+em\s+nome\s+da\s+petrobras\b", flags=re.IGNORECASE),
    re.compile(r"\btitularidade\s+(?:confirmada|regularizada|definitiva)\s+(?:em\s+nome\s+)?da\s+petrobras\b", flags=re.IGNORECASE),
    re.compile(r"\bpropriet[aá]ria\s+registrada\s*[:\-]?\s*petrobras\b", flags=re.IGNORECASE),
)

_PADROES_FISCAL_LIMPO_FALSO: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bcertid[aã]o\s+(?:fiscal|de\s+iptu)\s+(?:v[aá]lida|vigente|regular|negativa)\b", flags=re.IGNORECASE),
    re.compile(r"\baus[eê]ncia\s+de\s+d[eé]bitos\s+(?:fiscais|tribut[aá]rios|de\s+iptu)\b", flags=re.IGNORECASE),
    re.compile(r"\bsem\s+d[eé]bitos\s+(?:fiscais|de\s+iptu)\b", flags=re.IGNORECASE),
)

_PADROES_PARECER_APROVADO_FALSO: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bprotocolo\s+(?:liberado|aprovado)\s+para\s+registro\b", flags=re.IGNORECASE),
    re.compile(r"\bstatus(?:\s+do\s+parecer)?\s*[:\-]?\s*\*{0,2}APROVADO\*{0,2}\b", flags=re.IGNORECASE),
)


@dataclass(frozen=True)
class RegistroFatos:
    areas_permitidas: set[float]
    valores_brl_permitidos: set[float]
    percentuais_permitidos: set[float]
    regras_violadas_textos: tuple[str, ...]


def formatar_numero_br(valor: float, casas: int = 2) -> str:
    """Formata um número float no padrão brasileiro (ex.: 12500.0 -> '12.500,00')."""
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def parse_numero_br(texto: str) -> Optional[float]:
    """Converte representações numéricas BR ou internacionais para float."""
    bruto = (texto or "").strip().replace(" ", "")
    if not bruto:
        return None

    if "," in bruto and "." in bruto:
        if bruto.rfind(",") > bruto.rfind("."):
            normalizado = bruto.replace(".", "").replace(",", ".")
        else:
            normalizado = bruto.replace(",", "")
    elif "," in bruto:
        normalizado = bruto.replace(",", ".")
    elif "." in bruto:
        # Ex.: "14.900" -> milhar sem decimais; "6.24" -> decimal.
        if bruto.count(".") > 1 or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", bruto):
            normalizado = bruto.replace(".", "")
        else:
            normalizado = bruto
    else:
        normalizado = bruto

    try:
        return float(normalizado)
    except ValueError:
        return None


def _numero_corresponde(valor: float, permitidos: Iterable[float], tolerancia: float = 0.05) -> bool:
    return any(abs(valor - alvo) <= tolerancia for alvo in permitidos)


def _variantes_numero_texto(valor: float, casas: int = 2) -> list[str]:
    """Gera representações textuais válidas (BR e compactas) para busca flexível."""
    br_dec = formatar_numero_br(valor, casas=casas)
    br_int = formatar_numero_br(valor, casas=0) if float(valor).is_integer() else br_dec
    en_dec = f"{valor:.{casas}f}"
    raw_int = str(int(round(valor))) if float(valor).is_integer() else en_dec
    return list(dict.fromkeys([br_dec, br_int, en_dec, raw_int]))


def _coletar_textos_fonte(extracao: ExtracaoOutput, auditoria: AuditoriaPlanoOutput) -> list[str]:
    textos: list[str] = [
        extracao.nome_ativo,
        extracao.matricula.observacao_posse or "",
        auditoria.resumo_executivo_auditoria,
    ]
    for doc in extracao.documentos:
        textos.extend(doc.alertas)
        textos.extend(c.trecho_literal for c in doc.citacoes)
    for onus in extracao.matricula.onus_ativos:
        textos.append(onus.descricao)
        textos.append(onus.citacao.trecho_literal)
    if extracao.guia_pagamento is not None:
        textos.append(extracao.guia_pagamento.mensagem_sla)
        textos.append(extracao.guia_pagamento.citacao.trecho_literal)
    for inc in auditoria.inconsistencias:
        textos.extend([inc.titulo, inc.descricao, inc.evidencia, inc.regra_violada])
    for item in auditoria.checklist_faltante:
        textos.extend([item.documento_ou_acao, item.motivo])
    for acao in auditoria.eap_acoes:
        textos.extend([acao.tarefa, acao.entregavel])
    return [t for t in textos if t]


def construir_registro_fatos(
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
) -> RegistroFatos:
    """Extrai dinamicamente os valores canônicos permitidos dos JSONs 01 e 02."""
    areas: set[float] = {
        float(extracao.matricula.area_m2),
        float(auditoria.area_matricula_m2),
        float(auditoria.area_poligonal_campo_m2),
        abs(float(auditoria.divergencia_area_m2)),
    }
    valores_brl: set[float] = set()
    if extracao.guia_pagamento is not None:
        valores_brl.add(float(extracao.guia_pagamento.valor_brl))

    percentuais: set[float] = {
        abs(float(auditoria.divergencia_area_pct)),
        abs(float(auditoria.tolerancia_area_pct)),
    }

    for texto in _coletar_textos_fonte(extracao, auditoria):
        for match in _PADRAO_AREA_M2.findall(texto):
            val = parse_numero_br(match)
            if val is not None:
                areas.add(val)
        for match in _PADRAO_MOEDA_BRL.findall(texto):
            val = parse_numero_br(match)
            if val is not None:
                valores_brl.add(val)
        for match in _PADRAO_PERCENTUAL.findall(texto):
            val = parse_numero_br(match)
            if val is not None:
                percentuais.add(val)

    regras_violadas = tuple(
        inc.regra_violada.strip().lower()
        for inc in auditoria.inconsistencias
        if inc.regra_violada
    )
    return RegistroFatos(
        areas_permitidas=areas,
        valores_brl_permitidos=valores_brl,
        percentuais_permitidos=percentuais,
        regras_violadas_textos=regras_violadas,
    )


def _normalizar_espacos(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "")).strip().lower()


def _limpar_linha_markdown(texto: str) -> str:
    """Remove prefixos de citação/lista e marcadores ** para exibição limpa da afirmação."""
    sem_prefixo = re.sub(r"^(?:>\s*|[-*]\s+)+", "", (texto or "").strip())
    return sem_prefixo.replace("**", "").strip()


def _extrair_trecho_contexto(texto: str, inicio: int, fim: int, raio: int = 55) -> str:
    """Recorta a sentença ou janela curta ao redor da correspondência para exibição clara."""
    esq = max(0, texto.rfind("\n", 0, inicio) + 1)
    dir_nl = texto.find("\n", fim)
    dir_lim = len(texto) if dir_nl == -1 else dir_nl
    linha = texto[esq:dir_lim].strip()
    if len(linha) <= 180:
        return _limpar_linha_markdown(linha)
    ini_recorte = max(0, inicio - raio)
    fim_recorte = min(len(texto), fim + raio)
    return _limpar_linha_markdown(texto[ini_recorte:fim_recorte].replace("\n", " "))


def _detectar_inconsistencias_texto(
    texto: str,
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
    registro: RegistroFatos,
    ignorar_linhas_regra: bool = True,
) -> list[ItemAuditoriaGrounding]:
    """Executa os detectores determinísticos de alucinação numérica e contradição de domínio."""
    falhas: list[ItemAuditoriaGrounding] = []
    chaves_vistas: set[str] = set()

    def _adicionar_falha(chave: str, afirmacao: str, motivo: str) -> None:
        if chave in chaves_vistas:
            return
        chaves_vistas.add(chave)
        falhas.append(
            ItemAuditoriaGrounding(
                afirmacao=afirmacao,
                lastreado=False,
                origem_comprovada=None,
                motivo_falha=motivo,
            )
        )

    # 1. Detector de áreas sem lastro (m²)
    for match in _PADRAO_AREA_M2.finditer(texto):
        valor = parse_numero_br(match.group(1))
        if valor is None:
            continue
        if not _numero_corresponde(valor, registro.areas_permitidas, tolerancia=0.05):
            esperadas = ", ".join(
                f"{formatar_numero_br(v)} m²" for v in sorted(registro.areas_permitidas)
            )
            trecho = _extrair_trecho_contexto(texto, match.start(), match.end())
            _adicionar_falha(
                chave=f"area:{valor:.2f}",
                afirmacao=trecho,
                motivo=(
                    f"Área '{match.group(0)}' ({formatar_numero_br(valor)} m²) não consta nos "
                    f"JSONs 01/02. Áreas comprovadas: {esperadas}."
                ),
            )

    # 2. Detector de valores monetários sem lastro (R$)
    for match in _PADRAO_MOEDA_BRL.finditer(texto):
        valor = parse_numero_br(match.group(1))
        if valor is None:
            continue
        if not _numero_corresponde(valor, registro.valores_brl_permitidos, tolerancia=0.05):
            esperados = (
                ", ".join(f"R$ {formatar_numero_br(v)}" for v in sorted(registro.valores_brl_permitidos))
                or "nenhum valor monetário informado"
            )
            trecho = _extrair_trecho_contexto(texto, match.start(), match.end())
            _adicionar_falha(
                chave=f"brl:{valor:.2f}",
                afirmacao=trecho,
                motivo=(
                    f"Valor monetário '{match.group(0)}' não consta nos JSONs 01/02. "
                    f"Valores comprovados: {esperados}."
                ),
            )

    # 3. Detector de percentuais sem lastro (%)
    for match in _PADRAO_PERCENTUAL.finditer(texto):
        valor = parse_numero_br(match.group(1))
        if valor is None:
            continue
        if not _numero_corresponde(valor, registro.percentuais_permitidos, tolerancia=0.05):
            esperados = ", ".join(
                f"{formatar_numero_br(v)}%" for v in sorted(registro.percentuais_permitidos)
            )
            trecho = _extrair_trecho_contexto(texto, match.start(), match.end())
            _adicionar_falha(
                chave=f"pct:{valor:.2f}",
                afirmacao=trecho,
                motivo=(
                    f"Percentual '{match.group(0).strip()}' não possui lastro nos JSONs 01/02. "
                    f"Percentuais comprovados: {esperados}."
                ),
            )

    # 4. Contradições de domínio (avaliadas linha a linha para respeitar contexto)
    onus_ativos = [o for o in extracao.matricula.onus_ativos if o.ativo]
    iptu_invalido = any(
        d.tipo_documento == "CERTIDAO_FISCAL_IPTU" and (not d.validade_ok or bool(d.alertas))
        for d in extracao.documentos
    )

    for linha in texto.splitlines():
        linha_limpa = linha.strip()
        if not linha_limpa:
            continue
        linha_norm = linha_limpa.lower()
        if ignorar_linhas_regra and (
            "regra violada" in linha_norm
            or any(regra and regra in linha_norm for regra in registro.regras_violadas_textos)
        ):
            continue

        if onus_ativos:
            for padrao in _PADROES_NEGACAO_ONUS:
                if padrao.search(linha_limpa):
                    resumo_onus = "; ".join(
                        f"{o.averbacao} ({o.tipo}"
                        + (f" — {o.credor_ou_beneficiario}" if o.credor_ou_beneficiario else "")
                        + ")"
                        for o in onus_ativos
                    )
                    _adicionar_falha(
                        chave="contradicao:onus",
                        afirmacao=_limpar_linha_markdown(linha_limpa),
                        motivo=(
                            "Contradição com 01_extracao.matricula.onus_ativos: "
                            f"consta(m) ônus ativo(s) sem baixa [{resumo_onus}]."
                        ),
                    )
                    break

        if not extracao.matricula.titularidade_petrobras:
            for padrao in _PADROES_TITULARIDADE_FALSA_PETROBRAS:
                if padrao.search(linha_limpa):
                    _adicionar_falha(
                        chave="contradicao:titularidade",
                        afirmacao=_limpar_linha_markdown(linha_limpa),
                        motivo=(
                            "Contradição com 01_extracao.matricula.titularidade_petrobras=False: "
                            f"proprietário registrado é '{extracao.matricula.proprietario_registrado}'."
                        ),
                    )
                    break

        if iptu_invalido:
            for padrao in _PADROES_FISCAL_LIMPO_FALSO:
                if padrao.search(linha_limpa):
                    _adicionar_falha(
                        chave="contradicao:fiscal",
                        afirmacao=_limpar_linha_markdown(linha_limpa),
                        motivo=(
                            "Contradição com 01_extracao.documentos (CERTIDAO_FISCAL_IPTU): "
                            "a certidão encontra-se vencida e/ou com débito apontado."
                        ),
                    )
                    break

        if auditoria.status_parecer == "BLOQUEADO":
            for padrao in _PADROES_PARECER_APROVADO_FALSO:
                if padrao.search(linha_limpa):
                    _adicionar_falha(
                        chave="contradicao:parecer",
                        afirmacao=_limpar_linha_markdown(linha_limpa),
                        motivo=(
                            f"Contradição com 02_auditoria.status_parecer='{auditoria.status_parecer}': "
                            "o protocolo encontra-se bloqueado por pendências críticas."
                        ),
                    )
                    break

    return falhas


def auditar_grounding_deterministico(
    conteudo_markdown: str,
    extracao: ExtracaoOutput,
    auditoria: AuditoriaPlanoOutput,
) -> list[ItemAuditoriaGrounding]:
    """
    Verifica deterministicamente fatos positivos presentes na minuta e injeta
    todas as falhas de lastro/contradição encontradas no texto.
    """
    texto = conteudo_markdown or ""
    texto_norm = _normalizar_espacos(texto)
    registro = construir_registro_fatos(extracao, auditoria)
    itens: list[ItemAuditoriaGrounding] = []

    def _contem_qualquer(opcoes: Iterable[str]) -> bool:
        return any(op and op.lower() in texto_norm for op in opcoes)

    # 1. Identificação do imóvel
    if extracao.imovel_id.lower() in texto_norm:
        itens.append(
            ItemAuditoriaGrounding(
                afirmacao=f"Identificação do ativo: {extracao.imovel_id} ({extracao.municipio_uf})",
                lastreado=True,
                origem_comprovada="01_extracao.imovel_id / 01_extracao.municipio_uf",
            )
        )

    # 2. Matrícula e cartório
    if extracao.matricula.numero.lower() in texto_norm:
        itens.append(
            ItemAuditoriaGrounding(
                afirmacao=f"Matrícula nº {extracao.matricula.numero} — {extracao.matricula.cartorio}",
                lastreado=True,
                origem_comprovada=(
                    f"01_extracao.matricula.numero ({extracao.matricula.citacao_pagina.arquivo}, "
                    f"pág. {extracao.matricula.citacao_pagina.pagina})"
                ),
            )
        )

    # 3. Área registrada na matrícula
    if _contem_qualquer(_variantes_numero_texto(extracao.matricula.area_m2)):
        itens.append(
            ItemAuditoriaGrounding(
                afirmacao=f"Área registrada na matrícula: {formatar_numero_br(extracao.matricula.area_m2)} m²",
                lastreado=True,
                origem_comprovada="01_extracao.matricula.area_m2 / 02_auditoria.area_matricula_m2",
            )
        )

    # 4. Proprietário registrado e titularidade
    if extracao.matricula.proprietario_registrado.lower() in texto_norm:
        itens.append(
            ItemAuditoriaGrounding(
                afirmacao=(
                    f"Titular registrado: {extracao.matricula.proprietario_registrado} "
                    f"(titularidade_petrobras={extracao.matricula.titularidade_petrobras})"
                ),
                lastreado=True,
                origem_comprovada="01_extracao.matricula.proprietario_registrado / titularidade_petrobras",
            )
        )

    # 5. Observação de posse / promessa não averbada
    if extracao.matricula.observacao_posse and (
        "promessa" in texto_norm or extracao.matricula.observacao_posse[:30].lower() in texto_norm
    ):
        itens.append(
            ItemAuditoriaGrounding(
                afirmacao=f"Posse/ocupação: {extracao.matricula.observacao_posse}",
                lastreado=True,
                origem_comprovada="01_extracao.matricula.observacao_posse",
            )
        )

    # 6. Ônus reais ativos
    for idx, onus in enumerate(extracao.matricula.onus_ativos):
        if onus.averbacao.lower() in texto_norm or onus.tipo.lower() in texto_norm:
            credor = f" em favor de {onus.credor_ou_beneficiario}" if onus.credor_ou_beneficiario else ""
            itens.append(
                ItemAuditoriaGrounding(
                    afirmacao=f"Ônus ativo {onus.averbacao}: {onus.tipo}{credor}",
                    lastreado=True,
                    origem_comprovada=(
                        f"01_extracao.matricula.onus_ativos[{idx}] "
                        f"({onus.citacao.arquivo}, pág. {onus.citacao.pagina})"
                    ),
                )
            )

    # 7. Certidão Fiscal / IPTU
    for idx, doc in enumerate(extracao.documentos):
        if doc.tipo_documento == "CERTIDAO_FISCAL_IPTU" and (
            "iptu" in texto_norm or doc.arquivo.lower() in texto_norm
        ):
            status_fiscal = "válida" if doc.validade_ok else "vencida/irregular"
            itens.append(
                ItemAuditoriaGrounding(
                    afirmacao=f"Situação fiscal ({doc.arquivo}): certidão {status_fiscal}",
                    lastreado=True,
                    origem_comprovada=f"01_extracao.documentos[{idx}] (validade_ok={doc.validade_ok})",
                )
            )

    # 8. Guia de pagamento e SLA financeiro
    if extracao.guia_pagamento is not None:
        guia = extracao.guia_pagamento
        if _contem_qualquer(_variantes_numero_texto(guia.valor_brl)):
            itens.append(
                ItemAuditoriaGrounding(
                    afirmacao=(
                        f"Guia {guia.tipo_guia}: R$ {formatar_numero_br(guia.valor_brl)} — "
                        f"vencimento em {guia.dias_uteis_ate_vencimento} dias úteis "
                        f"(SLA mínimo: {guia.sla_minimo_dias_uteis} dias úteis)"
                    ),
                    lastreado=True,
                    origem_comprovada=(
                        f"01_extracao.guia_pagamento ({guia.citacao.arquivo}, pág. {guia.citacao.pagina})"
                    ),
                )
            )

    # 9. Área poligonal de campo e divergência cartográfica
    if _contem_qualquer(_variantes_numero_texto(auditoria.area_poligonal_campo_m2)):
        itens.append(
            ItemAuditoriaGrounding(
                afirmacao=(
                    f"Poligonal de campo: {formatar_numero_br(auditoria.area_poligonal_campo_m2)} m² "
                    f"(divergência de {formatar_numero_br(auditoria.divergencia_area_m2)} m² / "
                    f"{formatar_numero_br(auditoria.divergencia_area_pct)}% vs tolerância de "
                    f"{formatar_numero_br(auditoria.tolerancia_area_pct, casas=1)}%)"
                ),
                lastreado=True,
                origem_comprovada=(
                    "02_auditoria.area_poligonal_campo_m2 / divergencia_area_pct / exige_retificacao_area"
                ),
            )
        )

    # 10. Parecer de risco e inconsistências críticas
    if auditoria.status_parecer.lower() in texto_norm:
        itens.append(
            ItemAuditoriaGrounding(
                afirmacao=f"Parecer de auditoria: {auditoria.status_parecer} (risco {auditoria.nivel_risco})",
                lastreado=True,
                origem_comprovada="02_auditoria.status_parecer / 02_auditoria.nivel_risco",
            )
        )

    for idx, inc in enumerate(auditoria.inconsistencias):
        if inc.id.lower() in texto_norm:
            itens.append(
                ItemAuditoriaGrounding(
                    afirmacao=f"Inconsistência {inc.id} [{inc.eixo}/{inc.gravidade}]: {inc.titulo}",
                    lastreado=True,
                    origem_comprovada=f"02_auditoria.inconsistencias[{idx}]",
                )
            )

    # 11. Plano de Ação Sequenciado (EAP)
    codigos_presentes = [
        acao.codigo_wbs
        for acao in auditoria.eap_acoes
        if acao.codigo_wbs.lower() in texto_norm
    ]
    if codigos_presentes:
        itens.append(
            ItemAuditoriaGrounding(
                afirmacao=(
                    f"Plano de Ação (EAP) com {len(codigos_presentes)}/{len(auditoria.eap_acoes)} "
                    f"etapas WBS referenciadas ({', '.join(codigos_presentes)})"
                ),
                lastreado=True,
                origem_comprovada="02_auditoria.eap_acoes",
            )
        )

    # 12. Falhas determinísticas (números sem lastro + contradições)
    falhas = _detectar_inconsistencias_texto(texto, extracao, auditoria, registro)
    itens.extend(falhas)
    return itens


def _extrair_tokens_assinatura(texto: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (texto or "").lower()))


def _mesmo_achado(a: str, b: str) -> bool:
    norm_a = _normalizar_espacos(a)
    norm_b = _normalizar_espacos(b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b or norm_a in norm_b or norm_b in norm_a:
        return True
    nums_a = set(re.findall(r"\d+(?:[.,]\d+)?", norm_a))
    nums_b = set(re.findall(r"\d+(?:[.,]\d+)?", norm_b))
    if nums_a and nums_a == nums_b:
        return True
    tokens_a = _extrair_tokens_assinatura(norm_a)
    tokens_b = _extrair_tokens_assinatura(norm_b)
    if not tokens_a or not tokens_b:
        return False
    intersecao = len(tokens_a & tokens_b)
    return intersecao / min(len(tokens_a), len(tokens_b)) >= 0.7


def consolidar_relatorio_grounding(
    itens_llm: list[ItemAuditoriaGrounding],
    itens_deterministicos: list[ItemAuditoriaGrounding],
    extracao: Optional[ExtracaoOutput] = None,
    auditoria: Optional[AuditoriaPlanoOutput] = None,
) -> RelatorioGrounding:
    """
    Combina os achados do LLM Auditor com a verificação determinística em Python,
    rebaixando afirmações LLM que contenham números/contradições inválidos e
    garantindo invariantes matemáticos estritos para RelatorioGrounding.
    """
    registro: Optional[RegistroFatos] = (
        construir_registro_fatos(extracao, auditoria)
        if extracao is not None and auditoria is not None
        else None
    )

    if not itens_llm:
        verificados = list(itens_deterministicos)
    else:
        verificados = []
        for item in itens_llm:
            item_ajustado = item.model_copy()
            if (
                item_ajustado.lastreado
                and extracao is not None
                and auditoria is not None
                and registro is not None
            ):
                falhas_no_item = _detectar_inconsistencias_texto(
                    item_ajustado.afirmacao,
                    extracao,
                    auditoria,
                    registro,
                    ignorar_linhas_regra=False,
                )
                if falhas_no_item:
                    item_ajustado = ItemAuditoriaGrounding(
                        afirmacao=item_ajustado.afirmacao,
                        lastreado=False,
                        origem_comprovada=None,
                        motivo_falha=falhas_no_item[0].motivo_falha,
                    )
            verificados.append(item_ajustado)

        # Garante inclusão de todas as falhas determinísticas não capturadas pelo LLM
        for det_falha in [i for i in itens_deterministicos if not i.lastreado]:
            ja_registrada = any(
                not existente.lastreado and _mesmo_achado(existente.afirmacao, det_falha.afirmacao)
                for existente in verificados
            )
            if not ja_registrada:
                verificados.append(det_falha)

        # Se o LLM retornou pouquíssimos itens positivos, complementa com positivos determinísticos únicos
        if len(verificados) < 4:
            for det_ok in [i for i in itens_deterministicos if i.lastreado]:
                if not any(_mesmo_achado(e.afirmacao, det_ok.afirmacao) for e in verificados):
                    verificados.append(det_ok)

    itens_sem_lastro = [i for i in verificados if not i.lastreado]
    total = len(verificados)
    lastreadas = sum(1 for i in verificados if i.lastreado)
    taxa = round((lastreadas / total) * 100.0, 2) if total > 0 else 0.0
    aprovado = total > 0 and len(itens_sem_lastro) == 0

    return RelatorioGrounding(
        total_afirmacoes=total,
        afirmacoes_lastreadas=lastreadas,
        taxa_lastro_pct=taxa,
        aprovado_auditoria_automatica=aprovado,
        itens_verificados=verificados,
        itens_sem_lastro=itens_sem_lastro,
    )


def _extrair_termos_destaque(itens_sem_lastro: list[ItemAuditoriaGrounding]) -> list[str]:
    termos: list[str] = []
    for item in itens_sem_lastro:
        afirmacao = (item.afirmacao or "").strip()
        if afirmacao:
            termos.append(afirmacao)
            if ": " in afirmacao:
                termos.append(afirmacao.split(": ", 1)[1].strip())
        for padrao in (_PADRAO_AREA_M2, _PADRAO_MOEDA_BRL, _PADRAO_PERCENTUAL):
            for match in padrao.finditer(afirmacao):
                termos.append(match.group(0).strip())
        for grupo_padroes in (
            _PADROES_NEGACAO_ONUS,
            _PADROES_TITULARIDADE_FALSA_PETROBRAS,
            _PADROES_FISCAL_LIMPO_FALSO,
            _PADROES_PARECER_APROVADO_FALSO,
        ):
            for padrao in grupo_padroes:
                match = padrao.search(afirmacao)
                if match:
                    termos.append(match.group(0).strip())

    # Deduplica preservando do maior trecho para o menor (evita marcações parciais/aninhadas)
    unicos = {t for t in termos if len(t) >= 3}
    return sorted(unicos, key=len, reverse=True)


def destacar_trechos_sem_lastro_html(
    conteudo_markdown: str,
    itens_sem_lastro: list[ItemAuditoriaGrounding],
) -> str:
    """
    Aplica destaque HTML vermelho (<mark>) sobre os trechos e números sem lastro
    na prévia da minuta, escapando HTML inseguro do conteúdo original.
    """
    texto_seguro = html.escape(conteudo_markdown or "")
    if not itens_sem_lastro:
        return texto_seguro

    termos = _extrair_termos_destaque(itens_sem_lastro)
    if not termos:
        return texto_seguro

    estilo_mark = (
        'style="background-color:#fde2e1;color:#8c1d18;'
        'border-bottom:2px solid #d93025;padding:1px 4px;border-radius:3px;font-weight:600;"'
    )

    # Substituição via placeholders para impedir aninhamento de <mark> dentro de outro <mark>
    placeholders: dict[str, str] = {}
    resultado = texto_seguro

    for idx, termo in enumerate(termos):
        termo_escapado = html.escape(termo)
        padrao = re.compile(re.escape(termo_escapado), flags=re.IGNORECASE)

        def _substituir(m: re.Match[str], key_idx: int = idx) -> str:
            token = f"@@MARK_TOKEN_{key_idx}_{len(placeholders)}@@"
            placeholders[token] = f"<mark {estilo_mark}>{m.group(0)}</mark>"
            return token

        resultado = padrao.sub(_substituir, resultado)

    for token, tag_html in placeholders.items():
        resultado = resultado.replace(token, tag_html)

    return resultado
