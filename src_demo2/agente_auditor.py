"""
Agente Auditor Híbrido (Python Determinístico + LLM Tool Calling) — Frente 2.

Suporta execução determinística offline (`MOCK_OFFLINE`) e orquestração multi-turno
via Tool Calling compatível com a API OpenAI (`LLM_REAL`, OpenRouter-first),
com guardrail determinístico obrigatório pós-execução.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Optional

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

from schemas import (
    AcaoEAP,
    AuditoriaPlanoOutput,
    ExtracaoOutput,
    Inconsistencia,
    ItemChecklistFaltante,
)
from src_demo2.tools_auditoria import (
    avaliar_checklist_e_regras,
    calcular_divergencia_area,
    formatar_numero_br,
    reparar_precedencia_eap,
    validar_precedencia_eap,
)

MODELOS_OPENROUTER_CURADOS: list[str] = [
    "google/gemini-2.5-flash",
    "openai/gpt-4o-mini",
    "anthropic/claude-3.5-haiku",
    "anthropic/claude-sonnet-4",
]

_RANK_PARECER = {"APROVADO": 0, "PENDENTE": 1, "BLOQUEADO": 2}
_RANK_RISCO = {"BAIXO": 0, "MEDIO": 1, "ALTO": 2}


class ErroConfiguracaoLLM(RuntimeError):
    """Credenciais ou configuração de provedor ausentes/inválidas para LLM_REAL."""


class ErroExecucaoLLM(RuntimeError):
    """Erro de chamada de API, rede, limite de iterações ou parsing estruturado em LLM_REAL."""


@dataclass(frozen=True)
class ConfiguracaoLLM:
    provedor: str
    base_url: str
    api_key: str
    modelo: str
    extra_headers: dict[str, str] = field(default_factory=dict)


@dataclass
class RegistroToolCall:
    etapa: int
    tool_name: str
    argumentos: dict[str, Any]
    resultado: dict[str, Any]
    origem: Literal[
        "PYTHON_TOOL_CALL",
        "PYTHON_DETERMINISTICO",
        "GUARDRAIL_POS_VALIDACAO",
    ]
    duracao_ms: float


@dataclass
class ResultadoAuditoria:
    auditoria: AuditoriaPlanoOutput
    validacao_eap: dict[str, Any]
    rastro_tools: list[RegistroToolCall] = field(default_factory=list)
    avisos_guardrail: list[str] = field(default_factory=list)
    provedor_usado: Optional[str] = None
    modelo_usado: Optional[str] = None


class AuditoriaLLMDTO(BaseModel):
    """DTO estruturado para resposta final do agente auditor em modo LLM_REAL."""

    status_parecer: Literal["APROVADO", "PENDENTE", "BLOQUEADO"]
    nivel_risco: Literal["BAIXO", "MEDIO", "ALTO"]
    area_matricula_m2: float = Field(..., gt=0)
    area_poligonal_campo_m2: float = Field(..., gt=0)
    divergencia_area_m2: float
    divergencia_area_pct: float
    tolerancia_area_pct: float = 5.0
    exige_retificacao_area: bool
    resumo_executivo_auditoria: str
    inconsistencias: list[Inconsistencia]
    checklist_faltante: list[ItemChecklistFaltante]
    eap_acoes: list[AcaoEAP]


def detectar_provedores_disponiveis() -> dict[str, bool]:
    """Carrega .env e indica quais provedores possuem credenciais configuradas."""
    load_dotenv(override=False)
    return {
        "openrouter": bool((os.getenv("OPENROUTER_API_KEY") or "").strip()),
        "custom": bool(
            (os.getenv("LLM_API_KEY") or "").strip()
            and (os.getenv("LLM_BASE_URL") or "").strip()
        ),
        "openai": bool((os.getenv("OPENAI_API_KEY") or "").strip()),
        "gemini": bool(
            (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        ),
    }


def resolver_configuracao_llm(
    provedor: str = "auto",
    modelo_override: Optional[str] = None,
) -> ConfiguracaoLLM:
    """
    Resolve provedor, endpoint OpenAI-compatible, chave e modelo.
    Ordem de prioridade em `auto`: openrouter -> custom -> openai -> gemini.
    Nunca faz fallback silencioso para MOCK_OFFLINE.
    """
    load_dotenv(override=False)
    prov = (provedor or "auto").strip().lower()
    override = (modelo_override or "").strip() or None

    def _openrouter() -> ConfiguracaoLLM:
        key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
        if not key:
            raise ErroConfiguracaoLLM(
                "Variável OPENROUTER_API_KEY não configurada no ambiente/.env."
            )
        modelo = override or (os.getenv("OPENROUTER_MODEL") or "google/gemini-2.5-flash").strip()
        return ConfiguracaoLLM(
            provedor="openrouter",
            base_url="https://openrouter.ai/api/v1",
            api_key=key,
            modelo=modelo,
            extra_headers={
                "HTTP-Referer": os.getenv("OPENROUTER_REFERER", "http://localhost:8501"),
                "X-Title": os.getenv("OPENROUTER_TITLE", "PoC Regularizacao Fundiaria IA"),
            },
        )

    def _custom() -> ConfiguracaoLLM:
        key = (os.getenv("LLM_API_KEY") or "").strip()
        url = (os.getenv("LLM_BASE_URL") or "").strip()
        if not key or not url:
            raise ErroConfiguracaoLLM(
                "Gateway customizado requer LLM_API_KEY e LLM_BASE_URL configuradas."
            )
        modelo = override or (os.getenv("LLM_MODEL") or "gpt-4o-mini").strip()
        return ConfiguracaoLLM(
            provedor="custom",
            base_url=url,
            api_key=key,
            modelo=modelo,
        )

    def _openai() -> ConfiguracaoLLM:
        key = (os.getenv("OPENAI_API_KEY") or "").strip()
        if not key:
            raise ErroConfiguracaoLLM(
                "Variável OPENAI_API_KEY não configurada no ambiente/.env."
            )
        modelo = override or (os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip()
        return ConfiguracaoLLM(
            provedor="openai",
            base_url="https://api.openai.com/v1",
            api_key=key,
            modelo=modelo,
        )

    def _gemini() -> ConfiguracaoLLM:
        key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        if not key:
            raise ErroConfiguracaoLLM(
                "Variável GEMINI_API_KEY/GOOGLE_API_KEY não configurada no ambiente/.env."
            )
        modelo = override or (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
        return ConfiguracaoLLM(
            provedor="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            api_key=key,
            modelo=modelo,
        )

    builders = {
        "openrouter": _openrouter,
        "custom": _custom,
        "openai": _openai,
        "gemini": _gemini,
    }

    if prov == "auto":
        disponiveis = detectar_provedores_disponiveis()
        for nome in ("openrouter", "custom", "openai", "gemini"):
            if disponiveis.get(nome):
                return builders[nome]()
        raise ErroConfiguracaoLLM(
            "Nenhuma credencial LLM encontrada (OPENROUTER_API_KEY, LLM_BASE_URL/LLM_API_KEY, "
            "OPENAI_API_KEY ou GEMINI_API_KEY). Configure uma chave no .env ou execute em MOCK_OFFLINE."
        )

    if prov not in builders:
        raise ErroConfiguracaoLLM(f"Provedor LLM desconhecido: '{provedor}'.")

    return builders[prov]()


def _construir_resumo_executivo(
    extracao: ExtracaoOutput,
    div: dict[str, Any],
    regras: dict[str, Any],
) -> str:
    """Compõe resumo executivo factual em português para o modo determinístico."""
    status = regras["status_parecer"]
    inconsistencias = regras["inconsistencias"]
    flags = regras["flags_regras"]

    if status == "APROVADO":
        pct = float(div["divergencia_area_pct"])
        sinal = "+" if pct > 0 else ""
        return (
            f"Protocolo aprovado para o ativo {extracao.imovel_id} (Matrícula {extracao.matricula.numero}): "
            f"divergência cartográfica de {sinal}{formatar_numero_br(pct)}% dentro da tolerância legal de "
            f"{formatar_numero_br(float(div['tolerancia_area_pct']), 1)}%, titularidade regular, "
            "sem ônus ativos impeditivos e regularidade fiscal/financeira conforme."
        )

    detalhes: list[str] = []
    if flags.get("exige_retificacao_area"):
        pct = float(div["divergencia_area_pct"])
        sinal = "+" if pct > 0 else ""
        detalhes.append(
            f"divergência cartográfica de {sinal}{formatar_numero_br(pct)}% "
            f"(acima da tolerância de {formatar_numero_br(float(div['tolerancia_area_pct']), 1)}%)"
        )
    if flags.get("titularidade_terceiro"):
        if extracao.matricula.observacao_posse:
            detalhes.append("titularidade em nome de terceiro sem averbação da promessa")
        else:
            detalhes.append("titularidade em nome de terceiro")
    if flags.get("tem_onus_ativo"):
        avs = ", ".join(o.averbacao for o in extracao.matricula.onus_ativos if o.ativo)
        detalhes.append(f"ônus real ativo ({avs}) sem baixa")
    if flags.get("pendencia_fiscal_iptu"):
        detalhes.append("certidão fiscal/IPTU irregular ou vencida com débito em aberto")
    if flags.get("quebra_sla_guia") and extracao.guia_pagamento is not None:
        detalhes.append(
            f"guia de emolumentos com SLA de pagamento crítico "
            f"({extracao.guia_pagamento.dias_uteis_ate_vencimento} dias úteis)"
        )
    if flags.get("pendencia_integridade_doc"):
        detalhes.append("inconsistência de legibilidade ou vínculo documental")

    verbo = "Protocolo bloqueado" if status == "BLOQUEADO" else "Protocolo pendente"
    qtd = len(inconsistencias)
    if len(detalhes) > 1:
        corpo = ", ".join(detalhes[:-1]) + " e " + detalhes[-1]
    elif detalhes:
        corpo = detalhes[0]
    else:
        corpo = "pendências registradas na auditoria"

    return f"{verbo} devido a {qtd} pendência(s) identificada(s): {corpo}."


def _extrair_json_bruto(texto: str) -> str:
    """Remove cercas markdown ```json ... ``` antes da validação Pydantic."""
    conteudo = (texto or "").strip()
    match = re.search(r"```(?:json)?\s*(.*?)\s*```", conteudo, flags=re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return conteudo


def _definicoes_tools_openai() -> list[dict[str, Any]]:
    """Esquemas OpenAI Tool Calling expondo as 3 tools determinísticas em Python."""
    return [
        {
            "type": "function",
            "function": {
                "name": "calcular_divergencia_area",
                "description": (
                    "Calcula determinísticamente a divergência em m² e percentual entre "
                    "a área registrada na matrícula e a poligonal de campo, além da flag "
                    "exige_retificacao_area."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "area_matricula_m2": {"type": "number"},
                        "area_campo_m2": {"type": "number"},
                        "tolerancia_pct": {"type": "number"},
                    },
                    "required": ["area_matricula_m2", "area_campo_m2", "tolerancia_pct"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "avaliar_checklist_e_regras",
                "description": (
                    "Avalia regras contratuais e técnicas determinísticas sobre a extração ativa "
                    "(titularidade, ônus ativos, validade/débito IPTU, SLA de guia e divergência "
                    "cartográfica), retornando status sugerido, inconsistências, checklist faltante "
                    "e flags de regras."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "divergencia": {
                            "type": "object",
                            "description": "Objeto retornado por calcular_divergencia_area.",
                        }
                    },
                    "required": ["divergencia"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "validar_precedencia_eap",
                "description": (
                    "Valida a integridade do DAG da Mini-EAP, pré-requisitos de domínio "
                    "(baixa de ônus, CND/IPTU e retificação antes do registro final) e "
                    "calcula o cronograma CPM e caminho crítico."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "acoes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "ordem": {"type": "integer"},
                                    "codigo_wbs": {"type": "string"},
                                    "tarefa": {"type": "string"},
                                    "responsavel": {
                                        "type": "string",
                                        "enum": ["OAB", "CREA/CAU", "CAMPO", "PMO"],
                                    },
                                    "dependencias": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                    "prazo_estimado_dias": {"type": "integer"},
                                    "entregavel": {"type": "string"},
                                },
                                "required": [
                                    "ordem",
                                    "codigo_wbs",
                                    "tarefa",
                                    "responsavel",
                                    "dependencias",
                                    "prazo_estimado_dias",
                                    "entregavel",
                                ],
                            },
                        }
                    },
                    "required": ["acoes"],
                },
            },
        },
    ]


def _executar_tool_chamada(
    nome_tool: str,
    args_json: str,
    extracao: ExtracaoOutput,
    area_campo_m2: float,
    tolerancia_pct: float,
    flags_regras_ref: Optional[dict[str, bool]],
    etapa: int,
) -> tuple[dict[str, Any], RegistroToolCall]:
    """Executa uma tool determinística em Python a partir de argumentos vindos do LLM."""
    t0 = time.perf_counter()
    try:
        args = json.loads(args_json) if args_json else {}
        if not isinstance(args, dict):
            args = {}
    except json.JSONDecodeError:
        args = {}

    if nome_tool == "calcular_divergencia_area":
        area_mat = float(args.get("area_matricula_m2", extracao.matricula.area_m2))
        area_cmp = float(args.get("area_campo_m2", area_campo_m2))
        tol = float(args.get("tolerancia_pct", tolerancia_pct))
        args_exec = {
            "area_matricula_m2": area_mat,
            "area_campo_m2": area_cmp,
            "tolerancia_pct": tol,
        }
        resultado = calcular_divergencia_area(**args_exec)
    elif nome_tool == "avaliar_checklist_e_regras":
        div_arg = args.get("divergencia")
        if not isinstance(div_arg, dict) or not div_arg:
            div_arg = calcular_divergencia_area(
                extracao.matricula.area_m2, area_campo_m2, tolerancia_pct
            )
        args_exec = {"imovel_id": extracao.imovel_id, "divergencia": div_arg}
        resultado = avaliar_checklist_e_regras(extracao, div_arg)
    elif nome_tool == "validar_precedencia_eap":
        acoes_arg = args.get("acoes", [])
        if not isinstance(acoes_arg, list):
            acoes_arg = []
        args_exec = {"total_acoes": len(acoes_arg), "acoes": acoes_arg}
        resultado = validar_precedencia_eap(acoes_arg, flags_regras=flags_regras_ref)
    else:
        args_exec = args
        resultado = {"erro": f"Tool desconhecida: {nome_tool}"}

    duracao_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    registro = RegistroToolCall(
        etapa=etapa,
        tool_name=nome_tool,
        argumentos=args_exec,
        resultado=resultado,
        origem="PYTHON_TOOL_CALL",
        duracao_ms=duracao_ms,
    )
    return resultado, registro


def _chamar_structured_output(
    client: Any,
    modelo: str,
    messages: list[dict[str, Any]],
) -> AuditoriaLLMDTO:
    """Solicita JSON estruturado validado em AuditoriaLLMDTO com fallback para json_object."""
    schema = AuditoriaLLMDTO.model_json_schema()
    try:
        resp = client.chat.completions.create(
            model=modelo,
            messages=messages,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "auditoria_plano_output",
                    "strict": False,
                    "schema": schema,
                },
            },
            temperature=0,
        )
        raw = _extrair_json_bruto(resp.choices[0].message.content or "")
        return AuditoriaLLMDTO.model_validate_json(raw)
    except Exception:
        # Fallback único para modelos OpenRouter/customizados que não suportam json_schema
        schema_msg = {
            "role": "user",
            "content": (
                "Retorne APENAS um objeto JSON válido aderente ao schema abaixo, sem texto adicional:\n"
                + json.dumps(schema, ensure_ascii=False)
            ),
        }
        resp = client.chat.completions.create(
            model=modelo,
            messages=[*messages, schema_msg],
            response_format={"type": "json_object"},
            temperature=0,
        )
        raw = _extrair_json_bruto(resp.choices[0].message.content or "")
        return AuditoriaLLMDTO.model_validate_json(raw)


def _aplicar_guardrail_pos_validacao(
    dto: AuditoriaLLMDTO,
    extracao: ExtracaoOutput,
    div_det: dict[str, Any],
    regras_det: dict[str, Any],
) -> tuple[AuditoriaPlanoOutput, dict[str, Any], list[str], RegistroToolCall]:
    """
    Aplica guardrail determinístico obrigatório sobre a saída do LLM:
    - Garante exatidão matemática das áreas e percentuais;
    - Impede rebaixamento de gravidade/parecer frente às regras contratuais;
    - Garante cobertura de todas as inconsistências e itens obrigatórios determinísticos;
    - Garante precedência WBS válida e cronograma CPM.
    """
    t0 = time.perf_counter()
    avisos: list[str] = []

    # 1. Campos matemáticos determinísticos
    checks_numericos = [
        ("area_matricula_m2", float(div_det["area_matricula_m2"]), dto.area_matricula_m2),
        (
            "area_poligonal_campo_m2",
            float(div_det["area_poligonal_campo_m2"]),
            dto.area_poligonal_campo_m2,
        ),
        ("divergencia_area_m2", float(div_det["divergencia_area_m2"]), dto.divergencia_area_m2),
        ("divergencia_area_pct", float(div_det["divergencia_area_pct"]), dto.divergencia_area_pct),
        ("tolerancia_area_pct", float(div_det["tolerancia_area_pct"]), dto.tolerancia_area_pct),
    ]
    for campo, esperado, obtido in checks_numericos:
        if abs(float(obtido) - esperado) > 1e-4:
            avisos.append(
                f"Guardrail corrigiu '{campo}' de {obtido} para valor determinístico {esperado}."
            )

    if bool(dto.exige_retificacao_area) != bool(div_det["exige_retificacao_area"]):
        avisos.append(
            f"Guardrail corrigiu 'exige_retificacao_area' de {dto.exige_retificacao_area} "
            f"para {div_det['exige_retificacao_area']}."
        )

    # 2. Integridade das inconsistências determinísticas
    inconsistencias = list(dto.inconsistencias)
    chaves_llm = {(i.eixo, i.gravidade) for i in inconsistencias}
    det_incons = [Inconsistencia.model_validate(i) for i in regras_det["inconsistencias"]]
    adicionadas = 0
    for inc_det in det_incons:
        if (inc_det.eixo, inc_det.gravidade) not in chaves_llm:
            inconsistencias.append(inc_det)
            adicionadas += 1
    if adicionadas:
        avisos.append(
            f"Guardrail reinseriu {adicionadas} inconsistência(s) determinística(s) omitida(s) pelo LLM."
        )

    inconsistencias = [
        inc.model_copy(update={"id": f"INC-{idx:02d}"})
        for idx, inc in enumerate(inconsistencias, start=1)
    ]

    # 3. Integridade do checklist obrigatório
    checklist = list(dto.checklist_faltante)
    eixos_chk_llm = {c.eixo for c in checklist}
    det_checklist = [
        ItemChecklistFaltante.model_validate(c) for c in regras_det["checklist_faltante"]
    ]
    chk_adicionados = 0
    for chk_det in det_checklist:
        if chk_det.obrigatorio_para_protocolo and chk_det.eixo not in eixos_chk_llm:
            checklist.append(chk_det)
            eixos_chk_llm.add(chk_det.eixo)
            chk_adicionados += 1
    if chk_adicionados:
        avisos.append(
            f"Guardrail reinseriu {chk_adicionados} item(ns) obrigatório(s) no checklist faltante."
        )

    # 4. Piso de severidade do parecer e risco
    status_det = regras_det["status_parecer"]
    risco_det = regras_det["nivel_risco"]
    status_final = dto.status_parecer
    risco_final = dto.nivel_risco

    # Consistência com eventuais inconsistências extras do LLM
    if any(i.gravidade == "ALTA" for i in inconsistencias):
        piso_status = "BLOQUEADO"
        piso_risco = "ALTO"
    elif any(i.gravidade in ("MEDIA", "BAIXA") for i in inconsistencias):
        piso_status = "PENDENTE"
        piso_risco = "MEDIO"
    else:
        piso_status = status_det
        piso_risco = risco_det

    if _RANK_PARECER[piso_status] < _RANK_PARECER[status_det]:
        piso_status = status_det
    if _RANK_RISCO[piso_risco] < _RANK_RISCO[risco_det]:
        piso_risco = risco_det

    if _RANK_PARECER[status_final] < _RANK_PARECER[piso_status]:
        avisos.append(
            f"Guardrail elevou 'status_parecer' de '{status_final}' para '{piso_status}'."
        )
        status_final = piso_status

    if _RANK_RISCO[risco_final] < _RANK_RISCO[piso_risco]:
        avisos.append(
            f"Guardrail elevou 'nivel_risco' de '{risco_final}' para '{piso_risco}'."
        )
        risco_final = piso_risco

    # 5. Precedência e reparo determinístico da EAP
    flags = regras_det["flags_regras"]
    baseline_eap = [
        AcaoEAP.model_validate(a) for a in regras_det["eap_acoes_sugeridas"]
    ]
    eap_final, avisos_eap = reparar_precedencia_eap(
        dto.eap_acoes, flags_regras=flags, baseline_acoes=baseline_eap
    )
    avisos.extend(avisos_eap)
    val_eap = validar_precedencia_eap(eap_final, flags_regras=flags)

    auditoria = AuditoriaPlanoOutput(
        schema_version="1.0",
        gerado_em=datetime.now(),
        modo_execucao="LLM_REAL",
        imovel_id=extracao.imovel_id,
        status_parecer=status_final,
        nivel_risco=risco_final,
        area_matricula_m2=float(div_det["area_matricula_m2"]),
        area_poligonal_campo_m2=float(div_det["area_poligonal_campo_m2"]),
        divergencia_area_m2=float(div_det["divergencia_area_m2"]),
        divergencia_area_pct=float(div_det["divergencia_area_pct"]),
        tolerancia_area_pct=float(div_det["tolerancia_area_pct"]),
        exige_retificacao_area=bool(div_det["exige_retificacao_area"]),
        resumo_executivo_auditoria=dto.resumo_executivo_auditoria.strip(),
        inconsistencias=inconsistencias,
        checklist_faltante=checklist,
        eap_acoes=eap_final,
    )

    duracao_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    registro = RegistroToolCall(
        etapa=99,
        tool_name="guardrail_deterministico_pos_auditoria",
        argumentos={"imovel_id": extracao.imovel_id, "status_llm": dto.status_parecer},
        resultado={
            "status_final": auditoria.status_parecer,
            "nivel_risco_final": auditoria.nivel_risco,
            "divergencia_area_pct": auditoria.divergencia_area_pct,
            "eap_valida": val_eap["valido"],
            "ajustes_aplicados": len(avisos),
        },
        origem="GUARDRAIL_POS_VALIDACAO",
        duracao_ms=duracao_ms,
    )
    return auditoria, val_eap, avisos, registro


def _executar_offline(
    extracao: ExtracaoOutput,
    area_poligonal_campo_m2: float,
    tolerancia_area_pct: float,
) -> ResultadoAuditoria:
    """Executa o pipeline completo determinístico em modo MOCK_OFFLINE."""
    rastro: list[RegistroToolCall] = []

    t0 = time.perf_counter()
    div_args = {
        "area_matricula_m2": extracao.matricula.area_m2,
        "area_campo_m2": float(area_poligonal_campo_m2),
        "tolerancia_pct": float(tolerancia_area_pct),
    }
    div = calcular_divergencia_area(**div_args)
    rastro.append(
        RegistroToolCall(
            etapa=1,
            tool_name="calcular_divergencia_area",
            argumentos=div_args,
            resultado=div,
            origem="PYTHON_DETERMINISTICO",
            duracao_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
    )

    t1 = time.perf_counter()
    regras = avaliar_checklist_e_regras(extracao, div)
    rastro.append(
        RegistroToolCall(
            etapa=2,
            tool_name="avaliar_checklist_e_regras",
            argumentos={"imovel_id": extracao.imovel_id, "divergencia": div},
            resultado=regras,
            origem="PYTHON_DETERMINISTICO",
            duracao_ms=round((time.perf_counter() - t1) * 1000.0, 2),
        )
    )

    eap_acoes = [AcaoEAP.model_validate(a) for a in regras["eap_acoes_sugeridas"]]
    t2 = time.perf_counter()
    val_eap = validar_precedencia_eap(eap_acoes, flags_regras=regras["flags_regras"])
    rastro.append(
        RegistroToolCall(
            etapa=3,
            tool_name="validar_precedencia_eap",
            argumentos={"total_acoes": len(eap_acoes)},
            resultado=val_eap,
            origem="PYTHON_DETERMINISTICO",
            duracao_ms=round((time.perf_counter() - t2) * 1000.0, 2),
        )
    )

    resumo = _construir_resumo_executivo(extracao, div, regras)
    auditoria = AuditoriaPlanoOutput(
        schema_version="1.0",
        gerado_em=datetime.now(),
        modo_execucao="MOCK_OFFLINE",
        imovel_id=extracao.imovel_id,
        status_parecer=regras["status_parecer"],
        nivel_risco=regras["nivel_risco"],
        area_matricula_m2=float(div["area_matricula_m2"]),
        area_poligonal_campo_m2=float(div["area_poligonal_campo_m2"]),
        divergencia_area_m2=float(div["divergencia_area_m2"]),
        divergencia_area_pct=float(div["divergencia_area_pct"]),
        tolerancia_area_pct=float(div["tolerancia_area_pct"]),
        exige_retificacao_area=bool(div["exige_retificacao_area"]),
        resumo_executivo_auditoria=resumo,
        inconsistencias=[
            Inconsistencia.model_validate(i) for i in regras["inconsistencias"]
        ],
        checklist_faltante=[
            ItemChecklistFaltante.model_validate(c) for c in regras["checklist_faltante"]
        ],
        eap_acoes=eap_acoes,
    )

    return ResultadoAuditoria(
        auditoria=auditoria,
        validacao_eap=val_eap,
        rastro_tools=rastro,
        avisos_guardrail=[],
        provedor_usado="PYTHON_OFFLINE",
        modelo_usado="deterministico-v1",
    )


def _executar_llm_real(
    extracao: ExtracaoOutput,
    area_poligonal_campo_m2: float,
    tolerancia_area_pct: float,
    provedor: str = "auto",
    modelo_override: Optional[str] = None,
    client_override: Any = None,
) -> ResultadoAuditoria:
    """Executa auditoria híbrida com Tool Calling real + auto-correção EAP + guardrail."""
    cfg = resolver_configuracao_llm(provedor=provedor, modelo_override=modelo_override)
    client = client_override or OpenAI(
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        default_headers=cfg.extra_headers or None,
    )

    div_det = calcular_divergencia_area(
        extracao.matricula.area_m2, area_poligonal_campo_m2, tolerancia_area_pct
    )
    regras_det = avaliar_checklist_e_regras(extracao, div_det)
    flags_det = regras_det["flags_regras"]

    system_prompt = (
        "Você é um Agente Auditor Sênior de Regularização Fundiária.\n"
        "REGRAS OBRIGATÓRIAS:\n"
        "1. NUNCA faça cálculos matemáticos mentalmente. Sempre invoque `calcular_divergencia_area`.\n"
        "2. Sempre invoque `avaliar_checklist_e_regras` com o retorno de `calcular_divergencia_area`.\n"
        "3. Estruture a Mini-EAP respeitando precedência legal/técnica (baixa de ônus, CND/IPTU e "
        "retificação de área como pré-requisitos do protocolo/registro definitivo) e valide-a chamando "
        "`validar_precedencia_eap`.\n"
        "4. Responda ao final estritamente em JSON aderente ao contrato `AuditoriaLLMDTO`."
    )
    user_prompt = (
        f"Execute a auditoria cruzada e gere a Mini-EAP para o ativo:\n"
        f"- Imóvel ID: {extracao.imovel_id} ({extracao.nome_ativo}, {extracao.municipio_uf})\n"
        f"- Área da Matrícula ({extracao.matricula.numero}): {extracao.matricula.area_m2} m²\n"
        f"- Área da Poligonal de Campo informada: {float(area_poligonal_campo_m2)} m²\n"
        f"- Tolerância legal configurada: {float(tolerancia_area_pct)}%\n\n"
        f"JSON de Extração da Etapa 1:\n{extracao.model_dump_json(indent=2)}"
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    tools = _definicoes_tools_openai()
    rastro: list[RegistroToolCall] = []
    dto: Optional[AuditoriaLLMDTO] = None

    try:
        for etapa in range(1, 7):
            response = client.chat.completions.create(
                model=cfg.modelo,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                temperature=0,
            )
            msg = response.choices[0].message
            tool_calls = getattr(msg, "tool_calls", None) or []

            if tool_calls:
                messages.append(
                    {
                        "role": "assistant",
                        "content": getattr(msg, "content", None) or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                },
                            }
                            for tc in tool_calls
                        ],
                    }
                )
                for tc in tool_calls:
                    res_tool, registro = _executar_tool_chamada(
                        nome_tool=tc.function.name,
                        args_json=tc.function.arguments,
                        extracao=extracao,
                        area_campo_m2=float(area_poligonal_campo_m2),
                        tolerancia_pct=float(tolerancia_area_pct),
                        flags_regras_ref=flags_det,
                        etapa=etapa,
                    )
                    rastro.append(registro)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps(res_tool, ensure_ascii=False),
                        }
                    )
                continue

            conteudo = getattr(msg, "content", None) or ""
            if conteudo.strip():
                try:
                    dto = AuditoriaLLMDTO.model_validate_json(_extrair_json_bruto(conteudo))
                    messages.append({"role": "assistant", "content": conteudo})
                    break
                except Exception:  # noqa: BLE001
                    messages.append({"role": "assistant", "content": conteudo})
                    dto = _chamar_structured_output(client, cfg.modelo, messages)
                    break

            dto = _chamar_structured_output(client, cfg.modelo, messages)
            break

        if dto is None:
            dto = _chamar_structured_output(client, cfg.modelo, messages)

        # Auto-correção (1 tentativa) caso a EAP proposta tenha erros de precedência
        val_inicial = validar_precedencia_eap(dto.eap_acoes, flags_regras=flags_det)
        if not val_inicial["valido"]:
            erros_txt = "\n".join(f"- {e}" for e in val_inicial["erros"])
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "A Mini-EAP retornada foi reprovada pelo validador determinístico "
                        "`validar_precedencia_eap` pelos seguintes erros:\n"
                        f"{erros_txt}\n\n"
                        "Corrija `eap_acoes` respeitando dependências, ordem sequencial e pré-requisitos, "
                        "e retorne o objeto JSON completo atualizado."
                    ),
                }
            )
            dto = _chamar_structured_output(client, cfg.modelo, messages)
    except ErroConfiguracaoLLM:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ErroExecucaoLLM(
            f"Falha ao executar auditoria em LLM_REAL ({cfg.provedor} / {cfg.modelo}): {exc}"
        ) from exc

    auditoria, val_eap, avisos_guardrail, reg_guardrail = _aplicar_guardrail_pos_validacao(
        dto=dto,
        extracao=extracao,
        div_det=div_det,
        regras_det=regras_det,
    )
    rastro.append(reg_guardrail)

    return ResultadoAuditoria(
        auditoria=auditoria,
        validacao_eap=val_eap,
        rastro_tools=rastro,
        avisos_guardrail=avisos_guardrail,
        provedor_usado=cfg.provedor,
        modelo_usado=cfg.modelo,
    )


def executar_auditoria(
    extracao: ExtracaoOutput,
    area_poligonal_campo_m2: float = 13280.0,
    tolerancia_area_pct: float = 5.0,
    modo: Literal["MOCK_OFFLINE", "LLM_REAL"] = "MOCK_OFFLINE",
    provedor: str = "auto",
    modelo_override: Optional[str] = None,
    client_override: Any = None,
) -> ResultadoAuditoria:
    """
    Ponto de entrada unificado do Agente Auditor (Etapa 2).

    Retorna ResultadoAuditoria contendo instância válida de schemas.AuditoriaPlanoOutput,
    metadados CPM da EAP e o rastro completo das tools determinísticas.
    """
    if modo == "MOCK_OFFLINE":
        return _executar_offline(
            extracao=extracao,
            area_poligonal_campo_m2=area_poligonal_campo_m2,
            tolerancia_area_pct=tolerancia_area_pct,
        )
    if modo == "LLM_REAL":
        return _executar_llm_real(
            extracao=extracao,
            area_poligonal_campo_m2=area_poligonal_campo_m2,
            tolerancia_area_pct=tolerancia_area_pct,
            provedor=provedor,
            modelo_override=modelo_override,
            client_override=client_override,
        )
    raise ValueError(f"Modo de execução inválido: '{modo}'. Use 'MOCK_OFFLINE' ou 'LLM_REAL'.")
