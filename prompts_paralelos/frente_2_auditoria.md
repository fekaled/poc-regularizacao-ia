# Prompt de Ramificação — Frente 2 (`demo_02_auditoria`)

Anexe os arquivos `schemas.py` e `data/mock_01_extracao.json` deste pacote inicial junto com este prompt:

---

Você vai implementar a página `pages/2_Auditoria_e_EAP.py` (e scripts auxiliares em um subdiretório `src_demo2/`) do repositório `poc-regularizacao-ia`, respeitando rigorosamente os modelos Pydantic definidos no arquivo `schemas.py` em anexo.

**Objetivo:** Demonstrar a etapa de **Auditoria Cruzada, Motor Híbrido de Regras (Python + LLM Tool Calling) e Geração de Mini-EAP Sequenciada**.

**Requisitos obrigatórios:**
1. Carregar a entrada usando `carregar_extracao(usar_mock_se_ausente=True)` de `schemas.py` (lendo automaticamente `data/01_extracao.json` se existir ou `data/mock_01_extracao.json` em desenvolvimento paralelo).
2. Permitir configurar na barra lateral a **Área da Poligonal de Campo** (valor padrão: `13280.0` m²) e a **Tolerância legal** (padrão: `5.0%`).
3. Implementar **Tools determinísticas em Python** (`src_demo2/tools_auditoria.py`) — nenhuma conta matemática deve ser delegada ao LLM:
   - `calcular_divergencia_area(area_matricula_m2, area_campo_m2, tolerancia_pct)` -> retorna divergência em m², percentual exato (`+6.24%` no caso padrão) e flag `exige_retificacao_area`.
   - `avaliar_checklist_e_regras(extracao, divergencia)` -> aplica regras contratuais/técnicas sobre titularidade, ônus ativos, validade de IPTU, SLA de guia (< 5 dias úteis) e retificação de área.
   - `validar_precedencia_eap(acoes)` -> verifica se a ordem e dependências WBS respeitam pré-requisitos (ex.: baixa de hipoteca, CND e retificação antes do registro definitivo).
4. Implementar o agente auditor em `src_demo2/agente_auditor.py` retornando obrigatoriamente uma instância válida de `AuditoriaPlanoOutput` (de `schemas.py`), suportando modo `LLM_REAL` (via Tool Calling) e modo `MOCK_OFFLINE` (usando as tools determinísticas reais em Python + síntese estruturada).
5. Gravar o resultado usando `salvar_json(resultado, FILE_02_AUDITORIA)` de `schemas.py` (`data/02_auditoria_plano.json`).
6. Construir a interface em `pages/2_Auditoria_e_EAP.py` exibindo:
   - Banner semáforo com `status_parecer` (`BLOQUEADO` / `PENDENTE` / `APROVADO`), `nivel_risco` e métricas de área (Matrícula vs. Campo vs. Divergência %).
   - Tabela de inconsistências colorida por gravidade com evidência e regra violada.
   - Checklist de documentos faltantes e visualização da Mini-EAP (tabela + gráfico de sequência/timeline ou diagrama de dependências por perfil: `OAB`, `CREA/CAU`, `CAMPO`, `PMO`).

---

> **Regra de branch (`feat/demo-02-auditoria`):** Não altere `schemas.py`, `app.py`, `.gitignore`, `.env.example`, `requirements.txt`, `data/mock_*.json` nem páginas/pastas de outras frentes. Trabalhe apenas em `pages/2_Auditoria_e_EAP.py`, na sua pasta `src_demo2/` e no seu arquivo de testes isolado `tests/test_demo2.py` (não crie nem edite arquivos compartilhados como `tests/__init__.py` ou `tests/conftest.py`). Caso precise de alguma biblioteca fora de `requirements.txt`, apenas liste no resumo final.
