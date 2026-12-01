# Implementation Plan — Frente 2 (`demo_02_auditoria`)

## 1. Objective & Scope

Implement **Etapa 2 — Auditoria Cruzada, Motor Híbrido de Regras (Python + LLM Tool Calling) e Geração de Mini-EAP Sequenciada** for the `poc-regularizacao-ia` repository ([frente_2_auditoria.md](../prompts_paralelos/frente_2_auditoria.md)), strictly conforming to the shared Pydantic v2 data contract in [schemas.py](../schemas.py) so inputs are loaded via `carregar_extracao(usar_mock_se_ausente=True)` and validated outputs feed Front 3 and [app.py](../app.py) via `data/02_auditoria_plano.json`.

**Branch Isolation Guardrails (`feat/demo-02-auditoria`):**
- Only create/modify code in `pages/2_Auditoria_e_EAP.py`, `src_demo2/`, and `tests/test_demo2.py`.
- Do **not** modify `schemas.py`, `app.py`, `.gitignore`, `.env.example`, `requirements.txt`, `data/mock_*.json`, `tests/__init__.py`, `tests/conftest.py`, or any files belonging to Fronts 1 or 3.
- Keep **zero new external dependencies** (rely exclusively on packages already in [requirements.txt](../requirements.txt) plus Python stdlib and libraries bundled with Streamlit such as Altair and `st.graphviz_chart`).

---

## 2. Agreed Design Decisions

All key architectural trade-offs were aligned during the design interview:

| Area | Agreed Decision |
| --- | --- |
| **LLM Abstraction & Tool Calling (`LLM_REAL`)** | **OpenRouter-first** (`OPENROUTER_API_KEY` -> `https://openrouter.ai/api/v1`) via a single unified OpenAI-compatible client (`openai.OpenAI(base_url=..., api_key=...)`) with **zero new dependencies**, matching `.env.example` and Front 1 (self-contained in `src_demo2/`, no cross-front imports). Automatically falls back to `LLM_BASE_URL` + `LLM_API_KEY`, direct `OPENAI_API_KEY`, or `GEMINI_API_KEY` / `GOOGLE_API_KEY`. Uses a real multi-turn OpenAI **Tool Calling** loop exposing all 3 deterministic Python tools, plus a **mandatory deterministic post-guardrail** and a visible **Tool Call Trace**. |
| **`LLM_REAL` Error Handling** | Never silently downgrade. Show a clear error banner (missing key, quota, network, tool-loop, or schema error) with a **one-click button** to re-run in `MOCK_OFFLINE`. |
| **Deterministic Rules & Reactive States** | Fully reactive across all 3 decision states: any `ALTA` inconsistency -> `BLOQUEADO` / `ALTO`; only `MEDIA`/`BAIXA` -> `PENDENTE` / `MEDIO`; zero inconsistencies -> `APROVADO` / `BAIXO`. Evaluates `abs(divergencia_pct) > tolerancia_pct` (catching both positive excess and negative deficit). Combines third-party ownership + active encumbrances into `INC-02` on `IMOVEL-PB-0042` (preserving exact 4-inconsistency parity with `mock_02_auditoria_plano.json` and `app.py`) while handling single-cause and custom-upload edge cases (missing/unreadable IPTU, unreadable/mismatched docs). |
| **WBS Precedence & CPM Validator (`validar_precedencia_eap`)** | Full 3-in-1 deterministic validator: (1) structural DAG checks (unique `codigo_wbs`, sequential `ordem`, valid refs, no cycles, topological order); (2) domain prerequisite checks (final registration/protocol task must depend on any present hipoteca/ônus cancellation, CND/IPTU, and area rectification tasks — compatible with `mock_02` where GRERJ `1.1` runs in parallel); and (3) deterministic CPM schedule (`inicio_dia`, `fim_dia`, `duracao_total_dias`, `caminho_critico_wbs`). In `LLM_REAL`, invalid EAPs get **1 self-correction retry** with exact errors before deterministic repair. |
| **Mini-EAP Visualization** | **Zero new dependencies**: render (1) structured EAP table, (2) interactive **Altair Gantt/Timeline chart** (bundled with Streamlit) color-coded by profile (`OAB`, `CREA/CAU`, `CAMPO`, `PMO`) with critical-path callout and total duration in days, and (3) **dependency DAG diagram** via `st.graphviz_chart` showing WBS flow and prerequisites. |
| **UI Execution Flow & Live Demo Ergonomics** | Explicit **"⚡ Executar Auditoria e Gerar Mini-EAP"** button that auto-saves `data/02_auditoria_plano.json` on success; auto-loads an existing `data/02_auditoria_plano.json` on page reload; displays a stale-parameter warning if sidebar inputs change relative to the displayed audit; includes a sidebar **"🗑️ Resetar `02_auditoria_plano.json`"** button, quick **"Cenário What-If"** presets (e.g., `13.280 m² Bloqueado` vs `12.800 m² Dentro da Tolerância`), and an expandable **"🔍 Rastro das Tools Determinísticas (Motor Híbrido)"** panel. |
| **Testing & Verification** | Isolated Python stdlib `unittest` suite in `tests/test_demo2.py` (zero additions to `requirements.txt`, no shared `tests/__init__.py` or `tests/conftest.py`) + `.venv` setup + Streamlit `AppTest` smoke verification. |

---

## 3. Architecture & Data Flow

```mermaid
flowchart TD
    A["carregar_extracao(usar_mock_se_ausente=True)\ndata/01_extracao.json or mock_01_extracao.json"] --> C
    B["Sidebar Inputs\nArea Campo (13280.0 m2) & Tolerancia (5.0%)\n+ What-If Presets"] --> C
    C{"Execution Mode\nsrc_demo2/agente_auditor.py"} -->|"MOCK_OFFLINE"| D["Deterministic Pipeline\nCalls all 3 Python tools directly\n+ Structured Executive Synthesis"]
    C -->|"LLM_REAL\n(OpenRouter / OpenAI / Gemini\nOpenAI-compatible client)"| E["Multi-Turn Tool Calling Loop\nExposes 3 Python tools via OpenAI tools API"]
    E -->|"Key missing / API error"| F["Visible Error Banner\n+ 1-Click Switch to MOCK_OFFLINE"]
    E <-->|"Tool calls + JSON results"| T["Deterministic Python Tools\nsrc_demo2/tools_auditoria.py\n1. calcular_divergencia_area\n2. avaliar_checklist_e_regras\n3. validar_precedencia_eap"]
    D --> T
    E -->|"If EAP invalid: 1 self-correction turn"| E
    D --> G["Mandatory Deterministic Post-Guardrail\nEnforce exact math, status/risk floor,\nvalid WBS DAG & CPM schedule"]
    E --> G
    G --> H["Validated AuditoriaPlanoOutput\n(schemas.py) + Tool Call Trace"]
    H -->|"salvar_json()"| I["data/02_auditoria_plano.json"]
    H --> J["pages/2_Auditoria_e_EAP.py\nTraffic-Light Banner + Inconsistencies\n+ Checklist + Altair Gantt + Graphviz DAG"]
```

---

## 4. Detailed File-by-File Plan

### 4.1 New Package: `src_demo2/`

#### [NEW] `src_demo2/__init__.py`
Exports primary symbols (`calcular_divergencia_area`, `avaliar_checklist_e_regras`, `validar_precedencia_eap`, `reparar_precedencia_eap`, `executar_auditoria`, `ResultadoAuditoria`, `RegistroToolCall`, `ConfiguracaoLLM`, `resolver_configuracao_llm`, `detectar_provedores_disponiveis`, `ErroConfiguracaoLLM`, `ErroExecucaoLLM`) for clean imports from `pages/2_Auditoria_e_EAP.py` and `tests/test_demo2.py`.

---

#### [NEW] `src_demo2/tools_auditoria.py`
Pure, 100% deterministic Python calculation, compliance rules, and WBS validation/CPM engine — **zero math or precedence logic is ever delegated to the LLM**:

1. **`calcular_divergencia_area(area_matricula_m2: float, area_campo_m2: float, tolerancia_pct: float = 5.0) -> dict`**
   - Validates `area_matricula_m2 > 0`, `area_campo_m2 > 0`, and `tolerancia_pct >= 0` (raising `ValueError` on invalid input).
   - Computes:
     - `divergencia_area_m2 = round(area_campo_m2 - area_matricula_m2, 2)`
     - `divergencia_area_pct = round(((area_campo_m2 - area_matricula_m2) / area_matricula_m2) * 100.0, 2)`
       - Default case (`12500.0` vs `13280.0`): `+780.0` m² and **`+6.24%`**.
     - `exige_retificacao_area = abs(divergencia_area_pct) > tolerancia_pct` (strictly greater than tolerance, catching both positive excess and negative deficit).
     - `direcao`: `"ACRESCIMO"` (`> 0`), `"REDUCAO"` (`< 0`), or `"EXATA"` (`== 0`).
     - `formula_evidencia`: deterministic formatted formula string (e.g., `"(13280.0 - 12500.0) / 12500.0 = +6,24% (> 5,0%)"`).
   - Returns a JSON-serializable `dict` ready for both direct Python callers and OpenAI Tool Calling responses.

2. **`avaliar_checklist_e_regras(extracao: ExtracaoOutput | dict, divergencia: dict) -> dict`**
   - Accepts either an `ExtracaoOutput` instance or a serialized `dict` (validated via `ExtracaoOutput.model_validate`) so it works identically from Python and LLM Tool Calling.
   - Evaluates deterministic contractual/technical rules across all axes:
     - **Cartográfico (`CARTOGRAFICO` / `ALTA`)**:
       - Triggered when `divergencia["exige_retificacao_area"] is True`.
       - Emits `Inconsistencia` with exact signed area/percentage evidence and rule *"Tolerância de divergência de área (X%) — exige procedimento de Retificação de Área."*
       - Adds `ItemChecklistFaltante(eixo="CARTOGRAFICO", documento_ou_acao="Planta, Memorial Descritivo retificado (N-1041 / NBR-17047), ART/RRT e anuência dos confrontantes", obrigatorio_para_protocolo=True)`.
     - **Dominial (`DOMINIAL` / `ALTA`)**:
       - Inspects `extracao.matricula.titularidade_petrobras` and active encumbrances (`[o for o in extracao.matricula.onus_ativos if o.ativo]`).
       - When **both** third-party ownership (`titularidade_petrobras=False`) and active encumbrances exist: emits a single combined `ALTA` `DOMINIAL` inconsistency (preserving exact 4-inconsistency parity with `mock_02_auditoria_plano.json`'s `INC-02` on `IMOVEL-PB-0042`), citing pages/averbações and creditor(s).
       - When **only** active encumbrances or **only** third-party ownership exists: emits a targeted `ALTA` `DOMINIAL` inconsistency for the active condition.
       - Adds `ItemChecklistFaltante(eixo="DOMINIAL", ...)` for cancellation/release of each active encumbrance (e.g., *"Termo de Quitação / Autorização de Baixa da Hipoteca (Av. 04)"*), or definitive transfer instrument if ownership is third-party without active encumbrances.
     - **Fiscal / IPTU (`FISCAL` / `ALTA`)**:
       - Finds all `CERTIDAO_FISCAL_IPTU` documents in `extracao.documentos`.
       - Triggers if: no IPTU cert is present, any IPTU cert has `legivel=False`, `validade_ok=False`, or debt indicators (`"débito"` / `"debito"` / `"em aberto"` in alerts or citations).
       - Emits `ALTA` `FISCAL` inconsistency referencing exact emission date, filename, and page.
       - Adds `ItemChecklistFaltante(eixo="FISCAL", documento_ou_acao="Certidão Negativa de Débitos Municipais (CND/IPTU) atualizada", obrigatorio_para_protocolo=True)`.
     - **Financeiro / SLA de Guia (`FINANCEIRO_SLA` / `MEDIA`)**:
       - Inspects `extracao.guia_pagamento` (when not `None`).
       - Triggers when `guia.sla_alerta is True` or `guia.dias_uteis_ate_vencimento < guia.sla_minimo_dias_uteis`.
       - Emits `MEDIA` `FINANCEIRO_SLA` inconsistency with exact value (`R$ 1.850,00`), remaining business days (`3`), minimum SLA (`5`), due date, and source PDF citation.
       - Adds `ItemChecklistFaltante(eixo="OPERACIONAL", documento_ou_acao="Reemissão de guia GRERJ com novo vencimento (>= 5 dias úteis)", obrigatorio_para_protocolo=True)`.
     - **Integridade Documental (Custom Upload Edge Cases)**:
       - Checks any document with `legivel=False` (excluding IPTU already flagged) or `pertence_ao_imovel=False`, emitting an appropriate `ALTA` (if `MATRICULA`) or `MEDIA` inconsistency + operational checklist item.
   - Numbers inconsistencies sequentially (`INC-01`, `INC-02`, ...).
   - Derives `status_parecer` and `nivel_risco` strictly from severities:
     - Any `ALTA` -> `status_parecer="BLOQUEADO"`, `nivel_risco="ALTO"`
     - Else if any `MEDIA` or `BAIXA` -> `status_parecer="PENDENTE"`, `nivel_risco="MEDIO"`
     - Else (0 inconsistencies) -> `status_parecer="APROVADO"`, `nivel_risco="BAIXO"`
   - Dynamically synthesizes a baseline `eap_acoes_sugeridas` list tailored to the active `flags_regras`:
     - On `IMOVEL-PB-0042` (`13280.0 m²`, `5.0%`): generates the exact 5-step sequence (`1.1` PMO GRERJ 2d, `1.2` CAMPO IPTU/CND 10d, `2.1` OAB Baixa Hipoteca Av. 04 25d, `2.2` CREA/CAU Planta/Memorial/ART 20d, `3.1` OAB Protocolo/Registro Definitivo 30d depending on `["1.2", "2.1", "2.2"]`).
     - When area is within tolerance (`exige_retificacao_area=False`): omits the `CREA/CAU` rectification task (`2.2`) and updates final registration dependencies accordingly.
     - When scenario is completely clean (`APROVADO`): generates a concise protocol/archiving action (`1.1` OAB / PMO) so the EAP is always non-empty and actionable.

3. **`validar_precedencia_eap(acoes: list[AcaoEAP | dict], flags_regras: Optional[dict] = None) -> dict`**
   - **Layer 1 — Structural DAG & Ordering**:
     - Verifies non-empty list, valid `AcaoEAP` fields, unique `codigo_wbs`, sequential `ordem` (`1..N`), all `dependencias` reference existing `codigo_wbs`, no self-dependencies, acyclic graph (Kahn's algorithm), and strict topological ordering (`ordem(dep) < ordem(acao)`).
   - **Layer 2 — Domain Prerequisite Rules**:
     - Classifies tasks into domain roles via normalized text + `responsavel` (e.g., `baixa_onus`, `cnd_iptu`, `retificacao_area`, `reemissao_guia`, `protocolo_registro_final`).
     - Verifies that any final registration/protocol task transitively depends on every present prerequisite task among `{baixa_onus, cnd_iptu, retificacao_area}`.
     - Note: compatible with `mock_02_auditoria_plano.json` where `1.1` (reemissão GRERJ) runs in parallel without blocking `3.1` (optional advisory note if desired, never an error).
     - When `flags_regras` is supplied, also verifies that every active blocking rule (`tem_onus_ativo`, `pendencia_fiscal_iptu`, `exige_retificacao_area`) is covered by at least one EAP remediation task before the final registration task.
   - **Layer 3 — Deterministic CPM Schedule & Critical Path**:
     - When acyclic, computes `inicio_dia` (`0` if no deps, else `max(fim_dia[d] for d in deps)`) and `fim_dia = inicio_dia + prazo_estimado_dias` for every task.
     - Computes `duracao_total_dias` (`max(fim_dia)`) and traces `caminho_critico_wbs` (for `IMOVEL-PB-0042`: `duracao_total_dias = 55`, `caminho_critico_wbs = ["2.1", "3.1"]`).
   - Returns `{ "valido": bool, "erros": list[str], "avisos": list[str], "duracao_total_dias": int, "caminho_critico_wbs": list[str], "cronograma": list[dict] }`.

4. **`reparar_precedencia_eap(acoes: list[AcaoEAP], flags_regras: dict, baseline_acoes: list[AcaoEAP]) -> tuple[list[AcaoEAP], list[str]]`**
   - Deterministic safety net used only if `LLM_REAL` still produces an invalid EAP after its 1 self-correction turn: attempts topological/dependency repair first; if structural/domain integrity still fails, substitutes the deterministic baseline EAP from `avaliar_checklist_e_regras` and records a clear guardrail notice.

---

#### [NEW] `src_demo2/agente_auditor.py`
Hybrid auditor orchestrator supporting `MOCK_OFFLINE` and `LLM_REAL` (via OpenAI-compatible Tool Calling):

- **Environment & Provider Resolution** (loads `.env` via `dotenv.load_dotenv()`, self-contained in `src_demo2/`):
  - `ConfiguracaoLLM(provedor: str, base_url: str, api_key: str, modelo: str, extra_headers: dict[str, str])`
  - `detectar_provedores_disponiveis() -> dict[str, bool]` (`openrouter`, `custom`, `openai`, `gemini`).
  - Priority order when `provedor="auto"`:
    1. **OpenRouter (Primary):** `OPENROUTER_API_KEY` -> `https://openrouter.ai/api/v1`, default `OPENROUTER_MODEL` (`"google/gemini-2.5-flash"`), headers `HTTP-Referer` & `X-Title`.
    2. **Custom Gateway Override:** `LLM_API_KEY` + `LLM_BASE_URL` -> `LLM_MODEL`.
    3. **Direct OpenAI fallback:** `OPENAI_API_KEY` -> `https://api.openai.com/v1`, default `OPENAI_MODEL` (`"gpt-4o-mini"`).
    4. **Direct Gemini fallback:** `GEMINI_API_KEY` or `GOOGLE_API_KEY` -> `https://generativelanguage.googleapis.com/v1beta/openai/`, default `GEMINI_MODEL` (`"gemini-2.5-flash"`).
  - Curated OpenRouter model presets matching Front 1 (`google/gemini-2.5-flash`, `openai/gpt-4o-mini`, `anthropic/claude-3.5-haiku`, `anthropic/claude-sonnet-4`, plus custom model ID input).
- **Result Wrapper & Explicit Error Types**:
  - `ErroConfiguracaoLLM(RuntimeError)` — missing key or invalid provider config.
  - `ErroExecucaoLLM(RuntimeError)` — API/network/rate-limit/tool-loop/schema error in `LLM_REAL`.
  - `RegistroToolCall` dataclass (`etapa`, `tool_name`, `argumentos`, `resultado`, `origem`, `duracao_ms`).
  - `ResultadoAuditoria` dataclass (`auditoria: AuditoriaPlanoOutput`, `validacao_eap: dict`, `rastro_tools: list[RegistroToolCall]`, `avisos_guardrail: list[str]`, `provedor_usado: Optional[str]`, `modelo_usado: Optional[str]`).
- **`MOCK_OFFLINE` Execution Path**:
  - Calls `calcular_divergencia_area` -> `avaliar_checklist_e_regras` -> `validar_precedencia_eap` directly, logging every call into `rastro_tools` with `origem="PYTHON_DETERMINISTICO"`.
  - Composes a factual, crisp Portuguese `resumo_executivo_auditoria` referencing exact counts, area percentage, encumbrances, fiscal status, and SLA status.
  - Validates and returns `AuditoriaPlanoOutput(modo_execucao="MOCK_OFFLINE", ...)`.
- **`LLM_REAL` Tool-Calling Orchestration**:
  - Defines OpenAI function-calling schemas (`tools=[...]`) for:
    1. `calcular_divergencia_area(area_matricula_m2, area_campo_m2, tolerancia_pct)`
    2. `avaliar_checklist_e_regras(usar_extracao_ativa, divergencia)` (injects the active `ExtracaoOutput` server-side so the LLM cannot tamper with source extraction facts!)
    3. `validar_precedencia_eap(acoes)`
  - Runs a bounded multi-turn tool-calling loop (up to 6 iterations, `temperature=0`):
    - System prompt enforces: never perform arithmetic in natural language; invoke `calcular_divergencia_area`, then `avaliar_checklist_e_regras`, design the sequenced Mini-EAP, and verify it with `validar_precedencia_eap` before writing the final JSON.
    - Each `tool_call` runs the real Python function in `src_demo2/tools_auditoria.py`, appends the `role="tool"` message, and records a `RegistroToolCall(origem="PYTHON_TOOL_CALL")`.
    - When the LLM returns the final structured payload (`AuditoriaLLMDTO` via `json_schema`, with graceful fallback to `json_object` + markdown fence stripping for heterogeneous OpenRouter models):
      - Runs `validar_precedencia_eap(eap_acoes, flags_regras=...)`.
      - If invalid, appends a corrective user message listing the exact validation errors and gives the LLM **1 self-correction turn**.
- **Mandatory Deterministic Post-Guardrail (runs on `LLM_REAL` output)**:
  - Re-runs `calcular_divergencia_area` and `avaliar_checklist_e_regras` against the real `extracao` and sidebar inputs.
  - Enforces exact numeric fields (`area_matricula_m2`, `area_poligonal_campo_m2`, `divergencia_area_m2`, `divergencia_area_pct`, `tolerancia_area_pct`, `exige_retificacao_area`) — never allowing LLM math drift.
  - Enforces decision-severity floor: `status_parecer` and `nivel_risco` can never be more permissive than the deterministic rule outcome (e.g., cannot downgrade `BLOQUEADO` -> `PENDENTE`/`APROVADO`).
  - Ensures no deterministic `ALTA` inconsistency or mandatory checklist item is omitted.
  - Ensures `validar_precedencia_eap` passes (running `reparar_precedencia_eap` if still invalid after the LLM's retry) and records any adjustments transparently in `avisos_guardrail` and `rastro_tools`.
  - Validates final result through `schemas.AuditoriaPlanoOutput`.

---

### 4.2 Streamlit Page: `pages/2_Auditoria_e_EAP.py`

Replaces the current starter stub in [2_Auditoria_e_EAP.py](../pages/2_Auditoria_e_EAP.py) with an executive-grade interface consistent with [app.py](../app.py) and Front 1:

1. **Sidebar Controls**:
   - **Fonte da Etapa 1**: calls `carregar_extracao(usar_mock_se_ausente=True)` and displays whether input came from live `data/01_extracao.json` or parallel `data/mock_01_extracao.json`, with asset summary (`imovel_id`, `matricula.numero`, `area_m2`).
   - **Parâmetros da Auditoria Cartográfica**:
     - `Área da Poligonal de Campo (m²)` (`st.number_input`, default `13280.0`, min `1.0`, step `50.0`, format `"%.2f"`).
     - `Tolerância Legal (%)` (`st.number_input`, default `5.0`, min `0.0`, max `100.0`, step `0.5`, format `"%.2f"`).
   - **Cenários Rápidos (What-If)** (quick preset buttons updating session state for live rehearsal):
     - *"Caso Padrão (`13.280 m²` / `+6,24%`)"*
     - *"Dentro da Tolerância (`12.800 m²` / `+2,40%`)"*
     - *"Déficit Crítico (`11.500 m²` / `-8,00%`)"*
   - **Motor de Execução**:
     - `MOCK_OFFLINE` vs `LLM_REAL` (defaulting to `MOCK_OFFLINE` when no API key is configured, showing detected key badges for `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `LLM_BASE_URL`).
     - When `LLM_REAL` is selected: endpoint selector (`Auto (OpenRouter primeiro)`, `OpenRouter`, `OpenAI`, `Gemini`, `Custom Gateway`) + curated OpenRouter model dropdown + custom model text input.
   - **Persistência & Reset**:
     - Status badge of `data/02_auditoria_plano.json` on disk.
     - **"🗑️ Resetar `02_auditoria_plano.json`"** button (deletes `data/02_auditoria_plano.json` and clears page session state between rehearsals).

2. **Primary Action Bar & Recovery UX**:
   - Prominent primary button: **"⚡ Executar Auditoria e Gerar Mini-EAP"** — runs `executar_auditoria(...)`, auto-saves via `salvar_json(resultado.auditoria, FILE_02_AUDITORIA)`, and stores `ResultadoAuditoria` in `st.session_state`.
   - **Auto-Load on Reload**: if `st.session_state` has no active result on page load and `FILE_02_AUDITORIA` exists on disk, loads it cleanly via `carregar_auditoria(usar_mock_se_ausente=False)` and computes its CPM/validation metadata so charts render immediately.
   - **Stale-Parameter Warning**: if the sidebar `area_campo_m2` or `tolerancia_pct` differs from the displayed `auditoria`, shows an `st.info` / `st.warning` banner prompting the user to click *"Executar Auditoria e Gerar Mini-EAP"* to recompute and overwrite `02_auditoria_plano.json`.
   - **`LLM_REAL` Error Recovery**: on `ErroConfiguracaoLLM` or `ErroExecucaoLLM`, displays a clear `st.error(...)` with a 1-click button **"🔁 Executar agora em modo MOCK_OFFLINE"**.

3. **Executive Traffic-Light Banner & Area KPIs**:
   - High-contrast styled HTML/CSS banner (dark/light theme safe):
     - `BLOQUEADO` -> red accent (`🔴 PARECER: BLOQUEADO`)
     - `PENDENTE` -> amber accent (`🟠 PARECER: PENDENTE`)
     - `APROVADO` -> green accent (`🟢 PARECER: APROVADO`)
     - Displays `Nível de Risco` pill (`ALTO` / `MEDIO` / `BAIXO`), execution mode/model badge, and `resumo_executivo_auditoria`.
   - **Area & Schedule KPI Row (5 Columns)**:
     1. `Área Matrícula` (`12.500,00 m²`)
     2. `Área Poligonal de Campo` (`13.280,00 m²`)
     3. `Divergência` (`+780,00 m²` / delta `+6,24%`)
     4. `Tolerância & Retificação` (`5,0%` — `Exige Retificação: Sim/Não`)
     5. `Prazo Total (Caminho Crítico)` (`55 dias` — WBS `2.1 → 3.1`)

4. **Inconsistências Identificadas (Color-Coded Table)**:
   - Optional filter chips by `gravidade` (`ALTA`, `MEDIA`, `BAIXA`) or `eixo`.
   - Styled `pandas.DataFrame` (via `DataFrame.style.map` / color badges) highlighting `ALTA` (red), `MEDIA` (amber), `BAIXA` (blue/neutral), showing columns: `ID`, `Eixo`, `Gravidade`, `Título`, `Descrição`, `Evidência`, `Regra Violada`.
   - Graceful green confirmation box when `inconsistencias` is empty (`APROVADO`).

5. **Checklist de Documentos e Ações Faltantes**:
   - Structured view / cards or styled dataframe grouped with `Eixo`, `Documento ou Ação`, `Motivo`, and `Obrigatório p/ Protocolo` (`🔴 Sim` / `⚪ Opcional`) + summary count (`X obrigatórios`).

6. **Mini-EAP Sequenciada (Tabela + Timeline Altair + DAG de Dependências)**:
   - **Precedence Status Badge**: `✅ Precedência WBS validada determinísticamente — Caminho crítico: 2.1 → 3.1 (55 dias)` (plus any guardrail adjustment notices if `LLM_REAL` was repaired).
   - **Profile Summary Strip**: task count & effort days grouped by `OAB`, `CREA/CAU`, `CAMPO`, `PMO`.
   - **Tab 1 — Timeline / Gantt (Altair)**: horizontal bar chart (`inicio_dia` to `fim_dia`) ordered by `ordem`, color-coded by `responsavel` (`OAB`, `CREA/CAU`, `CAMPO`, `PMO`), rich hover tooltips (`codigo_wbs`, `tarefa`, `dependencias`, `entregavel`, `prazo_estimado_dias`, `critico`), with critical-path emphasis.
   - **Tab 2 — Diagrama de Dependências (Graphviz DAG)**: `st.graphviz_chart` rendering left-to-right (`rankdir=LR`) WBS nodes colored by `responsavel`, showing `[WBS] Tarefa (Xd)` and directed prerequisite arrows (bold red/accent arrows along the critical path).
   - **Tab 3 — Tabela Completa da EAP**: `st.dataframe` with `Ordem`, `WBS`, `Tarefa`, `Responsável`, `Dependências`, `Início (Dia)`, `Fim (Dia)`, `Prazo (Dias)`, `Caminho Crítico`, `Entregável`.

7. **Transparência do Motor Híbrido & Contrato JSON**:
   - Expandable **"🔍 Rastro das Tools Determinísticas (Motor Híbrido)"** showing each recorded `RegistroToolCall` (tool name, origin badge, arguments, deterministic output JSON, latency ms) — proving live to executives that Python executed every calculation and rule check.
   - Expandable **"📄 Contrato JSON Validado (`data/02_auditoria_plano.json`)"** with `st.json(auditoria.model_dump(mode="json"))`, JSON download button, and caption guiding the user to Page 3 (`3_Geracao_Validada.py`).

---

### 4.3 Downstream Contract Compatibility Check (`schemas.py` -> Front 3 & `app.py`)

| Field in `AuditoriaPlanoOutput` | Generated Value (`IMOVEL-PB-0042` Default) | Downstream Usage (Front 3 & `app.py`) |
| --- | --- | --- |
| `imovel_id` | `"IMOVEL-PB-0042"` | Header & report identity in Demo 3 (`MinutaAuditadaOutput`) |
| `status_parecer` / `nivel_risco` | `"BLOQUEADO"` / `"ALTO"` | Section 4 (*Parecer de Risco*) & Grounding verification |
| `area_matricula_m2` / `area_poligonal_campo_m2` | `12500.0` / `13280.0` | Section 3 (*Análise Cartográfica*) & hallucination trap check (`14.900,00 m²`) |
| `divergencia_area_m2` / `divergencia_area_pct` | `780.0` / `6.24` | Grounded quantitative evidence in Demo 3 & `app.py` narrative |
| `tolerancia_area_pct` / `exige_retificacao_area` | `5.0` / `True` | Triggers rectification narrative & technical justification |
| `resumo_executivo_auditoria` | Concise factual summary of the 4 critical findings | Executive synthesis reference for Redator agent |
| `inconsistencias` (`INC-01`..`INC-04`) | 4 structured items (`CARTOGRAFICO`, `DOMINIAL`, `FISCAL`, `FINANCEIRO_SLA`) | Populates Word `.docx` inconsistencies table & Grounding facts |
| `checklist_faltante` | 4 mandatory protocol items (`DOMINIAL`, `CARTOGRAFICO`, `FISCAL`, `OPERACIONAL`) | Section 4 (*Pendências Críticas*) in Demo 3 |
| `eap_acoes` (`1.1`, `1.2`, `2.1`, `2.2`, `3.1`) | 5 sequenced WBS actions across `PMO`, `CAMPO`, `OAB`, `CREA/CAU` | Section 5 (*Plano de Ação Sequenciado*) & Word `.docx` EAP table |

---

### 4.4 Automated Test Suite: `tests/test_demo2.py`

Using Python standard library `unittest` (zero additions to `requirements.txt`; no `tests/__init__.py` or `tests/conftest.py`):

1. **Deterministic Area Divergence (`TestDivergenciaArea`)**:
   - Default `12500.0` vs `13280.0` (`5.0%`) -> `divergencia_area_m2=780.0`, `divergencia_area_pct=6.24`, `exige_retificacao_area=True`.
   - Exact boundary `+5.0%` (`13125.0`) -> `exige_retificacao_area=False`; `+5.01%` -> `True`.
   - Negative divergence (`11500.0`, `-8.0%`) -> `divergencia_area_m2=-1000.0`, `divergencia_area_pct=-8.0`, `exige_retificacao_area=True`.
   - Invalid inputs (`area_matricula_m2 <= 0`, `area_campo_m2 <= 0`, `tolerancia_pct < 0`) -> raises `ValueError`.
2. **Rules & Checklist Reactivity (`TestRegrasEChecklist`)**:
   - `mock_01_extracao.json` + default `13280.0 m²` -> `BLOQUEADO`/`ALTO`, exact 4 inconsistencies (`INC-01`..`INC-04`) matching `mock_02_auditoria_plano.json`, 4 mandatory checklist items, 5 EAP tasks.
   - Changing field area to `12800.0 m²` (`+2.40%`) removes `CARTOGRAFICO` inconsistency, cartographic checklist item, and `CREA/CAU` rectification EAP task while still remaining `BLOQUEADO` due to dominial/fiscal issues.
   - Synthetic extraction with only SLA breach -> `PENDENTE` / `MEDIO`.
   - Clean extraction (Petrobras owner, no active onus, valid IPTU, compliant SLA, area within tolerance) -> `APROVADO` / `BAIXO`, 0 inconsistencies, lightweight protocol EAP.
   - Edge cases: missing IPTU cert, unreadable PDF (`legivel=False`), document with `pertence_ao_imovel=False`.
3. **WBS Precedence & CPM (`TestValidacaoPrecedenciaEAP`)**:
   - `data/mock_02_auditoria_plano.json` passes with `valido=True`, `erros=[]`, `duracao_total_dias=55`, `caminho_critico_wbs=["2.1", "3.1"]`.
   - Detects cycles (`1.1 -> 2.1 -> 1.1`), dangling dependency codes, duplicate `codigo_wbs`, and out-of-order `ordem` (dependency appearing after dependent task).
   - Detects domain violation when final registration/protocol task omits dependency on hipoteca cancellation, CND/IPTU, or area rectification.
   - Verifies `reparar_precedencia_eap` recovers an invalid EAP into a valid DAG.
4. **Offline End-to-End Agent (`TestAgenteAuditorOffline`)**:
   - Full round-trip `carregar_extracao` -> `executar_auditoria(modo="MOCK_OFFLINE")` -> `salvar_json` (to temp path) -> `AuditoriaPlanoOutput.model_validate_json`.
   - Confirms `rastro_tools` records all 3 deterministic tool executions and `validacao_eap["valido"] is True`.
5. **Mocked `LLM_REAL` Tool-Calling & Guardrail Tests (`TestAgenteAuditorLLMRealMocked`)**:
   - Provider resolution priority (`OPENROUTER_API_KEY` > `LLM_BASE_URL` > `OPENAI_API_KEY` > `GEMINI_API_KEY`) and `ErroConfiguracaoLLM` when unconfigured (no silent downgrade).
   - Mocked multi-turn OpenAI Tool Calling sequence: verifies the agent invokes real Python tools, sends tool results back to the LLM, records `PYTHON_TOOL_CALL` traces, and returns valid `AuditoriaPlanoOutput(modo_execucao="LLM_REAL")`.
   - Self-correction test: mocked LLM initially proposes an EAP missing hipoteca dependency -> validator rejects -> agent sends 1 retry turn -> LLM fixes dependencies -> succeeds cleanly.
   - Guardrail override test: mocked LLM hallucinates `divergencia_area_pct=9.99` and `status_parecer="APROVADO"` -> deterministic guardrail forces `6.24` and `"BLOQUEADO"`, recording warnings in `avisos_guardrail`.
   - Simulated API exception -> raises `ErroExecucaoLLM`.
6. **Streamlit Headless Smoke Test (`TestStreamlitPage2Smoke`)**:
   - Uses `streamlit.testing.v1.AppTest.from_file("pages/2_Auditoria_e_EAP.py")` to verify clean startup, clicking *"Executar Auditoria e Gerar Mini-EAP"*, zero uncaught exceptions, and valid `AuditoriaPlanoOutput` generation (cleaning up any temporary state cleanly).

---

## 5. Environment Setup & Verification Steps

1. Create local virtual environment `.venv` and install dependencies from [requirements.txt](../requirements.txt).
2. Run `python -m unittest discover -s tests -p "test_demo2.py" -v` and confirm 100% passing tests.
3. Run offline smoke execution producing `data/02_auditoria_plano.json` and validate with `schemas.carregar_auditoria(usar_mock_se_ausente=False)`.
4. Run Streamlit headless `AppTest` verification on [2_Auditoria_e_EAP.py](../pages/2_Auditoria_e_EAP.py) and startup check on [app.py](../app.py) confirming Front 2 status turns green (`02_auditoria_plano.json gerado ao vivo`).
5. Verify branch isolation via `git status` (confirming zero edits to forbidden shared files: `schemas.py`, `app.py`, `.gitignore`, `.env.example`, `requirements.txt`, `data/mock_*.json`, `tests/__init__.py`, `tests/conftest.py`).
