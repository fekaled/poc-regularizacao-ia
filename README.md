# PoC de IA — Regularização Fundiária (Pacote Inicial *Contract-First*)

Repositório base para desenvolver em paralelo as **3 demonstrações genéricas de IA** (Ingestão, Auditoria/EAP e Geração com Grounding) e integrá-las em uma única aplicação multi-página em **Streamlit** para apresentação executiva.

## Estrutura do Projeto

```text
poc-regularizacao-ia/
├── app.py                              # Capa executiva + status do pipeline em tempo real
├── schemas.py                          # Contrato de dados único em Pydantic v2 (compartilhado)
├── requirements.txt                    # Dependências mínimas
├── data/                               # Repositório compartilhado de entrada/saída
│   ├── mock_01_extracao.json           # Mock validado da Etapa 1 (para rodar Etapas 2 e 3 em paralelo)
│   └── mock_02_auditoria_plano.json    # Mock validado da Etapa 2 (para rodar Etapa 3 em paralelo)
├── pages/                              # Páginas do Streamlit (substituir stubs pelas 3 frentes)
│   ├── 1_Ingestao_Extracao.py
│   ├── 2_Auditoria_e_EAP.py
│   └── 3_Geracao_Validada.py
└── prompts_paralelos/                  # Specs prontas para distribuir a 3 agentes/chats simultâneos
    ├── frente_1_ingestao.md
    ├── frente_2_auditoria.md
    └── frente_3_geracao.md
```

## Como Rodar Agora (Teste do Pacote Base)

```bash
python -m venv .venv
# Linux/Mac: source .venv/bin/activate | Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Fluxo de Trabalho em Paralelo

1. **Abra 3 chats/agentes de codificação simultâneos.**
2. Em cada chat, anexe `schemas.py` (e os mocks da pasta `data/` conforme indicado) e cole o respectivo arquivo de `prompts_paralelos/`.
3. Ao receber os códigos das 3 frentes, substitua os stubs em `pages/` e adicione as pastas `src_demo1/`, `src_demo2/` e `src_demo3/`.
4. Rode `streamlit run app.py`: o caso `IMOVEL-PB-0042` fluirá automaticamente da Etapa 1 → Etapa 2 → Etapa 3 pela pasta `data/`.
