"""Regras determinísticas de prazo, validade documental, SLA e auditoria de citações."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from schemas import CitacaoFonte, DocumentoTriado, ExtracaoOutput, GuiaPagamento
from src_demo1.pdf_reader import DocumentoPDFBruto


@dataclass
class StatusCitacao:
    """Resultado da auditoria determinística de uma citação literal contra o PDF bruto."""

    citacao: CitacaoFonte
    verificada: bool
    motivo: Optional[str] = None
    contexto: str = ""


def _normalizar_texto(texto: str) -> str:
    """Normaliza espaços, traços e caixa preservando caracteres acentuados."""
    norm = unicodedata.normalize("NFKC", texto)
    norm = norm.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    norm = re.sub(r"\s+", " ", norm).strip()
    return norm.casefold()


def _remover_acentos(texto: str) -> str:
    """Remove diacríticos para comparações robustas de nomes próprios."""
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _adicionar_alerta_unico(alertas: list[str], novo_alerta: str) -> list[str]:
    """Adiciona um alerta se ainda não existir outro idêntico (case-insensitive)."""
    alvo = novo_alerta.strip().casefold()
    if any(a.strip().casefold() == alvo for a in alertas):
        return alertas
    return [*alertas, novo_alerta]


def adicionar_dias_uteis(data_inicio: date, dias_uteis: int) -> date:
    """Soma ou subtrai dias úteis (segunda a sexta) a partir de `data_inicio`."""
    if dias_uteis == 0:
        return data_inicio
    passo = 1 if dias_uteis > 0 else -1
    restantes = abs(dias_uteis)
    atual = data_inicio
    while restantes > 0:
        atual += timedelta(days=passo)
        if atual.weekday() < 5:
            restantes -= 1
    return atual


def contar_dias_uteis(data_referencia: date, data_alvo: date) -> int:
    """Conta dias úteis (segunda a sexta) entre `data_referencia` e `data_alvo`.

    Retorna positivo para datas futuras, 0 para a mesma data e negativo para datas vencidas.
    Garante o invariante `contar_dias_uteis(ref, adicionar_dias_uteis(ref, n)) == n`.
    """
    if data_alvo == data_referencia:
        return 0

    contagem = 0
    if data_alvo > data_referencia:
        atual = data_referencia + timedelta(days=1)
        while atual <= data_alvo:
            if atual.weekday() < 5:
                contagem += 1
            atual += timedelta(days=1)
        return contagem

    atual = data_alvo
    while atual < data_referencia:
        if atual.weekday() < 5:
            contagem += 1
        atual += timedelta(days=1)
    return -contagem


def validar_validade_documento(
    doc: DocumentoTriado,
    data_referencia: date,
    prazo_certidao_dias: int = 180,
) -> DocumentoTriado:
    """Recalcula deterministicamente `validade_ok` e alertas padronizados de validade."""
    atualizado = doc.model_copy(deep=True)

    if not atualizado.legivel:
        atualizado.validade_ok = False
        if not any("ilegível" in a.casefold() or "ilegivel" in a.casefold() for a in atualizado.alertas):
            atualizado.alertas = _adicionar_alerta_unico(
                atualizado.alertas,
                "Documento ilegível ou sem camada de texto extraível (possível PDF digitalizado/corrompido).",
            )
        return atualizado

    if atualizado.tipo_documento == "CERTIDAO_FISCAL_IPTU":
        if atualizado.data_validade is None and atualizado.data_emissao is not None:
            atualizado.data_validade = atualizado.data_emissao + timedelta(days=prazo_certidao_dias)

        if atualizado.data_validade is None and atualizado.data_emissao is None:
            atualizado.validade_ok = False
            atualizado.alertas = _adicionar_alerta_unico(
                atualizado.alertas,
                "Certidão fiscal sem data de emissão ou validade identificável.",
            )
            return atualizado

        valido_data = (
            atualizado.data_validade >= data_referencia
            if atualizado.data_validade is not None
            else True
        )
        valido_prazo = (
            (data_referencia - atualizado.data_emissao).days <= prazo_certidao_dias
            if atualizado.data_emissao is not None
            else True
        )
        atualizado.validade_ok = bool(valido_data and valido_prazo)

        # Remove alertas antigos de vencimento antes de aplicar a mensagem determinística.
        atualizado.alertas = [
            a
            for a in atualizado.alertas
            if "vencid" not in a.casefold() and "validade máxima" not in a.casefold()
        ]
        if not atualizado.validade_ok:
            if atualizado.data_emissao is not None:
                idade_dias = (data_referencia - atualizado.data_emissao).days
                msg = (
                    f"Certidão fiscal vencida (emitida há {idade_dias} dias; "
                    f"validade máxima de {prazo_certidao_dias} dias)."
                )
            else:
                assert atualizado.data_validade is not None
                msg = f"Certidão fiscal vencida em {atualizado.data_validade.strftime('%d/%m/%Y')}."
            atualizado.alertas = _adicionar_alerta_unico(atualizado.alertas, msg)
        return atualizado

    if atualizado.data_validade is not None:
        atualizado.validade_ok = atualizado.data_validade >= data_referencia
        atualizado.alertas = [
            a
            for a in atualizado.alertas
            if "documento vencido" not in a.casefold()
        ]
        if not atualizado.validade_ok:
            atualizado.alertas = _adicionar_alerta_unico(
                atualizado.alertas,
                f"Documento vencido em {atualizado.data_validade.strftime('%d/%m/%Y')}.",
            )

    return atualizado


def validar_sla_guia(
    guia: GuiaPagamento,
    data_referencia: date,
    sla_minimo: int = 5,
) -> GuiaPagamento:
    """Recalcula dias úteis até o vencimento e sinaliza quebra de SLA contratual."""
    dias = contar_dias_uteis(data_referencia, guia.data_vencimento)
    alerta = dias < sla_minimo
    unidade = "dia útil" if abs(dias) == 1 else "dias úteis"

    if dias < 0:
        mensagem = (
            f"CRÍTICO: Guia vencida há {abs(dias)} {unidade}. "
            f"Regra contratual exige envio mínimo com {sla_minimo} dias úteis de antecedência."
        )
    elif dias == 0:
        mensagem = (
            "ATENÇÃO: Guia vence hoje (0 dias úteis). "
            f"Regra contratual exige envio mínimo com {sla_minimo} dias úteis de antecedência."
        )
    elif alerta:
        mensagem = (
            f"ATENÇÃO: Guia vence em {dias} {unidade}. "
            f"Regra contratual exige envio mínimo com {sla_minimo} dias úteis de antecedência."
        )
    else:
        mensagem = (
            f"SLA atendido: guia vence em {dias} {unidade} "
            f"(antecedência mínima contratual: {sla_minimo} dias úteis)."
        )

    return guia.model_copy(
        update={
            "dias_uteis_ate_vencimento": dias,
            "sla_minimo_dias_uteis": sla_minimo,
            "sla_alerta": alerta,
            "mensagem_sla": mensagem,
        }
    )


def verificar_citacao(
    citacao: CitacaoFonte,
    docs_brutos: dict[str, DocumentoPDFBruto],
    contexto: str = "",
) -> StatusCitacao:
    """Confere se `citacao.trecho_literal` ocorre literalmente na página indicada do PDF."""
    doc_bruto = docs_brutos.get(citacao.arquivo)
    if doc_bruto is None:
        return StatusCitacao(
            citacao=citacao,
            verificada=False,
            motivo=f"Arquivo '{citacao.arquivo}' não encontrado entre os PDFs carregados.",
            contexto=contexto,
        )

    if not doc_bruto.legivel or doc_bruto.total_paginas == 0:
        return StatusCitacao(
            citacao=citacao,
            verificada=False,
            motivo=f"Arquivo '{citacao.arquivo}' não possui camada de texto legível.",
            contexto=contexto,
        )

    if citacao.pagina < 1 or citacao.pagina > doc_bruto.total_paginas:
        return StatusCitacao(
            citacao=citacao,
            verificada=False,
            motivo=(
                f"Página {citacao.pagina} fora do intervalo de '{citacao.arquivo}' "
                f"(1..{doc_bruto.total_paginas})."
            ),
            contexto=contexto,
        )

    trecho_norm = _normalizar_texto(citacao.trecho_literal)
    if not trecho_norm:
        return StatusCitacao(
            citacao=citacao,
            verificada=False,
            motivo="Trecho literal vazio.",
            contexto=contexto,
        )

    texto_pagina_norm = _normalizar_texto(doc_bruto.paginas[citacao.pagina - 1].texto)
    if trecho_norm in texto_pagina_norm:
        return StatusCitacao(
            citacao=citacao,
            verificada=True,
            motivo=None,
            contexto=contexto,
        )

    return StatusCitacao(
        citacao=citacao,
        verificada=False,
        motivo=(
            f"Trecho literal não encontrado exatamente na página {citacao.pagina} "
            f"de '{citacao.arquivo}'."
        ),
        contexto=contexto,
    )


def _eh_titularidade_petrobras(proprietario: str) -> bool:
    """Retorna True somente se o proprietário registrado corresponder à Petrobras."""
    norm = _remover_acentos(proprietario).casefold()
    return "petrobras" in norm or "petroleo brasileiro" in norm


def aplicar_validacoes_deterministicas(
    extracao: ExtracaoOutput,
    docs_brutos: list[DocumentoPDFBruto],
    data_referencia: Optional[date] = None,
) -> tuple[ExtracaoOutput, list[StatusCitacao]]:
    """Aplica o pós-validador determinístico compartilhado a `ExtracaoOutput`."""
    ref = data_referencia or date.today()
    docs_por_nome = {doc.arquivo: doc for doc in docs_brutos}

    resultado = extracao.model_copy(deep=True)

    # 1. Titularidade e ônus da matrícula
    resultado.matricula.titularidade_petrobras = _eh_titularidade_petrobras(
        resultado.matricula.proprietario_registrado
    )

    # 2. Validade e alertas dos documentos triados
    docs_validados: list[DocumentoTriado] = []
    for doc in resultado.documentos:
        doc_copia = doc.model_copy(deep=True)
        bruto = docs_por_nome.get(doc_copia.arquivo)
        if bruto is not None and not bruto.legivel:
            doc_copia.legivel = False

        doc_copia = validar_validade_documento(doc_copia, data_referencia=ref)

        if doc_copia.tipo_documento == "MATRICULA":
            if resultado.matricula.titularidade_petrobras:
                doc_copia.alertas = [
                    a
                    for a in doc_copia.alertas
                    if "titularidade em nome de terceiro" not in a.casefold()
                ]
            elif not any(
                "titularidade" in a.casefold() and "terceiro" in a.casefold()
                for a in doc_copia.alertas
            ):
                doc_copia.alertas = _adicionar_alerta_unico(
                    doc_copia.alertas,
                    f"Titularidade em nome de terceiro ({resultado.matricula.proprietario_registrado}).",
                )

            for onus in resultado.matricula.onus_ativos:
                if onus.ativo and not any(
                    onus.averbacao.casefold() in a.casefold()
                    or ("ônus real ativo" in a.casefold() and onus.tipo.casefold() in a.casefold())
                    for a in doc_copia.alertas
                ):
                    doc_copia.alertas = _adicionar_alerta_unico(
                        doc_copia.alertas,
                        f"Ônus real ativo identificado na {onus.averbacao} ({onus.tipo} sem baixa).",
                    )

        docs_validados.append(doc_copia)

    resultado.documentos = docs_validados

    # 3. SLA da guia de pagamento e sincronização no documento triado correspondente
    if resultado.guia_pagamento is not None:
        guia_validada = validar_sla_guia(resultado.guia_pagamento, data_referencia=ref, sla_minimo=5)
        resultado.guia_pagamento = guia_validada

        for doc in resultado.documentos:
            if doc.tipo_documento == "GUIA_PAGAMENTO":
                doc.alertas = [
                    a
                    for a in doc.alertas
                    if "quebra de sla" not in a.casefold() and "sla" not in a.casefold()
                ]
                if guia_validada.sla_alerta:
                    if guia_validada.dias_uteis_ate_vencimento < 0:
                        unidade = (
                            "dia útil"
                            if abs(guia_validada.dias_uteis_ate_vencimento) == 1
                            else "dias úteis"
                        )
                        alerta_sla = (
                            f"QUEBRA DE SLA: Guia vencida há {abs(guia_validada.dias_uteis_ate_vencimento)} "
                            f"{unidade} (antecedência mínima contratual de "
                            f"{guia_validada.sla_minimo_dias_uteis} dias úteis)."
                        )
                    else:
                        unidade = (
                            "dia útil" if guia_validada.dias_uteis_ate_vencimento == 1 else "dias úteis"
                        )
                        alerta_sla = (
                            f"QUEBRA DE SLA: Vencimento em {guia_validada.dias_uteis_ate_vencimento} "
                            f"{unidade} (abaixo da antecedência mínima contratual de "
                            f"{guia_validada.sla_minimo_dias_uteis} dias úteis)."
                        )
                    doc.alertas = _adicionar_alerta_unico(doc.alertas, alerta_sla)

    # 4. Verificação determinística de todas as citações literais
    status_citacoes: list[StatusCitacao] = []
    for doc in resultado.documentos:
        for cit in doc.citacoes:
            status_citacoes.append(
                verificar_citacao(cit, docs_por_nome, contexto=f"Triagem ({doc.arquivo})")
            )

    status_citacoes.append(
        verificar_citacao(
            resultado.matricula.citacao_pagina,
            docs_por_nome,
            contexto="Matrícula (Dados Gerais)",
        )
    )

    for onus in resultado.matricula.onus_ativos:
        status_citacoes.append(
            verificar_citacao(
                onus.citacao,
                docs_por_nome,
                contexto=f"Ônus ({onus.averbacao} - {onus.tipo})",
            )
        )

    if resultado.guia_pagamento is not None:
        status_citacoes.append(
            verificar_citacao(
                resultado.guia_pagamento.citacao,
                docs_por_nome,
                contexto="Guia de Pagamento",
            )
        )

    return resultado, status_citacoes
