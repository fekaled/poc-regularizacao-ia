# Prompt de Ramificação — Frente 1 (`demo_01_ingestao`)

Anexe o arquivo `schemas.py` deste pacote inicial junto com este prompt:

---

Você vai implementar a página `pages/1_Ingestao_Extracao.py` (e scripts auxiliares em um subdiretório `src_demo1/`) do repositório `poc-regularizacao-ia`, respeitando rigorosamente os modelos Pydantic definidos no arquivo `schemas.py` em anexo.

**Objetivo:** Demonstrar a etapa de **Ingestão Multimodal, Triagem e Extração Estruturada com Rastreabilidade** para regularização fundiária.

**Requisitos obrigatórios:**
1. Criar o script `src_demo1/gerar_docs_sinteticos.py` (usando `fpdf2`) que gere 3 PDFs realistas na pasta `data/pdfs_sinteticos/` para o imóvel `IMOVEL-PB-0042` (Duque de Caxias - RJ):
   - `01_Matricula_18450_IMOVEL-PB-0042.pdf` (2 páginas: área `12.500,00 m²`, proprietária `Indústria Metalúrgica Guanabara Ltda.`, observação de promessa não averbada e na página 2 a `Av. 04` com hipoteca ativa em favor do `Banco Regional de Fomento S.A.`).
   - `02_Certidao_IPTU_IMOVEL-PB-0042.pdf` (emitida há 210 dias, validade 180 dias -> vencida, constando débito de IPTU em aberto).
   - `03_Guia_GRERJ_IMOVEL-PB-0042.pdf` (valor `R$ 1.850,00`, vencimento em 3 dias úteis -> violando o SLA mínimo de 5 dias úteis).
2. Implementar o motor de extração em `src_demo1/extrator.py` retornando obrigatoriamente uma instância válida de `ExtracaoOutput` (de `schemas.py`), com dois modos selecionáveis na interface:
   - **Modo LLM Real:** extrai texto dos PDFs via `pypdf` e usa Structured Outputs (OpenAI ou Gemini via variável de ambiente) preenchendo `ExtracaoOutput` com citações exatas de página e trecho literal (`CitacaoFonte`).
   - **Modo Mock/Offline (contingência para apresentação):** executa a leitura real dos PDFs sintéticos e retorna a extração estruturada determinística compatível com `ExtracaoOutput` sem exigir chave de API.
3. Implementar validação determinística em Python para `validade_ok` da certidão e cálculo de `dias_uteis_ate_vencimento` / `sla_alerta` da guia.
4. Gravar o resultado final usando `salvar_json(resultado, FILE_01_EXTRACAO)` de `schemas.py` (`data/01_extracao.json`).
5. Construir a interface em `pages/1_Ingestao_Extracao.py` com:
   - Seletor de modo (`LLM_REAL` / `MOCK_OFFLINE`), botão "Gerar e Carregar Caso IMOVEL-PB-0042" e suporte a upload manual de PDFs.
   - Cards visuais de alerta (vermelho para certidão vencida, hipoteca ativa e quebra de SLA < 5 dias úteis).
   - Visualização lado a lado: texto/metadados dos PDFs + tabela de documentos triados + JSON estruturado com citações expansíveis por página.

---

> **Regra de branch (`feat/demo-01-ingestao`):** Não altere `schemas.py`, `app.py`, `.gitignore`, `.env.example`, `requirements.txt`, `data/mock_*.json` nem páginas/pastas de outras frentes. Trabalhe apenas em `pages/1_Ingestao_Extracao.py`, na sua pasta `src_demo1/` e no seu arquivo de testes isolado `tests/test_demo1.py` (não crie nem edite arquivos compartilhados como `tests/__init__.py` ou `tests/conftest.py`). Caso precise de alguma biblioteca fora de `requirements.txt`, apenas liste no resumo final.
