# Implementation Plan — Frente 1 (`demo_01_ingestao`)

## 1. Objective & Scope

Implement **Etapa 1 — Ingestão Multimodal, Triagem e Extração Estruturada com Rastreabilidade** for the `poc-regularizacao-ia` repository ([frente_1_ingestao.md](../prompts_paralelos/frente_1_ingestao.md)), strictly conforming to the shared Pydantic v2 data contract in [schemas.py](../schemas.py) (without modifying `schemas.py` or `requirements.txt`) so downstream outputs seamlessly feed Fronts 2 and 3 via `data/01_extracao.json`.

---

## 2. Agreed Design Decisions

All key architectural trade-offs were aligned during the design review:

| Area | Agreed Decision |
| --- | --- |
| **LLM Abstraction (`LLM_REAL`)** | **OpenRouter-first** (`OPENROUTER_API_KEY` -> `https://openrouter.ai/api/v1`) via a single unified OpenAI-compatible client (`openai.OpenAI(base_url=..., api_key=...)`) with **zero new dependencies**. Automatically falls back to `LLM_BASE_URL` + `LLM_API_KEY`, direct `OPENAI_API_KEY`, or `GEMINI_API_KEY` / `GOOGLE_API_KEY` (via Google's OpenAI-compatible endpoint). Loads `.env` via `python-dotenv` and exposes a sidebar model selector (curated OpenRouter models + custom model ID). |
| **`LLM_REAL` Error Handling** | Never silently downgrade. Show a clear error banner (missing key, quota, network, or parsing error) with a **one-click button** to re-run in `MOCK_OFFLINE`. |
| **`MOCK_OFFLINE` Engine** | Perform real `pypdf` text extraction followed by deterministic regex/heuristic parsing so all extracted fields and literal page citations genuinely originate from the PDF pages (works for synthetic PDFs and degrades gracefully on custom uploads). |
| **Manual Upload Edge Cases** | Keep `schemas.py` untouched. Flag empty-text/scanned PDFs as `legivel=False` with an alert. If a manual upload lacks a valid `MATRICULA` (required by `ExtracaoOutput`), render a partial triage & text preview in the UI with a clear validation message **without** overwriting `data/01_extracao.json`. |
| **Date Reference & Business Days** | Generate synthetic PDF dates dynamically relative to `date.today()` (accepting an optional `data_referencia: date` parameter for deterministic tests). Count business days using Mon–Fri (`weekday() < 5`), no extra holiday library. |
| **Deterministic Post-Validator & Citation Audit** | Run a single shared Python post-validator in **both** `LLM_REAL` and `MOCK_OFFLINE` modes: always recompute/override `validade_ok`, `dias_uteis_ate_vencimento`, `sla_alerta`, `mensagem_sla`, and standard alerts; verify every `CitacaoFonte.trecho_literal` against the extracted text of `pagina` and surface a verification badge in the UI. |
| **UI Persistence & Flow** | **1-click live flow**: clicking *"Gerar e Carregar Caso IMOVEL-PB-0042"* generates the 3 synthetic PDFs, immediately runs extraction in the active mode, and auto-saves `data/01_extracao.json`. Include a sidebar reset button to delete `data/01_extracao.json` between rehearsals. |
| **Visual Presentation** | Side-by-side layout: per-page PDF text viewer with inline HTML `<mark>` highlighting of extracted citations, PDF metadata + download buttons, triaged documents table, structured JSON + expandable citations per page (with verification badge), and **4 executive alert cards** (3 red mandatory alerts + 1 amber card for third-party ownership). |
| **Testing & Verification** | Comprehensive Python stdlib `unittest` suite (no changes to `requirements.txt`) + `.venv` setup + CLI & Streamlit smoke verification. |

---

## 3. Architecture & Data Flow

```mermaid
flowchart TD
    A["Synthetic Generator (fpdf2)\nsrc_demo1/gerar_docs_sinteticos.py"] -->|"3 PDFs in data/pdfs_sinteticos/"| C
    B["Manual PDF Upload\n(Streamlit file_uploader)"] --> C
    C["PDF Reader (pypdf)\nsrc_demo1/pdf_reader.py"] -->|"Per-page text, metadata, legivel"| D{"Execution Mode"}
    D -->|"MOCK_OFFLINE"| E["Deterministic Regex Parser\nsrc_demo1/extrator.py"]
    D -->|"LLM_REAL\n(OpenRouter / OpenAI / Gemini\nvia unified OpenAI-compatible client)"| F["Structured Output Adapter\nsrc_demo1/extrator.py"]
    F -->|"Key missing / API error"| G["Visible Error Banner\n+ 1-Click Switch to MOCK_OFFLINE"]
    E --> H{"Has valid MATRICULA?"}
    F --> H
    H -->|"No (partial manual upload)"| I["UI Partial Triage Preview\n(do not overwrite 01_extracao.json)"]
    H -->|"Yes"| J["Shared Deterministic Post-Validator\nsrc_demo1/validacoes.py"]
    J -->|"Recompute validade_ok, SLA,\nstandard alerts & verify citations"| K["Validated ExtracaoOutput\n(schemas.py)"]
    K -->|"salvar_json()"| L["data/01_extracao.json"]
    K --> M["pages/1_Ingestao_Extracao.py\n(4 Alert Cards + Side-by-Side Viewer)"]
```

---

## 4. Detailed File-by-File Plan

### 4.1 New Package: `src_demo1/`

#### [NEW] `src_demo1/__init__.py`
Exports primary symbols (`gerar_pdfs_caso_imovel_pb_0042`, `executar_extracao`, `ResultadoIngestao`, `ConfiguracaoLLM`, `resolver_configuracao_llm`, `detectar_provedores_disponiveis`, etc.) for clean imports from `pages/1_Ingestao_Extracao.py` and tests.

---

#### [NEW] `src_demo1/gerar_docs_sinteticos.py`
Generates 3 realistic, well-formatted Brazilian legal/fiscal PDFs in `data/pdfs_sinteticos/` using `fpdf2` for case `IMOVEL-PB-0042` (`Duque de Caxias - RJ`):

- **API**:
  - `PDF_OUTPUT_DIR = DATA_DIR / "pdfs_sinteticos"`
  - `gerar_pdfs_caso_imovel_pb_0042(output_dir: Path = PDF_OUTPUT_DIR, data_referencia: Optional[date] = None) -> list[Path]`
  - CLI entrypoint (`if __name__ == "__main__":`) for standalone execution.
- **Portable Typography**:
  - Detect system TrueType font (`DejaVuSans.ttf` / `DejaVuSans-Bold.ttf` on Linux) for full UTF-8 rendering (`m²`, `nº`, `ç`, `ã`, `—`), with automatic fallback to built-in `Helvetica` + Latin-1 normalization so the script works identically across Linux, macOS, and Windows.
- **Dynamic Reference Dates** (anchored to `ref = data_referencia or date.today()`):
  - **Matrícula**: issued `ref - timedelta(days=14)`, validity `emissao + timedelta(days=30)` (valid).
  - **Certidão IPTU**: issued `ref - timedelta(days=210)`, validity `emissao + timedelta(days=180)` (expired 30 days ago).
  - **Guia GRERJ**: issued `ref - timedelta(days=2)` (or previous business day), due date computed via `adicionar_dias_uteis(ref, 3)` so `dias_uteis_ate_vencimento` is **always exactly 3** on `ref` (violating SLA `< 5` business days).
- **Document Contents & Layout**:
  1. `01_Matricula_18450_IMOVEL-PB-0042.pdf` (**2 pages**):
     - Institutional cartório header (`2º OFÍCIO DE REGISTRO DE IMÓVEIS DE DUQUE DE CAXIAS - RJ`), Livro 2 — Registro Geral, Matrícula `18.450`, Referência do Ativo `IMOVEL-PB-0042` (`Terreno Urbano/Industrial - Estação de Válvulas / Apoio Operacional`).
     - **Page 1**: `IMÓVEL: Terreno urbano com área total de 12.500,00 m², situado no Município de Duque de Caxias - RJ`, confrontações/metadados realistas, `R. 01` proprietária atual `Indústria Metalúrgica Guanabara Ltda.`, observação expressa de posse/promessa: *"Imóvel ocupado com base em Instrumento Particular de Promessa de Compra e Venda não averbado na matrícula."* + certidão de inteiro teor com data de emissão e validade (30 dias).
     - **Page 2**: Histórico de averbações (`Av. 02`, `Av. 03` e destaque para `Av. 04 - HIPOTECA: Constituída hipoteca em favor do Banco Regional de Fomento S.A., sem averbação de cancelamento ou quitação.`), assinatura/selo cartorial fictício.
  2. `02_Certidao_IPTU_IMOVEL-PB-0042.pdf` (**1 page**):
     - Header `PREFEITURA MUNICIPAL DE DUQUE DE CAXIAS - SECRETARIA DE FAZENDA`, Certidão Fiscal Imobiliária / IPTU vinculada ao `IMOVEL-PB-0042` / Matrícula `18.450`.
     - Explicit fields: `Data de Emissão: DD/MM/AAAA`, `Validade: 180 dias`, `Data de Validade: DD/MM/AAAA`, `Situação Fiscal: CONSTA DÉBITO DE IPTU EM ABERTO referente ao exercício anterior.`
  3. `03_Guia_GRERJ_IMOVEL-PB-0042.pdf` (**1 page**):
     - Header `TRIBUNAL DE JUSTIÇA DO ESTADO DO RIO DE JANEIRO - GRERJ (Guia de Recolhimento Eletrônico - Emolumentos Cartorários)`, vinculada ao `IMOVEL-PB-0042` / Matrícula `18.450`.
     - Explicit fields: `Tipo: GRERJ - Emolumentos Cartorários`, `Valor Total: R$ 1.850,00`, `Data de Emissão: DD/MM/AAAA`, `Vencimento: DD/MM/AAAA`, `Linha Digitável / Código de Barras` (44 digits incorporating `YYYYMMDD` and `185000`) + rendered visual barcode bars via `fpdf2` rectangles for presentation polish.

---

#### [NEW] `src_demo1/pdf_reader.py`
Encapsulates raw PDF ingestion via `pypdf` for both local `Path` files and uploaded Streamlit `bytes` buffers:

- **Dataclasses**:
  - `PaginaPDF(numero: int, texto: str)` (1-indexed page number)
  - `DocumentoPDFBruto(arquivo: str, caminho: Optional[Path], tamanho_bytes: int, total_paginas: int, paginas: list[PaginaPDF], legivel: bool, erro_leitura: Optional[str] = None, conteudo_bytes: Optional[bytes] = None)`
- **Behavior**:
  - Uses `pypdf.PdfReader` (`BytesIO` or file path).
  - Extracts text page by page (`page.extract_text() or ""`).
  - Determines `legivel`: `True` if non-whitespace extracted text across all pages meets a minimal threshold (e.g., `>= 20` characters) and no `pypdf` read exception occurred; otherwise `False` (handling scanned/image-only or corrupted PDFs cleanly).

---

#### [NEW] `src_demo1/validacoes.py`
Pure, 100% deterministic Python validation, date arithmetic, and citation verification layer — **never delegated to the LLM**:

- **Business-Day & Date Utilities**:
  - `adicionar_dias_uteis(data_inicio: date, dias_uteis: int) -> date` — advances Mon–Fri days (`weekday() < 5`).
  - `contar_dias_uteis(data_referencia: date, data_alvo: date) -> int` — counts Mon–Fri days strictly between `data_referencia` and `data_alvo` (positive when future, `0` when same day, negative when overdue). Guaranteed invariant: `contar_dias_uteis(ref, adicionar_dias_uteis(ref, 3)) == 3` for every calendar day `ref` (including weekends!).
- **Deterministic Certificate & Document Validity**:
  - `validar_validade_documento(doc: DocumentoTriado, data_referencia: date, prazo_certidao_dias: int = 180) -> DocumentoTriado`:
    - For `CERTIDAO_FISCAL_IPTU`: if `data_validade` is missing but `data_emissao` exists, computes `data_validade = data_emissao + timedelta(days=prazo_certidao_dias)`. Sets `validade_ok = (data_validade >= data_referencia)` (and also checks `(data_referencia - data_emissao).days <= prazo_certidao_dias` when `data_emissao` is present). Adds a standardized expiration alert with exact age in days when `validade_ok` is `False` (deduplicated).
    - For other document types with `data_validade`: sets `validade_ok = (data_validade >= data_referencia)`.
    - If `not doc.legivel`: ensures `validade_ok = False` and appends an unreadability alert.
- **Deterministic Payment Guide SLA**:
  - `validar_sla_guia(guia: GuiaPagamento, data_referencia: date, sla_minimo: int = 5) -> GuiaPagamento`:
    - Recomputes `dias_uteis_ate_vencimento = contar_dias_uteis(data_referencia, guia.data_vencimento)`.
    - Sets `sla_minimo_dias_uteis = sla_minimo`.
    - Sets `sla_alerta = dias_uteis_ate_vencimento < sla_minimo`.
    - Generates deterministic `mensagem_sla` (distinguishing overdue `< 0`, due today `0`, SLA breach `1..4`, and compliant `>= 5`).
    - Syncs corresponding SLA alert onto the matching `GUIA_PAGAMENTO` entry in `documentos`.
- **Ownership & Onus Guardrails**:
  - Deterministically verifies `titularidade_petrobras` (True only if `"petrobras"` or `"petróleo brasileiro"` appears in `proprietario_registrado.lower()`).
  - Ensures standard alerts exist on the `MATRICULA` document when `titularidade_petrobras is False` or any `onus.ativo is True`.
- **Literal Citation Verification**:
  - `StatusCitacao(citacao: CitacaoFonte, verificada: bool, motivo: Optional[str])`
  - `verificar_citacao(citacao: CitacaoFonte, docs_brutos: dict[str, DocumentoPDFBruto]) -> StatusCitacao`:
    - Checks that `citacao.arquivo` exists in ingested PDFs, `1 <= citacao.pagina <= total_paginas`, and whitespace/case-normalized `trecho_literal` appears in that exact page's extracted text.
  - `aplicar_validacoes_deterministicas(extracao: ExtracaoOutput, docs_brutos: list[DocumentoPDFBruto], data_referencia: Optional[date] = None) -> tuple[ExtracaoOutput, dict[str, StatusCitacao]]`.

---

#### [NEW] `src_demo1/extrator.py`
Unified extraction orchestrator supporting `MOCK_OFFLINE` and `LLM_REAL` via a **single OpenRouter-first OpenAI-compatible client**:

- **Environment & Provider Resolution** (loads `.env` via `dotenv.load_dotenv()`):
  - `ConfiguracaoLLM(provedor: str, base_url: str, api_key: str, modelo: str, extra_headers: dict[str, str])`
  - `detectar_provedores_disponiveis() -> dict[str, bool]` returning availability for `openrouter`, `custom`, `openai`, `gemini`.
  - Priority order when `provedor="auto"`:
    1. **OpenRouter (Primary):** `OPENROUTER_API_KEY` -> `base_url="https://openrouter.ai/api/v1"`, default model `OPENROUTER_MODEL` (`"google/gemini-2.5-flash"`), headers `{"HTTP-Referer": ..., "X-Title": "PoC Regularizacao Fundiaria IA"}`.
    2. **Custom Gateway Override:** `LLM_API_KEY` + `LLM_BASE_URL` -> model `LLM_MODEL` (enables Azure/Ollama/vLLM/LiteLLM Proxy with zero code change).
    3. **Direct OpenAI fallback:** `OPENAI_API_KEY` -> `base_url="https://api.openai.com/v1"`, default model `OPENAI_MODEL` (`"gpt-4o-mini"`).
    4. **Direct Gemini fallback:** `GEMINI_API_KEY` or `GOOGLE_API_KEY` -> Google's OpenAI-compatible endpoint `base_url="https://generativelanguage.googleapis.com/v1beta/openai/"`, default model `GEMINI_MODEL` (`"gemini-2.5-flash"`).
  - Curated OpenRouter model presets for the UI dropdown:
    - `google/gemini-2.5-flash` (default — fast, cost-effective, strong structured outputs)
    - `openai/gpt-4o-mini`
    - `anthropic/claude-3.5-haiku`
    - `anthropic/claude-sonnet-4`
    - Plus a **"Modelo customizado"** text input so any OpenRouter model ID can be tested live.
- **Result Wrapper & Explicit Error Types**:
  - `ErroConfiguracaoLLM(RuntimeError)` — missing key or invalid provider config.
  - `ErroExecucaoLLM(RuntimeError)` — API/network/rate-limit/schema error in `LLM_REAL`.
  - `ResultadoIngestao` (dataclass):
    - `extracao: Optional[ExtracaoOutput]` (`None` only when manual upload lacks a valid Matrícula)
    - `documentos_brutos: list[DocumentoPDFBruto]`
    - `documentos_triados_parciais: list[DocumentoTriado]` (populated even when Matrícula is missing so UI renders partial triage!)
    - `status_citacoes: list[StatusCitacao]`
    - `erro_contrato: Optional[str]` (explains missing Matrícula when `extracao is None`)
    - `provedor_usado: Optional[str]`
    - `modelo_usado: Optional[str]`
- **`MOCK_OFFLINE` Deterministic Parser**:
  - Classifies each `DocumentoPDFBruto` by content keywords (and filename hints): `MATRICULA`, `CERTIDAO_FISCAL_IPTU`, `GUIA_PAGAMENTO`, `ESCRITURA`, `OUTRO`.
  - Extracts dates (`DD/MM/YYYY` and `YYYY-MM-DD`), monetary values (`R$ 1.850,00` -> `1850.0`), area (`12.500,00 m²` -> `12500.0`), matrícula number, cartório, município/UF, `imovel_id` (`IMOVEL-[A-Z0-9-]+`), `nome_ativo`, registered owner, unrecorded promise note, active encumbrances (`Av. XX` + hipoteca/penhora/servidão + credor + check for absence of baixa/cancelamento), IPTU debt status, GRERJ type, and 44-digit barcode directly from the `pypdf` page texts.
  - Selects **real literal lines/sentences** from the matching page text to populate every `CitacaoFonte` (`arquivo`, `pagina`, `trecho_literal`), guaranteeing 100% verified citations!
  - If a manual upload batch has no `MATRICULA` (or unreadable Matrícula where `area_m2` cannot be extracted), returns `ResultadoIngestao(extracao=None, documentos_triados_parciais=..., erro_contrato=...)` instead of fabricating dummy values.
- **`LLM_REAL` Unified OpenAI-Compatible Structured Outputs Adapter**:
  - Builds a structured prompt containing every PDF's filename, page count, legibility flag, and page-delimited raw text (`=== ARQUIVO: ... | PÁGINA 1 === ...`), instructing the LLM to:
    - Triage every PDF strictly into the enum types.
    - Quote **verbatim substrings** from the exact page for every `CitacaoFonte.trecho_literal`.
    - Extract raw factual dates (`YYYY-MM-DD`), values, owner, encumbrances, and observations without guessing missing documents.
  - **Defensive Structured Output Bridge (OpenRouter + multi-provider resilience)**:
    - Define a clean internal Pydantic DTO (`ExtracaoLLMDTO`) using ISO date strings (`YYYY-MM-DD`), no `default_factory`, and `matricula: Optional[DadosMatriculaDTO]` so the LLM can honestly report when a manual upload lacks a Matrícula.
    - Send `client.chat.completions.create(model=..., messages=[...], response_format={"type": "json_schema", "json_schema": {"name": "extracao_fundiaria", "strict": False, "schema": ExtracaoLLMDTO.model_json_schema()}}, temperature=0)` — with graceful single retry using `response_format={"type": "json_object"}` + schema-in-prompt if a custom OpenRouter upstream model rejects `json_schema`.
    - Defensive JSON parsing: strip accidental markdown ```` ```json ... ``` ```` fences before validating with `ExtracaoLLMDTO.model_validate_json(...)`.
    - Converts `ExtracaoLLMDTO` -> `schemas.ExtracaoOutput` (setting `modo_execucao="LLM_REAL"`, `gerado_em=datetime.now()`), or returns partial triage if `matricula is None`.
- **Shared Post-Processing**:
  - Both `MOCK_OFFLINE` and `LLM_REAL` funnel through `aplicar_validacoes_deterministicas(...)` before returning `ResultadoIngestao`.

---

#### [NEW] `.env.example`
Minimal template documenting `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` (default `google/gemini-2.5-flash`), plus optional direct `OPENAI_API_KEY`, `GEMINI_API_KEY`, and `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` overrides.

---

### 4.2 Streamlit Page: `pages/1_Ingestao_Extracao.py`

Replaces the current starter stub in [1_Ingestao_Extracao.py](../pages/1_Ingestao_Extracao.py) with an executive-grade interface consistent with [app.py](../app.py):

1. **Sidebar Controls**:
   - Mode selector: `MOCK_OFFLINE` vs `LLM_REAL` (defaulting to `MOCK_OFFLINE` when no API key is detected, showing live configuration status for `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `LLM_BASE_URL`).
   - When `LLM_REAL` is selected:
     - Endpoint selector (`Auto (OpenRouter primeiro)`, `OpenRouter`, `OpenAI`, `Gemini`, `Custom Gateway`).
     - Model selector dropdown with curated OpenRouter models (`google/gemini-2.5-flash`, `openai/gpt-4o-mini`, `anthropic/claude-3.5-haiku`, `anthropic/claude-sonnet-4`, `Custom...`) + custom model text input.
   - Reference date indicator (`date.today()`) + SLA threshold indicator (`5 dias úteis`).
   - Demo utility: **"🗑️ Resetar `01_extracao.json`"** button (clears `data/01_extracao.json` and `st.session_state` for clean live rehearsals) + status badge of `data/01_extracao.json`.
2. **Primary Action Bar (Top of Page)**:
   - Prominent primary button: **"⚡ Gerar e Carregar Caso IMOVEL-PB-0042"** — 1-click flow:
     1. Generates the 3 PDFs in `data/pdfs_sinteticos/`.
     2. Executes `executar_extracao(...)` in the active mode.
     3. Saves valid `ExtracaoOutput` via `salvar_json(resultado, FILE_01_EXTRACAO)`.
     4. Persists state in `st.session_state` so UI interactions remain instant across reruns.
   - Expandable / adjacent **"📤 Upload Manual de PDFs"** (`st.file_uploader(..., type=["pdf"], accept_multiple_files=True)`) + **"Executar Extração nos PDFs Enviados"** button.
   - **Error Recovery UX**: if `LLM_REAL` raises `ErroConfiguracaoLLM` or `ErroExecucaoLLM`, displays a clear `st.error(...)` explaining the exact cause alongside a 1-click button **"🔁 Executar agora em modo MOCK_OFFLINE"** (keeping the loaded PDFs intact).
   - **Persistence on Reload**: if `st.session_state` is empty on page load and `FILE_01_EXTRACAO` exists on disk, automatically loads and displays it (and matches PDFs in `data/pdfs_sinteticos/` if present).
3. **Executive Alert Cards (4 Columns)**:
   - Custom HTML/CSS styled cards (dark/light theme safe with high-contrast red/amber/green accents):
     1. **🔴 Certidão IPTU Vencida / Débito** (red when `validade_ok=False` or IPTU debt alert, green when valid)
     2. **🔴 Ônus Real Ativo (Hipoteca Av. 04)** (red when `onus_ativos` has any `ativo=True`, green when none)
     3. **🔴 Quebra de SLA Financeiro (< 5 dias úteis)** (red when `guia_pagamento.sla_alerta=True`, green when compliant, neutral when no guide)
     4. **🟠 Titularidade em Nome de Terceiro** (amber when `titularidade_petrobras=False`, green when `True`)
   - Summary KPI row below cards: `Imóvel ID`, `Matrícula nº`, `Área Registrada (m²)`, `Docs Triados`, `Citações Verificadas (X/Y)`, `Modo / Modelo`.
4. **Side-by-Side Workspace (2 Balanced Columns)**:
   - **Left Column — Documentos PDF Brutos & Rastreabilidade Visual**:
     - Tabs (one per ingested PDF):
       - Metadata strip: filename, pages, size (KB), legibility badge (`Legível` / `Ilegível`), `st.download_button` for the actual PDF file.
       - Per-page containers (`Página 1`, `Página 2`, ...): renders extracted text inside a styled scrollable box with **inline HTML `<mark>` highlighting** for every `CitacaoFonte.trecho_literal` referencing that file & page (escaping HTML safely before applying highlight spans).
   - **Right Column — Triagem, Citações Expansíveis e Contrato JSON**:
     - **Tabela de Documentos Triados** (`st.dataframe` with arquivo, tipo, pertence ao imóvel, legível, emissão, validade, status validade, nº alertas).
     - **Dados Extraídos da Matrícula & Guia GRERJ** (structured summary metrics + list of active encumbrances).
     - **Citações Expansíveis por Página** (`st.expander` grouped by document & page showing each `trecho_literal`, associated field/entity, and deterministic verification badge `✅ Trecho confirmado na pág. X` vs `⚠️ Trecho aproximado`).
     - **Contrato JSON Validado (`data/01_extracao.json`)**: `st.json(extracao.model_dump(mode="json"))` + download JSON button + confirmation caption pointing to Page 2 (`2_Auditoria_e_EAP.py`).

---

### 4.3 Downstream Contract Compatibility Check (`schemas.py` -> Fronts 2 & 3)

| Field in `ExtracaoOutput` | Generated Value (`IMOVEL-PB-0042`) | Downstream Usage (Fronts 2 & 3) |
| --- | --- | --- |
| `imovel_id` | `"IMOVEL-PB-0042"` | Header & report identity across Fronts 2 & 3 |
| `matricula.numero` | `"18.450"` | Evidence in `INC-01` & Grounding check |
| `matricula.area_m2` | `12500.0` | Divergência `(+6.24%)` vs `13280.0 m²` in Demo 2 |
| `matricula.proprietario_registrado` | `"Indústria Metalúrgica Guanabara Ltda."` | `INC-02` & Grounding check |
| `matricula.titularidade_petrobras` | `False` | Triggers `INC-02` (dominial block) |
| `matricula.observacao_posse` | Promessa de compra e venda não averbada | Diagnostic narrative in Demo 2 & 3 |
| `matricula.onus_ativos[0]` | `Av. 04`, `Hipoteca`, `Banco Regional de Fomento S.A.`, `ativo=True`, `pagina=2` | Triggers `INC-02`, checklist & EAP `2.1` |
| `documentos[IPTU].validade_ok` | `False` (issued 210d ago, validity 180d) + débito alert | Triggers `INC-03`, checklist & EAP `1.2` |
| `guia_pagamento` | `valor_brl=1850.0`, `dias_uteis_ate_vencimento=3`, `sla_minimo_dias_uteis=5`, `sla_alerta=True` | Triggers `INC-04`, checklist & EAP `1.1` |

---

### 4.4 Automated Test Suite: `tests/test_demo1.py`

Using Python standard library `unittest` (zero additions to `requirements.txt`):

1. **Synthetic PDF Generation & Round-Trip (`TestGeracaoPDFs`)**:
   - Generates all 3 PDFs into a `tempfile.TemporaryDirectory` with fixed `data_referencia` (both weekday and weekend reference dates, e.g., `2026-11-29` Sunday and `2026-12-02` Wednesday).
   - Asserts exact filenames, page counts (`2`, `1`, `1`), non-empty text extracted via `pypdf`, and presence of key legal/fiscal terms (`12.500,00 m²`, `Av. 04`, `Banco Regional de Fomento S.A.`, `R$ 1.850,00`, `DÉBITO DE IPTU`).
2. **Deterministic Rules (`TestValidacoesDeterministicas`)**:
   - Tests `adicionar_dias_uteis` & `contar_dias_uteis` across weekdays, Fridays, Saturdays, Sundays, overdue dates (`< 0`), due today (`0`), boundary `4` vs `5` business days.
   - Tests `validar_validade_documento` for expired cert (210 days -> `validade_ok=False`), valid cert (30 days -> `validade_ok=True`), missing `data_validade` derived from `data_emissao + 180d`, and `legivel=False`.
   - Tests `validar_sla_guia` overriding an intentionally wrong LLM value (e.g., LLM says `dias_uteis=10, sla_alerta=False` while `data_vencimento` is 3 business days away -> post-validator forces `3` and `True`).
   - Tests `verificar_citacao` matching verbatim substrings, whitespace-normalized substrings, wrong page numbers, and hallucinated text.
3. **Offline End-to-End Pipeline (`TestExtratorOffline`)**:
   - Runs full `gerar_pdfs -> executar_extracao(modo="MOCK_OFFLINE") -> salvar_json -> carregar_extracao` round-trip.
   - Verifies strict Pydantic validation against `schemas.ExtracaoOutput`, every key domain value (`12500.0`, `Av. 04`, `validade_ok=False`, `dias_uteis_ate_vencimento=3`, `sla_alerta=True`), and `100%` verified literal citations.
4. **Manual Upload Edge Cases (`TestUploadEdgeCases`)**:
   - Empty/blank PDF (no text) -> `legivel=False` + alert.
   - Partial upload (only IPTU + GRERJ, no Matrícula) -> returns `extracao=None`, populated `documentos_triados_parciais`, clear `erro_contrato`, and does not write invalid JSON.
5. **Mocked `LLM_REAL` & Provider Resolution Tests (`TestExtratorLLMRealMocked`)**:
   - Provider resolution priority: `OPENROUTER_API_KEY` wins over direct keys in `auto` mode, falls back cleanly to `LLM_BASE_URL` / `OPENAI_API_KEY` / `GEMINI_API_KEY`, and raises `ErroConfiguracaoLLM` when no keys exist (no silent fallback).
   - Mocked OpenRouter client returning JSON (including a test case wrapped in ```` ```json ... ``` ```` fences) -> validates into `ExtracaoOutput`, sets `modo_execucao="LLM_REAL"`, and applies deterministic post-validator overrides.
   - Fallback retry from `json_schema` to `json_object` when a simulated custom OpenRouter model rejects strict `json_schema`.
   - Simulated API exception -> raises `ErroExecucaoLLM`.

---

## 5. Environment Setup & Verification Steps

1. Create local virtual environment `.venv` and install dependencies from [requirements.txt](../requirements.txt).
2. Run `python -m unittest discover -s tests -v` and confirm 100% passing tests.
3. Run standalone CLI smoke test: `python -m src_demo1.gerar_docs_sinteticos` and inspect generated PDFs in `data/pdfs_sinteticos/`.
4. Run Streamlit headless/startup smoke test (`AppTest` on [1_Ingestao_Extracao.py](../pages/1_Ingestao_Extracao.py) + startup check for [app.py](../app.py), ensuring `data/01_extracao.json` passes `schemas.carregar_extracao()`).
5. Verify [app.py](../app.py) and [2_Auditoria_e_EAP.py](../pages/2_Auditoria_e_EAP.py) detect `data/01_extracao.json` cleanly with zero contract errors.
