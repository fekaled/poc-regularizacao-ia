"""
Suíte de testes isolada da Frente 3 (demo_03_geracao).

Execução:
    python -m unittest tests/test_demo3.py -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from docx import Document

_ROOT_DIR = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from schemas import (
    AcaoEAP,
    AuditoriaPlanoOutput,
    CitacaoFonte,
    DadosMatricula,
    DocumentoTriado,
    ExtracaoOutput,
    Inconsistencia,
    ItemAuditoriaGrounding,
    ItemChecklistFaltante,
    MinutaAuditadaOutput,
    carregar_auditoria,
    carregar_extracao,
)
from src_demo3.grounding import (
    auditar_grounding_deterministico,
    consolidar_relatorio_grounding,
    destacar_trechos_sem_lastro_html,
)
from src_demo3.llm_client import (
    ErroConfiguracaoLLM,
    ErroExecucaoLLM,
    detectar_provedores_disponiveis,
    resolver_configuracao_llm,
)
from src_demo3.pipeline_geracao import (
    HALLUCINACAO_SECAO_2_TEXTO,
    HALLUCINACAO_SECAO_3_TEXTO,
    atualizar_revisao_humana,
    executar_pipeline_geracao,
    gerar_minuta_markdown_offline,
    injetar_alucinacoes,
)


def _mock_chat_response(texto: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=texto))]
    )


def _extrair_todo_texto_docx(caminho_docx: Path) -> str:
    doc = Document(str(caminho_docx))
    partes: list[str] = []
    for sec in doc.sections:
        partes.extend(p.text for p in sec.header.paragraphs)
        partes.extend(p.text for p in sec.footer.paragraphs)
    partes.extend(p.text for p in doc.paragraphs)
    for tabela in doc.tables:
        for row in tabela.rows:
            for cell in row.cells:
                partes.append(cell.text)
    return "\n".join(partes)


class TestPipelineOfflineLimpo(unittest.TestCase):
    def test_pipeline_offline_limpo_gera_minuta_e_docx_100_lastreado(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dest_json = tmp / "03_minuta_auditada.json"
            dest_docx = tmp / "Relatorio_IMOVEL-PB-0042.docx"

            res = executar_pipeline_geracao(
                modo="MOCK_OFFLINE",
                simular_alucinacao=False,
                destino_json=dest_json,
                destino_docx=dest_docx,
                persistir=True,
            )

            minuta = res.minuta
            self.assertEqual(minuta.imovel_id, "IMOVEL-PB-0042")
            self.assertEqual(minuta.modo_execucao, "MOCK_OFFLINE")
            self.assertFalse(minuta.simulacao_alucinacao_ativa)

            for secao in (
                "1. Identificação do Ativo",
                "2. Situação Dominial e Fiscal",
                "3. Análise Cartográfica",
                "4. Parecer de Risco e Pendências Críticas",
                "5. Plano de Ação Sequenciado (EAP)",
                "6. Quadro de Aprovações Obrigatórias",
            ):
                self.assertIn(secao, minuta.conteudo_markdown)

            rel = minuta.relatorio_grounding
            self.assertTrue(rel.aprovado_auditoria_automatica)
            self.assertEqual(rel.taxa_lastro_pct, 100.0)
            self.assertEqual(rel.itens_sem_lastro, [])
            self.assertGreater(rel.total_afirmacoes, 5)
            self.assertEqual(rel.total_afirmacoes, rel.afirmacoes_lastreadas)

            perfis = [p.perfil_revisor for p in minuta.pontos_revisao_humana]
            self.assertEqual(perfis, ["OAB", "CREA/CAU", "PMP"])
            self.assertTrue(all(p.status == "PENDENTE" for p in minuta.pontos_revisao_humana))

            self.assertTrue(dest_json.exists())
            self.assertTrue(dest_docx.exists())
            self.assertIsNotNone(minuta.caminho_docx)

            recarregado = MinutaAuditadaOutput.model_validate_json(
                dest_json.read_text(encoding="utf-8")
            )
            self.assertEqual(recarregado.imovel_id, "IMOVEL-PB-0042")
            self.assertTrue(recarregado.relatorio_grounding.aprovado_auditoria_automatica)


class TestSimulacaoAlucinacaoEBloqueio(unittest.TestCase):
    def test_simulacao_alucinacao_bloqueia_e_remove_docx_obsoleto(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dest_json = tmp / "03_minuta_auditada.json"
            dest_docx = tmp / "Relatorio_IMOVEL-PB-0042.docx"
            dest_docx.write_bytes(b"stale-docx-must-be-removed")

            res = executar_pipeline_geracao(
                modo="MOCK_OFFLINE",
                simular_alucinacao=True,
                destino_json=dest_json,
                destino_docx=dest_docx,
                persistir=True,
            )

            minuta = res.minuta
            self.assertTrue(minuta.simulacao_alucinacao_ativa)
            self.assertIn("14.900,00 m²", minuta.conteudo_markdown)
            self.assertIn("ausência de ônus reais", minuta.conteudo_markdown.lower())

            rel = minuta.relatorio_grounding
            self.assertFalse(rel.aprovado_auditoria_automatica)
            self.assertLess(rel.taxa_lastro_pct, 100.0)
            self.assertGreaterEqual(len(rel.itens_sem_lastro), 2)

            texto_falhas = " | ".join(i.afirmacao for i in rel.itens_sem_lastro).lower()
            self.assertIn("14.900,00", texto_falhas)
            self.assertIn("ônus", texto_falhas)

            # Hard Governance Block
            self.assertIsNone(minuta.caminho_docx)
            self.assertFalse(dest_docx.exists())
            self.assertTrue(dest_json.exists())

            # Destaque visual seguro contra XSS
            preview_html = destacar_trechos_sem_lastro_html(
                minuta.conteudo_markdown + "\n<script>alert(1)</script>",
                rel.itens_sem_lastro,
            )
            self.assertIn("<mark", preview_html)
            self.assertIn("14.900,00 m²", preview_html)
            self.assertNotIn("<script>", preview_html)
            self.assertIn("&lt;script&gt;", preview_html)

    def test_injetar_alucinacoes_com_cabecalhos_h3(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        auditoria, _ = carregar_auditoria(usar_mock_se_ausente=True)
        md_h3 = "\n".join(
            [
                "### 1. Identificação do Ativo",
                "Texto seção 1.",
                "",
                "### 2. Situação Dominial e Fiscal",
                "Texto seção 2.",
                "",
                "### 3. Análise Cartográfica",
                "Texto seção 3.",
                "",
                "### 4. Parecer de Risco e Pendências Críticas",
                "Texto seção 4.",
                "",
                "### 5. Plano de Ação Sequenciado (EAP)",
                "Texto seção 5.",
                "",
                "### 6. Quadro de Aprovações Obrigatórias (OAB, CREA/CAU, PMP)",
                "Texto seção 6.",
            ]
        )

        modificado, _ = injetar_alucinacoes(md_h3, extracao, auditoria)
        self.assertNotIn("(Nota Injetada)", modificado)

        pos_sec2 = modificado.index("### 2.")
        pos_hal2 = modificado.index(HALLUCINACAO_SECAO_2_TEXTO)
        pos_sec3 = modificado.index("### 3.")
        pos_hal3 = modificado.index(HALLUCINACAO_SECAO_3_TEXTO)
        pos_sec4 = modificado.index("### 4.")

        self.assertLess(pos_sec2, pos_hal2)
        self.assertLess(pos_hal2, pos_sec3)
        self.assertLess(pos_sec3, pos_hal3)
        self.assertLess(pos_hal3, pos_sec4)


class TestMotorGroundingDeterministico(unittest.TestCase):
    def test_pipeline_dinamico_nao_chumbado_passa_100_pct(self) -> None:
        cit_mat = CitacaoFonte(
            arquivo="mat_sp.pdf",
            pagina=1,
            trecho_literal="Matrícula 99.100 - Área 8.400,00 m² - Proprietária Petrobras.",
        )
        extracao_dyn = ExtracaoOutput(
            gerado_em=datetime(2026, 11, 30, 10, 0, 0),
            modo_execucao="MOCK_OFFLINE",
            imovel_id="IMOVEL-SP-9999",
            nome_ativo="Base Operacional Campinas",
            municipio_uf="Campinas - SP",
            documentos=[
                DocumentoTriado(
                    arquivo="mat_sp.pdf",
                    tipo_documento="MATRICULA",
                    validade_ok=True,
                    data_emissao=date(2026, 11, 1),
                    data_validade=date(2026, 12, 1),
                    citacoes=[cit_mat],
                )
            ],
            matricula=DadosMatricula(
                numero="99.100",
                cartorio="1º RGI de Campinas - SP",
                municipio_uf="Campinas - SP",
                area_m2=8400.0,
                proprietario_registrado="Petróleo Brasileiro S.A. - Petrobras",
                titularidade_petrobras=True,
                observacao_posse=None,
                onus_ativos=[],
                citacao_pagina=cit_mat,
            ),
            guia_pagamento=None,
        )
        auditoria_dyn = AuditoriaPlanoOutput(
            gerado_em=datetime(2026, 11, 30, 10, 5, 0),
            modo_execucao="MOCK_OFFLINE",
            imovel_id="IMOVEL-SP-9999",
            status_parecer="APROVADO",
            nivel_risco="BAIXO",
            area_matricula_m2=8400.0,
            area_poligonal_campo_m2=8500.0,
            divergencia_area_m2=100.0,
            divergencia_area_pct=1.19,
            tolerancia_area_pct=5.0,
            exige_retificacao_area=False,
            resumo_executivo_auditoria="Ativo regular com divergência de +1,19% dentro da tolerância.",
            inconsistencias=[],
            checklist_faltante=[],
            eap_acoes=[
                AcaoEAP(
                    ordem=1,
                    codigo_wbs="1.1",
                    tarefa="Arquivar dossiê definitivo",
                    responsavel="PMO",
                    dependencias=[],
                    prazo_estimado_dias=3,
                    entregavel="Termo de encerramento",
                )
            ],
        )

        res = executar_pipeline_geracao(
            modo="MOCK_OFFLINE",
            simular_alucinacao=False,
            extracao=extracao_dyn,
            auditoria=auditoria_dyn,
            persistir=False,
        )
        self.assertEqual(res.minuta.imovel_id, "IMOVEL-SP-9999")
        self.assertIn("8.400,00 m²", res.minuta.conteudo_markdown)
        self.assertNotIn("IMOVEL-PB-0042", res.minuta.conteudo_markdown)
        self.assertTrue(res.minuta.relatorio_grounding.aprovado_auditoria_automatica)
        self.assertEqual(res.minuta.relatorio_grounding.taxa_lastro_pct, 100.0)

    def test_detectores_numericos_contradicoes_e_rebaixamento_hibrido(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        auditoria, _ = carregar_auditoria(usar_mock_se_ausente=True)

        md_base = gerar_minuta_markdown_offline(extracao, auditoria)
        md_adulterado = (
            md_base
            + "\n- Área estimada sem base: 9.999,00 m²."
            + "\n- Taxa extra inventada: R$ 9.500,00."
            + "\n- Índice inventado: 12,5%."
            + "\n- Imóvel encontra-se livre e desembaraçado e sem ônus reais."
        )

        itens_det = auditar_grounding_deterministico(md_adulterado, extracao, auditoria)
        falhas_det = [i for i in itens_det if not i.lastreado]
        self.assertGreaterEqual(len(falhas_det), 4)

        # Simula LLM otimista que aprovou erroneamente um número inventado
        itens_llm_otimista = [
            ItemAuditoriaGrounding(
                afirmacao="Área total consolidada de 14.900,00 m² confirmada.",
                lastreado=True,
                origem_comprovada="01_extracao.matricula.area_m2",
            ),
            ItemAuditoriaGrounding(
                afirmacao="Imóvel identificado como IMOVEL-PB-0042.",
                lastreado=True,
                origem_comprovada="01_extracao.imovel_id",
            ),
        ]
        rel = consolidar_relatorio_grounding(
            itens_llm=itens_llm_otimista,
            itens_deterministicos=itens_det,
            extracao=extracao,
            auditoria=auditoria,
        )
        self.assertFalse(rel.aprovado_auditoria_automatica)
        self.assertLess(rel.taxa_lastro_pct, 100.0)
        self.assertTrue(any("14.900,00" in i.afirmacao for i in rel.itens_sem_lastro))


class TestExportadorDocxEHitlSync(unittest.TestCase):
    def test_docx_contem_tabelas_e_sincroniza_hitl(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        auditoria, _ = carregar_auditoria(usar_mock_se_ausente=True)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dest_json = tmp / "03_minuta_auditada.json"
            dest_docx = tmp / "Relatorio_IMOVEL-PB-0042.docx"

            res = executar_pipeline_geracao(
                modo="MOCK_OFFLINE",
                simular_alucinacao=False,
                extracao=extracao,
                auditoria=auditoria,
                destino_json=dest_json,
                destino_docx=dest_docx,
                persistir=True,
            )

            texto_docx = _extrair_todo_texto_docx(dest_docx)
            self.assertIn("GERÊNCIA DE REGULARIZAÇÃO FUNDIÁRIA", texto_docx)
            self.assertIn("IMOVEL-PB-0042", texto_docx)
            self.assertIn("1. Identificação do Ativo", texto_docx)
            self.assertIn("5. Plano de Ação Sequenciado (EAP)", texto_docx)
            self.assertIn("INC-01", texto_docx)
            self.assertIn("INC-04", texto_docx)
            self.assertIn("3.1", texto_docx)
            self.assertIn("OAB", texto_docx)
            self.assertIn("CREA/CAU", texto_docx)
            self.assertIn("PMP", texto_docx)

            # Atualiza decisões HITL e verifica sincronização JSON + .docx
            minuta_atualizada = atualizar_revisao_humana(
                minuta=res.minuta,
                atualizacoes_status={
                    "OAB": "APROVADO",
                    "CREA/CAU": "AJUSTE_SOLICITADO",
                },
                extracao=extracao,
                auditoria=auditoria,
                destino_json=dest_json,
                destino_docx=dest_docx,
            )

            status_map = {
                p.perfil_revisor: p.status for p in minuta_atualizada.pontos_revisao_humana
            }
            self.assertEqual(status_map["OAB"], "APROVADO")
            self.assertEqual(status_map["CREA/CAU"], "AJUSTE_SOLICITADO")
            self.assertEqual(status_map["PMP"], "PENDENTE")

            recarregado = MinutaAuditadaOutput.model_validate_json(
                dest_json.read_text(encoding="utf-8")
            )
            self.assertEqual(
                {p.perfil_revisor: p.status for p in recarregado.pontos_revisao_humana},
                status_map,
            )

            texto_docx_sync = _extrair_todo_texto_docx(dest_docx)
            self.assertIn("APROVADO", texto_docx_sync)
            self.assertIn("AJUSTE_SOLICITADO", texto_docx_sync)


class TestLLMRealMockedECrossModel(unittest.TestCase):
    def test_prioridade_provedores_e_erro_sem_chave(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            disp = detectar_provedores_disponiveis()
            self.assertEqual(
                disp,
                {"openrouter": False, "custom": False, "openai": False, "gemini": False},
            )
            with self.assertRaises(ErroConfiguracaoLLM):
                resolver_configuracao_llm("auto")

        with mock.patch.dict(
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

        with mock.patch.dict(
            os.environ,
            {
                "LLM_BASE_URL": "http://localhost:4000/v1",
                "LLM_API_KEY": "gw-key",
                "OPENAI_API_KEY": "oa-key",
            },
            clear=True,
        ):
            cfg = resolver_configuracao_llm("auto")
            self.assertEqual(cfg.provedor, "custom")

        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "oa-key"}, clear=True):
            self.assertEqual(resolver_configuracao_llm("auto").provedor, "openai")

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "gm-key"}, clear=True):
            self.assertEqual(resolver_configuracao_llm("auto").provedor, "gemini")

    def test_llm_real_cross_model_com_fallback_json_object_e_bloqueio_hibrido(self) -> None:
        extracao, _ = carregar_extracao(usar_mock_se_ausente=True)
        auditoria, _ = carregar_auditoria(usar_mock_se_ausente=True)
        md_limpo = gerar_minuta_markdown_offline(extracao, auditoria)

        payload_grounding = {
            "itens": [
                {
                    "afirmacao": "Imóvel IMOVEL-PB-0042 com Matrícula nº 18.450 e área de 12.500,00 m².",
                    "lastreado": True,
                    "origem_comprovada": "01_extracao.matricula",
                    "motivo_falha": None,
                },
                {
                    "afirmacao": "Divergência cartográfica de +6,24% (poligonal 13.280,00 m²).",
                    "lastreado": True,
                    "origem_comprovada": "02_auditoria.divergencia_area_pct",
                    "motivo_falha": None,
                },
            ]
        }
        json_com_cerca = f"```json\n{json.dumps(payload_grounding, ensure_ascii=False)}\n```"

        cliente_redator = mock.MagicMock()
        cliente_redator.chat.completions.create.return_value = _mock_chat_response(md_limpo)

        # Simula rejeição de json_schema na 1ª tentativa e sucesso no retry com json_object
        cliente_auditor = mock.MagicMock()
        cliente_auditor.chat.completions.create.side_effect = [
            ValueError("json_schema not supported by upstream model"),
            _mock_chat_response(json_com_cerca),
        ]

        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "or-test-key"}, clear=True):
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp = Path(tmpdir)
                dest_json = tmp / "03_minuta.json"
                dest_docx = tmp / "Relatorio.docx"

                res = executar_pipeline_geracao(
                    modo="LLM_REAL",
                    simular_alucinacao=False,
                    provedor="openrouter",
                    modelo_redator="google/gemini-2.5-flash",
                    modelo_auditor="anthropic/claude-sonnet-4",
                    extracao=extracao,
                    auditoria=auditoria,
                    destino_json=dest_json,
                    destino_docx=dest_docx,
                    persistir=True,
                    client_redator_override=cliente_redator,
                    client_auditor_override=cliente_auditor,
                )

                self.assertEqual(res.provedor_usado, "openrouter")
                self.assertEqual(res.modelo_redator, "google/gemini-2.5-flash")
                self.assertEqual(res.modelo_auditor, "anthropic/claude-sonnet-4")
                self.assertEqual(res.minuta.modo_execucao, "LLM_REAL")
                self.assertTrue(res.minuta.relatorio_grounding.aprovado_auditoria_automatica)
                self.assertTrue(dest_docx.exists())

                self.assertEqual(
                    cliente_redator.chat.completions.create.call_args.kwargs["model"],
                    "google/gemini-2.5-flash",
                )
                self.assertEqual(cliente_auditor.chat.completions.create.call_count, 2)
                self.assertEqual(
                    cliente_auditor.chat.completions.create.call_args.kwargs["model"],
                    "anthropic/claude-sonnet-4",
                )

                # Agora testa simulação de alucinação no LLM_REAL mesmo se LLM Auditor retornar apenas itens válidos
                cliente_auditor_otimista = mock.MagicMock()
                cliente_auditor_otimista.chat.completions.create.return_value = _mock_chat_response(
                    json.dumps(payload_grounding, ensure_ascii=False)
                )
                res_blo = executar_pipeline_geracao(
                    modo="LLM_REAL",
                    simular_alucinacao=True,
                    provedor="openrouter",
                    modelo_redator="google/gemini-2.5-flash",
                    modelo_auditor="anthropic/claude-sonnet-4",
                    extracao=extracao,
                    auditoria=auditoria,
                    destino_json=dest_json,
                    destino_docx=dest_docx,
                    persistir=True,
                    client_redator_override=cliente_redator,
                    client_auditor_override=cliente_auditor_otimista,
                )
                self.assertFalse(res_blo.minuta.relatorio_grounding.aprovado_auditoria_automatica)
                self.assertIsNone(res_blo.minuta.caminho_docx)
                self.assertFalse(dest_docx.exists())

                # Simula falha de API -> ErroExecucaoLLM
                cliente_falho = mock.MagicMock()
                cliente_falho.chat.completions.create.side_effect = RuntimeError("Timeout 504")
                with self.assertRaises(ErroExecucaoLLM):
                    executar_pipeline_geracao(
                        modo="LLM_REAL",
                        simular_alucinacao=False,
                        provedor="openrouter",
                        extracao=extracao,
                        auditoria=auditoria,
                        persistir=False,
                        client_redator_override=cliente_falho,
                    )


if __name__ == "__main__":
    unittest.main()
