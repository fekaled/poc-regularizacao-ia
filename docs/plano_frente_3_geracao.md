# Implementation Plan — Frente 3 (`demo_03_geracao`)

## 1. Objective & Scope

Implement **Etapa 3 — Geração Controlada de Documentos Técnicos (Multi-Agente: Redator + Auditor de Grounding) com Governança Human-in-the-Loop** for the `poc-regularizacao-ia` repository ([frente_3_geracao.md](../prompts_paralelos/frente_3_geracao.md)), consuming upstream data from Fronts 1 and 2 (`carregar_extracao(usar_mock_se_ausente=True)` and `carregar_auditoria(usar_mock_se_ausente=True)`) and strictly conforming to the shared Pydantic v2 data contract in [schemas.py](../schemas.py).

### Branch Isolation Rules (`feat/demo-03-geracao`)

- **Allowed implementation targets:** [3_Geracao_Validada.py](../pages/3_Geracao_Validada.py), `src_demo3/`, and the isolated test file `tests/test_demo3.py`.
- **Forbidden modifications:** [schemas.py](../schemas.py), [app.py](../app.py), [.gitignore](../.gitignore), [.env.example](../.env.example), [requirements.txt](../requirements.txt), [mock_01_extracao.json](../data/mock_01_extracao.json), [mock_02_auditoria_plano.json](../data/mock_02_auditoria_plano.json), pages/packages of Fronts 1 and 2, and shared test files (`tests/__init__.py`, `tests/conftest.py`).
- **Dependencies:** Zero new external packages beyond [requirements.txt](../requirements.txt) (`streamlit`, `pydantic`, `python-docx`, `openai`, `python-dotenv`, `pandas`, plus Python stdlib `unittest`).

---

## 2. Agreed Design Decisions

All key architectural and governance trade-offs were aligned during the design review:

| Area | Agreed Decision |
| --- | --- |
| **Multi-Agent Architecture & Grounding Auditor** | **Hybrid Grounding Auditor**. In `LLM_REAL`, Agente 1 (Redator LLM) generates the 6-section Markdown draft, optional hallucination injection runs, Agente 2 (Auditor LLM) audits claims against JSONs 01 and 02, and a shared deterministic Python verifier cross-checks critical numbers, entities, and domain negations, merges findings, and enforces exact math and blocking rules. In `MOCK_OFFLINE`, Agente 1 renders a dynamic template-driven Markdown draft from JSONs 01 and 02 (never hardcoded to mock values) and the same deterministic verifier inspects the generated Markdown text. |
| **LLM Abstraction & Cross-Model Auditing (`LLM_REAL`)** | Mirror Frente 1 — **OpenRouter-first** (`OPENROUTER_API_KEY` -> `https://openrouter.ai/api/v1`) via a single unified OpenAI-compatible client (`openai.OpenAI(base_url=..., api_key=...)`) with automatic fallback to `LLM_BASE_URL` + `LLM_API_KEY`, direct `OPENAI_API_KEY`, or `GEMINI_API_KEY` / `GOOGLE_API_KEY` (via Google's OpenAI-compatible endpoint). Loads `.env` via `python-dotenv`. Shares one selected model by default with an **optional sidebar toggle for Cross-Model Auditing** (selecting an independent model for Agente 2). |
| **`LLM_REAL` Error Handling** | Never silently downgrade. Show a clear `st.error(...)` banner (missing key, quota, network, or schema parsing error) alongside a **1-click button** to re-run in `MOCK_OFFLINE`. |
| **Hallucination Simulation ("Simular Alucinação")** | **Deterministic post-Agent-1 in-section injection in both modes**. Programmatically injects 2 false claims directly inside Section 2 (*Situação Dominial e Fiscal* — false claim of `"ausência de ônus reais ou gravames impeditivos na matrícula"`) and Section 3 (*Análise Cartográfica* — fabricated area `"14.900,00 m²"`) before passing the draft to Agente 2, guaranteeing 100% reproducible live blocking and exact inline red highlighting. |
| **`.docx` Governance & Blocking Policy** | **Hard Governance Block**. When `aprovado_auditoria_automatica` is `False`, still persist `data/03_minuta_auditada.json` (recording the failed audit with `caminho_docx=None`), delete any stale `data/Relatorio_IMOVEL-PB-0042.docx` on disk (so [app.py](../app.py) accurately reflects no official `.docx` is ready), and disable the `.docx` download button (`disabled=True`) with a prominent red lock banner until 100% grounding passes. |
| **Human-in-the-Loop (HITL) Persistence & Sync** | **Live JSON + `.docx` Sync (Non-Blocking Download)**. Updating `OAB`, `CREA/CAU`, or `PMP` statuses (`PENDENTE`, `APROVADO`, `AJUSTE_SOLICITADO`) immediately persists to `data/03_minuta_auditada.json` and regenerates `data/Relatorio_IMOVEL-PB-0042.docx` (when grounding is approved) so the Word signature table reflects live statuses. Download stays enabled whenever grounding passes, displaying an explicit `X/3 aprovações humanas` badge. |
| **Word (`.docx`) Visual Polish** | **Executive Institutional Report** exported to `FILE_03_DOCX` (`data/Relatorio_IMOVEL-PB-0042.docx`) with institutional running header and footer (dynamic XML page numbers and grounding metadata), executive KPI summary grid, Markdown-to-DOCX parser for all 6 sections, styled color-coded **Tabela de Inconsistências**, **Tabela de Checklist Faltante**, **Tabela da EAP**, **Resumo da Auditoria de Grounding**, and **Quadro de Aprovações e Assinaturas (`OAB`, `CREA/CAU`, `PMP`)** with live HITL statuses and signature lines. |
| **Visual Presentation (`pages/3_Geracao_Validada.py`)** | **Executive 2-Column Workspace** mirroring Frente 1: top Grounding Audit Seal + KPI strip; Left column rendering the formatted 6-section Markdown draft with inline red `<mark>` highlighting on ungrounded excerpts (+ raw Markdown toggle); Right column housing the Grounding Evidence Table, interactive HITL panel, `.docx`/JSON download controls, and expandable `03_minuta_auditada.json` inspector; Sidebar with mode/provider/model controls (+ cross-model toggle), upstream source provenance badges, and a Reset button. |
| **Testing & Verification** | Standalone Python stdlib `unittest` suite in `tests/test_demo3.py` (no shared `tests/__init__.py` or `tests/conftest.py`, zero changes to [requirements.txt](../requirements.txt)) + `.venv` verification + `streamlit.testing.v1.AppTest` smoke check. |

---

## 3. Architecture & Data Flow

```mermaid
flowchart TD
    A["Upstream Inputs (schemas.py)\ncarregar_extracao() + carregar_auditoria()\n(Live JSONs 01/02 or mock_01/mock_02)"] --> B{"Execution Mode"}
    B -->|"MOCK_OFFLINE"| C["Agente 1: Dynamic Template Redator\nsrc_demo3/pipeline_geracao.py"]
    B -->|"LLM_REAL\n(OpenRouter / OpenAI / Gemini\nvia unified client)"| D["Agente 1: Redator LLM\nsrc_demo3/pipeline_geracao.py"]
    D -->|"Key missing / API error"| E["Visible Error Banner\n+ 1-Click Switch to MOCK_OFFLINE"]
    C --> F{"Simular Alucinação\nToggle Active?"}
    D --> F
    F -->|"Yes"| G["Post-Agent-1 In-Section Injector\nSec 2: ausência de ônus reais\nSec 3: 14.900,00 m²"]
    F -->|"No"| H{"Agente 2: Auditor de Grounding"}
    G --> H
    H -->|"MOCK_OFFLINE"| I["Deterministic Grounding Verifier\nsrc_demo3/grounding.py"]
    H -->|"LLM_REAL\n(Same or Cross-Model)"| J["Auditor LLM (RelatorioGroundingDTO)\n+ Deterministic Verifier & Reconciler"]
    I --> K["MinutaAuditadaOutput (schemas.py)\n+ 3 HITL Review Points (OAB, CREA/CAU, PMP)"]
    J --> K
    K -->|"Always salvar_json()"| L["data/03_minuta_auditada.json"]
    K --> M{"aprovado_auditoria_automatica\n== True?"}
    M -->|"No (Blocked)"| N["Hard Governance Block\ncaminho_docx = None\nRemove stale FILE_03_DOCX\nDisable .docx Download"]
    M -->|"Yes (100% Grounded)"| O["Executive Export (python-docx)\nsrc_demo3/exportador_docx.py\ndata/Relatorio_IMOVEL-PB-0042.docx"]
    O <-->|"Live HITL Status Updates\n(JSON + .docx Sync)"| P["pages/3_Geracao_Validada.py\n(Grounding Seal + 2-Column Workspace)"]
    N --> P
    L --> P
```

---

## 4. Detailed File-by-File Plan

### 4.1 New Package: `src_demo3/`

#### [NEW] `src_demo3/__init__.py`
Exports primary symbols (`executar_pipeline_geracao`, `atualizar_revisao_humana`, `ResultadoGeracao`, `exportar_docx`, `ConfiguracaoLLM`, `ErroConfiguracaoLLM`, `ErroExecucaoLLM`, `MODELOS_OPENROUTER_CURADOS`, `detectar_provedores_disponiveis`, `resolver_configuracao_llm`, `destacar_trechos_sem_lastro_html`, etc.) for clean imports from [3_Geracao_Validada.py](../pages/3_Geracao_Validada.py) and `tests/test_demo3.py`.

---

#### [NEW] `src_demo3/llm_client.py`
Unified OpenRouter-first OpenAI-compatible client module supporting both Agente 1 (Markdown generation) and Agente 2 (structured grounding JSON audit, optionally on a separate model for Cross-Model Auditing):

- **Environment & Provider Resolution** (loads `.env` via `dotenv.load_dotenv()` and matches [.env.example](../.env.example)):
  - `ConfiguracaoLLM(provedor: str, base_url: str, api_key: str, modelo: str, extra_headers: dict[str, str])` (dataclass).
  - `ErroConfiguracaoLLM(RuntimeError)` — missing key or invalid provider configuration (never swallowed).
  - `ErroExecucaoLLM(RuntimeError)` — network, timeout, quota, HTTP, or schema validation failure during `LLM_REAL` calls.
  - `MODELOS_OPENROUTER_CURADOS`:
    - `google/gemini-2.5-flash` (default — fast, cost-effective, strong structured outputs)
    - `openai/gpt-4o-mini`
    - `anthropic/claude-3.5-haiku`
    - `anthropic/claude-sonnet-4`
  - `detectar_provedores_disponiveis() -> dict[str, bool]` returning availability flags for `openrouter`, `custom`, `openai`, `gemini`.
  - `resolver_configuracao_llm(provedor: str = "auto", modelo_override: Optional[str] = None) -> ConfiguracaoLLM` with priority order when `provedor == "auto"`:
    1. **OpenRouter (Primary):** `OPENROUTER_API_KEY` -> `base_url="https://openrouter.ai/api/v1"`, default model `OPENROUTER_MODEL` (`"google/gemini-2.5-flash"`), headers `{"HTTP-Referer": "https://github.com/poc-regularizacao-ia", "X-Title": "PoC Regularizacao Fundiaria IA"}`.
    2. **Custom Gateway Override:** `LLM_API_KEY` + `LLM_BASE_URL` -> model `LLM_MODEL`.
    3. **Direct OpenAI fallback:** `OPENAI_API_KEY` -> `base_url="https://api.openai.com/v1"`, default model `OPENAI_MODEL` (`"gpt-4o-mini"`).
    4. **Direct Gemini fallback:** `GEMINI_API_KEY` or `GOOGLE_API_KEY` -> Google's OpenAI-compatible endpoint `base_url="https://generativelanguage.googleapis.com/v1beta/openai/"`, default model `GEMINI_MODEL` (`"gemini-2.5-flash"`).
- **LLM Invocation Helpers**:
  - `criar_cliente_openai(config: ConfiguracaoLLM) -> openai.OpenAI` (accepts optional injected client in tests).
  - `chamar_chat_texto(config: ConfiguracaoLLM, system_prompt: str, user_prompt: str, temperature: float = 0.2, client_override: Optional[Any] = None) -> str` — used by Agente 1 to generate the 6-section Markdown report; validates non-empty response and raises `ErroExecucaoLLM` on client/API errors.
  - `chamar_chat_json_estruturado(config: ConfiguracaoLLM, system_prompt: str, user_prompt: str, schema_model: type[BaseModel], schema_name: str, temperature: float = 0.0, client_override: Optional[Any] = None) -> BaseModel`:
    - Sends `response_format={"type": "json_schema", "json_schema": {"name": schema_name, "strict": False, "schema": schema_model.model_json_schema()}}`.
    - Performs a single automatic fallback retry with `response_format={"type": "json_object"}` + schema instructions appended to the prompt if an OpenRouter upstream model rejects `json_schema`.
    - Strips accidental markdown ```` ```json ... ``` ```` code fences before calling `schema_model.model_validate_json(...)`; raises `ErroExecucaoLLM` on malformed JSON or API failure.

---

#### [NEW] `src_demo3/grounding.py`
Deterministic grounding verification, contradiction detection, hybrid reconciliation, and inline UI highlighting layer — guarantees mathematical correctness and prevents ungrounded claims from slipping past Agente 2:

- **Canonical Fact Registry (`RegistroFatos`, `FatoCanonic`)**:
  - Dynamically constructed from `ExtracaoOutput` and `AuditoriaPlanoOutput` (works for `IMOVEL-PB-0042` and any modified/live JSONs 01 and 02).
  - Captures canonical numbers, entities, dates, statuses, and exact JSON key paths (`origem_comprovada`, e.g., `01_extracao.matricula.area_m2`, `01_extracao.matricula.onus_ativos[0]`, `02_auditoria.divergencia_area_pct`, `02_auditoria.eap_acoes[0..N]`).
- **Deterministic Grounding Verifier (`auditar_grounding_deterministico(conteudo_markdown: str, extracao: ExtracaoOutput, auditoria: AuditoriaPlanoOutput) -> list[ItemAuditoriaGrounding]`)**:
  1. **Positive Fact Verification:** Scans the generated Markdown for key canonical claims actually present in the draft (imóvel ID, município/UF, matrícula number, registered area, field polygon area, area divergence % and m², registered owner, unrecorded promise note, active encumbrances/creditor, IPTU validity/debt, GRERJ value & SLA days, `status_parecer`, `nivel_risco`, inconsistency IDs, EAP WBS actions, and required reviewer profiles `OAB`, `CREA/CAU`, `PMP`). Each verified claim produces `ItemAuditoriaGrounding(afirmacao=..., lastreado=True, origem_comprovada=...)`.
  2. **Deterministic Hallucination & Contradiction Detectors (always flagged with `lastreado=False`):**
     - **Area Mismatch Detector:** Scans all `m²` / `m2` values in the Markdown (`r"(\d[\d\.]*(?:,\d+)?)\s*m(?:²|2)"`), parses Brazilian numeric formatting (`14.900,00` -> `14900.0`), and flags any area not matching `matricula.area_m2`, `auditoria.area_poligonal_campo_m2`, or `abs(auditoria.divergencia_area_m2)` (catches `14.900,00 m²` or any fabricated measurement).
     - **Monetary Value Detector:** Scans all `R$` values and flags amounts not matching `guia_pagamento.valor_brl` (or authorized monetary fields in JSONs 01/02).
     - **Percentage Detector:** Scans `%` figures and flags percentages not matching `auditoria.divergencia_area_pct` or `auditoria.tolerancia_area_pct` (ignoring grounding audit metadata if absent).
     - **Domain Contradiction Detectors:**
       - *Encumbrance negation:* Detects phrases such as `"ausência de ônus"`, `"sem ônus reais"`, `"inexistência de gravames"`, `"livre e desembaraçado"`, `"nenhum ônus ativo"` whenever `any(o.ativo for o in extracao.matricula.onus_ativos)`.
       - *Ownership contradiction:* Detects claims stating `"propriedade já registrada em nome da Petrobras"` / `"titularidade confirmada da Petrobras"` when `extracao.matricula.titularidade_petrobras is False`.
       - *Fiscal contradiction:* Detects claims stating `"certidão fiscal válida"` / `"ausência de débitos de IPTU"` when any `CERTIDAO_FISCAL_IPTU` has `validade_ok is False` or debt alerts.
       - *Parecer status contradiction:* Detects claims stating `"protocolo liberado"` / `"status APROVADO"` when `auditoria.status_parecer == "BLOQUEADO"`.
- **Hybrid Reconciliation & Math Invariants (`consolidar_relatorio_grounding(itens_llm: list[ItemAuditoriaGrounding], itens_deterministicos: list[ItemAuditoriaGrounding]) -> RelatorioGrounding`)**:
  - In `MOCK_OFFLINE`, receives `itens_llm=[]` and uses `itens_deterministicos`.
  - In `LLM_REAL`, merges `itens_llm` with `itens_deterministicos`:
    - Deduplicates by normalized claim/contradiction key so the same failure is not double-counted unnecessarily, while ensuring **every** deterministic `lastreado=False` finding is preserved even if the LLM missed it or marked a similar sentence as `lastreado=True`.
    - Cross-checks any LLM-verified item containing a mismatched number or contradictory phrase and downgrades it to `lastreado=False` with a clear `motivo_falha` if deterministic checks catch an error.
  - **Enforced Mathematical Invariants (always computed in Python):**
    - `itens_verificados`: full list of audited items (`len == total_afirmacoes`).
    - `itens_sem_lastro = [item for item in itens_verificados if not item.lastreado]`.
    - `total_afirmacoes = len(itens_verificados)`.
    - `afirmacoes_lastreadas = sum(1 for item in itens_verificados if item.lastreado)`.
    - `taxa_lastro_pct = round((afirmacoes_lastreadas / total_afirmacoes) * 100.0, 2) if total_afirmacoes > 0 else 0.0`.
    - `aprovado_auditoria_automatica = (total_afirmacoes > 0 and len(itens_sem_lastro) == 0)`.
- **Visual Inline Highlighting (`destacar_trechos_sem_lastro_html(conteudo_markdown: str, itens_sem_lastro: list[ItemAuditoriaGrounding]) -> str`)**:
  - Safely escapes/renders ungrounded phrases and numbers (e.g., `14.900,00 m²`, `"ausência de ônus reais..."`, and extracted literal snippets from `itens_sem_lastro`) inside high-contrast red `<mark>` spans (`background-color: #fde2e1; color: #8c1d18; border-bottom: 2px solid #d93025; padding: 1px 4px; border-radius: 3px; font-weight: 600;`) for the Streamlit preview.

---

#### [NEW] `src_demo3/pipeline_geracao.py`
Multi-agent orchestration module returning a validated `MinutaAuditadaOutput` ([schemas.py](../schemas.py)) and enforcing governance persistence:

- **Result Wrapper (`ResultadoGeracao` dataclass)**:
  - `minuta: MinutaAuditadaOutput`
  - `origem_01: str`
  - `origem_02: str`
  - `provedor_usado: Optional[str]`
  - `modelo_redator: Optional[str]`
  - `modelo_auditor: Optional[str]`
  - `alucinacoes_injetadas: list[str]`
- **Agente 1 — Redator Técnico**:
  - Generates the Markdown report *"Relatório Sintético de Diagnóstico Fundiário e Plano de Ação"* strictly containing the **6 mandatory sections**:
    1. `## 1. Identificação do Ativo`
    2. `## 2. Situação Dominial e Fiscal`
    3. `## 3. Análise Cartográfica`
    4. `## 4. Parecer de Risco e Pendências Críticas`
    5. `## 5. Plano de Ação Sequenciado (EAP)`
    6. `## 6. Quadro de Aprovações Obrigatórias (OAB, CREA/CAU, PMP)`
  - `gerar_minuta_markdown_offline(extracao, auditoria) -> str`: dynamically interpolates every value from `extracao` and `auditoria` (including `documentos`, `onus_ativos`, `guia_pagamento`, `inconsistencias`, `checklist_faltante`, and `eap_acoes` table) so it adapts cleanly to any live Front 1/2 output.
  - `gerar_minuta_markdown_llm(extracao, auditoria, config_redator, client_override=None) -> str`: sends JSONs 01 and 02 in full inside a strict grounding prompt forbidding invented numbers, dates, entities, or ungrounded legal conclusions, requiring all 6 numbered headings.
- **Hallucination Robustness Injector (`injetar_alucinacoes(conteudo_markdown: str, extracao: ExtracaoOutput, auditoria: AuditoriaPlanoOutput) -> tuple[str, list[str]]`)**:
  - When `simular_alucinacao=True` (in either `MOCK_OFFLINE` or `LLM_REAL`):
    - Injects directly inside **Section 2 (`Situação Dominial e Fiscal`)**: explicit false statement asserting **"ausência de ônus reais ou gravames impeditivos registrados na matrícula, encontrando-se o imóvel livre e desembaraçado para transferência imediata"**.
    - Injects directly inside **Section 3 (`Análise Cartográfica`)**: explicit fabricated area statement asserting **"medição complementar estimou área consolidada de `14.900,00 m²` sem necessidade de retificação"**.
  - Falls back cleanly to appending annotated subsections if an LLM response omits standard Section 2/3 markers, ensuring the 2 false claims are always present before Agente 2 runs.
- **Agente 2 — Auditor de Grounding**:
  - Internal structured output DTO `RelatorioGroundingDTO` (used only in `LLM_REAL`, avoiding default factories that complicate OpenRouter JSON schemas) returning `itens: list[ItemAuditoriaGroundingDTO]` (`afirmacao`, `lastreado`, `origem_comprovada`, `motivo_falha`).
  - `auditar_grounding_llm(conteudo_markdown, extracao, auditoria, config_auditor, client_override=None) -> list[ItemAuditoriaGrounding]`: prompts Agente 2 (running on `config_auditor`, supporting Cross-Model Auditing) to extract and verify every critical factual/numeric/entity claim in the Markdown against JSONs 01 and 02.
  - Passes through `auditar_grounding_deterministico(...)` and `consolidar_relatorio_grounding(...)` to guarantee deterministic catches and exact `RelatorioGrounding` invariants.
- **Human-in-the-Loop Review Generator (`gerar_pontos_revisao_humana(extracao, auditoria) -> list[PontoRevisaoHumana]`)**:
  - Produces the 3 mandatory review gates in order:
    1. `perfil_revisor="OAB"` — Section `2. Situação Dominial e Fiscal / 4. Parecer de Risco`, referencing third-party ownership, unrecorded promise, active encumbrances (`onus_ativos`), and WBS legal actions (`2.1`, `3.1`).
    2. `perfil_revisor="CREA/CAU"` — Section `3. Análise Cartográfica / 5. Plano de Ação (EAP)`, referencing area divergence (`divergencia_area_pct`), `exige_retificacao_area`, and technical WBS action (`2.2`).
    3. `perfil_revisor="PMP"` — Section `4. Parecer de Risco / 5. Plano de Ação (EAP)`, referencing fiscal/SLA blockers (`guia_pagamento.sla_alerta`), checklist compliance, and schedule/reimbursement governance (`1.1`, `1.2`).
  - All 3 initialize with `status="PENDENTE"`.
- **Main Orchestrator & Governance Gate**:
  - `executar_pipeline_geracao(modo: Literal["MOCK_OFFLINE", "LLM_REAL"] = "MOCK_OFFLINE", simular_alucinacao: bool = False, provedor: str = "auto", modelo_redator: Optional[str] = None, modelo_auditor: Optional[str] = None, extracao: Optional[ExtracaoOutput] = None, auditoria: Optional[AuditoriaPlanoOutput] = None, destino_json: Path = FILE_03_MINUTA, destino_docx: Path = FILE_03_DOCX, persistir: bool = True, client_redator_override: Optional[Any] = None, client_auditor_override: Optional[Any] = None) -> ResultadoGeracao`:
    1. Loads `extracao, origem_01 = carregar_extracao(usar_mock_se_ausente=True)` and `auditoria, origem_02 = carregar_auditoria(usar_mock_se_ausente=True)` unless injected by tests.
    2. Runs Agente 1 -> optional `injetar_alucinacoes` -> Agente 2 -> `gerar_pontos_revisao_humana`.
    3. Builds `MinutaAuditadaOutput` with `simulacao_alucinacao_ativa=simular_alucinacao` and `modo_execucao=modo`.
    4. **Hard Governance Block**:
       - If `minuta.relatorio_grounding.aprovado_auditoria_automatica` is `True`: calls `exportar_docx(minuta, extracao, auditoria, destino=destino_docx)` when `persistir=True` and sets `minuta.caminho_docx = str(destino_docx)` (relative/clean path or `str(FILE_03_DOCX)`).
       - If `aprovado_auditoria_automatica` is `False`: sets `minuta.caminho_docx = None` and, when `persistir=True` and `destino_docx.exists()`, deletes the stale `.docx` (`destino_docx.unlink()`) so [app.py](../app.py) accurately displays no valid `.docx` ready.
    5. When `persistir=True`, calls `salvar_json(minuta, destino_json)`.
- **Live HITL Sync (`atualizar_revisao_humana(...) -> MinutaAuditadaOutput`)**:
  - Updates `status` (`"PENDENTE"`, `"APROVADO"`, `"AJUSTE_SOLICITADO"`) for each `perfil_revisor` (`OAB`, `CREA/CAU`, `PMP`) on the active `MinutaAuditadaOutput`.
  - Calls `salvar_json(minuta, destino_json)`.
  - If `minuta.relatorio_grounding.aprovado_auditoria_automatica` is `True`, immediately regenerates `destino_docx` via `exportar_docx(minuta, extracao, auditoria, destino=destino_docx)` and ensures `minuta.caminho_docx` is updated before saving JSON.

---

#### [NEW] `src_demo3/exportador_docx.py`
Executive institutional Word (`.docx`) generator built with `python-docx`:

- **Public API**:
  - `exportar_docx(minuta: MinutaAuditadaOutput, extracao: ExtracaoOutput, auditoria: AuditoriaPlanoOutput, destino: Path = FILE_03_DOCX) -> Path`
- **Styling & XML Helpers**:
  - Cross-platform sans-serif typography (`Calibri` with clean sizes: `18pt` cover title, `13pt` H2 sections, `10.5pt` body text, `9pt` dense tables).
  - Corporate color palette (`NAVY = #1B365D`, `SLATE = #4A607A`, `BORDER = #CBD5E1`, `RED_BG = #FDE8E8`, `AMBER_BG = #FEF3C7`, `GREEN_BG = #DEF7EC`, `ZEBRA = #F8FAFC`).
  - Pure `oxml` helpers for cell background shading (`w:shd`), clean table borders, cell padding/margins, `cantSplit` / `tblHeader` repeat-header rows on multi-page tables, and dynamic Word `PAGE` / `NUMPAGES` fields in the footer.
- **Document Structure**:
  1. **Running Institutional Header & Footer**:
     - Header: *GERÊNCIA DE REGULARIZAÇÃO FUNDIÁRIA — RELATÓRIO TÉCNICO VALIDADO POR IA* | `IMOVEL_ID` & Matrícula number.
     - Footer: *Documento auditado automaticamente (Taxa de Lastro: 100,0%)* | Generation timestamp + `Página X de Y`.
  2. **Title Banner & Executive KPI Summary Grid** (4-box summary table):
     - `Imóvel / Ativo`, `Status Parecer (BLOQUEADO / Nível de Risco)`, `Divergência Cartográfica (+6,24%)`, `Taxa de Lastro Grounding (100,0%)`.
  3. **Formatted 6-Section Technical Draft Body**:
     - Lightweight Markdown-to-DOCX parser converting `#`/`##`/`###` headings, `**bold**` inline runs, bulleted/numbered lists, and Markdown tables into styled native Word paragraphs and tables.
  4. **Tabela Estruturada de Inconsistências Críticas (`auditoria.inconsistencias`)**:
     - Columns: `ID`, `Eixo`, `Gravidade` (color-coded pill/cell: red `ALTA`, amber `MEDIA`), `Título & Descrição`, `Evidência`, `Regra Violada`.
  5. **Tabela de Checklist Documental Faltante (`auditoria.checklist_faltante`)**:
     - Columns: `Eixo`, `Documento / Ação Requerida`, `Motivo`, `Protocolo` (`Obrigatório` / `Recomendado`).
  6. **Tabela da EAP — Plano de Ação Sequenciado (`auditoria.eap_acoes`)**:
     - Columns: `WBS`, `Ordem`, `Tarefa`, `Responsável`, `Dependências`, `Prazo (dias)`, `Entregável`.
  7. **Resumo da Auditoria de Grounding (`minuta.relatorio_grounding`)**:
     - Summary bar (`total_afirmacoes`, `afirmacoes_lastreadas`, `taxa_lastro_pct`, `aprovado_auditoria_automatica`) + compact verification log listing audited claims and JSON origins.
  8. **Quadro de Aprovações Obrigatórias e Assinaturas (`minuta.pontos_revisao_humana` — `OAB`, `CREA/CAU`, `PMP`)**:
     - Columns: `Perfil Revisor`, `Seção Auditada`, `Escopo / Motivo da Revisão`, `Status HITL` (color-coded `APROVADO` / `AJUSTE_SOLICITADO` / `PENDENTE`), `Assinatura / Registro / Data`.

---

### 4.2 Streamlit Page: `pages/3_Geracao_Validada.py`

Replaces the current starter stub in [3_Geracao_Validada.py](../pages/3_Geracao_Validada.py) with an executive 2-column governance workspace consistent with [app.py](../app.py) and Frente 1:

1. **Sidebar Controls**:
   - **Execution Mode**: `MOCK_OFFLINE` vs `LLM_REAL` (auto-detecting configured keys via `detectar_provedores_disponiveis()`, displaying live status badges for `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `LLM_BASE_URL`).
   - **When `LLM_REAL` is selected**:
     - Endpoint selector (`Auto (OpenRouter primeiro)`, `OpenRouter`, `OpenAI`, `Gemini`, `Custom Gateway`).
     - Model selector dropdown with curated OpenRouter models (`google/gemini-2.5-flash`, `openai/gpt-4o-mini`, `anthropic/claude-3.5-haiku`, `anthropic/claude-sonnet-4`, `Custom...`) + custom model ID input for Agente 1 (Redator).
     - **Optional Toggle: "🔀 Cross-Model Auditing (Agente 2 independente)"**: reveals a second model selector so the presenter can demonstrate one model writing and a different model auditing.
   - **Upstream Provenance Panel**: shows exact filenames loaded (`data/01_extracao.json` vs `mock_01_extracao.json`; `data/02_auditoria_plano.json` vs `mock_02_auditoria_plano.json`), `imovel_id`, `status_parecer`, and `divergencia_area_pct`.
   - **Demo Utility**: **"🗑️ Resetar Saídas da Etapa 3"** button (deletes `data/03_minuta_auditada.json`, `data/Relatorio_IMOVEL-PB-0042.docx`, and clears `st.session_state` between live rehearsals).
2. **Primary Action Bar & Robustness Toggle (Top of Page)**:
   - Prominent toggle: **"🧪 Simular Alucinação (Teste de Bloqueio do Auditor)"** with clear tooltip explaining the 2 injected false claims (`14.900,00 m²` and `"ausência de ônus reais"`).
   - Primary CTA button: **"⚡ Gerar e Auditar Minuta (`IMOVEL-PB-0042`)"** — executes `executar_pipeline_geracao(...)`, persists outputs according to governance rules, and updates `st.session_state`.
   - **Error Recovery UX**: if `LLM_REAL` raises `ErroConfiguracaoLLM` or `ErroExecucaoLLM`, displays a descriptive `st.error(...)` banner alongside a 1-click button **"🔁 Executar agora em modo MOCK_OFFLINE"**.
   - **Persistence on Reload**: on page load when `st.session_state` is empty, calls `carregar_minuta()` to restore any existing `data/03_minuta_auditada.json` seamlessly.
3. **Grounding Audit Seal & KPI Strip**:
   - Full-width custom HTML/CSS executive banner:
     - **🟢 `APROVADO — 100% LASTREADO`** (green seal when `aprovado_auditoria_automatica is True`): confirms zero ungrounded claims, `.docx` unlocked and ready.
     - **🔴 `BLOQUEADO POR ALUCINAÇÃO DETECTADA`** (red seal when `aprovado_auditoria_automatica is False`): lists exact ungrounded statements (`itens_sem_lastro`) and states that `.docx` export was blocked by governance.
   - KPI Metrics Row: `Afirmações Auditadas`, `Taxa de Lastro (%)`, `Itens Sem Lastro`, `Aprovações HITL (X/3)`, `Modo / Modelos`.
4. **Executive 2-Column Workspace**:
   - **Left Column — Prévia da Minuta Técnica & Destaque de Alucinações**:
     - Toggle/radio to switch between **"Prévia Formatada (com destaque de alucinações)"** (renders HTML-styled 6-section document with red inline `<mark>` highlighting on ungrounded excerpts via `destacar_trechos_sem_lastro_html`) and **"Markdown Bruto"** (`st.code(..., language="markdown")`).
     - If blocked, displays an inline callout banner right above the draft explaining each highlighted false claim.
   - **Right Column — Auditoria de Grounding, Governança HITL & Exportação**:
     - **Tabela de Evidências de Grounding**: filterable/color-coded table of `itens_verificados` showing `Status` (`✅ Lastreado` / `❌ Sem Lastro`), `Afirmação`, `Origem Comprovada` (JSON key path), and `Motivo da Falha`.
     - **Painel Interativo *Human-in-the-Loop* (`OAB`, `CREA/CAU`, `PMP`)**:
       - One card/row per `PontoRevisaoHumana` displaying `perfil_revisor`, `secao`, `motivo_revisao`, and an interactive status selector (`PENDENTE`, `APROVADO`, `AJUSTE_SOLICITADO`).
       - Changing any status (or clicking **"💾 Salvar Decisões HITL"** / live `on_change` callback) invokes `atualizar_revisao_humana(...)`, persisting immediately to `data/03_minuta_auditada.json` and regenerating `data/Relatorio_IMOVEL-PB-0042.docx` when grounding is approved.
     - **Exportação & Governança (`.docx` + JSON)**:
       - When `aprovado_auditoria_automatica is True` and `FILE_03_DOCX.exists()`: displays `X/3 aprovações humanas` badge and enabled `st.download_button` for `Relatorio_IMOVEL-PB-0042.docx` (`mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"`).
       - When `aprovado_auditoria_automatica is False`: displays a red lock warning banner and a **disabled** `st.download_button(..., disabled=True)` enforcing the Hard Governance Block.
       - Secondary download button for `03_minuta_auditada.json`.
     - **Contrato JSON Validado (`data/03_minuta_auditada.json`)**: `st.expander` showing `st.json(minuta.model_dump(mode="json"))`.

---

### 4.3 Upstream & Downstream Contract Compatibility Check (`schemas.py`)

| Contract Interface | Field / Value (`IMOVEL-PB-0042`) | Usage & Guarantee in Frente 3 |
| --- | --- | --- |
| `carregar_extracao(True)` | `ExtracaoOutput` from `01_extracao.json` or `mock_01_extracao.json` | Provides `imovel_id`, `nome_ativo`, `matricula` (`18.450`, `12.500,00 m²`, `Indústria Metalúrgica Guanabara Ltda.`, `titularidade_petrobras=False`, `observacao_posse`, `Av. 04 Hipoteca` -> `Banco Regional de Fomento S.A.`), `documentos` (IPTU expired/debt), and `guia_pagamento` (`R$ 1.850,00`, `3 dias úteis`, `sla_alerta=True`) |
| `carregar_auditoria(True)` | `AuditoriaPlanoOutput` from `02_auditoria_plano.json` or `mock_02_auditoria_plano.json` | Provides `status_parecer="BLOQUEADO"`, `nivel_risco="ALTO"`, `area_poligonal_campo_m2=13280.0`, `divergencia_area_m2=780.0`, `divergencia_area_pct=6.24`, `tolerancia_area_pct=5.0`, `exige_retificacao_area=True`, `4 inconsistencias` (`INC-01`..`INC-04`), `4 checklist_faltante`, and `5 eap_acoes` (`1.1`..`3.1`) |
| `MinutaAuditadaOutput` | `imovel_id="IMOVEL-PB-0042"`, `tipo_relatorio="Relatório Sintético de Diagnóstico Fundiário e Plano de Ação"` | Strictly validated Pydantic v2 output written via `salvar_json(minuta, FILE_03_MINUTA)` |
| `RelatorioGrounding` | `taxa_lastro_pct` (`100.0` clean vs `< 100.0` hallucinated), `aprovado_auditoria_automatica` | Always `False` whenever `len(itens_sem_lastro) > 0`; enforces `caminho_docx=None` and `.docx` deletion when blocked |
| `PontoRevisaoHumana` | 3 entries: `OAB`, `CREA/CAU`, `PMP` | Interactive HITL statuses (`PENDENTE` / `APROVADO` / `AJUSTE_SOLICITADO`) persisted to `03_minuta_auditada.json` and synced to `.docx` |
| [app.py](../app.py) Status Panel | Checks `FILE_03_MINUTA.exists()` and `FILE_03_DOCX.exists()` | Displays `✅ 03_minuta_auditada.json + .docx pronto` when approved, or `✅ 03_minuta_auditada.json` without `.docx` when blocked |

---

### 4.4 Automated Test Suite: `tests/test_demo3.py`

Isolated Python stdlib `unittest` suite (zero changes to [requirements.txt](../requirements.txt); **no** shared `tests/__init__.py` or `tests/conftest.py`):

1. **Clean Offline Pipeline (`TestPipelineOfflineLimpo`)**:
   - Runs `executar_pipeline_geracao(modo="MOCK_OFFLINE", simular_alucinacao=False)` inside a `tempfile.TemporaryDirectory`.
   - Asserts strict validation against `schemas.MinutaAuditadaOutput`, presence of all 6 required sections in `conteudo_markdown`, `taxa_lastro_pct == 100.0`, `aprovado_auditoria_automatica is True`, `itens_sem_lastro == []`, `total_afirmacoes == afirmacoes_lastreadas > 0`, 3 HITL points (`OAB`, `CREA/CAU`, `PMP`) initialized to `"PENDENTE"`, and clean round-trip via `MinutaAuditadaOutput.model_validate_json(...)`.
2. **Hallucination Injection & Hard Governance Block (`TestSimulacaoAlucinacaoEBloqueio`)**:
   - Pre-creates a dummy stale `.docx` at `destino_docx`, then runs `executar_pipeline_geracao(modo="MOCK_OFFLINE", simular_alucinacao=True)`.
   - Verifies both false claims (`14.900,00 m²` in Section 3 and `"ausência de ônus reais"` in Section 2) are present in `conteudo_markdown`, caught in `itens_sem_lastro` (`len >= 2`), `aprovado_auditoria_automatica is False`, `taxa_lastro_pct < 100.0`, `simulacao_alucinacao_ativa is True`, `caminho_docx is None`, stale `.docx` was deleted (`not destino_docx.exists()`), and `03_minuta_auditada.json` still persisted the failed audit record.
   - Verifies `destacar_trechos_sem_lastro_html(...)` wraps ungrounded excerpts in `<mark` tags without breaking safe HTML escaping.
3. **Deterministic Grounding Engine & Hybrid Reconciliation (`TestMotorGroundingDeterministico`)**:
   - Tests dynamic non-mock `ExtracaoOutput` and `AuditoriaPlanoOutput` inputs (different area, owner, `titularidade_petrobras=True`, `status_parecer="APROVADO"`) to ensure zero hardcoded values.
   - Tests area regex mismatch detection (`14.900,00 m²`, `9.999 m²`), monetary mismatch (`R$ 9.500,00`), percentage mismatch (`12,5%`), and contradictory negations (`"sem ônus reais"`, `"livre e desembaraçado"`).
   - Tests `consolidar_relatorio_grounding` overriding an optimistic mocked LLM verdict (e.g., LLM marked an ungrounded claim as `lastreado=True` -> deterministic verifier forces `lastreado=False`, recomputes `taxa_lastro_pct < 100.0`, and forces `aprovado_auditoria_automatica = False`).
4. **Word Export & Live HITL Sync (`TestExportadorDocxEHitlSync`)**:
   - Opens generated `.docx` via `python-docx.Document(destino_docx)` and verifies institutional header/footer text, all 6 section headings, `IMOVEL-PB-0042` KPI metadata, Inconsistências table (`INC-01`..`INC-04`), EAP table (`1.1`..`3.1`), and Quadro de Assinaturas (`OAB`, `CREA/CAU`, `PMP`).
   - Calls `atualizar_revisao_humana(...)` setting `OAB -> "APROVADO"` and `CREA/CAU -> "AJUSTE_SOLICITADO"`, then asserts both `03_minuta_auditada.json` and the regenerated `.docx` signature table contain `"APROVADO"` and `"AJUSTE_SOLICITADO"`.
5. **Mocked `LLM_REAL` & Cross-Model Auditing (`TestLLMRealMockedECrossModel`)**:
   - Tests provider resolution priority (`OPENROUTER_API_KEY` > `LLM_BASE_URL` > `OPENAI_API_KEY` > `GEMINI_API_KEY`) and verifies missing keys raise `ErroConfiguracaoLLM` (no silent fallback to `MOCK_OFFLINE`).
   - Tests Cross-Model Auditing where Agente 1 uses `google/gemini-2.5-flash` and Agente 2 uses `anthropic/claude-sonnet-4` via injected mock clients.
   - Tests clean mocked LLM response (including JSON wrapped in ```` ```json ... ``` ```` fences and fallback retry from `json_schema` to `json_object`), hallucination injection in `LLM_REAL` caught by hybrid auditor, and API exception raising `ErroExecucaoLLM`.

---

## 5. Environment Setup & Verification Steps

1. Verify virtual environment `.venv` has all dependencies from [requirements.txt](../requirements.txt) (`streamlit`, `pydantic`, `python-docx`, `openai`, `python-dotenv`, `pandas`).
2. Run isolated unit test suite: `python -m unittest tests/test_demo3.py -v` and confirm 100% passing tests.
3. Run CLI smoke tests for `src_demo3.pipeline_geracao`:
   - Clean run (`simular_alucinacao=False`) -> confirm `data/03_minuta_auditada.json` passes `schemas.carregar_minuta()` with `taxa_lastro_pct == 100.0` and `data/Relatorio_IMOVEL-PB-0042.docx` exists and opens via `python-docx`.
   - Blocked run (`simular_alucinacao=True`) -> confirm `aprovado_auditoria_automatica is False`, `caminho_docx is None`, and `data/Relatorio_IMOVEL-PB-0042.docx` is removed from disk.
4. Run Streamlit headless `AppTest` smoke check on [3_Geracao_Validada.py](../pages/3_Geracao_Validada.py) covering clean generation, hallucination toggle blocking, and HITL status update persistence.
5. Verify [app.py](../app.py) startup and Etapa 3 status panel accurately reflect both approved (`+ .docx pronto`) and blocked (no `.docx`) states, and confirm `git status` shows only allowed Frente 3 files touched.
