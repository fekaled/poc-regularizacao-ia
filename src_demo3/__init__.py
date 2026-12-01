"""
Pacote auxiliar da Frente 3 (demo_03_geracao): Geração Controlada, Auditoria de Grounding e Exportação Word.
"""

from src_demo3.exportador_docx import exportar_docx
from src_demo3.grounding import (
    auditar_grounding_deterministico,
    consolidar_relatorio_grounding,
    construir_registro_fatos,
    destacar_trechos_sem_lastro_html,
    formatar_numero_br,
    parse_numero_br,
)
from src_demo3.llm_client import (
    ConfiguracaoLLM,
    ErroConfiguracaoLLM,
    ErroExecucaoLLM,
    MODELOS_OPENROUTER_CURADOS,
    chamar_chat_json_estruturado,
    chamar_chat_texto,
    detectar_provedores_disponiveis,
    limpar_blocos_markdown_json,
    resolver_configuracao_llm,
)
from src_demo3.pipeline_geracao import (
    HALLUCINACAO_SECAO_2_TEXTO,
    HALLUCINACAO_SECAO_3_TEXTO,
    ResultadoGeracao,
    atualizar_revisao_humana,
    auditar_grounding_llm,
    executar_pipeline_geracao,
    gerar_minuta_markdown_llm,
    gerar_minuta_markdown_offline,
    gerar_pontos_revisao_humana,
    injetar_alucinacoes,
)

__all__ = [
    "ConfiguracaoLLM",
    "ErroConfiguracaoLLM",
    "ErroExecucaoLLM",
    "HALLUCINACAO_SECAO_2_TEXTO",
    "HALLUCINACAO_SECAO_3_TEXTO",
    "MODELOS_OPENROUTER_CURADOS",
    "ResultadoGeracao",
    "atualizar_revisao_humana",
    "auditar_grounding_deterministico",
    "auditar_grounding_llm",
    "chamar_chat_json_estruturado",
    "chamar_chat_texto",
    "consolidar_relatorio_grounding",
    "construir_registro_fatos",
    "destacar_trechos_sem_lastro_html",
    "detectar_provedores_disponiveis",
    "executar_pipeline_geracao",
    "exportar_docx",
    "formatar_numero_br",
    "gerar_minuta_markdown_llm",
    "gerar_minuta_markdown_offline",
    "gerar_pontos_revisao_humana",
    "injetar_alucinacoes",
    "limpar_blocos_markdown_json",
    "parse_numero_br",
    "resolver_configuracao_llm",
]
