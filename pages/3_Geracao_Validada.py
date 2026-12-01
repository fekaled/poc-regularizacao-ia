"""
Etapa 3 — Geração Controlada de Documentos Técnicos (Multi-Agente: Redator + Auditor de Grounding)
com Governança Human-in-the-Loop e Exportação Word (.docx).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Literal, Optional

import pandas as pd
import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from schemas import (
    FILE_03_DOCX,
    FILE_03_MINUTA,
    MinutaAuditadaOutput,
    carregar_auditoria,
    carregar_extracao,
    carregar_minuta,
)
from src_demo3.grounding import destacar_trechos_sem_lastro_html
from src_demo3.llm_client import (
    MODELOS_OPENROUTER_CURADOS,
    ErroConfiguracaoLLM,
    ErroExecucaoLLM,
    detectar_provedores_disponiveis,
)
from src_demo3.pipeline_geracao import (
    ResultadoGeracao,
    atualizar_revisao_humana,
    executar_pipeline_geracao,
)

st.set_page_config(
    page_title="3. Geração Validada",
    page_icon="📝",
    layout="wide",
)

_OPCOES_HITL: tuple[Literal["PENDENTE", "APROVADO", "AJUSTE_SOLICITADO"], ...] = (
    "PENDENTE",
    "APROVADO",
    "AJUSTE_SOLICITADO",
)
_LABELS_HITL: dict[str, str] = {
    "PENDENTE": "⏳ PENDENTE",
    "APROVADO": "✅ APROVADO",
    "AJUSTE_SOLICITADO": "✏️ AJUSTE_SOLICITADO",
}
_PROVEDORES_UI: dict[str, str] = {
    "auto": "Auto (OpenRouter primeiro)",
    "openrouter": "OpenRouter",
    "openai": "OpenAI (Direto)",
    "gemini": "Google Gemini (Direto)",
    "custom": "Gateway Customizado (LLM_BASE_URL)",
}


def _sincronizar_widgets_hitl(minuta: MinutaAuditadaOutput) -> None:
    """Atualiza os valores dos widgets HITL no session_state após nova geração."""
    for ponto in minuta.pontos_revisao_humana:
        st.session_state[f"demo3_hitl_{ponto.perfil_revisor}"] = ponto.status


def _renderizar_preview_markdown_com_destaques(
    conteudo_markdown: str,
    minuta: MinutaAuditadaOutput,
) -> None:
    """Renderiza a minuta formatada, destacando em vermelho os trechos sem lastro quando houver."""
    itens_falhos = minuta.relatorio_grounding.itens_sem_lastro
    if not itens_falhos:
        st.markdown(conteudo_markdown)
        return

    destacado = destacar_trechos_sem_lastro_html(conteudo_markdown, itens_falhos)
    # Restaura apenas o marcador de citação Markdown no início da linha preservando escape XSS
    destacado = re.sub(r"(?m)^&gt;\s*", "> ", destacado)
    st.markdown(destacado, unsafe_allow_html=True)


def _executar_e_armazenar(
    modo: Literal["MOCK_OFFLINE", "LLM_REAL"],
    simular_alucinacao: bool,
    provedor: str,
    modelo_redator: Optional[str],
    modelo_auditor: Optional[str],
) -> None:
    resultado: ResultadoGeracao = executar_pipeline_geracao(
        modo=modo,
        simular_alucinacao=simular_alucinacao,
        provedor=provedor,
        modelo_redator=modelo_redator,
        modelo_auditor=modelo_auditor,
    )
    st.session_state["demo3_minuta"] = resultado.minuta
    st.session_state["demo3_meta"] = {
        "origem_01": resultado.origem_01,
        "origem_02": resultado.origem_02,
        "provedor_usado": resultado.provedor_usado,
        "modelo_redator": resultado.modelo_redator,
        "modelo_auditor": resultado.modelo_auditor,
        "alucinacoes_injetadas": resultado.alucinacoes_injetadas,
    }
    st.session_state["demo3_erro_llm"] = None
    _sincronizar_widgets_hitl(resultado.minuta)


def _resetar_etapa_3() -> None:
    if FILE_03_MINUTA.exists():
        FILE_03_MINUTA.unlink()
    if FILE_03_DOCX.exists():
        FILE_03_DOCX.unlink()
    for chave in list(st.session_state.keys()):
        if chave.startswith("demo3_"):
            del st.session_state[chave]


# -----------------------------------------------------------------------------
# Carregamento das entradas compartilhadas (Etapas 1 e 2)
# -----------------------------------------------------------------------------
st.title("📝 Etapa 3 — Geração Controlada + Auditor de Grounding")
st.caption(
    "Arquitetura Multi-Agente (Agente 1: Redator Técnico + Agente 2: Auditor de Grounding) "
    "com bloqueio automático contra alucinações, revisão Human-in-the-Loop e exportação .docx."
)

try:
    extracao, origem_01 = carregar_extracao(usar_mock_se_ausente=True)
    auditoria, origem_02 = carregar_auditoria(usar_mock_se_ausente=True)
except FileNotFoundError as exc:
    st.error(f"Não foi possível carregar os dados das Etapas 1 e 2: {exc}")
    st.stop()

if "demo3_minuta" not in st.session_state:
    minuta_disco = carregar_minuta()
    if minuta_disco is not None:
        st.session_state["demo3_minuta"] = minuta_disco
        _sincronizar_widgets_hitl(minuta_disco)

# -----------------------------------------------------------------------------
# Barra Lateral — Modo de Execução, Cross-Model Auditing e Origem dos Dados
# -----------------------------------------------------------------------------
provedores_disp = detectar_provedores_disponiveis()

with st.sidebar:
    st.header("⚙️ Configuração Multi-Agente")
    modo_selecionado: Literal["MOCK_OFFLINE", "LLM_REAL"] = st.radio(
        "Modo de Execução",
        options=("MOCK_OFFLINE", "LLM_REAL"),
        index=0,
        key="demo3_modo",
        help="MOCK_OFFLINE executa deterministicamente sem chamadas externas. LLM_REAL usa OpenRouter/OpenAI/Gemini.",
    )

    badges_prov = " | ".join(
        f"{'🟢' if ativo else '⚪'} {nome.upper()}"
        for nome, ativo in provedores_disp.items()
    )
    st.caption(f"Chaves detectadas (.env): {badges_prov}")

    provedor_escolhido = "auto"
    modelo_redator_escolhido: Optional[str] = None
    modelo_auditor_escolhido: Optional[str] = None

    if modo_selecionado == "LLM_REAL":
        provedor_escolhido = st.selectbox(
            "Provedor LLM",
            options=list(_PROVEDORES_UI.keys()),
            format_func=lambda k: _PROVEDORES_UI[k],
            key="demo3_provedor",
        )
        opcoes_modelo = MODELOS_OPENROUTER_CURADOS + ["Custom..."]
        sel_redator = st.selectbox(
            "Modelo — Agente 1 (Redator)",
            options=opcoes_modelo,
            index=0,
            key="demo3_sel_modelo_redator",
        )
        if sel_redator == "Custom...":
            modelo_redator_escolhido = st.text_input(
                "ID do modelo customizado (Redator)",
                value="google/gemini-2.5-flash",
                key="demo3_custom_redator",
            ).strip()
        else:
            modelo_redator_escolhido = sel_redator

        cross_model = st.checkbox(
            "🔀 Cross-Model Auditing (Agente 2 independente)",
            value=False,
            key="demo3_cross_model",
            help="Permite usar um modelo diferente para auditar o texto gerado pelo Agente 1.",
        )
        if cross_model:
            sel_auditor = st.selectbox(
                "Modelo — Agente 2 (Auditor)",
                options=opcoes_modelo,
                index=min(3, len(opcoes_modelo) - 1),
                key="demo3_sel_modelo_auditor",
            )
            if sel_auditor == "Custom...":
                modelo_auditor_escolhido = st.text_input(
                    "ID do modelo customizado (Auditor)",
                    value="anthropic/claude-sonnet-4",
                    key="demo3_custom_auditor",
                ).strip()
            else:
                modelo_auditor_escolhido = sel_auditor
        else:
            modelo_auditor_escolhido = modelo_redator_escolhido

    st.divider()
    st.subheader("📥 Entradas Carregadas")
    tipo_01 = "Mock paralelo" if origem_01.startswith("mock_") else "Ao vivo (Etapa 1)"
    tipo_02 = "Mock paralelo" if origem_02.startswith("mock_") else "Ao vivo (Etapa 2)"
    st.markdown(
        f"- **Etapa 1:** `{origem_01}` *({tipo_01})*\n"
        f"- **Etapa 2:** `{origem_02}` *({tipo_02})*\n"
        f"- **Imóvel:** `{extracao.imovel_id}`\n"
        f"- **Parecer:** `{auditoria.status_parecer}` | Divergência: `+{auditoria.divergencia_area_pct:.2f}%`"
    )

    st.divider()
    st.subheader("🧹 Utilitário de Demonstração")
    if st.button("🗑️ Resetar Saídas da Etapa 3", use_container_width=True):
        _resetar_etapa_3()
        st.rerun()

# -----------------------------------------------------------------------------
# Barra de Ação Principal + Toggle "Simular Alucinação"
# -----------------------------------------------------------------------------
col_toggle, col_cta = st.columns([1.4, 1.0], vertical_alignment="center")
with col_toggle:
    simular_alucinacao = st.toggle(
        "🧪 Simular Alucinação (Teste de Bloqueio do Auditor)",
        value=False,
        key="demo3_simular_alucinacao",
        help=(
            "Injeta propositalmente 2 afirmações falsas antes do Agente 2: "
            "(1) ausência de ônus reais na matrícula e (2) área inventada de 14.900,00 m²."
        ),
    )
    if simular_alucinacao:
        st.caption(
            "⚠️ **Teste de robustez ativo:** serão injetadas 2 afirmações falsas nas Seções 2 e 3 "
            "para testar a detecção e o bloqueio pelo Agente 2."
        )

with col_cta:
    if st.button("⚡ Gerar e Auditar Minuta", type="primary", use_container_width=True):
        try:
            with st.spinner("Executando Agente 1 (Redator) e Agente 2 (Auditor de Grounding)..."):
                _executar_e_armazenar(
                    modo=modo_selecionado,
                    simular_alucinacao=simular_alucinacao,
                    provedor=provedor_escolhido,
                    modelo_redator=modelo_redator_escolhido,
                    modelo_auditor=modelo_auditor_escolhido,
                )
        except (ErroConfiguracaoLLM, ErroExecucaoLLM) as exc:
            st.session_state["demo3_erro_llm"] = str(exc)

erro_llm_ativo: Optional[str] = st.session_state.get("demo3_erro_llm")
if erro_llm_ativo:
    st.error(f"**Erro no modo `LLM_REAL`:** {erro_llm_ativo}")
    if st.button("🔁 Executar agora em modo MOCK_OFFLINE"):
        with st.spinner("Reexecutando pipeline em modo MOCK_OFFLINE..."):
            _executar_e_armazenar(
                modo="MOCK_OFFLINE",
                simular_alucinacao=simular_alucinacao,
                provedor="auto",
                modelo_redator=None,
                modelo_auditor=None,
            )
        st.rerun()

# -----------------------------------------------------------------------------
# Exibição da Minuta Auditada, Selo de Grounding e Painel 2 Colunas
# -----------------------------------------------------------------------------
minuta: Optional[MinutaAuditadaOutput] = st.session_state.get("demo3_minuta")
if minuta is None:
    st.info(
        "Nenhuma minuta gerada ainda em `data/03_minuta_auditada.json`. "
        "Clique em **⚡ Gerar e Auditar Minuta** acima (com ou sem o toggle de alucinação) para iniciar."
    )
    st.stop()

rel = minuta.relatorio_grounding
meta = st.session_state.get("demo3_meta") or {}

# Selo Executivo de Auditoria de Grounding
if rel.aprovado_auditoria_automatica:
    st.markdown(
        f"""
        <div style="background:#def7ec;border:2px solid #0e9f6e;border-radius:10px;padding:16px 20px;margin:10px 0 16px 0;color:#03543f;">
            <div style="font-size:1.25rem;font-weight:800;">
                🟢 SELO DE GROUNDING: APROVADO — {rel.taxa_lastro_pct:.1f}% LASTREADO
            </div>
            <div style="margin-top:4px;font-size:0.95rem;">
                Todas as <strong>{rel.afirmacoes_lastreadas}/{rel.total_afirmacoes}</strong> afirmações verificadas
                possuem lastro comprovado nos JSONs 01 e 02. Exportação oficial em Word (<code>.docx</code>) liberada.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
else:
    itens_html = "".join(
        f"<li><strong>{item.afirmacao}</strong> — {item.motivo_falha or 'Sem lastro comprovado.'}</li>"
        for item in rel.itens_sem_lastro
    )
    st.markdown(
        f"""
        <div style="background:#fde8e8;border:2px solid #e02424;border-radius:10px;padding:16px 20px;margin:10px 0 16px 0;color:#771d1d;">
            <div style="font-size:1.25rem;font-weight:800;">
                🔴 BLOQUEADO POR ALUCINAÇÃO DETECTADA ({rel.taxa_lastro_pct:.1f}% lastreado)
            </div>
            <div style="margin-top:4px;font-size:0.95rem;">
                O Agente 2 identificou <strong>{len(rel.itens_sem_lastro)}</strong> trecho(s) sem lastro nos JSONs 01/02
                e bloqueou a geração oficial do arquivo <code>.docx</code>:
            </div>
            <ul style="margin:8px 0 0 18px;font-size:0.92rem;">{itens_html}</ul>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Faixa de KPIs
aprovacoes_hitl = sum(1 for p in minuta.pontos_revisao_humana if p.status == "APROVADO")
total_hitl = len(minuta.pontos_revisao_humana)

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Afirmações Auditadas", rel.total_afirmacoes)
k2.metric("Taxa de Lastro", f"{rel.taxa_lastro_pct:.1f}%")
k3.metric("Itens Sem Lastro", len(rel.itens_sem_lastro))
k4.metric("Aprovações HITL", f"{aprovacoes_hitl}/{total_hitl}")
k5.metric("Modo de Execução", minuta.modo_execucao)

if meta.get("modelo_redator"):
    st.caption(
        f"Provedor: `{meta.get('provedor_usado')}` | Redator: `{meta.get('modelo_redator')}` | "
        f"Auditor: `{meta.get('modelo_auditor')}`"
    )

st.divider()

# Workspace Executivo em 2 Colunas
col_esq, col_dir = st.columns([1.15, 1.0], gap="large")

with col_esq:
    st.subheader("📄 Prévia da Minuta Técnica")
    modo_visualizacao = st.radio(
        "Visualização",
        options=("Prévia Formatada (com destaque de alucinações)", "Markdown Bruto"),
        horizontal=True,
        label_visibility="collapsed",
        key="demo3_view_mode",
    )
    if not rel.aprovado_auditoria_automatica:
        st.warning(
            "Os trechos destacados em **vermelho** abaixo representam afirmações sem lastro "
            "detectadas pelo Auditor de Grounding."
        )

    with st.container(border=True):
        if modo_visualizacao.startswith("Prévia"):
            _renderizar_preview_markdown_com_destaques(minuta.conteudo_markdown, minuta)
        else:
            st.code(minuta.conteudo_markdown, language="markdown")

with col_dir:
    st.subheader("🛡️ Auditoria de Grounding (Agente 2)")
    dados_auditoria = [
        {
            "Status": "✅ Lastreado" if item.lastreado else "❌ Sem Lastro",
            "Afirmação": item.afirmacao,
            "Origem Comprovada": item.origem_comprovada or "—",
            "Motivo da Falha": item.motivo_falha or "—",
        }
        for item in rel.itens_verificados
    ]
    st.dataframe(
        pd.DataFrame(dados_auditoria),
        use_container_width=True,
        hide_index=True,
        height=260,
    )

    st.subheader("✍️ Revisão Human-in-the-Loop (OAB / CREA/CAU / PMP)")
    st.caption(
        f"Governança de aprovação formal: **{aprovacoes_hitl}/{total_hitl} aprovações humanas**. "
        "As decisões são salvas em `03_minuta_auditada.json` e sincronizadas no `.docx`."
    )

    novas_decisoes: dict[str, Literal["PENDENTE", "APROVADO", "AJUSTE_SOLICITADO"]] = {}
    houve_alteracao = False
    for ponto in minuta.pontos_revisao_humana:
        widget_key = f"demo3_hitl_{ponto.perfil_revisor}"
        if widget_key not in st.session_state:
            st.session_state[widget_key] = ponto.status

        with st.container(border=True):
            c_info, c_sel = st.columns([1.4, 1.0], vertical_alignment="center")
            with c_info:
                st.markdown(f"**{ponto.perfil_revisor}** — *{ponto.secao}*")
                st.caption(ponto.motivo_revisao)
            with c_sel:
                escolhido = st.selectbox(
                    f"Status {ponto.perfil_revisor}",
                    options=_OPCOES_HITL,
                    format_func=lambda s: _LABELS_HITL[s],
                    key=widget_key,
                    label_visibility="collapsed",
                )
                novas_decisoes[ponto.perfil_revisor] = escolhido
                if escolhido != ponto.status:
                    houve_alteracao = True

    if houve_alteracao:
        minuta_atualizada = atualizar_revisao_humana(
            minuta=minuta,
            atualizacoes_status=novas_decisoes,
            extracao=extracao,
            auditoria=auditoria,
        )
        st.session_state["demo3_minuta"] = minuta_atualizada
        st.rerun()

    st.subheader("📦 Exportação & Governança")
    if rel.aprovado_auditoria_automatica and FILE_03_DOCX.exists():
        st.success(
            f"Documento oficial liberado em `{FILE_03_DOCX.name}` "
            f"({aprovacoes_hitl}/{total_hitl} aprovações humanas registradas)."
        )
        st.download_button(
            label="⬇️ Baixar Relatório Word (.docx)",
            data=FILE_03_DOCX.read_bytes(),
            file_name=FILE_03_DOCX.name,
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            type="primary",
            use_container_width=True,
        )
    else:
        st.error(
            "🔒 **Exportação `.docx` bloqueada pela governança:** "
            "o documento oficial só é gerado e liberado para download quando o Auditor de Grounding "
            "atestar 100% de lastro (0 alucinações)."
        )
        st.download_button(
            label="🔒 Download Word (.docx) Bloqueado",
            data=b"",
            file_name=FILE_03_DOCX.name,
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            disabled=True,
            use_container_width=True,
        )

    st.download_button(
        label="⬇️ Baixar JSON Auditado (03_minuta_auditada.json)",
        data=minuta.model_dump_json(indent=2).encode("utf-8"),
        file_name=FILE_03_MINUTA.name,
        mime="application/json",
        use_container_width=True,
    )

    with st.expander("🔍 Contrato JSON Validado (`data/03_minuta_auditada.json`)"):
        st.json(minuta.model_dump(mode="json"))
