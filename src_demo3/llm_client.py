"""
Cliente LLM unificado (OpenRouter-first, compatível com OpenAI/Gemini/Custom Gateway)
para a Frente 3 (Redator Técnico + Auditor de Grounding).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Optional, TypeVar

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel

# Carrega .env uma única vez na importação para não sobrescrever patches de ambiente em testes.
load_dotenv(override=False)

T = TypeVar("T", bound=BaseModel)

MODELOS_OPENROUTER_CURADOS: list[str] = [
    "google/gemini-2.5-flash",
    "openai/gpt-4o-mini",
    "anthropic/claude-3.5-haiku",
    "anthropic/claude-sonnet-4",
]

_OPENROUTER_HEADERS: dict[str, str] = {
    "HTTP-Referer": "https://github.com/poc-regularizacao-ia",
    "X-Title": "PoC Regularizacao Fundiaria IA",
}


class ErroConfiguracaoLLM(RuntimeError):
    """Erro explícito quando as credenciais ou o provedor LLM estão ausentes/inválidos."""


class ErroExecucaoLLM(RuntimeError):
    """Erro explícito durante chamada de API, rede, cota ou validação de saída do LLM."""


@dataclass(frozen=True)
class ConfiguracaoLLM:
    provedor: str
    base_url: str
    api_key: str
    modelo: str
    extra_headers: dict[str, str]


def _env_limpo(nome: str) -> str:
    return (os.getenv(nome) or "").strip()


def detectar_provedores_disponiveis() -> dict[str, bool]:
    """Retorna a disponibilidade de cada provedor suportado com base nas variáveis de ambiente."""
    return {
        "openrouter": bool(_env_limpo("OPENROUTER_API_KEY")),
        "custom": bool(_env_limpo("LLM_API_KEY") and _env_limpo("LLM_BASE_URL")),
        "openai": bool(_env_limpo("OPENAI_API_KEY")),
        "gemini": bool(_env_limpo("GEMINI_API_KEY") or _env_limpo("GOOGLE_API_KEY")),
    }


def _construir_config_provedor(
    provedor: str,
    modelo_override: Optional[str] = None,
) -> Optional[ConfiguracaoLLM]:
    override = (modelo_override or "").strip()

    if provedor == "openrouter":
        api_key = _env_limpo("OPENROUTER_API_KEY")
        if not api_key:
            return None
        modelo = override or _env_limpo("OPENROUTER_MODEL") or "google/gemini-2.5-flash"
        return ConfiguracaoLLM(
            provedor="openrouter",
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            modelo=modelo,
            extra_headers=dict(_OPENROUTER_HEADERS),
        )

    if provedor == "custom":
        api_key = _env_limpo("LLM_API_KEY")
        base_url = _env_limpo("LLM_BASE_URL")
        if not (api_key and base_url):
            return None
        modelo = override or _env_limpo("LLM_MODEL") or "gpt-4o-mini"
        return ConfiguracaoLLM(
            provedor="custom",
            base_url=base_url,
            api_key=api_key,
            modelo=modelo,
            extra_headers={},
        )

    if provedor == "openai":
        api_key = _env_limpo("OPENAI_API_KEY")
        if not api_key:
            return None
        modelo = override or _env_limpo("OPENAI_MODEL") or "gpt-4o-mini"
        return ConfiguracaoLLM(
            provedor="openai",
            base_url="https://api.openai.com/v1",
            api_key=api_key,
            modelo=modelo,
            extra_headers={},
        )

    if provedor == "gemini":
        api_key = _env_limpo("GEMINI_API_KEY") or _env_limpo("GOOGLE_API_KEY")
        if not api_key:
            return None
        modelo = override or _env_limpo("GEMINI_MODEL") or "gemini-2.5-flash"
        return ConfiguracaoLLM(
            provedor="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            api_key=api_key,
            modelo=modelo,
            extra_headers={},
        )

    raise ErroConfiguracaoLLM(f"Provedor LLM desconhecido: '{provedor}'.")


def resolver_configuracao_llm(
    provedor: str = "auto",
    modelo_override: Optional[str] = None,
) -> ConfiguracaoLLM:
    """
    Resolve a configuração do provedor LLM seguindo a prioridade:
    OpenRouter -> Custom Gateway -> OpenAI -> Gemini.
    Nunca faz fallback silencioso para MOCK_OFFLINE.
    """
    provedor_norm = (provedor or "auto").strip().lower()
    ordem = ("openrouter", "custom", "openai", "gemini")

    if provedor_norm == "auto":
        for candidato in ordem:
            cfg = _construir_config_provedor(candidato, modelo_override=modelo_override)
            if cfg is not None:
                return cfg
        raise ErroConfiguracaoLLM(
            "Nenhuma chave de API configurada para o modo LLM_REAL. "
            "Defina OPENROUTER_API_KEY (recomendado), LLM_BASE_URL+LLM_API_KEY, "
            "OPENAI_API_KEY ou GEMINI_API_KEY no arquivo .env, ou execute em MOCK_OFFLINE."
        )

    cfg = _construir_config_provedor(provedor_norm, modelo_override=modelo_override)
    if cfg is None:
        requisitos = {
            "openrouter": "OPENROUTER_API_KEY",
            "custom": "LLM_BASE_URL e LLM_API_KEY",
            "openai": "OPENAI_API_KEY",
            "gemini": "GEMINI_API_KEY (ou GOOGLE_API_KEY)",
        }
        raise ErroConfiguracaoLLM(
            f"Provedor '{provedor_norm}' selecionado, mas {requisitos[provedor_norm]} "
            "não está configurado no ambiente/.env."
        )
    return cfg


def criar_cliente_openai(config: ConfiguracaoLLM) -> OpenAI:
    """Instancia o cliente OpenAI-compatible configurado para o provedor escolhido."""
    return OpenAI(
        api_key=config.api_key,
        base_url=config.base_url,
        default_headers=config.extra_headers or None,
    )


def limpar_blocos_markdown_json(texto: str) -> str:
    """Remove cercas de código markdown (```json ... ```) que alguns modelos emitem."""
    conteudo = (texto or "").strip()
    if not conteudo:
        return ""

    padrao_fence = re.compile(
        r"^```(?:json|JSON)?\s*\n?(.*?)\n?```$",
        flags=re.DOTALL,
    )
    correspondencia = padrao_fence.match(conteudo)
    if correspondencia:
        return correspondencia.group(1).strip()

    if "```" in conteudo:
        bloco = re.search(r"```(?:json|JSON)?\s*\n(.*?)\n```", conteudo, flags=re.DOTALL)
        if bloco:
            return bloco.group(1).strip()

    return conteudo


def _extrair_texto_resposta(resposta: Any) -> str:
    try:
        mensagem = resposta.choices[0].message
        conteudo = mensagem.content
    except (AttributeError, IndexError, TypeError) as exc:
        raise ErroExecucaoLLM(f"Resposta inesperada do provedor LLM: {exc}") from exc

    if isinstance(conteudo, list):
        partes = [
            str(item.get("text", "") if isinstance(item, dict) else getattr(item, "text", ""))
            for item in conteudo
        ]
        conteudo = "\n".join(p for p in partes if p)

    texto = (conteudo or "").strip()
    if not texto:
        raise ErroExecucaoLLM("O provedor LLM retornou uma resposta vazia.")
    return texto


def chamar_chat_texto(
    config: ConfiguracaoLLM,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.2,
    client_override: Optional[Any] = None,
) -> str:
    """Executa chamada chat completions retornando texto/Markdown não vazio."""
    cliente = client_override if client_override is not None else criar_cliente_openai(config)
    mensagens = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    try:
        resposta = cliente.chat.completions.create(
            model=config.modelo,
            messages=mensagens,
            temperature=temperature,
        )
        return _extrair_texto_resposta(resposta)
    except ErroExecucaoLLM:
        raise
    except Exception as exc:
        raise ErroExecucaoLLM(
            f"Falha na chamada de texto ({config.provedor} / {config.modelo}): {exc}"
        ) from exc


def chamar_chat_json_estruturado(
    config: ConfiguracaoLLM,
    system_prompt: str,
    user_prompt: str,
    schema_model: type[T],
    schema_name: str,
    temperature: float = 0.0,
    client_override: Optional[Any] = None,
) -> T:
    """
    Executa chamada chat completions com json_schema e fallback único para json_object
    caso o modelo upstream não suporte json_schema estrito.
    """
    cliente = client_override if client_override is not None else criar_cliente_openai(config)
    schema_dict = schema_model.model_json_schema()

    mensagens_schema = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    try:
        resposta = cliente.chat.completions.create(
            model=config.modelo,
            messages=mensagens_schema,
            temperature=temperature,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": False,
                    "schema": schema_dict,
                },
            },
        )
        texto_bruto = limpar_blocos_markdown_json(_extrair_texto_resposta(resposta))
        return schema_model.model_validate_json(texto_bruto)
    except Exception as primeiro_erro:
        # Retry único com response_format={"type": "json_object"} + schema explícito no prompt
        import json

        instrucoes_schema = (
            f"{user_prompt}\n\n"
            "Responda ESTRITAMENTE com um objeto JSON válido seguindo exatamente este schema:\n"
            f"{json.dumps(schema_dict, ensure_ascii=False)}"
        )
        mensagens_fallback = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": instrucoes_schema},
        ]
        try:
            resposta_fb = cliente.chat.completions.create(
                model=config.modelo,
                messages=mensagens_fallback,
                temperature=temperature,
                response_format={"type": "json_object"},
            )
            texto_fb = limpar_blocos_markdown_json(_extrair_texto_resposta(resposta_fb))
            return schema_model.model_validate_json(texto_fb)
        except Exception as segundo_erro:
            raise ErroExecucaoLLM(
                f"Falha na auditoria estruturada ({config.provedor} / {config.modelo}): "
                f"{segundo_erro} (erro inicial: {primeiro_erro})"
            ) from segundo_erro
