"""
Suíte de testes isolada da Frente 2 (`demo_02_auditoria`).
Executar com: python -m unittest discover -s tests -p "test_demo2.py" -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from schemas import (  # noqa: E402
    FILE_02_AUDITORIA,
    FILE_02_MOCK,
    AcaoEAP,
    AuditoriaPlanoOutput,
    CitacaoFonte,
    DadosMatricula,
    DocumentoTriado,
    ExtracaoOutput,
    GuiaPagamento,
    carregar_extracao,
    salvar_json,
)
from src_demo2 import (  # noqa: E402
    ErroConfiguracaoLLM,
    ErroExecucaoLLM,
    avaliar_checklist_e_regras,
    calcular_divergencia_area,
    executar_auditoria,
    reparar_precedencia_eap,
    resolver_configuracao_llm,
    validar_precedencia_eap,
)


def _extracao_base_limpa() -> ExtracaoOutput:
    """Cria uma ExtracaoOutput sintética totalmente conforme (APROVADO)."""
    hoje = date(2026, 11, 30)
    cit_mat = CitacaoFonte(
        arquivo="01_Matricula_Limpa.pdf",
        pagina=1,
        trecho_literal="Matrícula 99.100 - Área 10.000,00 m² - Proprietária: Petrobras S.A.",
    )
    cit_iptu = CitacaoFonte(
        arquivo="02_CND_IPTU.pdf",
        pagina=1,
        trecho_literal="Certidão Negativa de Débitos - Situação: Regular, sem débitos.",
    )
    cit_guia = CitacaoFonte(
        arquivo="03_Guia_GRERJ.pdf",
        pagina=1,
        trecho_literal="Guia GRERJ - Valor: R$ 950,00 - Vencimento em 7 dias úteis.",
    )
    return ExtracaoOutput(
        imovel_id="IMOVEL-PB-TESTE",
        nome_ativo="Estação Teste Conforme",
        municipio_uf="Duque de Caxias - RJ",
        documentos=[
            DocumentoTriado(
                arquivo="01_Matricula_Limpa.pdf",
                tipo_documento="MATRICULA",
                pertence_ao_imovel=True,
                legivel=True,
                data_emissao=hoje - timedelta(days=5),
                data_validade=hoje + timedelta(days=25),
                validade_ok=True,
                alertas=[],
                citacoes=[cit_mat],
            ),
            DocumentoTriado(
                arquivo="02_CND_IPTU.pdf",
                tipo_documento="CERTIDAO_FISCAL_IPTU",
                pertence_ao_imovel=True,
                legivel=True,
                data_emissao=hoje - timedelta(days=15),
                data_validade=hoje + timedelta(days=165),
                validade_ok=True,
                alertas=[],
                citacoes=[cit_iptu],
            ),
            DocumentoTriado(
                arquivo="03_Guia_GRERJ.pdf",
                tipo_documento="GUIA_PAGAMENTO",
                pertence_ao_imovel=True,
                legivel=True,
                data_emissao=hoje - timedelta(days=1),
                data_validade=hoje + timedelta(days=9),
                validade_ok=True,
                alertas=[],
                citacoes=[cit_guia],
            ),
        ],
        matricula=DadosMatricula(
            numero="99.100",
            cartorio="2º Ofício de Registro de Imóveis de Duque de Caxias - RJ",
            municipio_uf="Duque de Caxias - RJ",
            area_m2=10000.0,
            proprietario_registrado="Petróleo Brasileiro S.A. - Petrobras",
            titularidade_petrobras=True,
            observacao_posse=None,
            onus_ativos=[],
            citacao_pagina=cit_mat,
        ),
        guia_pagamento=GuiaPagamento(
            tipo_guia="GRERJ - Emolumentos Cartorários",
            valor_brl=950.0,
            data_vencimento=hoje + timedelta(days=9),
            dias_uteis_ate_vencimento=7,
            sla_minimo_dias_uteis=5,
            sla_alerta=False,
            mensagem_sla="Guia enviada dentro do SLA contratual.",
            citacao=cit_guia,
        ),
    )


class _FakeToolCall:
    def __init__(self, call_id: str, name: str, arguments: dict) -> None:
        self.id = call_id
        self.function = SimpleNamespace(name=name, arguments=json.dumps(arguments))


class _FakeMessage:
    def __init__(self, content: str | None = None, tool_calls: list | None = None) -> None:
        self.content = content
        self.tool_calls = tool_calls or []


class _FakeClient:
    """Cliente OpenAI fake que reproduz respostas sequenciais para testar Tool Calling."""

    def __init__(self, steps: list[Any]) -> None:
        self._steps = list(steps)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self._steps:
            raise AssertionError("FakeClient ficou sem respostas configuradas.")
        nxt = self._steps.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return SimpleNamespace(choices=[SimpleNamespace(message=nxt)])


class TestDivergenciaArea(unittest.TestCase):
    def test_caso_padrao_imovel_pb_0042(self) -> None:
        res = calcular_divergencia_area(12500.0, 13280.0, 5.0)
        self.assertEqual(res["divergencia_area_m2"], 780.0)
        self.assertEqual(res["divergencia_area_pct"], 6.24)
        self.assertTrue(res["exige_retificacao_area"])
        self.assertEqual(res["direcao"], "ACRESCIMO")
        self.assertIn("+6,24%", res["formula_evidencia"])

    def test_fronteira_exata_tolerancia(self) -> None:
        exata = calcular_divergencia_area(12500.0, 13125.0, 5.0)
        self.assertEqual(exata["divergencia_area_pct"], 5.0)
        self.assertFalse(exata["exige_retificacao_area"])

        acima = calcular_divergencia_area(12500.0, 13126.25, 5.0)
        self.assertEqual(acima["divergencia_area_pct"], 5.01)
        self.assertTrue(acima["exige_retificacao_area"])

    def test_divergencia_negativa_exige_retificacao(self) -> None:
        res = calcular_divergencia_area(12500.0, 11500.0, 5.0)
        self.assertEqual(res["divergencia_area_m2"], -1000.0)
        self.assertEqual(res["divergencia_area_pct"], -8.0)
        self.assertTrue(res["exige_retificacao_area"])
        self.assertEqual(res["direcao"], "REDUCAO")

    def test_entradas_invalidas_levantam_value_error(self) -> None:
        with self.assertRaises(ValueError):
            calcular_divergencia_area(0.0, 1000.0, 5.0)
        with self.assertRaises(ValueError):
            calcular_divergencia_area(1000.0, -10.0, 5.0)
        with self.assertRaises(ValueError):
            calcular_divergencia_area(1000.0, 1000.0, -1.0)


class TestRegrasEChecklist(unittest.TestCase):
    def test_mock_01_padrao_gera_4_inconsistencias_e_bloqueado(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        div = calcular_divergencia_area(extracao.matricula.area_m2, 13280.0, 5.0)
        regras = avaliar_checklist_e_regras(extracao, div)

        self.assertEqual(regras["status_parecer"], "BLOQUEADO")
        self.assertEqual(regras["nivel_risco"], "ALTO")
        self.assertEqual(len(regras["inconsistencias"]), 4)
        self.assertEqual(
            [i["id"] for i in regras["inconsistencias"]],
            ["INC-01", "INC-02", "INC-03", "INC-04"],
        )
        self.assertEqual(
            [i["eixo"] for i in regras["inconsistencias"]],
            ["CARTOGRAFICO", "DOMINIAL", "FISCAL", "FINANCEIRO_SLA"],
        )
        self.assertEqual(len(regras["checklist_faltante"]), 4)
        self.assertEqual(len(regras["eap_acoes_sugeridas"]), 5)

    def test_area_dentro_tolerancia_remove_retificacao_da_eap(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        div = calcular_divergencia_area(extracao.matricula.area_m2, 12800.0, 5.0)
        regras = avaliar_checklist_e_regras(extracao, div)

        self.assertFalse(div["exige_retificacao_area"])
        self.assertEqual(regras["status_parecer"], "BLOQUEADO")
        eixos = [i["eixo"] for i in regras["inconsistencias"]]
        self.assertNotIn("CARTOGRAFICO", eixos)
        self.assertEqual(len(regras["inconsistencias"]), 3)
        responsaveis_eap = [a["responsavel"] for a in regras["eap_acoes_sugeridas"]]
        self.assertNotIn("CREA/CAU", responsaveis_eap)

    def test_apenas_sla_gera_pendente_medio(self) -> None:
        ext = _extracao_base_limpa()
        assert ext.guia_pagamento is not None
        ext.guia_pagamento.dias_uteis_ate_vencimento = 2
        ext.guia_pagamento.sla_alerta = True

        div = calcular_divergencia_area(ext.matricula.area_m2, 10100.0, 5.0)
        regras = avaliar_checklist_e_regras(ext, div)

        self.assertEqual(regras["status_parecer"], "PENDENTE")
        self.assertEqual(regras["nivel_risco"], "MEDIO")
        self.assertEqual(len(regras["inconsistencias"]), 1)
        self.assertEqual(regras["inconsistencias"][0]["eixo"], "FINANCEIRO_SLA")

    def test_cenario_limpo_gera_aprovado_baixo(self) -> None:
        ext = _extracao_base_limpa()
        div = calcular_divergencia_area(ext.matricula.area_m2, 10200.0, 5.0)
        regras = avaliar_checklist_e_regras(ext, div)

        self.assertEqual(regras["status_parecer"], "APROVADO")
        self.assertEqual(regras["nivel_risco"], "BAIXO")
        self.assertEqual(regras["inconsistencias"], [])
        self.assertEqual(regras["checklist_faltante"], [])
        self.assertGreaterEqual(len(regras["eap_acoes_sugeridas"]), 1)

    def test_edge_cases_iptu_ausente_ilegivel_e_doc_outro_imovel(self) -> None:
        ext = _extracao_base_limpa()
        ext.documentos = [
            d for d in ext.documentos if d.tipo_documento != "CERTIDAO_FISCAL_IPTU"
        ]
        ext.documentos[0].legivel = False
        ext.documentos[1].pertence_ao_imovel = False

        div = calcular_divergencia_area(ext.matricula.area_m2, 10000.0, 5.0)
        regras = avaliar_checklist_e_regras(ext, div)

        self.assertEqual(regras["status_parecer"], "BLOQUEADO")
        titulos = " | ".join(i["titulo"] for i in regras["inconsistencias"])
        self.assertIn("ausente", titulos.lower())
        self.assertIn("ilegível", titulos.lower())
        self.assertIn("divergente", titulos.lower())


class TestValidacaoPrecedenciaEAP(unittest.TestCase):
    def test_mock_02_valido_com_cpm_55_dias(self) -> None:
        mock_02 = AuditoriaPlanoOutput.model_validate_json(
            FILE_02_MOCK.read_text(encoding="utf-8")
        )
        res = validar_precedencia_eap(mock_02.eap_acoes)
        self.assertTrue(res["valido"], msg=res["erros"])
        self.assertEqual(res["erros"], [])
        self.assertEqual(res["duracao_total_dias"], 55)
        self.assertEqual(res["caminho_critico_wbs"], ["2.1", "3.1"])

    def test_detecta_ciclo_referencia_inexistente_duplicado_e_ordem(self) -> None:
        acoes_ciclo = [
            AcaoEAP(
                ordem=1,
                codigo_wbs="1.1",
                tarefa="Baixa de hipoteca Av. 04",
                responsavel="OAB",
                dependencias=["2.1"],
                prazo_estimado_dias=10,
                entregavel="Baixa",
            ),
            AcaoEAP(
                ordem=2,
                codigo_wbs="2.1",
                tarefa="Protocolar transferência definitiva",
                responsavel="OAB",
                dependencias=["1.1"],
                prazo_estimado_dias=20,
                entregavel="Registro",
            ),
        ]
        res_ciclo = validar_precedencia_eap(acoes_ciclo)
        self.assertFalse(res_ciclo["valido"])
        self.assertTrue(any("ciclo" in e.lower() for e in res_ciclo["erros"]))

        acoes_ref_dupl = [
            AcaoEAP(
                ordem=1,
                codigo_wbs="1.1",
                tarefa="Emitir CND IPTU",
                responsavel="CAMPO",
                dependencias=["9.9"],
                prazo_estimado_dias=5,
                entregavel="CND",
            ),
            AcaoEAP(
                ordem=2,
                codigo_wbs="1.1",
                tarefa="Duplicada",
                responsavel="PMO",
                dependencias=[],
                prazo_estimado_dias=5,
                entregavel="X",
            ),
        ]
        res_dup = validar_precedencia_eap(acoes_ref_dupl)
        self.assertFalse(res_dup["valido"])
        self.assertTrue(any("duplicado" in e.lower() for e in res_dup["erros"]))
        self.assertTrue(any("inexistente" in e.lower() for e in res_dup["erros"]))

    def test_detecta_violacao_prerequisito_dominio_e_repara(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        div = calcular_divergencia_area(extracao.matricula.area_m2, 13280.0, 5.0)
        regras = avaliar_checklist_e_regras(extracao, div)
        baseline = [AcaoEAP.model_validate(a) for a in regras["eap_acoes_sugeridas"]]

        # Remove dependência de baixa de hipoteca (2.1) na ação final (3.1) e inverte ordem
        quebrada = [
            baseline[0],
            baseline[1],
            baseline[3],
            baseline[4].model_copy(update={"ordem": 4, "dependencias": ["1.2", "2.2"]}),
            baseline[2].model_copy(update={"ordem": 5}),
        ]
        res = validar_precedencia_eap(quebrada, flags_regras=regras["flags_regras"])
        self.assertFalse(res["valido"])
        self.assertTrue(any("pré-requisito de domínio" in e.lower() for e in res["erros"]))

        reparada, avisos = reparar_precedencia_eap(
            quebrada, flags_regras=regras["flags_regras"], baseline_acoes=baseline
        )
        self.assertTrue(avisos)
        res_reparada = validar_precedencia_eap(
            reparada, flags_regras=regras["flags_regras"]
        )
        self.assertTrue(res_reparada["valido"], msg=res_reparada["erros"])


class TestAgenteAuditorOffline(unittest.TestCase):
    def test_round_trip_offline_e_persistencia(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        resultado = executar_auditoria(
            extracao=extracao,
            area_poligonal_campo_m2=13280.0,
            tolerancia_area_pct=5.0,
            modo="MOCK_OFFLINE",
        )

        self.assertEqual(resultado.auditoria.modo_execucao, "MOCK_OFFLINE")
        self.assertEqual(resultado.auditoria.status_parecer, "BLOQUEADO")
        self.assertEqual(resultado.auditoria.divergencia_area_pct, 6.24)
        self.assertTrue(resultado.validacao_eap["valido"])
        self.assertEqual(
            [r.tool_name for r in resultado.rastro_tools],
            [
                "calcular_divergencia_area",
                "avaliar_checklist_e_regras",
                "validar_precedencia_eap",
            ],
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            destino = Path(tmpdir) / "02_auditoria_plano.json"
            salvar_json(resultado.auditoria, destino)
            carregada = AuditoriaPlanoOutput.model_validate_json(
                destino.read_text(encoding="utf-8")
            )
            self.assertEqual(carregada.imovel_id, "IMOVEL-PB-0042")
            self.assertEqual(len(carregada.eap_acoes), 5)


class TestAgenteAuditorLLMRealMocked(unittest.TestCase):
    def test_prioridade_provedor_e_erro_sem_chave(self) -> None:
        with patch("src_demo2.agente_auditor.load_dotenv"):
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ErroConfiguracaoLLM):
                    resolver_configuracao_llm("auto")

            with patch.dict(
                os.environ,
                {
                    "OPENROUTER_API_KEY": "or-key",
                    "OPENAI_API_KEY": "oa-key",
                    "GEMINI_API_KEY": "gm-key",
                },
                clear=True,
            ):
                cfg = resolver_configuracao_llm("auto")
                self.assertEqual(cfg.provedor, "openrouter")
                self.assertEqual(cfg.base_url, "https://openrouter.ai/api/v1")

            with patch.dict(
                os.environ,
                {"OPENAI_API_KEY": "oa-key", "GEMINI_API_KEY": "gm-key"},
                clear=True,
            ):
                cfg = resolver_configuracao_llm("auto")
                self.assertEqual(cfg.provedor, "openai")

            with patch.dict(os.environ, {"GEMINI_API_KEY": "gm-key"}, clear=True):
                cfg = resolver_configuracao_llm("auto")
                self.assertEqual(cfg.provedor, "gemini")

    def _payload_valido_llm(self) -> dict[str, Any]:
        mock_02 = json.loads(FILE_02_MOCK.read_text(encoding="utf-8"))
        return {
            "status_parecer": mock_02["status_parecer"],
            "nivel_risco": mock_02["nivel_risco"],
            "area_matricula_m2": mock_02["area_matricula_m2"],
            "area_poligonal_campo_m2": mock_02["area_poligonal_campo_m2"],
            "divergencia_area_m2": mock_02["divergencia_area_m2"],
            "divergencia_area_pct": mock_02["divergencia_area_pct"],
            "tolerancia_area_pct": mock_02["tolerancia_area_pct"],
            "exige_retificacao_area": mock_02["exige_retificacao_area"],
            "resumo_executivo_auditoria": mock_02["resumo_executivo_auditoria"],
            "inconsistencias": mock_02["inconsistencias"],
            "checklist_faltante": mock_02["checklist_faltante"],
            "eap_acoes": mock_02["eap_acoes"],
        }

    def test_tool_calling_multi_turno_mockado(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        payload = self._payload_valido_llm()
        div_args = {"area_matricula_m2": 12500.0, "area_campo_m2": 13280.0, "tolerancia_pct": 5.0}
        div_res = calcular_divergencia_area(**div_args)

        fake_client = _FakeClient(
            [
                _FakeMessage(
                    tool_calls=[
                        _FakeToolCall("tc1", "calcular_divergencia_area", div_args),
                    ]
                ),
                _FakeMessage(
                    tool_calls=[
                        _FakeToolCall(
                            "tc2", "avaliar_checklist_e_regras", {"divergencia": div_res}
                        ),
                    ]
                ),
                _FakeMessage(
                    tool_calls=[
                        _FakeToolCall(
                            "tc3",
                            "validar_precedencia_eap",
                            {"acoes": payload["eap_acoes"]},
                        ),
                    ]
                ),
                _FakeMessage(content=f"```json\n{json.dumps(payload, ensure_ascii=False)}\n```"),
            ]
        )

        with patch("src_demo2.agente_auditor.load_dotenv"):
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}, clear=True):
                res = executar_auditoria(
                    extracao=extracao,
                    area_poligonal_campo_m2=13280.0,
                    tolerancia_area_pct=5.0,
                    modo="LLM_REAL",
                    client_override=fake_client,
                )

        self.assertEqual(res.auditoria.modo_execucao, "LLM_REAL")
        self.assertEqual(res.provedor_usado, "openrouter")
        self.assertEqual(res.auditoria.divergencia_area_pct, 6.24)
        self.assertEqual(res.avisos_guardrail, [])
        origens = [r.origem for r in res.rastro_tools]
        self.assertEqual(origens.count("PYTHON_TOOL_CALL"), 3)
        self.assertIn("GUARDRAIL_POS_VALIDACAO", origens)

    def test_autocorrecao_eap_1_tentativa(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        payload_ruim = self._payload_valido_llm()
        # Omite 2.1 (baixa de hipoteca) das dependências de 3.1
        payload_ruim["eap_acoes"][4]["dependencias"] = ["1.2", "2.2"]
        payload_bom = self._payload_valido_llm()

        fake_client = _FakeClient(
            [
                _FakeMessage(content=json.dumps(payload_ruim, ensure_ascii=False)),
                _FakeMessage(content=json.dumps(payload_bom, ensure_ascii=False)),
            ]
        )

        with patch("src_demo2.agente_auditor.load_dotenv"):
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}, clear=True):
                res = executar_auditoria(
                    extracao=extracao,
                    modo="LLM_REAL",
                    client_override=fake_client,
                )

        self.assertEqual(len(fake_client.calls), 2)
        self.assertTrue(res.validacao_eap["valido"])
        self.assertEqual(res.avisos_guardrail, [])

    def test_guardrail_corrige_alucinacao_matematica_e_rebaixamento_parecer(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        payload_alucinado = self._payload_valido_llm()
        payload_alucinado["divergencia_area_pct"] = 9.99
        payload_alucinado["status_parecer"] = "APROVADO"
        payload_alucinado["nivel_risco"] = "BAIXO"

        fake_client = _FakeClient(
            [_FakeMessage(content=json.dumps(payload_alucinado, ensure_ascii=False))]
        )

        with patch("src_demo2.agente_auditor.load_dotenv"):
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}, clear=True):
                res = executar_auditoria(
                    extracao=extracao,
                    modo="LLM_REAL",
                    client_override=fake_client,
                )

        self.assertEqual(res.auditoria.divergencia_area_pct, 6.24)
        self.assertEqual(res.auditoria.status_parecer, "BLOQUEADO")
        self.assertEqual(res.auditoria.nivel_risco, "ALTO")
        self.assertGreaterEqual(len(res.avisos_guardrail), 3)

    def test_erro_api_levanta_erro_execucao_llm(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        fake_client = _FakeClient([RuntimeError("timeout simulado")])

        with patch("src_demo2.agente_auditor.load_dotenv"):
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}, clear=True):
                with self.assertRaises(ErroExecucaoLLM):
                    executar_auditoria(
                        extracao=extracao,
                        modo="LLM_REAL",
                        client_override=fake_client,
                    )


class TestStreamlitPage2Smoke(unittest.TestCase):
    def test_page2_executa_e_grava_auditoria_sem_excecoes(self) -> None:
        from streamlit.testing.v1 import AppTest

        backup_bytes: bytes | None = (
            FILE_02_AUDITORIA.read_bytes() if FILE_02_AUDITORIA.exists() else None
        )
        try:
            if FILE_02_AUDITORIA.exists():
                FILE_02_AUDITORIA.unlink()

            at = AppTest.from_file(
                str(ROOT_DIR / "pages" / "2_Auditoria_e_EAP.py"),
                default_timeout=20,
            )
            at.run()
            self.assertEqual(len(at.exception), 0, msg=at.exception)

            botoes_exec = [
                b for b in at.button if "Executar Auditoria" in b.label
            ]
            self.assertEqual(len(botoes_exec), 1)
            botoes_exec[0].click()
            at.run()

            self.assertEqual(len(at.exception), 0, msg=at.exception)
            self.assertTrue(FILE_02_AUDITORIA.exists())
            aud = AuditoriaPlanoOutput.model_validate_json(
                FILE_02_AUDITORIA.read_text(encoding="utf-8")
            )
            self.assertEqual(aud.imovel_id, "IMOVEL-PB-0042")
            self.assertEqual(aud.status_parecer, "BLOQUEADO")
            self.assertEqual(aud.divergencia_area_pct, 6.24)
        finally:
            if backup_bytes is not None:
                FILE_02_AUDITORIA.write_bytes(backup_bytes)
            elif FILE_02_AUDITORIA.exists():
                FILE_02_AUDITORIA.unlink()


if __name__ == "__main__":
    unittest.main()
