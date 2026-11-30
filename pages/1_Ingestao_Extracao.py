"""
Stub da Frente 1 — Substituir pelo código completo gerado para demo_01_ingestao.
"""
import streamlit as st
from schemas import FILE_01_EXTRACAO, carregar_extracao, salvar_json

st.set_page_config(page_title="1. Ingestão e Extração", page_icon="📄", layout="wide")
st.title("📄 Etapa 1 — Ingestão Multimodal e Extração Estruturada")
st.warning(
    "Modo Starter/Stub: substitua este arquivo pela implementação completa da Frente 1 "
    "(`prompts_paralelos/frente_1_ingestao.md`)."
)

extracao, origem = carregar_extracao(usar_mock_se_ausente=True)
st.caption(f"Dados carregados de: `data/{origem}`")

if st.button("Simular gravação em data/01_extracao.json (a partir do mock)"):
    salvar_json(extracao, FILE_01_EXTRACAO)
    st.success("Arquivo `data/01_extracao.json` gravado com validação Pydantic!")

st.json(extracao.model_dump(mode="json"))
