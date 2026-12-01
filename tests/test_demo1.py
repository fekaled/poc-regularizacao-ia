"""Suíte de testes automatizados (stdlib unittest) para Frente 1 (demo_01_ingestao)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fpdf import FPDF

from schemas import (
    CitacaoFonte,
    DocumentoTriado,
    ExtracaoOutput,
    GuiaPagamento,
    salvar_json,
)
from src_demo1.extrator import (
    ErroConfiguracaoLLM,
    ErroExecucaoLLM,
    executar_extracao,
    resolver_configuracao_llm,
)
from src_demo1.gerar_docs_sinteticos import gerar_pdfs_caso_imovel_pb_0042
from src_demo1.pdf_reader import ler_pdf_arquivo, ler_pdf_bytes, ler_pdfs_diretorio
from src_demo1.validacoes import (
    adicionar_dias_uteis,
    contar_dias_uteis,
    validar_sla_guia,
    validar_validade_documento,
    verificar_citacao,
)


def _criar_pdf_em_branco(destino: Path) -> Path:
    pdf = FPDF()
    pdf.add_page()
    pdf.output(str(destino))
    return destino


def _resposta_chat_simulada(texto_json: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=texto_json))]
    )


class TestGeracaoPDFs(unittest.TestCase):
    def test_geracao_pdfs_dia_util_e_fim_de_semana(self) -> None:
        for ref in (date(2026, 11, 29), date(2026, 12, 2)):
            with self.subTest(data_referencia=ref.isoformat()):
                with tempfile.TemporaryDirectory() as tmp:
                    out_dir = Path(tmp)
                    caminhos = gerar_pdfs_caso_imovel_pb_0042(
                        output_dir=out_dir,
                        data_referencia=ref,
                    )
                    self.assertEqual(
                        [c.name for c in caminhos],
                        [
                            "01_Matricula_18450_IMOVEL-PB-0042.pdf",
                            "02_Certidao_IPTU_IMOVEL-PB-0042.pdf",
                            "03_Guia_GRERJ_IMOVEL-PB-0042.pdf",
                        ],
                    )

                    mat = ler_pdf_arquivo(caminhos[0])
                    iptu = ler_pdf_arquivo(caminhos[1])
                    grerj = ler_pdf_arquivo(caminhos[2])

                    self.assertTrue(mat.legivel)
                    self.assertTrue(iptu.legivel)
                    self.assertTrue(grerj.legivel)

                    self.assertEqual(mat.total_paginas, 2)
                    self.assertEqual(iptu.total_paginas, 1)
                    self.assertEqual(grerj.total_paginas, 1)

                    p1_norm = " ".join(mat.paginas[0].texto.split())
                    p2_norm = " ".join(mat.paginas[1].texto.split())
                    iptu_norm = " ".join(iptu.paginas[0].texto.split())
                    grerj_norm = " ".join(grerj.paginas[0].texto.split())

                    self.assertIn("12.500,00 m²", p1_norm)
                    self.assertIn("Indústria Metalúrgica Guanabara Ltda.", p1_norm)
                    self.assertIn("Promessa de Compra e Venda", p1_norm)
                    self.assertIn("Av. 04", p2_norm)
                    self.assertIn("Banco Regional de Fomento S.A.", p2_norm)

                    self.assertIn("DÉBITO DE IPTU", iptu_norm)
                    self.assertIn("R$ 1.850,00", grerj_norm)
                    venc_esperado = adicionar_dias_uteis(ref, 3).strftime("%Y%m%d")
                    self.assertIn(venc_esperado, grerj_norm)


class TestValidacoesDeterministicas(unittest.TestCase):
    def test_invariante_dias_uteis_todos_os_dias_da_semana(self) -> None:
        segunda = date(2026, 11, 23)
        for offset in range(7):
            ref = segunda + timedelta(days=offset)
            alvo_3 = adicionar_dias_uteis(ref, 3)
            self.assertEqual(contar_dias_uteis(ref, alvo_3), 3)
            self.assertEqual(contar_dias_uteis(ref, ref), 0)

    def test_contar_dias_uteis_vencido_e_fronteira_sla(self) -> None:
        ref = date(2026, 12, 2)  # quarta-feira
        self.assertEqual(contar_dias_uteis(ref, date(2026, 11, 30)), -2)

        cit = CitacaoFonte(arquivo="guia.pdf", pagina=1, trecho_literal="Valor Total: R$ 1.850,00")
        guia_errada_llm = GuiaPagamento(
            tipo_guia="GRERJ",
            valor_brl=1850.0,
            data_vencimento=adicionar_dias_uteis(ref, 3),
            dias_uteis_ate_vencimento=10,
            sla_minimo_dias_uteis=2,
            sla_alerta=False,
            mensagem_sla="OK",
            citacao=cit,
        )
        corrigida = validar_sla_guia(guia_errada_llm, data_referencia=ref, sla_minimo=5)
        self.assertEqual(corrigida.dias_uteis_ate_vencimento, 3)
        self.assertEqual(corrigida.sla_minimo_dias_uteis, 5)
        self.assertTrue(corrigida.sla_alerta)

        guia_4 = validar_sla_guia(
            guia_errada_llm.model_copy(update={"data_vencimento": adicionar_dias_uteis(ref, 4)}),
            data_referencia=ref,
        )
        self.assertEqual(guia_4.dias_uteis_ate_vencimento, 4)
        self.assertTrue(guia_4.sla_alerta)

        guia_5 = validar_sla_guia(
            guia_errada_llm.model_copy(update={"data_vencimento": adicionar_dias_uteis(ref, 5)}),
            data_referencia=ref,
        )
        self.assertEqual(guia_5.dias_uteis_ate_vencimento, 5)
        self.assertFalse(guia_5.sla_alerta)

    def test_validade_certidao_e_ilegivel(self) -> None:
        ref = date(2026, 11, 30)
        cert_vencida = DocumentoTriado(
            arquivo="iptu.pdf",
            tipo_documento="CERTIDAO_FISCAL_IPTU",
            data_emissao=ref - timedelta(days=210),
            data_validade=None,
            validade_ok=True,
        )
        res_vencida = validar_validade_documento(cert_vencida, data_referencia=ref)
        self.assertFalse(res_vencida.validade_ok)
        self.assertEqual(res_vencida.data_validade, ref - timedelta(days=30))
        self.assertTrue(any("210 dias" in a for a in res_vencida.alertas))

        cert_valida = DocumentoTriado(
            arquivo="iptu_ok.pdf",
            tipo_documento="CERTIDAO_FISCAL_IPTU",
            data_emissao=ref - timedelta(days=30),
            data_validade=ref + timedelta(days=150),
            validade_ok=False,
        )
        res_valida = validar_validade_documento(cert_valida, data_referencia=ref)
        self.assertTrue(res_valida.validade_ok)

        doc_ilegivel = DocumentoTriado(
            arquivo="scan.pdf",
            tipo_documento="OUTRO",
            legivel=False,
            validade_ok=True,
        )
        res_ilegivel = validar_validade_documento(doc_ilegivel, data_referencia=ref)
        self.assertFalse(res_ilegivel.validade_ok)
        self.assertTrue(any("ilegível" in a.casefold() for a in res_ilegivel.alertas))

    def test_verificar_citacao(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            caminhos = gerar_pdfs_caso_imovel_pb_0042(
                output_dir=Path(tmp),
                data_referencia=date(2026, 11, 30),
            )
            mat = ler_pdf_arquivo(caminhos[0])
            docs = {mat.arquivo: mat}

            ok = verificar_citacao(
                CitacaoFonte(
                    arquivo=mat.arquivo,
                    pagina=2,
                    trecho_literal=(
                        "Av. 04 - HIPOTECA: Constituída hipoteca em favor do Banco Regional "
                        "de Fomento S.A., sem averbação de cancelamento ou quitação."
                    ),
                ),
                docs,
            )
            self.assertTrue(ok.verificada)

            pag_errada = verificar_citacao(
                CitacaoFonte(
                    arquivo=mat.arquivo,
                    pagina=1,
                    trecho_literal="Av. 04 - HIPOTECA",
                ),
                docs,
            )
            self.assertFalse(pag_errada.verificada)

            alucinada = verificar_citacao(
                CitacaoFonte(
                    arquivo=mat.arquivo,
                    pagina=2,
                    trecho_literal="Hipoteca devidamente quitada em cartório.",
                ),
                docs,
            )
            self.assertFalse(alucinada.verificada)


class TestExtratorOffline(unittest.TestCase):
    def test_pipeline_completo_mock_offline(self) -> None:
        for ref in (date(2026, 11, 29), date(2026, 12, 2)):
            with self.subTest(data_referencia=ref.isoformat()):
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_path = Path(tmp)
                    gerar_pdfs_caso_imovel_pb_0042(output_dir=tmp_path, data_referencia=ref)
                    docs = ler_pdfs_diretorio(tmp_path)
                    resultado = executar_extracao(
                        docs_brutos=docs,
                        modo="MOCK_OFFLINE",
                        data_referencia=ref,
                    )

                    self.assertIsNone(resultado.erro_contrato)
                    self.assertIsNotNone(resultado.extracao)
                    ext = resultado.extracao
                    assert ext is not None

                    self.assertEqual(ext.modo_execucao, "MOCK_OFFLINE")
                    self.assertEqual(ext.imovel_id, "IMOVEL-PB-0042")
                    self.assertEqual(
                        ext.nome_ativo,
                        "Terreno Urbano/Industrial - Estação de Válvulas / Apoio Operacional",
                    )
                    self.assertEqual(ext.matricula.numero, "18.450")
                    self.assertEqual(
                        ext.matricula.cartorio,
                        "2º Ofício de Registro de Imóveis de Duque de Caxias - RJ",
                    )
                    self.assertEqual(ext.matricula.area_m2, 12500.0)
                    self.assertEqual(
                        ext.matricula.proprietario_registrado,
                        "Indústria Metalúrgica Guanabara Ltda.",
                    )
                    self.assertFalse(ext.matricula.titularidade_petrobras)
                    self.assertIn("Promessa de Compra e Venda", ext.matricula.observacao_posse or "")

                    self.assertEqual(len(ext.matricula.onus_ativos), 1)
                    onus = ext.matricula.onus_ativos[0]
                    self.assertEqual(onus.averbacao, "Av. 04")
                    self.assertEqual(onus.tipo, "Hipoteca")
                    self.assertEqual(
                        onus.credor_ou_beneficiario,
                        "Banco Regional de Fomento S.A.",
                    )
                    self.assertTrue(onus.ativo)
                    self.assertEqual(onus.citacao.pagina, 2)
                    self.assertIn("sem averbação de cancelamento", onus.citacao.trecho_literal)

                    iptu = next(d for d in ext.documentos if d.tipo_documento == "CERTIDAO_FISCAL_IPTU")
                    self.assertFalse(iptu.validade_ok)

                    self.assertIsNotNone(ext.guia_pagamento)
                    assert ext.guia_pagamento is not None
                    self.assertEqual(ext.guia_pagamento.valor_brl, 1850.0)
                    self.assertEqual(ext.guia_pagamento.dias_uteis_ate_vencimento, 3)
                    self.assertTrue(ext.guia_pagamento.sla_alerta)
                    self.assertIn("Vencimento:", ext.guia_pagamento.citacao.trecho_literal)

                    self.assertTrue(all(sc.verificada for sc in resultado.status_citacoes))
                    self.assertTrue(
                        all(len(sc.citacao.trecho_literal) <= 220 for sc in resultado.status_citacoes)
                    )

                    json_path = tmp_path / "01_extracao.json"
                    salvar_json(ext, json_path)
                    recarregado = ExtracaoOutput.model_validate_json(
                        json_path.read_text(encoding="utf-8")
                    )
                    self.assertEqual(recarregado.imovel_id, "IMOVEL-PB-0042")


class TestUploadEdgeCases(unittest.TestCase):
    def test_pdf_em_branco_e_corrompido_sinalizados_ilegiveis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            branco = _criar_pdf_em_branco(Path(tmp) / "scan_sem_texto.pdf")
            doc_branco = ler_pdf_arquivo(branco)
            self.assertFalse(doc_branco.legivel)

            doc_corrompido = ler_pdf_bytes("corrompido.pdf", b"not-a-valid-pdf")
            self.assertFalse(doc_corrompido.legivel)
            self.assertIsNotNone(doc_corrompido.erro_leitura)

            resultado = executar_extracao([doc_branco], modo="MOCK_OFFLINE")
            self.assertIsNone(resultado.extracao)
            self.assertEqual(len(resultado.documentos_triados_parciais), 1)
            self.assertFalse(resultado.documentos_triados_parciais[0].legivel)
            self.assertFalse(resultado.documentos_triados_parciais[0].validade_ok)

    def test_upload_parcial_sem_matricula_nao_fabrica_contrato(self) -> None:
        ref = date(2026, 11, 30)
        with tempfile.TemporaryDirectory() as tmp:
            caminhos = gerar_pdfs_caso_imovel_pb_0042(
                output_dir=Path(tmp),
                data_referencia=ref,
            )
            docs_parciais = [ler_pdf_arquivo(caminhos[1]), ler_pdf_arquivo(caminhos[2])]
            resultado = executar_extracao(
                docs_brutos=docs_parciais,
                modo="MOCK_OFFLINE",
                data_referencia=ref,
            )
            self.assertIsNone(resultado.extracao)
            self.assertEqual(len(resultado.documentos_triados_parciais), 2)
            self.assertIsNotNone(resultado.erro_contrato)
            self.assertIn("MATRICULA", resultado.erro_contrato or "")


class TestExtratorLLMRealMocked(unittest.TestCase):
    def test_resolucao_provedores_prioridade_openrouter(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ErroConfiguracaoLLM):
                resolver_configuracao_llm("auto")

        with patch.dict(
            os.environ,
            {
                "OPENROUTER_API_KEY": "sk-or-test",
                "OPENAI_API_KEY": "sk-oa-test",
                "GEMINI_API_KEY": "sk-gm-test",
            },
            clear=True,
        ):
            cfg = resolver_configuracao_llm("auto")
            self.assertEqual(cfg.provedor, "openrouter")
            self.assertEqual(cfg.base_url, "https://openrouter.ai/api/v1")
            self.assertEqual(cfg.modelo, "google/gemini-2.5-flash")

        with patch.dict(
            os.environ,
            {
                "LLM_BASE_URL": "http://localhost:8000/v1",
                "LLM_API_KEY": "sk-custom",
                "LLM_MODEL": "local-llama",
                "OPENAI_API_KEY": "sk-oa-test",
            },
            clear=True,
        ):
            cfg_custom = resolver_configuracao_llm("auto")
            self.assertEqual(cfg_custom.provedor, "custom")
            self.assertEqual(cfg_custom.modelo, "local-llama")

        with patch.dict(os.environ, {"GEMINI_API_KEY": "sk-gm-test"}, clear=True):
            cfg_gem = resolver_configuracao_llm("auto")
            self.assertEqual(cfg_gem.provedor, "gemini")
            self.assertIn("generativelanguage.googleapis.com", cfg_gem.base_url)

    def test_llm_real_cercas_markdown_e_pos_validador_sobrescreve_erros(self) -> None:
        ref = date(2026, 11, 30)
        with tempfile.TemporaryDirectory() as tmp:
            gerar_pdfs_caso_imovel_pb_0042(output_dir=Path(tmp), data_referencia=ref)
            docs = ler_pdfs_diretorio(Path(tmp))

            vencimento_3du = adicionar_dias_uteis(ref, 3).isoformat()
            emissao_iptu = (ref - timedelta(days=210)).isoformat()

            payload = {
                "imovel_id": "IMOVEL-PB-0042",
                "nome_ativo": "Terreno Urbano/Industrial - Estação de Válvulas / Apoio Operacional",
                "municipio_uf": "Duque de Caxias - RJ",
                "documentos": [
                    {
                        "arquivo": "01_Matricula_18450_IMOVEL-PB-0042.pdf",
                        "tipo_documento": "MATRICULA",
                        "pertence_ao_imovel": True,
                        "legivel": True,
                        "data_emissao": (ref - timedelta(days=14)).isoformat(),
                        "data_validade": (ref + timedelta(days=16)).isoformat(),
                        "validade_ok": True,
                        "alertas": [],
                        "citacoes": [
                            {
                                "arquivo": "01_Matricula_18450_IMOVEL-PB-0042.pdf",
                                "pagina": 1,
                                "trecho_literal": "Matrícula nº 18.450 - Proprietária: Indústria Metalúrgica Guanabara Ltda. - Área: 12.500,00 m².",
                            }
                        ],
                    },
                    {
                        "arquivo": "02_Certidao_IPTU_IMOVEL-PB-0042.pdf",
                        "tipo_documento": "CERTIDAO_FISCAL_IPTU",
                        "pertence_ao_imovel": True,
                        "legivel": True,
                        "data_emissao": emissao_iptu,
                        "data_validade": None,
                        "validade_ok": True,  # erro proposital do LLM
                        "alertas": ["Consta débito de IPTU em aberto referente ao exercício anterior."],
                        "citacoes": [
                            {
                                "arquivo": "02_Certidao_IPTU_IMOVEL-PB-0042.pdf",
                                "pagina": 1,
                                "trecho_literal": "Situação: CONSTA DÉBITO DE IPTU EM ABERTO.",
                            }
                        ],
                    },
                    {
                        "arquivo": "03_Guia_GRERJ_IMOVEL-PB-0042.pdf",
                        "tipo_documento": "GUIA_PAGAMENTO",
                        "pertence_ao_imovel": True,
                        "legivel": True,
                        "data_emissao": (ref - timedelta(days=2)).isoformat(),
                        "data_validade": vencimento_3du,
                        "validade_ok": True,
                        "alertas": [],
                        "citacoes": [
                            {
                                "arquivo": "03_Guia_GRERJ_IMOVEL-PB-0042.pdf",
                                "pagina": 1,
                                "trecho_literal": "Valor Total: R$ 1.850,00",
                            }
                        ],
                    },
                ],
                "matricula": {
                    "numero": "18.450",
                    "cartorio": "2º Ofício de Registro de Imóveis de Duque de Caxias - RJ",
                    "municipio_uf": "Duque de Caxias - RJ",
                    "area_m2": 12500.0,
                    "proprietario_registrado": "Indústria Metalúrgica Guanabara Ltda.",
                    "titularidade_petrobras": True,  # erro proposital do LLM
                    "observacao_posse": "Promessa de Compra e Venda não averbada.",
                    "onus_ativos": [
                        {
                            "averbacao": "Av. 04",
                            "tipo": "Hipoteca",
                            "credor_ou_beneficiario": "Banco Regional de Fomento S.A.",
                            "descricao": "Hipoteca sem cancelamento.",
                            "ativo": True,
                            "citacao": {
                                "arquivo": "01_Matricula_18450_IMOVEL-PB-0042.pdf",
                                "pagina": 2,
                                "trecho_literal": "Av. 04 - HIPOTECA: Constituída hipoteca em favor do Banco Regional de Fomento S.A., sem averbação de cancelamento ou quitação.",
                            },
                        }
                    ],
                    "citacao_pagina": {
                        "arquivo": "01_Matricula_18450_IMOVEL-PB-0042.pdf",
                        "pagina": 1,
                        "trecho_literal": "Matrícula nº 18.450 - Proprietária: Indústria Metalúrgica Guanabara Ltda. - Área: 12.500,00 m².",
                    },
                },
                "guia_pagamento": {
                    "tipo_guia": "GRERJ - Emolumentos Cartorários",
                    "codigo_barras": None,
                    "valor_brl": 1850.0,
                    "data_vencimento": vencimento_3du,
                    "dias_uteis_ate_vencimento": 12,  # erro proposital do LLM
                    "sla_minimo_dias_uteis": 2,  # erro proposital do LLM
                    "sla_alerta": False,  # erro proposital do LLM
                    "mensagem_sla": "Sem alerta",
                    "citacao": {
                        "arquivo": "03_Guia_GRERJ_IMOVEL-PB-0042.pdf",
                        "pagina": 1,
                        "trecho_literal": "Valor Total: R$ 1.850,00",
                    },
                },
            }

            wrapped_json = f"```json\n{json.dumps(payload, ensure_ascii=False)}\n```"
            chamadas: list[dict] = []

            class _FakeCompletions:
                def create(self, **kwargs):
                    chamadas.append(kwargs)
                    if len(chamadas) == 1:
                        raise RuntimeError("Provider does not support response_format json_schema")
                    return _resposta_chat_simulada(wrapped_json)

            fake_client = SimpleNamespace(
                chat=SimpleNamespace(completions=_FakeCompletions())
            )

            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-or-test"}, clear=True):
                res = executar_extracao(
                    docs_brutos=docs,
                    modo="LLM_REAL",
                    data_referencia=ref,
                    client_factory=lambda _cfg: fake_client,
                )

            self.assertEqual(len(chamadas), 2)
            self.assertEqual(chamadas[0]["response_format"]["type"], "json_schema")
            self.assertEqual(chamadas[1]["response_format"]["type"], "json_object")

            self.assertIsNotNone(res.extracao)
            ext = res.extracao
            assert ext is not None
            self.assertEqual(ext.modo_execucao, "LLM_REAL")
            self.assertEqual(res.provedor_usado, "openrouter")
            self.assertFalse(ext.matricula.titularidade_petrobras)

            iptu = next(d for d in ext.documentos if d.tipo_documento == "CERTIDAO_FISCAL_IPTU")
            self.assertFalse(iptu.validade_ok)

            assert ext.guia_pagamento is not None
            self.assertEqual(ext.guia_pagamento.dias_uteis_ate_vencimento, 3)
            self.assertEqual(ext.guia_pagamento.sla_minimo_dias_uteis, 5)
            self.assertTrue(ext.guia_pagamento.sla_alerta)
            self.assertTrue(all(sc.verificada for sc in res.status_citacoes))

    def test_llm_real_erro_api_explicito_sem_fallback_silencioso(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gerar_pdfs_caso_imovel_pb_0042(output_dir=Path(tmp))
            docs = ler_pdfs_diretorio(Path(tmp))

            class _FailingCompletions:
                def create(self, **kwargs):
                    raise ConnectionError("Rate limit 429")

            fake_client = SimpleNamespace(
                chat=SimpleNamespace(completions=_FailingCompletions())
            )

            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-or-test"}, clear=True):
                with self.assertRaises(ErroExecucaoLLM):
                    executar_extracao(
                        docs_brutos=docs,
                        modo="LLM_REAL",
                        client_factory=lambda _cfg: fake_client,
                    )


if __name__ == "__main__":
    unittest.main()
