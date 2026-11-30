"""
Stub da Frente 2 — Substituir pelo código completo gerado para demo_02_auditoria.
"""
import streamlit as st
from schemas import FILE_02_AUDITORIA, carregar_auditoria, carregar_extracao, salvar_json

st.set_page_config(page_title="2. Auditoria e EAP", page_icon="⚖️", layout="wide")
st.title("⚖️ Etapa 2 — Auditoria Cruzada, Motor Híbrido e Mini-EAP")
st.warning(
    "Modo Starter/Stub: substitua este arquivo pela implementação completa da Frente 2 "
    "(`prompts_paralelos/frente_2_auditoria.md`)."
)

extracao, origem_01 = carregar_extracao(usar_mock_se_ausente=True)
auditoria, origem_02 = carregar_auditoria(usar_mock_se_ausente=True)
st.caption(f"Entrada Etapa 1: `data/{origem_01}` | Auditoria exibida: `data/{origem_02}`")

if st.button("Simular gravação em data/02_auditoria_plano.json (a partir do mock)"):
    salvar_json(auditoria, FILE_02_AUDITORIA)
    st.success("Arquivo `data/02_auditoria_plano.json` gravado com validação Pydantic!")

st.json(auditoria.model_dump(mode="json"))
