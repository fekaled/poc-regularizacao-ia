# Prompt de Ramificação — Frente 3 (`demo_03_geracao`)

Anexe os arquivos `schemas.py`, `data/mock_01_extracao.json` e `data/mock_02_auditoria_plano.json` deste pacote inicial junto com este prompt:

---

Você vai implementar a página `pages/3_Geracao_Validada.py` (e scripts auxiliares em um subdiretório `src_demo3/`) do repositório `poc-regularizacao-ia`, respeitando rigorosamente os modelos Pydantic definidos no arquivo `schemas.py` em anexo.

**Objetivo:** Demonstrar a etapa de **Geração Controlada de Documentos Técnicos (Multi-Agente: Redator + Auditor de Grounding) com Governança Human-in-the-Loop**.

**Requisitos obrigatórios:**
1. Carregar as entradas usando `carregar_extracao(usar_mock_se_ausente=True)` e `carregar_auditoria(usar_mock_se_ausente=True)` de `schemas.py`.
2. Implementar pipeline multi-agente em `src_demo3/pipeline_geracao.py` retornando obrigatoriamente uma instância válida de `MinutaAuditadaOutput` (de `schemas.py`), com modos `LLM_REAL` e `MOCK_OFFLINE`:
   - **Agente 1 — Redator Técnico:** gera em Markdown a minuta do *Relatório Sintético de Diagnóstico Fundiário e Plano de Ação* para o imóvel `IMOVEL-PB-0042` com seções: (1) Identificação do Ativo, (2) Situação Dominial e Fiscal, (3) Análise Cartográfica, (4) Parecer de Risco e Pendências Críticas, (5) Plano de Ação Sequenciado (EAP) e (6) Quadro de Aprovações Obrigatórias (`OAB`, `CREA/CAU`, `PMP`).
   - **Recurso de Teste de Robustez ("Simular Alucinação"):** toggle na interface que injeta propositalmente 2 afirmações falsas na minuta (ex.: um número de área inventado `14.900,00 m²` e uma informação falsa de "ausência de ônus reais") antes de enviar ao Agente 2.
   - **Agente 2 — Auditor de Grounding:** compara cada fato/número/entidade crítica da minuta contra os JSONs 01 e 02, preenchendo `RelatorioGrounding` (`total_afirmacoes`, `afirmacoes_lastreadas`, `taxa_lastro_pct`, `aprovado_auditoria_automatica`, `itens_verificados` e `itens_sem_lastro`). Se houver qualquer item sem lastro, `aprovado_auditoria_automatica` deve ser `False`.
3. Implementar exportação profissional para Word (`.docx`) em `src_demo3/exportador_docx.py` usando `python-docx`, gravando em `FILE_03_DOCX` (`data/Relatorio_IMOVEL-PB-0042.docx`) com cabeçalho institucional, tabela de inconsistências, tabela da EAP e quadro de assinaturas.
4. Gravar o JSON de auditoria usando `salvar_json(resultado, FILE_03_MINUTA)` (`data/03_minuta_auditada.json`).
5. Construir a interface em `pages/3_Geracao_Validada.py` exibindo:
   - Botão de geração + toggle **"Simular Alucinação (Teste de Bloqueio do Auditor)"**.
   - Selo de Auditoria de Grounding (verde `100% lastreado` ou vermelho `BLOQUEADO POR ALUCINAÇÃO DETECTADA` destacando exatamente os trechos sem lastro).
   - Prévia da minuta formatada, painel interativo de revisão *Human-in-the-Loop* (`OAB`, `CREA/CAU`, `PMP`) e botão de download do `.docx` (bloqueado ou com aviso caso o Auditor detecte alucinação).

---

> **Regra de branch (`feat/demo-03-geracao`):** Não altere `schemas.py`, `app.py`, `.gitignore`, `.env.example`, `requirements.txt`, `data/mock_*.json` nem páginas/pastas de outras frentes. Trabalhe apenas em `pages/3_Geracao_Validada.py`, na sua pasta `src_demo3/` e no seu arquivo de testes isolado `tests/test_demo3.py` (não crie nem edite arquivos compartilhados como `tests/__init__.py` ou `tests/conftest.py`). Caso precise de alguma biblioteca fora de `requirements.txt`, apenas liste no resumo final.
