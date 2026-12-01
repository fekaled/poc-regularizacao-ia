"""Pacote auxiliar da Frente 1 (demo_01_ingestao)."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "ConfiguracaoLLM": ("src_demo1.extrator", "ConfiguracaoLLM"),
    "DEFAULT_GEMINI_MODEL": ("src_demo1.extrator", "DEFAULT_GEMINI_MODEL"),
    "DEFAULT_OPENAI_MODEL": ("src_demo1.extrator", "DEFAULT_OPENAI_MODEL"),
    "DEFAULT_OPENROUTER_MODEL": ("src_demo1.extrator", "DEFAULT_OPENROUTER_MODEL"),
    "ErroConfiguracaoLLM": ("src_demo1.extrator", "ErroConfiguracaoLLM"),
    "ErroExecucaoLLM": ("src_demo1.extrator", "ErroExecucaoLLM"),
    "MODELOS_OPENROUTER_SUGERIDOS": ("src_demo1.extrator", "MODELOS_OPENROUTER_SUGERIDOS"),
    "ResultadoIngestao": ("src_demo1.extrator", "ResultadoIngestao"),
    "detectar_provedores_disponiveis": ("src_demo1.extrator", "detectar_provedores_disponiveis"),
    "executar_extracao": ("src_demo1.extrator", "executar_extracao"),
    "resolver_configuracao_llm": ("src_demo1.extrator", "resolver_configuracao_llm"),
    "PDF_OUTPUT_DIR": ("src_demo1.gerar_docs_sinteticos", "PDF_OUTPUT_DIR"),
    "gerar_pdfs_caso_imovel_pb_0042": (
        "src_demo1.gerar_docs_sinteticos",
        "gerar_pdfs_caso_imovel_pb_0042",
    ),
    "DocumentoPDFBruto": ("src_demo1.pdf_reader", "DocumentoPDFBruto"),
    "PaginaPDF": ("src_demo1.pdf_reader", "PaginaPDF"),
    "ler_pdf_arquivo": ("src_demo1.pdf_reader", "ler_pdf_arquivo"),
    "ler_pdf_bytes": ("src_demo1.pdf_reader", "ler_pdf_bytes"),
    "ler_pdfs_diretorio": ("src_demo1.pdf_reader", "ler_pdfs_diretorio"),
    "StatusCitacao": ("src_demo1.validacoes", "StatusCitacao"),
    "adicionar_dias_uteis": ("src_demo1.validacoes", "adicionar_dias_uteis"),
    "aplicar_validacoes_deterministicas": (
        "src_demo1.validacoes",
        "aplicar_validacoes_deterministicas",
    ),
    "contar_dias_uteis": ("src_demo1.validacoes", "contar_dias_uteis"),
    "validar_sla_guia": ("src_demo1.validacoes", "validar_sla_guia"),
    "validar_validade_documento": ("src_demo1.validacoes", "validar_validade_documento"),
    "verificar_citacao": ("src_demo1.validacoes", "verificar_citacao"),
}

__all__ = sorted(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    if name in _EXPORTS:
        mod_name, attr_name = _EXPORTS[name]
        module = import_module(mod_name)
        value = getattr(module, attr_name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
