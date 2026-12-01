"""Etapa 1 — Ingestão Multimodal, Triagem e Extração Estruturada com Rastreabilidade."""

from __future__ import annotations

import html
import re
import sys
from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from schemas import (  # noqa: E402
    FILE_01_EXTRACAO,
    ExtracaoOutput,
    carregar_extracao,
    salvar_json,
)
from src_demo1.extrator import (  # noqa: E402
    MODELOS_OPENROUTER_SUGERIDOS,
    ErroConfiguracaoLLM,
    ErroExecucaoLLM,
    ResultadoIngestao,
    detectar_provedores_disponiveis,
    executar_extracao,
)
from src_demo1.gerar_docs_sinteticos import (  # noqa: E402
    PDF_OUTPUT_DIR,
    gerar_pdfs_caso_imovel_pb_0042,
)
from src_demo1.pdf_reader import (  # noqa: E402
    DocumentoPDFBruto,
    ler_pdf_bytes,
    ler_pdfs_diretorio,
)
from src_demo1.validacoes import (  # noqa: E402
    StatusCitacao,
    verificar_citacao,
)

st.set_page_config(
    page_title="1. Ingestão e Extração",
    page_icon="📄",
    layout="wide",
)

PROVEDOR_OPCOES = {
    "Auto (OpenRouter primeiro)": "auto",
    "OpenRouter": "openrouter",
    "OpenAI": "openai",
    "Gemini": "gemini",
    "Custom Gateway": "custom",
}


def _auditar_citacoes_extracao(
    extracao: ExtracaoOutput,
    docs_brutos: list[DocumentoPDFBruto],
) -> list[StatusCitacao]:
    docs_por_nome = {doc.arquivo: doc for doc in docs_brutos}
    lista: list[StatusCitacao] = []
    for doc in extracao.documentos:
        for cit in doc.citacoes:
            lista.append(
                verificar_citacao(cit, docs_por_nome, contexto=f"Triagem ({doc.arquivo})")
            )
    lista.append(
        verificar_citacao(
            extracao.matricula.citacao_pagina,
            docs_por_nome,
            contexto="Matrícula (Dados Gerais)",
        )
    )
    for onus in extracao.matricula.onus_ativos:
        lista.append(
            verificar_citacao(
                onus.citacao,
                docs_por_nome,
                contexto=f"Ônus ({onus.averbacao} - {onus.tipo})",
            )
        )
    if extracao.guia_pagamento is not None:
        lista.append(
            verificar_citacao(
                extracao.guia_pagamento.citacao,
                docs_por_nome,
                contexto="Guia de Pagamento",
            )
        )
    return lista


def _garantir_estado_inicial() -> None:
    if "demo1_resultado" in st.session_state:
        return
    if FILE_01_EXTRACAO.exists():
        try:
            extracao, origem = carregar_extracao(usar_mock_se_ausente=False)
            docs_brutos = ler_pdfs_diretorio(PDF_OUTPUT_DIR) if PDF_OUTPUT_DIR.exists() else []
            status_cit = _auditar_citacoes_extracao(extracao, docs_brutos) if docs_brutos else []
            st.session_state["demo1_resultado"] = ResultadoIngestao(
                extracao=extracao,
                documentos_brutos=docs_brutos,
                documentos_triados_parciais=extracao.documentos,
                status_citacoes=status_cit,
                erro_contrato=None,
                provedor_usado=extracao.modo_execucao.lower(),
                modelo_usado="carregado-do-disco",
            )
            st.session_state["demo1_docs_pendentes"] = docs_brutos
            st.session_state["demo1_origem_info"] = f"Carregado do disco (`data/{origem}`)"
        except Exception:
            pass


def _processar_documentos(
    docs_brutos: list[DocumentoPDFBruto],
    *,
    modo: str,
    provedor: str,
    modelo_override: Optional[str],
    origem_label: str,
) -> None:
    st.session_state["demo1_docs_pendentes"] = docs_brutos
    st.session_state["demo1_erro_llm"] = None
    try:
        with st.spinner(f"Executando triagem e extração ({modo})..."):
            resultado = executar_extracao(
                docs_brutos=docs_brutos,
                modo=modo,  # type: ignore[arg-type]
                provedor=provedor,
                modelo_override=modelo_override,
                data_referencia=date.today(),
            )
    except (ErroConfiguracaoLLM, ErroExecucaoLLM) as exc:
        st.session_state["demo1_erro_llm"] = str(exc)
        return

    st.session_state["demo1_resultado"] = resultado
    if resultado.extracao is not None:
        salvar_json(resultado.extracao, FILE_01_EXTRACAO)
        st.session_state["demo1_origem_info"] = (
            f"{origem_label} — salvo em `data/{FILE_01_EXTRACAO.name}`"
        )
    else:
        st.session_state["demo1_origem_info"] = (
            f"{origem_label} — triagem parcial (contrato `01_extracao.json` preservado)"
        )


def _renderizar_card_alerta(
    titulo: str,
    status_badge: str,
    detalhe: str,
    nivel: str,
) -> None:
    paleta = {
        "red": ("rgba(220, 38, 38, 0.12)", "#dc2626", "#fca5a5"),
        "amber": ("rgba(217, 119, 6, 0.13)", "#d97706", "#fcd34d"),
        "green": ("rgba(22, 163, 74, 0.12)", "#16a34a", "#86efac"),
        "neutral": ("rgba(100, 116, 139, 0.12)", "#64748b", "#cbd5e1"),
    }
    bg, border, _ = paleta.get(nivel, paleta["neutral"])
    st.markdown(
        f"""
        <div style="
            background:{bg};
            border:1px solid {border};
            border-left:5px solid {border};
            border-radius:10px;
            padding:12px 14px;
            min-height:118px;
            margin-bottom:8px;
        ">
            <div style="font-size:0.82rem;font-weight:700;letter-spacing:0.02em;opacity:0.9;">
                {html.escape(status_badge)}
            </div>
            <div style="font-size:1.0rem;font-weight:700;margin:4px 0 6px 0;">
                {html.escape(titulo)}
            </div>
            <div style="font-size:0.85rem;line-height:1.35;opacity:0.92;">
                {html.escape(detalhe)}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _destacar_citacoes_html(texto_bruto: str, trechos: list[str]) -> str:
    texto_escapado = html.escape(texto_bruto)
    trechos_unicos = sorted(
        {t.strip() for t in trechos if t and t.strip()},
        key=len,
        reverse=True,
    )
    if not trechos_unicos:
        return texto_escapado.replace("\n", "<br>")

    padroes: list[str] = []
    for trecho in trechos_unicos:
        tokens = trecho.split()
        if not tokens:
            continue
        padrao_tokens = r"\s+".join(re.escape(html.escape(tok)) for tok in tokens)
        padroes.append(padrao_tokens)

    if padroes:
        regex = re.compile("(" + "|".join(padroes) + ")", flags=re.IGNORECASE)
        texto_escapado = regex.sub(
            r'<mark style="background-color:#fde047;color:#111827;'
            r'padding:1px 3px;border-radius:3px;font-weight:600;">\1</mark>',
            texto_escapado,
        )

    return texto_escapado.replace("\n", "<br>")


def _renderizar_cards_e_kpis(
    extracao: ExtracaoOutput,
    status_citacoes: list[StatusCitacao],
    resultado: ResultadoIngestao,
) -> None:
    docs_iptu = [d for d in extracao.documentos if d.tipo_documento == "CERTIDAO_FISCAL_IPTU"]
    tem_debito_iptu = any(
        "débito" in a.casefold() or "debito" in a.casefold()
        for d in docs_iptu
        for a in d.alertas
    )
    iptu_invalido = any(not d.validade_ok for d in docs_iptu)

    onus_ativos = [o for o in extracao.matricula.onus_ativos if o.ativo]
    guia = extracao.guia_pagamento

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if not docs_iptu:
            _renderizar_card_alerta(
                "Certidão Fiscal IPTU",
                "⚪ NÃO ENVIADA",
                "Nenhuma certidão fiscal de IPTU foi identificada no lote.",
                "neutral",
            )
        elif iptu_invalido or tem_debito_iptu:
            detalhes_iptu = "; ".join(docs_iptu[0].alertas) if docs_iptu[0].alertas else "Irregularidade fiscal detectada."
            _renderizar_card_alerta(
                "Certidão IPTU Vencida / Débito",
                "🔴 ALERTA FISCAL",
                detalhes_iptu,
                "red",
            )
        else:
            _renderizar_card_alerta(
                "Certidão IPTU Regular",
                "🟢 DENTRO DA VALIDADE",
                f"Certidão válida até {docs_iptu[0].data_validade.strftime('%d/%m/%Y') if docs_iptu[0].data_validade else 'prazo vigente'}.",
                "green",
            )

    with c2:
        if onus_ativos:
            primeiro = onus_ativos[0]
            credor = f" — {primeiro.credor_ou_beneficiario}" if primeiro.credor_ou_beneficiario else ""
            _renderizar_card_alerta(
                f"Ônus Real Ativo ({primeiro.averbacao})",
                "🔴 GRAVAME SEM BAIXA",
                f"{primeiro.tipo}{credor}. Impede transferência livre sem quitação/baixa.",
                "red",
            )
        else:
            _renderizar_card_alerta(
                "Ônus Reais na Matrícula",
                "🟢 SEM ÔNUS ATIVOS",
                "Nenhum gravame ativo identificado nas averbações extraídas.",
                "green",
            )

    with c3:
        if guia is None:
            _renderizar_card_alerta(
                "SLA de Guia Financeira",
                "⚪ SEM GUIA",
                "Nenhuma guia GRERJ/DARE foi identificada neste lote.",
                "neutral",
            )
        elif guia.sla_alerta:
            _renderizar_card_alerta(
                f"Quebra de SLA (< {guia.sla_minimo_dias_uteis} dias úteis)",
                "🔴 RISCO FINANCEIRO",
                f"{guia.tipo_guia} (R$ {guia.valor_brl:,.2f}) vence em {guia.dias_uteis_ate_vencimento} dia(s) útil(eis).",
                "red",
            )
        else:
            _renderizar_card_alerta(
                "SLA Financeiro Atendido",
                "🟢 PRAZO CONFORME",
                f"Vencimento em {guia.dias_uteis_ate_vencimento} dias úteis (mínimo: {guia.sla_minimo_dias_uteis}).",
                "green",
            )

    with c4:
        if not extracao.matricula.titularidade_petrobras:
            _renderizar_card_alerta(
                "Titularidade em Terceiro",
                "🟠 BLOQUEIO DOMINIAL",
                f"Proprietária registrada: {extracao.matricula.proprietario_registrado}.",
                "amber",
            )
        else:
            _renderizar_card_alerta(
                "Titularidade Petrobras",
                "🟢 TITULARIDADE OK",
                f"Proprietária confirmada: {extracao.matricula.proprietario_registrado}.",
                "green",
            )

    total_cit = len(status_citacoes)
    verif_cit = sum(1 for s in status_citacoes if s.verificada)
    cit_label = f"{verif_cit}/{total_cit}" if total_cit > 0 else "N/D"

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Imóvel ID", extracao.imovel_id)
    k2.metric("Matrícula nº", extracao.matricula.numero)
    k3.metric("Área Registrada", f"{extracao.matricula.area_m2:,.2f} m²")
    k4.metric("Docs Triados", str(len(extracao.documentos)))
    k5.metric("Citações Verificadas", cit_label)
    modelo_info = resultado.modelo_usado or extracao.modo_execucao
    k6.metric("Modo / Motor", extracao.modo_execucao, delta=modelo_info, delta_color="off")


def _renderizar_coluna_esquerda_pdfs(
    docs_brutos: list[DocumentoPDFBruto],
    status_citacoes: list[StatusCitacao],
) -> None:
    st.subheader("📑 Documentos PDF Brutos & Rastreabilidade Visual")
    if not docs_brutos:
        st.info(
            "Os arquivos PDF brutos não estão carregados nesta sessão. "
            "Clique em **Gerar e Carregar Caso IMOVEL-PB-0042** ou envie PDFs manualmente para visualizar texto e destaques."
        )
        return

    tabs = st.tabs([doc.arquivo for doc in docs_brutos])
    for tab, doc_bruto in zip(tabs, docs_brutos):
        with tab:
            m1, m2, m3, m4 = st.columns([1, 1, 1.1, 1.3])
            m1.caption(f"**Páginas:** {doc_bruto.total_paginas}")
            m2.caption(f"**Tamanho:** {doc_bruto.tamanho_bytes / 1024:.1f} KB")
            m3.caption("**Legibilidade:** " + ("✅ Legível" if doc_bruto.legivel else "⚠️ Ilegível"))
            with m4:
                if doc_bruto.conteudo_bytes:
                    st.download_button(
                        label="⬇️ Baixar PDF",
                        data=doc_bruto.conteudo_bytes,
                        file_name=doc_bruto.arquivo,
                        mime="application/pdf",
                        key=f"dl_pdf_{doc_bruto.arquivo}",
                        use_container_width=True,
                    )

            if not doc_bruto.legivel:
                st.warning(
                    "PDF sem camada de texto extraível (digitalizado/imagem ou corrompido). "
                    + (f"Detalhe: {doc_bruto.erro_leitura}" if doc_bruto.erro_leitura else "")
                )
                continue

            for pagina in doc_bruto.paginas:
                trechos_pagina = [
                    sc.citacao.trecho_literal
                    for sc in status_citacoes
                    if sc.citacao.arquivo == doc_bruto.arquivo
                    and sc.citacao.pagina == pagina.numero
                ]
                html_texto = _destacar_citacoes_html(pagina.texto, trechos_pagina)
                st.markdown(f"**Página {pagina.numero}/{doc_bruto.total_paginas}**")
                st.markdown(
                    f"""
                    <div style="
                        border:1px solid rgba(148, 163, 184, 0.35);
                        border-radius:8px;
                        padding:12px 14px;
                        max-height:300px;
                        overflow-y:auto;
                        font-family:monospace;
                        font-size:0.83rem;
                        line-height:1.5;
                        background:rgba(148, 163, 184, 0.06);
                        margin-bottom:12px;
                    ">{html_texto}</div>
                    """,
                    unsafe_allow_html=True,
                )


def _tabela_triagem(documentos: list) -> pd.DataFrame:
    linhas = []
    for doc in documentos:
        linhas.append(
            {
                "Arquivo": doc.arquivo,
                "Tipo": doc.tipo_documento,
                "Imóvel": "✅" if doc.pertence_ao_imovel else "⚠️",
                "Legível": "✅" if doc.legivel else "❌",
                "Emissão": doc.data_emissao.strftime("%d/%m/%Y") if doc.data_emissao else "-",
                "Validade": doc.data_validade.strftime("%d/%m/%Y") if doc.data_validade else "-",
                "Validade OK": "✅ Válido" if doc.validade_ok else "🔴 Irregular/Vencido",
                "Alertas": len(doc.alertas),
            }
        )
    return pd.DataFrame(linhas)


def _renderizar_citacoes_expansiveis(
    status_citacoes: list[StatusCitacao],
    tem_docs_brutos: bool,
) -> None:
    st.markdown("#### 🔍 Citações Literais Rastreadas por Página")
    if not status_citacoes:
        st.caption("Nenhuma citação literal registrada para exibição.")
        return

    grupos: dict[tuple[str, int], list[StatusCitacao]] = {}
    for sc in status_citacoes:
        chave = (sc.citacao.arquivo, sc.citacao.pagina)
        grupos.setdefault(chave, []).append(sc)

    for (arquivo, pagina), itens in grupos.items():
        verificadas = sum(1 for i in itens if i.verificada)
        titulo_exp = (
            f"📌 {arquivo} — Página {pagina} ({verificadas}/{len(itens)} confirmadas)"
            if tem_docs_brutos
            else f"📌 {arquivo} — Página {pagina} ({len(itens)} citação(ões))"
        )
        with st.expander(titulo_exp, expanded=(pagina == 2 or verificadas < len(itens))):
            for item in itens:
                if not tem_docs_brutos:
                    badge = "ℹ️ PDF bruto não carregado na sessão"
                elif item.verificada:
                    badge = f"✅ Trecho confirmado na pág. {item.citacao.pagina}"
                else:
                    badge = f"⚠️ Trecho aproximado ({item.motivo or 'divergência textual'})"
                st.markdown(f"**{item.contexto or 'Evidência'}** · {badge}")
                st.code(item.citacao.trecho_literal, language=None)


def _renderizar_coluna_direita_estruturada(
    resultado: ResultadoIngestao,
) -> None:
    st.subheader("🧭 Triagem, Citações e Contrato JSON")
    docs_triados = (
        resultado.extracao.documentos
        if resultado.extracao is not None
        else resultado.documentos_triados_parciais
    )
    if docs_triados:
        st.dataframe(_tabela_triagem(docs_triados), use_container_width=True, hide_index=True)

    extracao = resultado.extracao
    if extracao is None:
        _renderizar_citacoes_expansiveis(
            resultado.status_citacoes,
            tem_docs_brutos=bool(resultado.documentos_brutos),
        )
        return

    mat = extracao.matricula
    with st.expander("📜 Dados Extraídos da Matrícula & Guia Financeira", expanded=True):
        st.markdown(
            f"- **Cartório:** {mat.cartorio}\n"
            f"- **Município/UF:** {mat.municipio_uf}\n"
            f"- **Proprietária Registrada:** {mat.proprietario_registrado} "
            f"(`titularidade_petrobras={mat.titularidade_petrobras}`)\n"
            f"- **Observação de Posse:** {mat.observacao_posse or 'Não informada'}"
        )
        if mat.onus_ativos:
            st.markdown("**Ônus Identificados:**")
            for onus in mat.onus_ativos:
                status_onus = "🔴 Ativo" if onus.ativo else "🟢 Baixado"
                st.markdown(
                    f"  - **{onus.averbacao} ({onus.tipo})** [{status_onus}] — "
                    f"Credor: {onus.credor_ou_beneficiario or 'N/D'} (Pág. {onus.citacao.pagina})"
                )
        if extracao.guia_pagamento is not None:
            g = extracao.guia_pagamento
            st.markdown(
                f"**Guia de Pagamento:** {g.tipo_guia} · **R$ {g.valor_brl:,.2f}** · "
                f"Vencimento: `{g.data_vencimento.strftime('%d/%m/%Y')}` · "
                f"`dias_uteis_ate_vencimento={g.dias_uteis_ate_vencimento}` · "
                f"`sla_alerta={g.sla_alerta}`"
            )

    _renderizar_citacoes_expansiveis(
        resultado.status_citacoes,
        tem_docs_brutos=bool(resultado.documentos_brutos),
    )

    st.markdown("#### 📦 Contrato JSON Validado (`data/01_extracao.json`)")
    st.download_button(
        label="⬇️ Baixar 01_extracao.json",
        data=extracao.model_dump_json(indent=2),
        file_name="01_extracao.json",
        mime="application/json",
        use_container_width=True,
    )
    st.json(extracao.model_dump(mode="json"))
    st.caption(
        "Pronto para consumo pela Etapa 2 (`pages/2_Auditoria_e_EAP.py`) e Etapa 3 (`pages/3_Geracao_Validada.py`)."
    )


def main() -> None:
    _garantir_estado_inicial()

    st.title("📄 Etapa 1 — Ingestão Multimodal, Triagem e Extração Estruturada")
    st.caption(
        "Leitura real de PDFs (`pypdf`), extração estruturada rastreável por página e "
        "pós-validação determinística de prazos, validade e SLA (< 5 dias úteis)."
    )

    provedores = detectar_provedores_disponiveis()

    with st.sidebar:
        st.header("⚙️ Configuração da Extração")
        modo_selecionado = st.radio(
            "Modo de Execução",
            options=["MOCK_OFFLINE", "LLM_REAL"],
            index=0,
            key="demo1_modo_radio",
            help="MOCK_OFFLINE realiza leitura real dos PDFs via pypdf + parser determinístico sem exigir API.",
        )

        st.markdown("**Status das Chaves (.env / ambiente):**")
        st.markdown(
            "\n".join(
                [
                    f"- `OPENROUTER_API_KEY`: {'🟢 Configurada' if provedores['openrouter'] else '⚪ Ausente'}",
                    f"- `OPENAI_API_KEY`: {'🟢 Configurada' if provedores['openai'] else '⚪ Ausente'}",
                    f"- `GEMINI_API_KEY`: {'🟢 Configurada' if provedores['gemini'] else '⚪ Ausente'}",
                    f"- `LLM_BASE_URL + KEY`: {'🟢 Configurada' if provedores['custom'] else '⚪ Ausente'}",
                ]
            )
        )

        provedor_escolhido = "auto"
        modelo_override: Optional[str] = None
        if modo_selecionado == "LLM_REAL":
            label_provedor = st.selectbox(
                "Endpoint / Provedor LLM",
                options=list(PROVEDOR_OPCOES.keys()),
                index=0,
            )
            provedor_escolhido = PROVEDOR_OPCOES[label_provedor]

            opcoes_modelo = [
                "Padrão do provedor (.env)",
                *MODELOS_OPENROUTER_SUGERIDOS,
                "Modelo customizado...",
            ]
            modelo_sel = st.selectbox("Modelo LLM", options=opcoes_modelo, index=0)
            if modelo_sel == "Modelo customizado...":
                modelo_custom = st.text_input(
                    "ID do modelo (ex.: google/gemini-2.5-flash)",
                    value=MODELOS_OPENROUTER_SUGERIDOS[0],
                )
                modelo_override = modelo_custom.strip() or None
            elif modelo_sel != "Padrão do provedor (.env)":
                modelo_override = modelo_sel

        st.divider()
        st.caption(f"📅 Data de referência: **{date.today().strftime('%d/%m/%Y')}**")
        st.caption("⏱️ SLA mínimo de guias: **5 dias úteis**")

        st.divider()
        if FILE_01_EXTRACAO.exists():
            st.success("`data/01_extracao.json` presente")
        else:
            st.warning("`data/01_extracao.json` ainda não gerado")

        if st.button("🗑️ Resetar `01_extracao.json`", use_container_width=True):
            if FILE_01_EXTRACAO.exists():
                FILE_01_EXTRACAO.unlink()
            for chave in (
                "demo1_resultado",
                "demo1_docs_pendentes",
                "demo1_erro_llm",
                "demo1_origem_info",
            ):
                st.session_state.pop(chave, None)
            st.rerun()

    # Barra de ações principais
    col_acao, col_upload = st.columns([1.05, 1.15], gap="medium")
    with col_acao:
        if st.button(
            "⚡ Gerar e Carregar Caso IMOVEL-PB-0042",
            type="primary",
            use_container_width=True,
        ):
            gerar_pdfs_caso_imovel_pb_0042(output_dir=PDF_OUTPUT_DIR, data_referencia=date.today())
            docs_lidos = ler_pdfs_diretorio(PDF_OUTPUT_DIR)
            _processar_documentos(
                docs_lidos,
                modo=modo_selecionado,
                provedor=provedor_escolhido,
                modelo_override=modelo_override,
                origem_label="Caso sintético `IMOVEL-PB-0042` gerado ao vivo",
            )

    with col_upload:
        with st.expander("📤 Upload Manual de PDFs (teste de documentos customizados)", expanded=False):
            arquivos_enviados = st.file_uploader(
                "Selecione um ou mais arquivos PDF",
                type=["pdf"],
                accept_multiple_files=True,
                key="demo1_uploader",
            )
            if st.button("Executar Extração nos PDFs Enviados", use_container_width=True):
                if not arquivos_enviados:
                    st.warning("Selecione ao menos um arquivo PDF antes de executar.")
                else:
                    docs_upload = [
                        ler_pdf_bytes(arq.name, arq.getvalue()) for arq in arquivos_enviados
                    ]
                    _processar_documentos(
                        docs_upload,
                        modo=modo_selecionado,
                        provedor=provedor_escolhido,
                        modelo_override=modelo_override,
                        origem_label=f"Upload manual ({len(docs_upload)} arquivo(s))",
                    )

    # Banner explícito de erro em LLM_REAL com fallback 1-clique para MOCK_OFFLINE
    if st.session_state.get("demo1_erro_llm"):
        st.error(
            f"**Falha na execução em modo LLM_REAL:** {st.session_state['demo1_erro_llm']}"
        )
        docs_pendentes = st.session_state.get("demo1_docs_pendentes") or []
        if docs_pendentes and st.button(
            "🔁 Executar agora em modo MOCK_OFFLINE",
            use_container_width=False,
        ):
            _processar_documentos(
                docs_pendentes,
                modo="MOCK_OFFLINE",
                provedor="auto",
                modelo_override=None,
                origem_label="Reprocessado em contingência MOCK_OFFLINE",
            )
            st.rerun()

    resultado: Optional[ResultadoIngestao] = st.session_state.get("demo1_resultado")
    if resultado is None:
        st.info(
            "Clique em **⚡ Gerar e Carregar Caso IMOVEL-PB-0042** para gerar os 3 PDFs sintéticos, "
            "executar a extração estruturada e gravar `data/01_extracao.json`."
        )
        return

    if st.session_state.get("demo1_origem_info"):
        st.caption(f"📌 {st.session_state['demo1_origem_info']}")

    if resultado.erro_contrato:
        st.warning(f"⚠️ **Contrato parcial:** {resultado.erro_contrato}")

    if resultado.extracao is not None:
        _renderizar_cards_e_kpis(
            extracao=resultado.extracao,
            status_citacoes=resultado.status_citacoes,
            resultado=resultado,
        )
        st.divider()

    col_esq, col_dir = st.columns([1.05, 1.15], gap="large")
    with col_esq:
        _renderizar_coluna_esquerda_pdfs(
            docs_brutos=resultado.documentos_brutos,
            status_citacoes=resultado.status_citacoes,
        )
    with col_dir:
        _renderizar_coluna_direita_estruturada(resultado=resultado)


if __name__ == "__main__":
    main()
