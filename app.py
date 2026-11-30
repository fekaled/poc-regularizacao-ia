"""
Capa Executiva — Plataforma de PoCs de IA para Regularização Fundiária.
Executar com: streamlit run app.py
"""

import streamlit as st
from schemas import (
    FILE_01_EXTRACAO,
    FILE_01_MOCK,
    FILE_02_AUDITORIA,
    FILE_02_MOCK,
    FILE_03_DOCX,
    FILE_03_MINUTA,
)

st.set_page_config(
    page_title="PoC IA — Regularização Fundiária",
    page_icon="🏛️",
    layout="wide",
)

st.title("🏛️ Arquitetura de IA para Regularização Fundiária")
st.caption(
    "Demonstração integrada em 3 motores reutilizáveis cobrindo os 5 blocos contratuais "
    "— Caso fio condutor: IMOVEL-PB-0042 (Duque de Caxias/RJ)"
)

st.divider()

# Painel de status do pipeline compartilhado (data/)
st.subheader("📡 Status do Pipeline de Dados Compartilhado (`/data`)")

col1, col2, col3 = st.columns(3)

with col1:
    if FILE_01_EXTRACAO.exists():
        st.success("**Etapa 1 — Extração**\n\n✅ `01_extracao.json` gerado ao vivo")
    elif FILE_01_MOCK.exists():
        st.info("**Etapa 1 — Extração**\n\n🧪 Usando `mock_01_extracao.json` (modo paralelo)")
    else:
        st.warning("**Etapa 1 — Extração**\n\n⏳ Pendente")

with col2:
    if FILE_02_AUDITORIA.exists():
        st.success("**Etapa 2 — Auditoria & EAP**\n\n✅ `02_auditoria_plano.json` gerado ao vivo")
    elif FILE_02_MOCK.exists():
        st.info("**Etapa 2 — Auditoria & EAP**\n\n🧪 Usando `mock_02_auditoria_plano.json` (modo paralelo)")
    else:
        st.warning("**Etapa 2 — Auditoria & EAP**\n\n⏳ Pendente")

with col3:
    if FILE_03_MINUTA.exists():
        docx_msg = " + `.docx` pronto" if FILE_03_DOCX.exists() else ""
        st.success(f"**Etapa 3 — Geração Validada**\n\n✅ `03_minuta_auditada.json`{docx_msg}")
    else:
        st.info("**Etapa 3 — Geração Validada**\n\n⏳ Execute a página 3 para gerar a minuta")

st.divider()

# Visão executiva dos 3 motores x 5 blocos
st.subheader("🧩 Matriz de Cobertura: 3 Situações Genéricas de IA × 5 Blocos do Contrato")

matriz = [
    {
        "Bloco do Contrato": "Bloco 1 — Levantamento Cadastral",
        "Situação 1 (Ingestão & Extração)": "B1-POC-01 (Matrículas)",
        "Situação 2 (Auditoria & Decisão)": "B1-POC-04 (Pré-auditor cartográfico)",
        "Situação 3 (Geração Controlada)": "B1-POC-02 (Ficha) / B1-POC-03 (Memorial)",
    },
    {
        "Bloco do Contrato": "Bloco 2 — Obtenção Documental",
        "Situação 1 (Ingestão & Extração)": "B2-POC-01 (Triador PDF) / B2-POC-02 (Guias)",
        "Situação 2 (Auditoria & Decisão)": "B2-POC-02 (SLA/Teto) / B2-POC-04 (Fallback)",
        "Situação 3 (Geração Controlada)": "B2-POC-03 (Dossiê de diligência)",
    },
    {
        "Bloco do Contrato": "Bloco 3 — Diagnóstico e Viabilidade",
        "Situação 1 (Ingestão & Extração)": "Consome dados estruturados dos Blocos 1 e 2",
        "Situação 2 (Auditoria & Decisão)": "B3-POC-01 (Ônus) / B3-POC-02 (Checklist) / B3-POC-03 (Risco)",
        "Situação 3 (Geração Controlada)": "B3-POC-04 (4 Relatórios do Diagnóstico)",
    },
    {
        "Bloco do Contrato": "Bloco 4 — Planos e Gestão (PMO)",
        "Situação 1 (Ingestão & Extração)": "B4-POC-03 (Extração de Atas)",
        "Situação 2 (Auditoria & Decisão)": "B4-POC-01 (Gerador de EAP)",
        "Situação 3 (Geração Controlada)": "B4-POC-02 (Plano Regional) / B4-POC-03 (Status)",
    },
    {
        "Bloco do Contrato": "Bloco 5 — Regularização Efetiva",
        "Situação 1 (Ingestão & Extração)": "B5-POC-04 (Monitor de Movimentações)",
        "Situação 2 (Auditoria & Decisão)": "B5-POC-01 (Notas Devolutivas) / B5-POC-02 (Pré-Protocolo)",
        "Situação 3 (Geração Controlada)": "B5-POC-01 (Respostas) / B5-POC-03 (Requerimentos)",
    },
]

st.dataframe(matriz, use_container_width=True, hide_index=True)

st.divider()

st.subheader("🎯 Roteiro da Demonstração Ao Vivo (`IMOVEL-PB-0042`)")
c1, c2, c3 = st.columns(3)
with c1:
    st.markdown(
        """
        **1. Ingestão & Extração**
        - Lê 3 PDFs brutos (Matrícula, IPTU, GRERJ).
        - Extrai JSON validado com citação de página.
        - Alerta certidão vencida e SLA crítico (< 5 dias úteis).
        """
    )
with c2:
    st.markdown(
        """
        **2. Auditoria Híbrida & EAP**
        - Calcula divergência de área (+6,24%) via Python determinístico.
        - Bloqueia protocolo e aponta 4 inconsistências.
        - Gera mini-EAP atribuída a OAB, CREA/CAU, Campo e PMO.
        """
    )
with c3:
    st.markdown(
        """
        **3. Geração com Grounding**
        - Redige minuta técnica em Markdown e `.docx`.
        - Agente Auditor comprova lastro e detecta alucinações.
        - Painel *Human-in-the-Loop* para aprovação formal.
        """
    )

st.info(
    "👈 Use o menu lateral para navegar pelas 3 etapas. Cada página lê e grava arquivos "
    "validados pelo contrato compartilhado em `schemas.py`."
)
