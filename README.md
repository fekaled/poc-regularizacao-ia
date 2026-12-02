# PoC de IA — Regularização Fundiária

Aplicação multi-página em **Streamlit** que demonstra, de ponta a ponta, 3 motores de IA integrados por um contrato único de dados em Pydantic v2 (`schemas.py`) sobre o caso fio condutor **`IMOVEL-PB-0042` (Duque de Caxias/RJ)**:

1. **Etapa 1 — Ingestão Multimodal e Extração Estruturada**: lê 3 PDFs (Matrícula, Certidão IPTU e Guia GRERJ), extrai JSON validado com citação literal de página e aplica validações determinísticas de validade e SLA.
2. **Etapa 2 — Auditoria Cruzada, Motor Híbrido e Mini-EAP**: cruza dados dominiais, fiscais e cartográficos (cálculo de divergência de área 100% em Python determinístico) e gera uma Mini-EAP sequenciada por perfil (`OAB`, `CREA/CAU`, `CAMPO`, `PMO`).
3. **Etapa 3 — Geração Controlada + Auditor de Grounding**: pipeline multi-agente (**Redator + Auditor**) que redige a minuta técnica, valida 100% do lastro contra os dados das etapas anteriores (com modo de simulação de alucinação para teste de bloqueio), inclui revisão *Human-in-the-Loop* e exporta relatório em Word (`.docx`).

> **Modos de execução:** Todas as 3 etapas suportam **`MOCK_OFFLINE`** (funciona imediatamente sem nenhuma chave de API — ideal para testes iniciais ou apresentações sem internet) e **`LLM_REAL`** (conectado ao provedor configurado no arquivo `.env`).

---

## 1. Pré-requisitos

- **Git** instalado
- **Python 3.10 ou superior** (com `pip` e `venv`)
  - Verifique no terminal: `python --version` (Windows) ou `python3 --version` (Linux/macOS)
- *(Opcional — apenas para o modo `LLM_REAL`)* Uma chave de API do **OpenRouter** (recomendado), **OpenAI**, **Google Gemini** ou gateway compatível com a API OpenAI.

---

## 2. Configuração do Ambiente Python (Local)

### Passo 1 — Clonar o repositório

```bash
git clone https://github.com/fekaled/poc-regularizacao-ia.git
cd poc-regularizacao-ia
```

### Passo 2 — Criar e ativar o ambiente virtual (`.venv`)

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Windows (Prompt de Comando / CMD):**
```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

> Quando o ambiente estiver ativo, o prefixo `(.venv)` aparecerá no início da linha do terminal.

### Passo 3 — Instalar as dependências

```bash
pip install -r requirements.txt
```

---

## 3. Configuração do LLM no arquivo `.env`

> Se quiser testar primeiro **sem configurar chave de API**, pule direto para a [Seção 4](#4-como-executar-a-aplicação) e utilize o modo **`MOCK_OFFLINE`** na barra lateral.

### Passo 1 — Criar o arquivo `.env` a partir do modelo

**Windows (PowerShell ou CMD):**
```powershell
copy .env.example .env
```

**Linux / macOS:**
```bash
cp .env.example .env
```

> O arquivo `.env` já está listado no `.gitignore` e **nunca** é enviado ao GitHub.

### Passo 2 — Preencher a chave do provedor desejado

Abra o arquivo `.env` em qualquer editor de texto e preencha **apenas uma** das opções abaixo. Quando o seletor de provedor na interface estiver em **`Auto`**, a aplicação escolhe automaticamente na seguinte ordem de prioridade:

| Prioridade | Provedor | Variável obrigatória | Variável de modelo (opcional) | Modelo padrão |
| :---: | --- | --- | --- | --- |
| **1** | **OpenRouter** *(Recomendado)* | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL` | `google/gemini-2.5-flash` |
| **2** | **Gateway customizado** *(Ollama, LiteLLM, Azure, vLLM)* | `LLM_BASE_URL` + `LLM_API_KEY` | `LLM_MODEL` | `gpt-4o-mini` |
| **3** | **OpenAI (direto)** | `OPENAI_API_KEY` | `OPENAI_MODEL` | `gpt-4o-mini` |
| **4** | **Google Gemini (direto)** | `GEMINI_API_KEY` *(ou `GOOGLE_API_KEY`)* | `GEMINI_MODEL` | `gemini-2.5-flash` |

#### Exemplos prontos de `.env`

**Opção A — OpenRouter (Recomendado — permite trocar entre Gemini, GPT e Claude pela interface):**
```dotenv
OPENROUTER_API_KEY=sk-or-v1-sua-chave-aqui
OPENROUTER_MODEL=google/gemini-2.5-flash
```
*(Chave obtida em [openrouter.ai/keys](https://openrouter.ai/keys).)*

**Opção B — OpenAI direto:**
```dotenv
OPENAI_API_KEY=sk-proj-sua-chave-aqui
OPENAI_MODEL=gpt-4o-mini
```

**Opção C — Google Gemini direto:**
```dotenv
GEMINI_API_KEY=AIzaSy-sua-chave-aqui
GEMINI_MODEL=gemini-2.5-flash
```
*(Chave obtida no [Google AI Studio](https://aistudio.google.com/apikey).)*

**Opção D — Gateway OpenAI-compatible (ex.: LiteLLM, Ollama, vLLM, Azure):**
```dotenv
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=llama3.1
```

> **Dica:** Na barra lateral de cada etapa, você também pode trocar o provedor e o modelo ao vivo (inclusive escolher modelos diferentes para o **Redator** e o **Auditor** na Etapa 3). Após editar o `.env`, reinicie o Streamlit (`Ctrl+C` e rode novamente) para garantir que as novas variáveis sejam carregadas.

---

## 4. Como Executar a Aplicação

Com o ambiente `.venv` ativado, execute:

```bash
streamlit run app.py
```

A aplicação abrirá automaticamente no navegador em **`http://localhost:8501`**.

---

## 5. Roteiro de Uso (Fluxo Ponta a Ponta)

Use o menu lateral do Streamlit para navegar pelas 4 telas na ordem abaixo:

1. **Capa Executiva (`app.py`)**
   - Mostra em tempo real o status do pipeline na pasta `data/` (se cada etapa está usando mock ou dado gerado ao vivo) e a matriz de cobertura dos 3 motores sobre os 5 blocos contratuais.
2. **Etapa 1 — Ingestão e Extração (`1_Ingestao_Extracao`)**
   - Escolha `MOCK_OFFLINE` ou `LLM_REAL` na barra lateral.
   - Clique em **"Gerar e Carregar Caso IMOVEL-PB-0042"** (ou faça upload manual de PDFs).
   - O sistema gera os 3 PDFs sintéticos em `data/pdfs_sinteticos/`, extrai o JSON validado em `data/01_extracao.json`, destaca as citações literais por página e exibe os cards de alerta (IPTU vencido, Hipoteca `Av. 04`, quebra de SLA da GRERJ `< 5` dias úteis e titularidade de terceiro).
3. **Etapa 2 — Auditoria e EAP (`2_Auditoria_e_EAP`)**
   - Carrega automaticamente `data/01_extracao.json` (ou o mock se a Etapa 1 ainda não tiver sido rodada).
   - Ajuste, se desejar, a **Área da Poligonal de Campo** (padrão `13.280,0 m²`) e a **Tolerância legal** (padrão `5,0%`) na barra lateral e execute a auditoria.
   - Gera `data/02_auditoria_plano.json` com parecer `BLOQUEADO`, divergência determinística de `+6,24%`, tabela de inconsistências, checklist faltante e Mini-EAP com caminho crítico.
4. **Etapa 3 — Geração Validada (`3_Geracao_Validada`)**
   - Carrega os resultados das Etapas 1 e 2 e gera a minuta técnica + relatório de auditoria de grounding (`data/03_minuta_auditada.json`) + arquivo Word pronto para download (`data/Relatorio_IMOVEL-PB-0042.docx`).
   - Ative o toggle **"Simular Alucinação"** para injetar afirmações falsas propositais e observar o Auditor bloquear automaticamente a minuta e a exportação `.docx`, destacando exatamente os trechos sem lastro.
   - Utilize o painel *Human-in-the-Loop* (`OAB`, `CREA/CAU`, `PMP`) para registrar aprovações formais.

> **Resetar entre apresentações:** Cada página possui botão de reset na barra lateral para apagar os arquivos gerados em `data/` (`01_extracao.json`, `02_auditoria_plano.json`, `03_minuta_auditada.json`, `.docx`) sem afetar os arquivos `data/mock_*.json`.

---

## 6. Estrutura do Projeto

```text
poc-regularizacao-ia/
├── app.py                              # Capa executiva + status do pipeline em tempo real
├── schemas.py                          # Contrato único de dados (Pydantic v2) compartilhado
├── requirements.txt                    # Dependências Python
├── .env.example                        # Modelo de configuração de chaves LLM (copiar para .env)
├── pages/                              # Páginas do Streamlit
│   ├── 1_Ingestao_Extracao.py          # Etapa 1 — Ingestão, triagem e extração com citações
│   ├── 2_Auditoria_e_EAP.py            # Etapa 2 — Auditoria híbrida e Mini-EAP
│   └── 3_Geracao_Validada.py           # Etapa 3 — Redator, Auditor de Grounding, HITL e .docx
├── src_demo1/                          # Motor da Etapa 1 (PDFs sintéticos, pypdf, extrator, validações)
├── src_demo2/                          # Motor da Etapa 2 (tools determinísticas Python + agente auditor)
├── src_demo3/                          # Motor da Etapa 3 (pipeline multi-agente, grounding, exportador .docx)
├── data/                               # Dados compartilhados entre etapas (saídas de execução são ignoradas no git)
│   ├── mock_01_extracao.json           # Mock validado da Etapa 1
│   └── mock_02_auditoria_plano.json    # Mock validado da Etapa 2
├── tests/                              # Suíte automatizada (38 testes unitários)
│   ├── test_demo1.py
│   ├── test_demo2.py
│   └── test_demo3.py
└── docs/                               # Planos técnicos de arquitetura de cada frente
```

---

## 7. Executar os Testes Automatizados

Com o `.venv` ativado, você pode validar toda a suíte local (sem precisar de chave de API):

```bash
python -m unittest discover -s tests -v
```

---

## 8. Solução de Problemas Comuns

- **Windows PowerShell bloqueia a ativação do `.venv` (`Activate.ps1 cannot be loaded`):**
  Execute uma única vez no PowerShell e tente ativar novamente:
  ```powershell
  Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
  ```
- **Ubuntu/Debian retorna erro `ensurepip is not available` ao criar o `.venv`:**
  Instale o pacote `venv` do sistema e recrie o ambiente:
  ```bash
  sudo apt update && sudo apt install -y python3-venv
  python3 -m venv .venv
  ```
- **Modo `LLM_REAL` acusa chave ausente ou erro de autenticação:**
  - Confirme que o arquivo se chama exatamente `.env` (na raiz do projeto) e não `.env.txt`.
  - Não deixe espaços extras ao redor do `=` nem aspas desnecessárias na chave.
  - Reinicie o `streamlit run app.py` após salvar o `.env`.
  - Caso a API esteja indisponível durante uma demonstração, use o botão de contingência na própria tela para reexecutar em `MOCK_OFFLINE`.
- **Porta `8501` já está em uso:**
  Inicie em outra porta:
  ```bash
  streamlit run app.py --server.port 8502
  ```
