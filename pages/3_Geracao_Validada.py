"""
Stub da Frente 3 — Substituir pelo código completo gerado para demo_03_geracao.
"""
import streamlit as st
from schemas import carregar_auditoria, carregar_extracao, carregar_minuta

st.set_page_config(page_title="3. Geração Validada", page_icon="📝", layout="wide")
st.title("📝 Etapa 3 — Geração Controlada + Auditor de Grounding")
st.warning(
    "Modo Starter/Stub: substitua este arquivo pela implementação completa da Frente 3 "
    "(`prompts_paralelos/frente_3_geracao.md`)."
)

extracao, origem_01 = carregar_extracao(usar_mock_se_ausente=True)
auditoria, origem_02 = carregar_auditoria(usar_mock_se_ausente=True)
minuta = carregar_minuta()

st.caption(f"Fontes carregadas: `data/{origem_01}` e `data/{origem_02}`")
if minuta:
    st.success("Minuta auditada encontrada em `data/03_minuta_auditada.json`.")
    st.markdown(minuta.conteudo_markdown)
else:
    st.info("Ainda não há minuta gerada em `data/03_minuta_auditada.json`. Implemente a Frente 3 para gerá-la.")
