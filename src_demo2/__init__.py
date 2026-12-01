"""Pacote da Frente 2 (Auditoria Cruzada, Motor Híbrido e Mini-EAP Sequenciada)."""

from src_demo2.agente_auditor import (
    MODELOS_OPENROUTER_CURADOS,
    ConfiguracaoLLM,
    ErroConfiguracaoLLM,
    ErroExecucaoLLM,
    RegistroToolCall,
    ResultadoAuditoria,
    detectar_provedores_disponiveis,
    executar_auditoria,
    resolver_configuracao_llm,
)
from src_demo2.tools_auditoria import (
    avaliar_checklist_e_regras,
    calcular_divergencia_area,
    formatar_brl,
    formatar_numero_br,
    reparar_precedencia_eap,
    validar_precedencia_eap,
)

__all__ = [
    "MODELOS_OPENROUTER_CURADOS",
    "ConfiguracaoLLM",
    "ErroConfiguracaoLLM",
    "ErroExecucaoLLM",
    "RegistroToolCall",
    "ResultadoAuditoria",
    "avaliar_checklist_e_regras",
    "calcular_divergencia_area",
    "detectar_provedores_disponiveis",
    "executar_auditoria",
    "formatar_brl",
    "formatar_numero_br",
    "reparar_precedencia_eap",
    "resolver_configuracao_llm",
    "validar_precedencia_eap",
]
