"""
Etapa 2 — Auditoria Cruzada, Motor Híbrido de Regras (Python + LLM Tool Calling)
e Geração de Mini-EAP Sequenciada.
"""

from __future__ import annotations

import html
import sys
from pathlib import Path
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from schemas import (
    FILE_02_AUDITORIA,
    AuditoriaPlanoOutput,
    carregar_auditoria,
    carregar_extracao,
    salvar_json,
)
from src_demo2 import (
    MODELOS_OPENROUTER_CURADOS,
    ErroConfiguracaoLLM,
    ErroExecucaoLLM,
    ResultadoAuditoria,
    detectar_provedores_disponiveis,
    executar_auditoria,
    formatar_numero_br,
    validar_precedencia_eap,
)

st.set_page_config(page_title="2. Auditoria e EAP", page_icon="⚖️", layout="wide")

st.title("⚖️ Etapa 2 — Auditoria Cruzada, Motor Híbrido e Mini-EAP")
st.caption(
    "Motor híbrido combinando cálculos e regras determinísticas em Python com Tool Calling "
    "e geração de Mini-EAP sequenciada por perfil (OAB, CREA/CAU, CAMPO, PMO)."
)


def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "demo2_area_campo": 13280.0,
        "demo2_tolerancia": 5.0,
        "demo2_resultado": None,
        "demo2_erro_llm": None,
        "demo2_aviso_execucao": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _aplicar_cenario(area: float, tol: float) -> None:
    st.session_state["demo2_area_campo"] = float(area)
    st.session_state["demo2_tolerancia"] = float(tol)


def _carregar_persistido_se_disponivel() -> None:
    """Auto-carrega data/02_auditoria_plano.json ao abrir/recarregar a página."""
    if st.session_state["demo2_resultado"] is not None:
        return
    if not FILE_02_AUDITORIA.exists():
        return
    try:
        auditoria, _ = carregar_auditoria(usar_mock_se_ausente=False)
        val_eap = validar_precedencia_eap(auditoria.eap_acoes)
        st.session_state["demo2_resultado"] = ResultadoAuditoria(
            auditoria=auditoria,
            validacao_eap=val_eap,
            rastro_tools=[],
            avisos_guardrail=[],
            provedor_usado="DISCO (02_auditoria_plano.json)",
            modelo_usado=auditoria.modo_execucao,
        )
    except Exception:  # noqa: BLE001
        # Não trava a página se houver JSON corrompido de tentativa anterior
        pass


def _executar_e_persistir(
    extracao: Any,
    area_campo: float,
    tolerancia: float,
    modo: str,
    provedor: str,
    modelo_override: str | None,
) -> None:
    try:
        resultado = executar_auditoria(
            extracao=extracao,
            area_poligonal_campo_m2=area_campo,
            tolerancia_area_pct=tolerancia,
            modo=modo,  # type: ignore[arg-type]
            provedor=provedor,
            modelo_override=modelo_override,
        )
        salvar_json(resultado.auditoria, FILE_02_AUDITORIA)
        st.session_state["demo2_resultado"] = resultado
        st.session_state["demo2_erro_llm"] = None
        st.session_state["demo2_aviso_execucao"] = (
            f"Auditoria executada em modo `{resultado.auditoria.modo_execucao}` e gravada em "
            f"`data/{FILE_02_AUDITORIA.name}`."
        )
    except (ErroConfiguracaoLLM, ErroExecucaoLLM) as exc:
        st.session_state["demo2_erro_llm"] = str(exc)
        st.session_state["demo2_aviso_execucao"] = None


def _render_banner_parecer(resultado: ResultadoAuditoria) -> None:
    aud: AuditoriaPlanoOutput = resultado.auditoria
    estilos = {
        "BLOQUEADO": {
            "bg": "rgba(220, 38, 38, 0.12)",
            "border": "#DC2626",
            "badge_bg": "#DC2626",
            "icone": "🔴",
        },
        "PENDENTE": {
            "bg": "rgba(217, 119, 6, 0.12)",
            "border": "#D97706",
            "badge_bg": "#D97706",
            "icone": "🟠",
        },
        "APROVADO": {
            "bg": "rgba(22, 163, 74, 0.12)",
            "border": "#16A34A",
            "badge_bg": "#16A34A",
            "icone": "🟢",
        },
    }
    cfg = estilos[aud.status_parecer]
    provedor_info = f"{resultado.provedor_usado or aud.modo_execucao}"
    if resultado.modelo_usado:
        provedor_info += f" · {resultado.modelo_usado}"

    banner_html = f"""
    <div style="
        background: {cfg['bg']};
        border-left: 6px solid {cfg['border']};
        border-radius: 8px;
        padding: 16px 20px;
        margin: 12px 0 18px 0;
    ">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
            <div style="font-size:1.25rem; font-weight:700;">
                {cfg['icone']} PARECER DE AUDITORIA: {html.escape(aud.status_parecer)}
                <span style="
                    background:{cfg['badge_bg']};
                    color:#FFFFFF;
                    font-size:0.78rem;
                    padding:3px 10px;
                    border-radius:999px;
                    margin-left:10px;
                    vertical-align:middle;
                ">RISCO {html.escape(aud.nivel_risco)}</span>
            </div>
            <div style="font-size:0.85rem; opacity:0.85;">
                Ativo: <strong>{html.escape(aud.imovel_id)}</strong> |
                Motor: <code>{html.escape(provedor_info)}</code>
            </div>
        </div>
        <div style="font-size:0.96rem; line-height:1.45;">
            {html.escape(aud.resumo_executivo_auditoria)}
        </div>
    </div>
    """
    st.markdown(banner_html, unsafe_allow_html=True)


def _estilizar_gravidade(val: Any) -> str:
    if val == "ALTA":
        return "background-color: #FEE2E2; color: #991B1B; font-weight: 700;"
    if val == "MEDIA":
        return "background-color: #FEF3C7; color: #92400E; font-weight: 700;"
    if val == "BAIXA":
        return "background-color: #DBEAFE; color: #1E40AF; font-weight: 600;"
    return ""


def _render_inconsistencias(aud: AuditoriaPlanoOutput) -> None:
    st.subheader("🚨 Inconsistências Identificadas")
    if not aud.inconsistencias:
        st.success("✅ Nenhuma inconsistência encontrada. O dossiê atende às regras contratuais e técnicas.")
        return

    f1, f2 = st.columns(2)
    gravs_disp = sorted({i.gravidade for i in aud.inconsistencias})
    eixos_disp = sorted({i.eixo for i in aud.inconsistencias})
    with f1:
        filtro_grav = st.multiselect(
            "Filtrar por Gravidade",
            options=gravs_disp,
            default=gravs_disp,
            key="demo2_filtro_grav",
        )
    with f2:
        filtro_eixo = st.multiselect(
            "Filtrar por Eixo",
            options=eixos_disp,
            default=eixos_disp,
            key="demo2_filtro_eixo",
        )

    filtradas = [
        i
        for i in aud.inconsistencias
        if i.gravidade in filtro_grav and i.eixo in filtro_eixo
    ]

    if not filtradas:
        st.info("Nenhuma inconsistência corresponde aos filtros selecionados.")
        return

    rows = [
        {
            "ID": i.id,
            "Eixo": i.eixo,
            "Gravidade": i.gravidade,
            "Título": i.titulo,
            "Descrição": i.descricao,
            "Evidência": i.evidencia,
            "Regra Violada": i.regra_violada,
        }
        for i in filtradas
    ]
    df = pd.DataFrame(rows)
    styler = df.style
    map_fn = getattr(styler, "map", None) or styler.applymap
    styled_df = map_fn(_estilizar_gravidade, subset=["Gravidade"])
    st.dataframe(styled_df, use_container_width=True, hide_index=True)


def _render_checklist(aud: AuditoriaPlanoOutput) -> None:
    st.subheader("📋 Checklist de Documentos e Ações Faltantes")
    if not aud.checklist_faltante:
        st.success("✅ Checklist completo! Nenhum documento ou ação pendente para protocolo.")
        return

    obrigatorios = sum(1 for item in aud.checklist_faltante if item.obrigatorio_para_protocolo)
    st.caption(
        f"Total de itens pendentes: **{len(aud.checklist_faltante)}** "
        f"(**{obrigatorios}** obrigatórios para protocolo)."
    )

    df_chk = pd.DataFrame(
        [
            {
                "Eixo": item.eixo,
                "Documento ou Ação": item.documento_ou_acao,
                "Motivo": item.motivo,
                "Obrigatório p/ Protocolo": "🔴 Sim" if item.obrigatorio_para_protocolo else "⚪ Opcional",
            }
            for item in aud.checklist_faltante
        ]
    )
    st.dataframe(df_chk, use_container_width=True, hide_index=True)


def _escape_dot(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _quebrar_linha(texto: str, max_chars: int = 34) -> str:
    palavras = texto.split()
    linhas: list[str] = []
    atual = ""
    for p in palavras:
        if len(atual) + len(p) + 1 <= max_chars:
            atual = f"{atual} {p}".strip()
        else:
            if atual:
                linhas.append(atual)
            atual = p
    if atual:
        linhas.append(atual)
    if len(linhas) > 3:
        linhas = linhas[:3]
        linhas[-1] = linhas[-1][: max(0, max_chars - 3)] + "..."
    return "\\n".join(linhas)


def _gerar_dot_eap(cronograma: list[dict[str, Any]], caminho_critico: set[str]) -> str:
    cores_perfil = {
        "OAB": "#DBEAFE",
        "CREA/CAU": "#D1FAE5",
        "CAMPO": "#FEF3C7",
        "PMO": "#EDE9FE",
    }
    linhas = [
        "digraph MiniEAP {",
        '    rankdir=LR;',
        '    bgcolor="transparent";',
        '    node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10, margin="0.16,0.10"];',
        '    edge [fontname="Helvetica", fontsize=9];',
    ]

    for item in cronograma:
        wbs = item["codigo_wbs"]
        perfil = item["responsavel"]
        critico = wbs in caminho_critico
        fill = cores_perfil.get(perfil, "#F1F5F9")
        borda = "#DC2626" if critico else "#64748B"
        penwidth = "2.5" if critico else "1.2"
        titulo_curto = _quebrar_linha(item["tarefa"], max_chars=32)
        tag_critico = " ★ CRÍTICO" if critico else ""
        label = (
            f"[{_escape_dot(wbs)}] {_escape_dot(perfil)}{tag_critico}\\n"
            f"{_escape_dot(titulo_curto)}\\n"
            f"Dias {item['inicio_dia']}→{item['fim_dia']} ({item['prazo_estimado_dias']}d)"
        )
        linhas.append(
            f'    "{_escape_dot(wbs)}" [label="{label}", fillcolor="{fill}", color="{borda}", penwidth={penwidth}];'
        )

    for item in cronograma:
        wbs = item["codigo_wbs"]
        for dep in item["dependencias"]:
            eh_aresta_critica = wbs in caminho_critico and dep in caminho_critico
            cor_edge = "#DC2626" if eh_aresta_critica else "#64748B"
            pen_edge = "2.2" if eh_aresta_critica else "1.2"
            linhas.append(
                f'    "{_escape_dot(dep)}" -> "{_escape_dot(wbs)}" [color="{cor_edge}", penwidth={pen_edge}];'
            )

    linhas.append("}")
    return "\n".join(linhas)


def _render_mini_eap(resultado: ResultadoAuditoria) -> None:
    st.subheader("🗓️ Mini-EAP Sequenciada (Plano de Ação por Perfil)")
    aud = resultado.auditoria
    val_eap = resultado.validacao_eap or validar_precedencia_eap(aud.eap_acoes)
    cronograma = val_eap.get("cronograma") or []
    caminho_critico = val_eap.get("caminho_critico_wbs") or []

    if val_eap.get("valido"):
        rota_critica = " → ".join(caminho_critico) if caminho_critico else "N/A"
        st.success(
            f"✅ Precedência WBS validada determinísticamente — "
            f"Caminho crítico: **{rota_critica}** (**{val_eap.get('duracao_total_dias', 0)} dias**)"
        )
    else:
        erros_txt = "; ".join(val_eap.get("erros", []))
        st.error(f"❌ Falha na validação de precedência WBS: {erros_txt}")

    for aviso in resultado.avisos_guardrail:
        st.info(f"🛡️ {aviso}")

    # Resumo por perfil
    perfis = ["OAB", "CREA/CAU", "CAMPO", "PMO"]
    cols_perfil = st.columns(4)
    for idx, perfil in enumerate(perfis):
        tarefas_p = [a for a in aud.eap_acoes if a.responsavel == perfil]
        dias_p = sum(a.prazo_estimado_dias for a in tarefas_p)
        cols_perfil[idx].metric(
            label=f"Perfil {perfil}",
            value=f"{len(tarefas_p)} tarefa(s)",
            delta=f"{dias_p} dias de esforço" if tarefas_p else "Sem atuação",
            delta_color="off",
        )

    tab_gantt, tab_dag, tab_tabela = st.tabs(
        [
            "📊 Timeline / Gantt (Altair)",
            "🔀 Diagrama de Dependências (DAG)",
            "📑 Tabela Completa da EAP",
        ]
    )

    with tab_gantt:
        if not cronograma:
            st.warning("Cronograma indisponível para esta EAP.")
        else:
            df_cron = pd.DataFrame(cronograma)
            df_cron["rotulo"] = df_cron.apply(
                lambda r: f"{r['codigo_wbs']} · {r['tarefa'][:46]}{'...' if len(r['tarefa']) > 46 else ''}",
                axis=1,
            )
            df_cron["dependencias_str"] = df_cron["dependencias"].apply(
                lambda d: ", ".join(d) if d else "Nenhuma (início paralelo)"
            )
            df_cron["critico_str"] = df_cron["critico"].apply(
                lambda c: "Sim (Caminho Crítico)" if c else "Não"
            )
            df_cron["etiqueta_barra"] = df_cron.apply(
                lambda r: f"{r['codigo_wbs']} ({r['prazo_estimado_dias']}d)", axis=1
            )
            ordem_rotulos = df_cron.sort_values("ordem")["rotulo"].tolist()

            barras = (
                alt.Chart(df_cron)
                .mark_bar(cornerRadiusEnd=4, height=24)
                .encode(
                    x=alt.X("inicio_dia:Q", title="Cronograma em dias corridos estimados (Dia 0 → Fim)"),
                    x2=alt.X2("fim_dia:Q"),
                    y=alt.Y("rotulo:N", sort=ordem_rotulos, title="Etapa WBS"),
                    color=alt.Color(
                        "responsavel:N",
                        scale=alt.Scale(
                            domain=["OAB", "CREA/CAU", "CAMPO", "PMO"],
                            range=["#2563EB", "#059669", "#D97706", "#7C3AED"],
                        ),
                        title="Perfil Responsável",
                    ),
                    stroke=alt.condition(
                        alt.datum.critico,
                        alt.value("#DC2626"),
                        alt.value("#334155"),
                    ),
                    strokeWidth=alt.condition(
                        alt.datum.critico,
                        alt.value(2.5),
                        alt.value(0.6),
                    ),
                    tooltip=[
                        alt.Tooltip("codigo_wbs:N", title="WBS"),
                        alt.Tooltip("tarefa:N", title="Tarefa"),
                        alt.Tooltip("responsavel:N", title="Responsável"),
                        alt.Tooltip("dependencias_str:N", title="Dependências"),
                        alt.Tooltip("inicio_dia:Q", title="Início (Dia)"),
                        alt.Tooltip("fim_dia:Q", title="Fim (Dia)"),
                        alt.Tooltip("prazo_estimado_dias:Q", title="Prazo (Dias)"),
                        alt.Tooltip("critico_str:N", title="Caminho Crítico"),
                        alt.Tooltip("entregavel:N", title="Entregável"),
                    ],
                )
            )
            rotulos = (
                alt.Chart(df_cron)
                .mark_text(align="left", dx=6, fontSize=11)
                .encode(
                    x="fim_dia:Q",
                    y=alt.Y("rotulo:N", sort=ordem_rotulos),
                    text="etiqueta_barra:N",
                )
            )
            chart = (barras + rotulos).properties(
                height=max(240, 58 * len(df_cron)),
                title="Sequenciamento Cronológico da Mini-EAP (bordas vermelhas = caminho crítico)",
            )
            st.altair_chart(chart, use_container_width=True)

    with tab_dag:
        if not cronograma:
            st.warning("Diagrama indisponível para EAP sem cronograma válido.")
        else:
            dot_src = _gerar_dot_eap(cronograma, set(caminho_critico))
            st.graphviz_chart(dot_src, use_container_width=True)
            st.caption(
                "Fluxo direcionado da esquerda para a direita: setas e bordas em **vermelho** "
                "destacam o caminho crítico determinante do prazo total."
            )

    with tab_tabela:
        if cronograma:
            df_eap = pd.DataFrame(
                [
                    {
                        "Ordem": c["ordem"],
                        "WBS": c["codigo_wbs"],
                        "Tarefa": c["tarefa"],
                        "Responsável": c["responsavel"],
                        "Dependências": ", ".join(c["dependencias"]) if c["dependencias"] else "—",
                        "Início (Dia)": c["inicio_dia"],
                        "Fim (Dia)": c["fim_dia"],
                        "Prazo (Dias)": c["prazo_estimado_dias"],
                        "Folga (Dias)": c["folga_dias"],
                        "Crítico": "🔥 Sim" if c["critico"] else "Não",
                        "Entregável": c["entregavel"],
                    }
                    for c in cronograma
                ]
            )
        else:
            df_eap = pd.DataFrame(
                [
                    {
                        "Ordem": a.ordem,
                        "WBS": a.codigo_wbs,
                        "Tarefa": a.tarefa,
                        "Responsável": a.responsavel,
                        "Dependências": ", ".join(a.dependencias) if a.dependencias else "—",
                        "Prazo (Dias)": a.prazo_estimado_dias,
                        "Entregável": a.entregavel,
                    }
                    for a in aud.eap_acoes
                ]
            )
        st.dataframe(df_eap, use_container_width=True, hide_index=True)


def _render_paineis_transparencia(resultado: ResultadoAuditoria) -> None:
    aud = resultado.auditoria
    with st.expander("🔍 Rastro das Tools Determinísticas (Motor Híbrido)", expanded=False):
        if not resultado.rastro_tools:
            st.info(
                "Auditoria carregada do arquivo em disco (`data/02_auditoria_plano.json`). "
                "Clique em **⚡ Executar Auditoria e Gerar Mini-EAP** para visualizar o rastro "
                "ao vivo das chamadas às tools Python."
            )
        else:
            for reg in resultado.rastro_tools:
                st.markdown(
                    f"**Etapa {reg.etapa} — `{reg.tool_name}`** "
                    f"| Origem: `{reg.origem}` | Tempo: `{reg.duracao_ms:.2f} ms`"
                )
                c1, c2 = st.columns(2)
                with c1:
                    st.caption("Argumentos")
                    st.json(reg.argumentos)
                with c2:
                    st.caption("Saída Determinística")
                    st.json(reg.resultado)
                st.divider()

    with st.expander("📄 Contrato JSON Validado (`data/02_auditoria_plano.json`)", expanded=False):
        json_str = aud.model_dump_json(indent=2)
        st.download_button(
            label="⬇️ Baixar 02_auditoria_plano.json",
            data=json_str,
            file_name=FILE_02_AUDITORIA.name,
            mime="application/json",
        )
        st.json(aud.model_dump(mode="json"))
        st.caption(
            "Contrato validado via Pydantic v2 (`schemas.AuditoriaPlanoOutput`) pronto para "
            "consumo na **Etapa 3 (`pages/3_Geracao_Validada.py`)**."
        )


def main() -> None:
    _init_session_state()
    _carregar_persistido_se_disponivel()

    try:
        extracao, origem_01 = carregar_extracao(usar_mock_se_ausente=True)
    except FileNotFoundError as exc:
        st.error(f"Erro ao carregar entrada da Etapa 1: {exc}")
        st.stop()

    provedores = detectar_provedores_disponiveis()
    algum_provedor = any(provedores.values())

    # ------------------------------------------------------------------
    # BARRA LATERAL (Parâmetros Cartográficos, What-If, LLM e Reset)
    # ------------------------------------------------------------------
    with st.sidebar:
        st.header("⚙️ Configuração da Auditoria")
        eh_mock_01 = origem_01.startswith("mock_")
        if eh_mock_01:
            st.info(f"📥 Entrada Etapa 1: `data/{origem_01}` (mock paralelo)")
        else:
            st.success(f"📥 Entrada Etapa 1: `data/{origem_01}` (ao vivo)")

        st.caption(
            f"**Ativo:** `{extracao.imovel_id}` · **Matrícula:** `{extracao.matricula.numero}` · "
            f"**Área RGI:** `{formatar_numero_br(extracao.matricula.area_m2)} m²`"
        )

        st.divider()
        st.subheader("📐 Parâmetros Cartográficos")
        area_campo = st.number_input(
            "Área da Poligonal de Campo (m²)",
            min_value=1.0,
            step=50.0,
            format="%.2f",
            key="demo2_area_campo",
        )
        tolerancia = st.number_input(
            "Tolerância Legal (%)",
            min_value=0.0,
            max_value=100.0,
            step=0.5,
            format="%.2f",
            key="demo2_tolerancia",
        )

        st.caption("Cenários Rápidos (What-If)")
        st.button(
            "🔴 Caso Padrão (13.280 m² · +6,24%)",
            use_container_width=True,
            on_click=_aplicar_cenario,
            args=(13280.0, 5.0),
        )
        st.button(
            "🟡 Dentro da Tolerância (12.800 m² · +2,40%)",
            use_container_width=True,
            on_click=_aplicar_cenario,
            args=(12800.0, 5.0),
        )
        st.button(
            "🔵 Déficit Crítico (11.500 m² · -8,00%)",
            use_container_width=True,
            on_click=_aplicar_cenario,
            args=(11500.0, 5.0),
        )

        st.divider()
        st.subheader("🤖 Motor de Execução")
        modo = st.radio(
            "Modo do Agente Auditor",
            options=["MOCK_OFFLINE", "LLM_REAL"],
            index=0,
            help=(
                "MOCK_OFFLINE executa as tools determinísticas em Python + síntese estruturada. "
                "LLM_REAL usa Tool Calling multi-turno via cliente OpenAI-compatible."
            ),
        )

        provedor_selecionado = "auto"
        modelo_override: str | None = None

        chaves_ativas = [k.upper() for k, v in provedores.items() if v]
        if chaves_ativas:
            st.caption(f"Chaves detectadas: `{', '.join(chaves_ativas)}`")
        else:
            st.caption("Nenhuma chave LLM no `.env` (`MOCK_OFFLINE` pronto)")

        if modo == "LLM_REAL":
            if not algum_provedor:
                st.warning("Nenhuma chave LLM configurada no `.env`.")
            opcoes_prov = {
                "Auto (OpenRouter primeiro)": "auto",
                "OpenRouter": "openrouter",
                "OpenAI": "openai",
                "Gemini": "gemini",
                "Custom Gateway": "custom",
            }
            prov_label = st.selectbox("Provedor / Endpoint", list(opcoes_prov.keys()))
            provedor_selecionado = opcoes_prov[prov_label]

            opcoes_modelo = [*MODELOS_OPENROUTER_CURADOS, "Custom..."]
            modelo_escolhido = st.selectbox("Modelo (OpenRouter / LLM)", opcoes_modelo)
            if modelo_escolhido == "Custom...":
                modelo_custom = st.text_input(
                    "ID do Modelo Customizado",
                    value="google/gemini-2.5-flash",
                )
                modelo_override = modelo_custom.strip() or None
            else:
                modelo_override = modelo_escolhido

        st.divider()
        st.subheader("💾 Persistência (`/data`)")
        if FILE_02_AUDITORIA.exists():
            st.success("`data/02_auditoria_plano.json` salvo")
        else:
            st.warning("`data/02_auditoria_plano.json` ainda não gerado")

        if st.button("🗑️ Resetar 02_auditoria_plano.json", use_container_width=True):
            if FILE_02_AUDITORIA.exists():
                FILE_02_AUDITORIA.unlink()
            st.session_state["demo2_resultado"] = None
            st.session_state["demo2_erro_llm"] = None
            st.session_state["demo2_aviso_execucao"] = "Arquivo `data/02_auditoria_plano.json` removido."
            st.rerun()

    # ------------------------------------------------------------------
    # BARRA DE AÇÃO PRINCIPAL
    # ------------------------------------------------------------------
    col_btn, col_info = st.columns([2, 3])
    with col_btn:
        if st.button(
            "⚡ Executar Auditoria e Gerar Mini-EAP",
            type="primary",
            use_container_width=True,
        ):
            _executar_e_persistir(
                extracao=extracao,
                area_campo=float(area_campo),
                tolerancia=float(tolerancia),
                modo=modo,
                provedor=provedor_selecionado,
                modelo_override=modelo_override,
            )
            st.rerun()

    with col_info:
        if st.session_state.get("demo2_aviso_execucao"):
            st.info(st.session_state["demo2_aviso_execucao"])
        else:
            st.info(
                f"Pronto para auditar **{extracao.imovel_id}** (`{formatar_numero_br(extracao.matricula.area_m2)} m²` "
                f"vs `{formatar_numero_br(float(area_campo))} m²`, tolerância `{formatar_numero_br(float(tolerancia), 1)}%`)."
            )

    if st.session_state.get("demo2_erro_llm"):
        st.error(f"❌ Erro na execução em `LLM_REAL`: {st.session_state['demo2_erro_llm']}")
        if st.button("🔁 Executar agora em modo MOCK_OFFLINE"):
            _executar_e_persistir(
                extracao=extracao,
                area_campo=float(area_campo),
                tolerancia=float(tolerancia),
                modo="MOCK_OFFLINE",
                provedor="auto",
                modelo_override=None,
            )
            st.rerun()

    resultado: ResultadoAuditoria | None = st.session_state.get("demo2_resultado")
    if resultado is None:
        st.info(
            "Clique em **⚡ Executar Auditoria e Gerar Mini-EAP** acima para rodar o motor "
            "híbrido de regras, gerar o parecer executivo e salvar `data/02_auditoria_plano.json`."
        )
        return

    aud = resultado.auditoria
    if (
        abs(aud.area_poligonal_campo_m2 - float(area_campo)) > 1e-4
        or abs(aud.tolerancia_area_pct - float(tolerancia)) > 1e-4
        or aud.imovel_id != extracao.imovel_id
    ):
        st.warning(
            "⚠️ Os parâmetros atuais da barra lateral diferem do resultado exibido "
            f"(exibido: campo `{formatar_numero_br(aud.area_poligonal_campo_m2)} m²`, "
            f"tolerância `{formatar_numero_br(aud.tolerancia_area_pct, 1)}%`). "
            "Clique em **⚡ Executar Auditoria e Gerar Mini-EAP** para recalcular e atualizar `data/02_auditoria_plano.json`."
        )

    # ------------------------------------------------------------------
    # PAINEL EXECUTIVO (SEMÁFORO, KPIs, TABELAS E MINI-EAP)
    # ------------------------------------------------------------------
    _render_banner_parecer(resultado)

    val_eap = resultado.validacao_eap or validar_precedencia_eap(aud.eap_acoes)
    sinal_pct = "+" if aud.divergencia_area_pct > 0 else ""
    sinal_m2 = "+" if aud.divergencia_area_m2 > 0 else ""
    rota_critica = " → ".join(val_eap.get("caminho_critico_wbs") or []) or "—"

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Área Matrícula", f"{formatar_numero_br(aud.area_matricula_m2)} m²")
    k2.metric("Área Poligonal de Campo", f"{formatar_numero_br(aud.area_poligonal_campo_m2)} m²")
    k3.metric(
        "Divergência",
        f"{sinal_m2}{formatar_numero_br(aud.divergencia_area_m2)} m²",
        delta=f"{sinal_pct}{formatar_numero_br(aud.divergencia_area_pct)}%",
        delta_color="inverse" if aud.exige_retificacao_area else "normal",
    )
    k4.metric(
        "Tolerância Legal",
        f"{formatar_numero_br(aud.tolerancia_area_pct, 1)}%",
        delta="Exige Retificação: Sim" if aud.exige_retificacao_area else "Exige Retificação: Não",
        delta_color="inverse" if aud.exige_retificacao_area else "normal",
    )
    k5.metric(
        "Prazo Total (Crítico)",
        f"{val_eap.get('duracao_total_dias', 0)} dias",
        delta=f"WBS {rota_critica}",
        delta_color="off",
    )

    st.divider()
    _render_inconsistencias(aud)

    st.divider()
    _render_checklist(aud)

    st.divider()
    _render_mini_eap(resultado)

    st.divider()
    _render_paineis_transparencia(resultado)


if __name__ == "__main__":
    main()
