"""
Contrato de Dados Compartilhado (Contract-First) — PoCs de IA para Regularização Fundiária.

Este módulo define os schemas Pydantic v2 usados pelas 3 frentes paralelas:
- Demo 1 (Ingestão e Extração)      -> produz `data/01_extracao.json`
- Demo 2 (Auditoria e Mini-EAP)     -> consome `01_extracao.json` e produz `data/02_auditoria_plano.json`
- Demo 3 (Geração + Grounding)      -> consome `01` e `02` e produz `data/03_minuta_auditada.json` + `.docx`
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

# Caminhos padrão compartilhados entre app.py e pages/
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

FILE_01_EXTRACAO = DATA_DIR / "01_extracao.json"
FILE_01_MOCK = DATA_DIR / "mock_01_extracao.json"

FILE_02_AUDITORIA = DATA_DIR / "02_auditoria_plano.json"
FILE_02_MOCK = DATA_DIR / "mock_02_auditoria_plano.json"

FILE_03_MINUTA = DATA_DIR / "03_minuta_auditada.json"
FILE_03_DOCX = DATA_DIR / "Relatorio_IMOVEL-PB-0042.docx"


# =============================================================================
# DEMO 1: INGESTÃO MULTIMODAL, TRIAGEM E EXTRAÇÃO ESTRUTURADA
# =============================================================================

class CitacaoFonte(BaseModel):
    arquivo: str = Field(..., description="Nome do arquivo PDF de origem")
    pagina: int = Field(..., ge=1, description="Número da página (base 1)")
    trecho_literal: str = Field(..., description="Trecho literal extraído como evidência")


class OnusAtivo(BaseModel):
    averbacao: str = Field(..., description="Identificação da averbação ou registro (ex.: Av. 04)")
    tipo: str = Field(..., description="Tipo de gravame (ex.: Hipoteca, Penhora, Servidão)")
    credor_ou_beneficiario: Optional[str] = Field(None, description="Credor ou parte favorecida")
    descricao: str = Field(..., description="Resumo fiel do gravame")
    ativo: bool = Field(True, description="Indica se o ônus permanece sem baixa")
    citacao: CitacaoFonte


class DocumentoTriado(BaseModel):
    arquivo: str
    tipo_documento: Literal[
        "MATRICULA",
        "CERTIDAO_FISCAL_IPTU",
        "GUIA_PAGAMENTO",
        "ESCRITURA",
        "OUTRO",
    ]
    pertence_ao_imovel: bool = True
    legivel: bool = True
    data_emissao: Optional[date] = None
    data_validade: Optional[date] = None
    validade_ok: bool = Field(..., description="False se vencido ou fora do prazo aceito")
    alertas: list[str] = Field(default_factory=list)
    citacoes: list[CitacaoFonte] = Field(default_factory=list)


class DadosMatricula(BaseModel):
    numero: str = Field(..., description="Número da matrícula no RGI (ex.: 18.450)")
    cartorio: str = Field(..., description="Ofício de Registro de Imóveis")
    municipio_uf: str = Field(..., description="Município e UF do imóvel")
    area_m2: float = Field(..., gt=0, description="Área registrada em metros quadrados")
    proprietario_registrado: str = Field(..., description="Titular atual na matrícula")
    titularidade_petrobras: bool = Field(
        False, description="True somente se a Petrobras já constar como proprietária registrada"
    )
    observacao_posse: Optional[str] = Field(
        None, description="Informações sobre promessa de compra e venda, posse ou ocupação"
    )
    onus_ativos: list[OnusAtivo] = Field(default_factory=list)
    citacao_pagina: CitacaoFonte


class GuiaPagamento(BaseModel):
    tipo_guia: str = Field(..., description="Ex.: GRERJ, DARE, Emolumentos Cartoriais")
    codigo_barras: Optional[str] = None
    valor_brl: float = Field(..., gt=0, description="Valor total da guia em reais")
    data_vencimento: date
    dias_uteis_ate_vencimento: int = Field(
        ..., description="Dias úteis restantes até o vencimento na data de análise"
    )
    sla_minimo_dias_uteis: int = Field(
        5, description="Antecedência mínima exigida em contrato para envio de guias"
    )
    sla_alerta: bool = Field(..., description="True se dias_uteis_ate_vencimento < sla_minimo_dias_uteis")
    mensagem_sla: str
    citacao: CitacaoFonte


class ExtracaoOutput(BaseModel):
    schema_version: str = "1.0"
    gerado_em: datetime = Field(default_factory=datetime.now)
    modo_execucao: Literal["LLM_REAL", "MOCK_OFFLINE"] = "MOCK_OFFLINE"
    imovel_id: str = Field(..., description="Identificador único do imóvel (ex.: IMOVEL-PB-0042)")
    nome_ativo: str = Field(..., description="Descrição curta do ativo/instalação")
    municipio_uf: str
    documentos: list[DocumentoTriado]
    matricula: DadosMatricula
    guia_pagamento: Optional[GuiaPagamento] = None


# =============================================================================
# DEMO 2: AUDITORIA CRUZADA, MOTOR HÍBRIDO DE REGRAS E MINI-EAP
# =============================================================================

class Inconsistencia(BaseModel):
    id: str = Field(..., description="Código sequencial (ex.: INC-01)")
    eixo: Literal["DOMINIAL", "FISCAL", "CARTOGRAFICO", "FINANCEIRO_SLA", "AMBIENTAL"]
    gravidade: Literal["ALTA", "MEDIA", "BAIXA"]
    titulo: str
    descricao: str
    evidencia: str = Field(..., description="Referência ao documento, página ou cálculo determinístico")
    regra_violada: str = Field(..., description="Regra contratual, técnica ou legal aplicada")


class ItemChecklistFaltante(BaseModel):
    eixo: Literal["DOMINIAL", "FISCAL", "CARTOGRAFICO", "AMBIENTAL", "OPERACIONAL"]
    documento_ou_acao: str
    motivo: str
    obrigatorio_para_protocolo: bool = True


class AcaoEAP(BaseModel):
    ordem: int = Field(..., ge=1)
    codigo_wbs: str = Field(..., description="Ex.: 1.1, 1.2, 2.1")
    tarefa: str
    responsavel: Literal["OAB", "CREA/CAU", "CAMPO", "PMO"]
    dependencias: list[str] = Field(default_factory=list, description="Códigos WBS pré-requisitos")
    prazo_estimado_dias: int = Field(..., ge=1)
    entregavel: str


class AuditoriaPlanoOutput(BaseModel):
    schema_version: str = "1.0"
    gerado_em: datetime = Field(default_factory=datetime.now)
    modo_execucao: Literal["LLM_REAL", "MOCK_OFFLINE"] = "MOCK_OFFLINE"
    imovel_id: str
    status_parecer: Literal["APROVADO", "PENDENTE", "BLOQUEADO"]
    nivel_risco: Literal["BAIXO", "MEDIO", "ALTO"]
    area_matricula_m2: float = Field(..., gt=0)
    area_poligonal_campo_m2: float = Field(..., gt=0)
    divergencia_area_m2: float
    divergencia_area_pct: float = Field(
        ..., description="Percentual calculado de forma determinística via Python"
    )
    tolerancia_area_pct: float = 5.0
    exige_retificacao_area: bool
    resumo_executivo_auditoria: str
    inconsistencias: list[Inconsistencia]
    checklist_faltante: list[ItemChecklistFaltante]
    eap_acoes: list[AcaoEAP]


# =============================================================================
# DEMO 3: GERAÇÃO CONTROLADA DE DOCUMENTOS + AUDITOR DE GROUNDING
# =============================================================================

class ItemAuditoriaGrounding(BaseModel):
    afirmacao: str = Field(..., description="Trecho ou dado fático presente na minuta")
    lastreado: bool = Field(..., description="True se comprovado pelos JSONs 01 e/ou 02")
    origem_comprovada: Optional[str] = Field(
        None, description="Chave do JSON ou citação que comprova a afirmação"
    )
    motivo_falha: Optional[str] = Field(
        None, description="Explicação caso lastreado=False (possível alucinação)"
    )


class RelatorioGrounding(BaseModel):
    total_afirmacoes: int = Field(..., ge=0)
    afirmacoes_lastreadas: int = Field(..., ge=0)
    taxa_lastro_pct: float = Field(..., ge=0.0, le=100.0)
    aprovado_auditoria_automatica: bool
    itens_verificados: list[ItemAuditoriaGrounding] = Field(default_factory=list)
    itens_sem_lastro: list[ItemAuditoriaGrounding] = Field(default_factory=list)


class PontoRevisaoHumana(BaseModel):
    secao: str
    perfil_revisor: Literal["OAB", "CREA/CAU", "PMP"]
    motivo_revisao: str
    status: Literal["PENDENTE", "APROVADO", "AJUSTE_SOLICITADO"] = "PENDENTE"


class MinutaAuditadaOutput(BaseModel):
    schema_version: str = "1.0"
    gerado_em: datetime = Field(default_factory=datetime.now)
    modo_execucao: Literal["LLM_REAL", "MOCK_OFFLINE"] = "MOCK_OFFLINE"
    simulacao_alucinacao_ativa: bool = False
    imovel_id: str
    titulo: str
    tipo_relatorio: str = "Relatório Sintético de Diagnóstico Fundiário e Plano de Ação"
    conteudo_markdown: str
    caminho_docx: Optional[str] = None
    relatorio_grounding: RelatorioGrounding
    pontos_revisao_humana: list[PontoRevisaoHumana]


# =============================================================================
# FUNÇÕES UTILITÁRIAS DE PERSISTÊNCIA (COM FALLBACK PARA MOCK)
# =============================================================================

def salvar_json(modelo: BaseModel, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(modelo.model_dump_json(indent=2), encoding="utf-8")
    return destino


def carregar_extracao(usar_mock_se_ausente: bool = True) -> tuple[ExtracaoOutput, str]:
    if FILE_01_EXTRACAO.exists():
        return ExtracaoOutput.model_validate_json(FILE_01_EXTRACAO.read_text(encoding="utf-8")), str(FILE_01_EXTRACAO.name)
    if usar_mock_se_ausente and FILE_01_MOCK.exists():
        return ExtracaoOutput.model_validate_json(FILE_01_MOCK.read_text(encoding="utf-8")), str(FILE_01_MOCK.name)
    raise FileNotFoundError("Nenhum arquivo 01_extracao.json ou mock_01_extracao.json encontrado em data/.")


def carregar_auditoria(usar_mock_se_ausente: bool = True) -> tuple[AuditoriaPlanoOutput, str]:
    if FILE_02_AUDITORIA.exists():
        return AuditoriaPlanoOutput.model_validate_json(FILE_02_AUDITORIA.read_text(encoding="utf-8")), str(FILE_02_AUDITORIA.name)
    if usar_mock_se_ausente and FILE_02_MOCK.exists():
        return AuditoriaPlanoOutput.model_validate_json(FILE_02_MOCK.read_text(encoding="utf-8")), str(FILE_02_MOCK.name)
    raise FileNotFoundError("Nenhum arquivo 02_auditoria_plano.json ou mock_02_auditoria_plano.json encontrado em data/.")


def carregar_minuta() -> Optional[MinutaAuditadaOutput]:
    if FILE_03_MINUTA.exists():
        return MinutaAuditadaOutput.model_validate_json(FILE_03_MINUTA.read_text(encoding="utf-8"))
    return None
