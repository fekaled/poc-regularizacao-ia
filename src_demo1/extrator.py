"""Orquestrador de extração estruturada para Demo 1 (MOCK_OFFLINE e LLM_REAL)."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable, Literal, Optional

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

from schemas import (
    CitacaoFonte,
    DadosMatricula,
    DocumentoTriado,
    ExtracaoOutput,
    GuiaPagamento,
    OnusAtivo,
)
from src_demo1.pdf_reader import DocumentoPDFBruto
from src_demo1.validacoes import (
    StatusCitacao,
    _remover_acentos,
    aplicar_validacoes_deterministicas,
    validar_validade_documento,
    verificar_citacao,
)

load_dotenv()

MODELOS_OPENROUTER_SUGERIDOS: list[str] = [
    "google/gemini-2.5-flash",
    "openai/gpt-4o-mini",
    "anthropic/claude-3.5-haiku",
    "anthropic/claude-sonnet-4",
]

DEFAULT_OPENROUTER_MODEL = "google/gemini-2.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_CUSTOM_MODEL = "gpt-4o-mini"


class ErroConfiguracaoLLM(RuntimeError):
    """Erro explícito quando as credenciais ou parâmetros do provedor LLM estão ausentes."""


class ErroExecucaoLLM(RuntimeError):
    """Erro explícito durante chamada, resposta ou parsing do provedor LLM."""


@dataclass
class ConfiguracaoLLM:
    """Configuração resolvida de endpoint OpenAI-compatible para execução em LLM_REAL."""

    provedor: str
    base_url: str
    api_key: str
    modelo: str
    extra_headers: dict[str, str] = field(default_factory=dict)


@dataclass
class ResultadoIngestao:
    """Resultado completo da ingestão, triagem, extração e auditoria de citações."""

    extracao: Optional[ExtracaoOutput]
    documentos_brutos: list[DocumentoPDFBruto]
    documentos_triados_parciais: list[DocumentoTriado]
    status_citacoes: list[StatusCitacao]
    erro_contrato: Optional[str] = None
    provedor_usado: Optional[str] = None
    modelo_usado: Optional[str] = None


# =============================================================================
# DTOs INTERNOS PARA STRUCTURED OUTPUTS (OPENAI / OPENROUTER / GEMINI)
# =============================================================================


class CitacaoDTO(BaseModel):
    arquivo: str
    pagina: int
    trecho_literal: str


class OnusAtivoDTO(BaseModel):
    averbacao: str
    tipo: str
    credor_ou_beneficiario: Optional[str] = None
    descricao: str
    ativo: bool = True
    citacao: CitacaoDTO


class DocumentoTriadoDTO(BaseModel):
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
    data_emissao: Optional[str] = Field(None, description="Formato ISO YYYY-MM-DD ou null")
    data_validade: Optional[str] = Field(None, description="Formato ISO YYYY-MM-DD ou null")
    validade_ok: bool = True
    alertas: list[str]
    citacoes: list[CitacaoDTO]


class DadosMatriculaDTO(BaseModel):
    numero: str
    cartorio: str
    municipio_uf: str
    area_m2: float
    proprietario_registrado: str
    titularidade_petrobras: bool = False
    observacao_posse: Optional[str] = None
    onus_ativos: list[OnusAtivoDTO]
    citacao_pagina: CitacaoDTO


class GuiaPagamentoDTO(BaseModel):
    tipo_guia: str
    codigo_barras: Optional[str] = None
    valor_brl: float
    data_vencimento: str = Field(..., description="Formato ISO YYYY-MM-DD")
    dias_uteis_ate_vencimento: int = 0
    sla_minimo_dias_uteis: int = 5
    sla_alerta: bool = False
    mensagem_sla: str = ""
    citacao: CitacaoDTO


class ExtracaoLLMDTO(BaseModel):
    imovel_id: str
    nome_ativo: str
    municipio_uf: str
    documentos: list[DocumentoTriadoDTO]
    matricula: Optional[DadosMatriculaDTO] = None
    guia_pagamento: Optional[GuiaPagamentoDTO] = None


# =============================================================================
# RESOLUÇÃO DE PROVEDORES E CONFIGURAÇÃO DE AMBIENTE
# =============================================================================


def detectar_provedores_disponiveis() -> dict[str, bool]:
    """Inspeciona variáveis de ambiente para listar provedores configurados."""
    return {
        "openrouter": bool((os.getenv("OPENROUTER_API_KEY") or "").strip()),
        "custom": bool(
            (os.getenv("LLM_API_KEY") or "").strip()
            and (os.getenv("LLM_BASE_URL") or "").strip()
        ),
        "openai": bool((os.getenv("OPENAI_API_KEY") or "").strip()),
        "gemini": bool(
            (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        ),
    }


def _config_para_provedor(
    nome: str,
    modelo_override: Optional[str] = None,
) -> Optional[ConfiguracaoLLM]:
    override = (modelo_override or "").strip() or None

    if nome == "openrouter":
        api_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
        if not api_key:
            return None
        modelo = override or (os.getenv("OPENROUTER_MODEL") or "").strip() or DEFAULT_OPENROUTER_MODEL
        headers = {
            "HTTP-Referer": (
                os.getenv("OPENROUTER_SITE_URL") or "https://poc-regularizacao-ia.local"
            ).strip(),
            "X-Title": (
                os.getenv("OPENROUTER_APP_NAME") or "PoC Regularizacao Fundiaria IA"
            ).strip(),
        }
        return ConfiguracaoLLM(
            provedor="openrouter",
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            modelo=modelo,
            extra_headers=headers,
        )

    if nome == "custom":
        api_key = (os.getenv("LLM_API_KEY") or "").strip()
        base_url = (os.getenv("LLM_BASE_URL") or "").strip()
        if not api_key or not base_url:
            return None
        modelo = override or (os.getenv("LLM_MODEL") or "").strip() or DEFAULT_CUSTOM_MODEL
        return ConfiguracaoLLM(
            provedor="custom",
            base_url=base_url,
            api_key=api_key,
            modelo=modelo,
        )

    if nome == "openai":
        api_key = (os.getenv("OPENAI_API_KEY") or "").strip()
        if not api_key:
            return None
        modelo = override or (os.getenv("OPENAI_MODEL") or "").strip() or DEFAULT_OPENAI_MODEL
        return ConfiguracaoLLM(
            provedor="openai",
            base_url="https://api.openai.com/v1",
            api_key=api_key,
            modelo=modelo,
        )

    if nome == "gemini":
        api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        if not api_key:
            return None
        modelo = override or (os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_GEMINI_MODEL
        return ConfiguracaoLLM(
            provedor="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            api_key=api_key,
            modelo=modelo,
        )

    return None


def resolver_configuracao_llm(
    provedor: str = "auto",
    modelo_override: Optional[str] = None,
) -> ConfiguracaoLLM:
    """Resolve endpoint, API key e modelo seguindo ordem OpenRouter-first."""
    provedor_norm = (provedor or "auto").strip().lower()
    ordem = ("openrouter", "custom", "openai", "gemini")

    if provedor_norm == "auto":
        for candidato in ordem:
            cfg = _config_para_provedor(candidato, modelo_override=modelo_override)
            if cfg is not None:
                return cfg
        raise ErroConfiguracaoLLM(
            "Nenhuma chave de API LLM foi encontrada no ambiente. "
            "Configure OPENROUTER_API_KEY (recomendado), LLM_BASE_URL + LLM_API_KEY, "
            "OPENAI_API_KEY ou GEMINI_API_KEY no arquivo .env."
        )

    if provedor_norm not in ordem:
        raise ErroConfiguracaoLLM(
            f"Provedor LLM inválido: '{provedor}'. Opções aceitas: auto, {', '.join(ordem)}."
        )

    cfg = _config_para_provedor(provedor_norm, modelo_override=modelo_override)
    if cfg is None:
        raise ErroConfiguracaoLLM(
            f"Provedor '{provedor_norm}' selecionado, porém suas variáveis de ambiente não estão "
            "configuradas."
        )
    return cfg


# =============================================================================
# HELPERS DE PARSING DETERMINÍSTICO (MODO MOCK_OFFLINE)
# =============================================================================


def _parse_data_br_ou_iso(valor: Optional[str]) -> Optional[date]:
    if not valor:
        return None
    texto = valor.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def _parse_numero_br(valor: str) -> float:
    limpo = valor.strip()
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    return float(limpo)


def _texto_pagina_compacto(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip()


def _encontrar_trecho_literal(
    doc: DocumentoPDFBruto,
    padroes: list[str],
    pagina_preferida: Optional[int] = None,
) -> Optional[tuple[int, str]]:
    if not doc.paginas:
        return None

    paginas_ordenadas = list(doc.paginas)
    if pagina_preferida is not None:
        paginas_ordenadas.sort(key=lambda p: 0 if p.numero == pagina_preferida else p.numero)

    for pagina in paginas_ordenadas:
        compacto = _texto_pagina_compacto(pagina.texto)
        for padrao in padroes:
            match = re.search(padrao, compacto, flags=re.IGNORECASE)
            if match:
                return pagina.numero, match.group(0).strip()

    return None


def _primeira_frase_legivel(doc: DocumentoPDFBruto) -> Optional[tuple[int, str]]:
    for pagina in doc.paginas:
        compacto = _texto_pagina_compacto(pagina.texto)
        if compacto:
            return pagina.numero, compacto[:180].strip()
    return None


def _classificar_documento(
    doc: DocumentoPDFBruto,
) -> Literal["MATRICULA", "CERTIDAO_FISCAL_IPTU", "GUIA_PAGAMENTO", "ESCRITURA", "OUTRO"]:
    nome_norm = _remover_acentos(doc.arquivo).casefold()
    texto_norm = _remover_acentos(doc.texto_completo).casefold()

    if (
        "certidao fiscal" in texto_norm
        or "debito de iptu" in texto_norm
        or "iptu" in texto_norm
        or "iptu" in nome_norm
    ):
        return "CERTIDAO_FISCAL_IPTU"

    if (
        "grerj" in texto_norm
        or "guia de recolhimento" in texto_norm
        or "emolumentos" in texto_norm
        or "codigo de barras" in texto_norm
        or "grerj" in nome_norm
        or "guia" in nome_norm
        or "dare" in texto_norm
    ):
        return "GUIA_PAGAMENTO"

    if (
        "registro geral" in texto_norm
        or "oficio de registro de imoveis" in texto_norm
        or "certidao de inteiro teor" in texto_norm
        or "matricula" in nome_norm
    ):
        return "MATRICULA"

    if "escritura publica" in texto_norm or "escritura" in nome_norm:
        return "ESCRITURA"

    return "OUTRO"


def _extrair_datas_documento(
    texto_compacto: str,
) -> tuple[Optional[date], Optional[date], Optional[date]]:
    emissao_m = re.search(
        r"Data\s+de\s+Emiss[ãa]o\s*[:\-]\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})",
        texto_compacto,
        flags=re.IGNORECASE,
    )
    validade_m = re.search(
        r"Data\s+de\s+Validade\s*[:\-]\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})",
        texto_compacto,
        flags=re.IGNORECASE,
    )
    vencimento_m = re.search(
        r"(?:Data\s+de\s+)?Vencimento\s*[:\-]\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})",
        texto_compacto,
        flags=re.IGNORECASE,
    )

    data_emissao = _parse_data_br_ou_iso(emissao_m.group(1)) if emissao_m else None
    data_validade = _parse_data_br_ou_iso(validade_m.group(1)) if validade_m else None
    data_vencimento = _parse_data_br_ou_iso(vencimento_m.group(1)) if vencimento_m else None

    if data_validade is None and data_emissao is not None:
        prazo_m = re.search(r"Validade\s*[:\-]\s*(\d+)\s*dias", texto_compacto, flags=re.IGNORECASE)
        if prazo_m:
            data_validade = data_emissao + timedelta(days=int(prazo_m.group(1)))

    return data_emissao, data_validade, data_vencimento


def _extrair_onus_matricula(doc: DocumentoPDFBruto) -> list[OnusAtivo]:
    onus_encontrados: list[OnusAtivo] = []
    padrao_onus = re.compile(
        r"(?i:((?:Av\.|R\.)\s*\d+)\s*[-–—]\s*"
        r"(HIPOTECA|PENHORA|SERVID[ÃA]O|ALIENA[ÇC][ÃA]O\s+FIDUCI[ÁA]RIA|INDISPONIBILIDADE)\s*[:\-]\s*)"
        r"(.+?\.)(?=\s+(?:Av\.|R\.|Dou\s+f[ée]|Certid|Selo|[A-ZÁ-Ú])|$)",
    )

    for pagina in doc.paginas:
        compacto = _texto_pagina_compacto(pagina.texto)
        for match in padrao_onus.finditer(compacto):
            averbacao = re.sub(r"\s+", " ", match.group(1)).strip()
            tipo_raw = match.group(2).strip()
            tipo = tipo_raw.capitalize()
            corpo = match.group(3).strip()
            trecho_literal = match.group(0).strip()

            credor_m = re.search(
                r"em\s+favor\s+d[eoa]\s+([^,;]+)",
                corpo,
                flags=re.IGNORECASE,
            )
            credor = credor_m.group(1).strip() if credor_m else None

            corpo_norm = _remover_acentos(corpo).casefold()
            tem_baixa = (
                ("cancelament" in corpo_norm or "baix" in corpo_norm or "quitac" in corpo_norm)
                and "sem averbacao" not in corpo_norm
                and "sem baixa" not in corpo_norm
            )

            onus_encontrados.append(
                OnusAtivo(
                    averbacao=averbacao,
                    tipo=tipo,
                    credor_ou_beneficiario=credor,
                    descricao=corpo,
                    ativo=not tem_baixa,
                    citacao=CitacaoFonte(
                        arquivo=doc.arquivo,
                        pagina=pagina.numero,
                        trecho_literal=trecho_literal,
                    ),
                )
            )

    return onus_encontrados


def _extrair_dados_matricula(doc: DocumentoPDFBruto) -> Optional[DadosMatricula]:
    if not doc.legivel or not doc.paginas:
        return None

    texto_compacto = _texto_pagina_compacto(doc.texto_completo)
    numero_m = re.search(
        r"Matr[ií]cula\s*(?:n[º°o\.]*)?\s*([0-9]+(?:\.[0-9]+)*)",
        texto_compacto,
        flags=re.IGNORECASE,
    )
    area_m = re.search(
        r"([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]+|[0-9]+(?:\.[0-9]+)?)\s*m[²2]",
        texto_compacto,
        flags=re.IGNORECASE,
    )
    prop_m = re.search(
        r"PROPRIET[ÁA]RI[OA](?:\s+REGISTRAD[OA])?\s*[:\-]\s*(.+?)"
        r"(?=\s+-\s+[ÁA]rea|\s*,\s*inscrit|\s*,\s*CNPJ|$)",
        texto_compacto,
        flags=re.IGNORECASE,
    )

    if not (numero_m and area_m and prop_m):
        return None

    area_m2 = _parse_numero_br(area_m.group(1))
    if area_m2 <= 0:
        return None

    cartorio_m = re.search(
        r"([0-9]+[º°]?\s+OF[IÍ]CIO\s+DE\s+REGISTRO\s+DE\s+IM[ÓO]VEIS[^|\n]*?(?:-\s*[A-Z]{2})?)"
        r"(?=\s+LIVRO|\s+CERTID|$)",
        texto_compacto,
        flags=re.IGNORECASE,
    )
    cartorio = (
        cartorio_m.group(1).strip()
        if cartorio_m
        else "Ofício de Registro de Imóveis não especificado"
    )
    letras_maiusc = sum(1 for ch in cartorio if ch.isalpha() and ch.isupper())
    letras_minusc = sum(1 for ch in cartorio if ch.isalpha() and ch.islower())
    if letras_maiusc > letras_minusc:
        cartorio = cartorio.title().replace(" De ", " de ")
        cartorio = re.sub(r"-\s*([A-Za-z]{2})$", lambda m: f"- {m.group(1).upper()}", cartorio)

    mun_m = re.search(
        r"Munic[íi]pio(?:/UF)?\s*[:\-]\s*([A-Za-zÀ-ÿ\s]+\s*-\s*[A-Z]{2})",
        texto_compacto,
    )
    if not mun_m:
        mun_m = re.search(
            r"situado\s+no\s+Munic[íi]pio\s+de\s+([A-Za-zÀ-ÿ\s]+\s*[-/]\s*[A-Z]{2})",
            texto_compacto,
            flags=re.IGNORECASE,
        )
    municipio_uf = (
        re.sub(r"\s+", " ", mun_m.group(1)).strip().replace("/", " - ")
        if mun_m
        else "Município/UF não informado"
    )

    posse_m = re.search(
        r"OBSERVA[ÇC][ÃA]O\s+DE\s+POSSE\s*[:\-]\s*([^\n]+?\.)",
        texto_compacto,
        flags=re.IGNORECASE,
    )
    observacao_posse = posse_m.group(1).strip() if posse_m else None

    cit_mat = _encontrar_trecho_literal(
        doc,
        [
            r"Matr[ií]cula\s+n[º°o\.]*\s*[0-9\.]+\s*-\s*Propriet[áa]ri[oa]\s*:.+?m[²2]\.?",
            r"IM[ÓO]VEL\s*:.+?m[²2](?:,\s*situado\s+no\s+Munic[íi]pio\s+de\s+[^,\.]+)?",
            r"Matr[ií]cula\s*(?:n[º°o\.]*)?\s*[0-9\.]+[^\.]{0,120}\.",
        ],
        pagina_preferida=1,
    ) or _primeira_frase_legivel(doc)

    assert cit_mat is not None
    onus = _extrair_onus_matricula(doc)

    return DadosMatricula(
        numero=numero_m.group(1).strip(),
        cartorio=cartorio,
        municipio_uf=municipio_uf,
        area_m2=area_m2,
        proprietario_registrado=prop_m.group(1).strip().rstrip(",;"),
        titularidade_petrobras=False,
        observacao_posse=observacao_posse,
        onus_ativos=onus,
        citacao_pagina=CitacaoFonte(
            arquivo=doc.arquivo,
            pagina=cit_mat[0],
            trecho_literal=cit_mat[1],
        ),
    )


def _extrair_guia_pagamento(doc: DocumentoPDFBruto) -> Optional[GuiaPagamento]:
    if not doc.legivel or not doc.paginas:
        return None

    texto_compacto = _texto_pagina_compacto(doc.texto_completo)
    valor_m = re.search(
        r"Valor\s*(?:Total)?\s*[:\-]\s*R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|[0-9]+(?:\.[0-9]+)?)",
        texto_compacto,
        flags=re.IGNORECASE,
    )
    _, _, data_vencimento = _extrair_datas_documento(texto_compacto)
    if not (valor_m and data_vencimento):
        return None

    valor_brl = _parse_numero_br(valor_m.group(1))
    if valor_brl <= 0:
        return None

    tipo_m = re.search(
        r"Tipo\s*[:\-]\s*(.+?)(?=\s+Valor\s+Total|\s+Data\s+de\s+Emiss|$)",
        texto_compacto,
        flags=re.IGNORECASE,
    )
    tipo_guia = tipo_m.group(1).strip() if tipo_m else "GRERJ - Emolumentos Cartorários"

    barras_m = re.search(
        r"(?:C[óo]digo\s+de\s+Barras|Linha\s+Digit[áa]vel)[^0-9]*([0-9]{44,48})",
        texto_compacto,
        flags=re.IGNORECASE,
    ) or re.search(r"\b(\d{44})\b", texto_compacto)
    codigo_barras = barras_m.group(1) if barras_m else None

    cit_guia = _encontrar_trecho_literal(
        doc,
        [
            r"GRERJ\s*-\s*Emolumentos\s+Cartor[áa]rios\s*-\s*Valor\s+Total\s*:\s*R\$\s*[0-9\.,]+\s*-\s*Vencimento\s*:\s*\d{2}/\d{2}/\d{4}\.?",
            r"Valor\s+Total\s*:\s*R\$\s*[0-9\.,]+(?:\s*-\s*Vencimento\s*:\s*\d{2}/\d{2}/\d{4})?",
        ],
        pagina_preferida=1,
    ) or _primeira_frase_legivel(doc)
    assert cit_guia is not None

    return GuiaPagamento(
        tipo_guia=tipo_guia,
        codigo_barras=codigo_barras,
        valor_brl=valor_brl,
        data_vencimento=data_vencimento,
        dias_uteis_ate_vencimento=0,
        sla_minimo_dias_uteis=5,
        sla_alerta=False,
        mensagem_sla="Aguardando cálculo determinístico.",
        citacao=CitacaoFonte(
            arquivo=doc.arquivo,
            pagina=cit_guia[0],
            trecho_literal=cit_guia[1],
        ),
    )


def _triar_documento_bruto(
    doc: DocumentoPDFBruto,
    imovel_id_referencia: Optional[str],
    onus_matricula: list[OnusAtivo],
) -> DocumentoTriado:
    tipo = _classificar_documento(doc)
    if not doc.legivel:
        return DocumentoTriado(
            arquivo=doc.arquivo,
            tipo_documento=tipo,
            pertence_ao_imovel=True,
            legivel=False,
            data_emissao=None,
            data_validade=None,
            validade_ok=False,
            alertas=[
                "Documento ilegível ou sem camada de texto extraível (possível PDF digitalizado/corrompido)."
            ],
            citacoes=[],
        )

    texto_compacto = _texto_pagina_compacto(doc.texto_completo)
    data_emissao, data_validade, data_vencimento = _extrair_datas_documento(texto_compacto)

    pertence = True
    if imovel_id_referencia:
        ids_doc = re.findall(r"\bIMOVEL-[A-Z0-9-]+\b", texto_compacto)
        if ids_doc and imovel_id_referencia not in ids_doc:
            pertence = False

    citacoes: list[CitacaoFonte] = []
    alertas: list[str] = []

    if tipo == "MATRICULA":
        c1 = _encontrar_trecho_literal(
            doc,
            [
                r"IM[ÓO]VEL\s*:.+?m[²2](?:,\s*situado\s+no\s+Munic[íi]pio\s+de\s+[^,\.]+)?",
                r"Matr[ií]cula\s+n[º°o\.]*\s*[0-9\.]+\s*-\s*Propriet[áa]ri[oa]\s*:.+?m[²2]\.?",
            ],
            pagina_preferida=1,
        )
        if c1:
            citacoes.append(CitacaoFonte(arquivo=doc.arquivo, pagina=c1[0], trecho_literal=c1[1]))
        for onus in onus_matricula:
            citacoes.append(onus.citacao)

    elif tipo == "CERTIDAO_FISCAL_IPTU":
        c_iptu = _encontrar_trecho_literal(
            doc,
            [
                r"Data\s+de\s+Emiss[ãa]o\s*:\s*\d{2}/\d{2}/\d{4}\s*-\s*Validade\s*:\s*\d+\s*dias\.\s*Situa[çc][ãa]o\s*:\s*CONSTA\s+D[ÉE]BITO\s+DE\s+IPTU\s+EM\s+ABERTO\.?",
                r"Situa[çc][ãa]o\s*(?:Fiscal)?\s*:\s*CONSTA\s+D[ÉE]BITO\s+DE\s+IPTU\s+EM\s+ABERTO[^\.]*\.",
            ],
            pagina_preferida=1,
        ) or _primeira_frase_legivel(doc)
        if c_iptu:
            citacoes.append(
                CitacaoFonte(arquivo=doc.arquivo, pagina=c_iptu[0], trecho_literal=c_iptu[1])
            )
        texto_sem_acento = _remover_acentos(texto_compacto).casefold()
        if "debito de iptu" in texto_sem_acento or "em aberto" in texto_sem_acento:
            alertas.append("Consta débito de IPTU em aberto referente ao exercício anterior.")

    elif tipo == "GUIA_PAGAMENTO":
        if data_validade is None and data_vencimento is not None:
            data_validade = data_vencimento
        c_guia = _encontrar_trecho_literal(
            doc,
            [
                r"GRERJ\s*-\s*Emolumentos\s+Cartor[áa]rios\s*-\s*Valor\s+Total\s*:\s*R\$\s*[0-9\.,]+\s*-\s*Vencimento\s*:\s*\d{2}/\d{2}/\d{4}\.?",
                r"Valor\s+Total\s*:\s*R\$\s*[0-9\.,]+(?:\s*-\s*Vencimento\s*:\s*\d{2}/\d{2}/\d{4})?",
            ],
            pagina_preferida=1,
        ) or _primeira_frase_legivel(doc)
        if c_guia:
            citacoes.append(
                CitacaoFonte(arquivo=doc.arquivo, pagina=c_guia[0], trecho_literal=c_guia[1])
            )

    else:
        c_outro = _primeira_frase_legivel(doc)
        if c_outro:
            citacoes.append(
                CitacaoFonte(arquivo=doc.arquivo, pagina=c_outro[0], trecho_literal=c_outro[1])
            )

    return DocumentoTriado(
        arquivo=doc.arquivo,
        tipo_documento=tipo,
        pertence_ao_imovel=pertence,
        legivel=True,
        data_emissao=data_emissao,
        data_validade=data_validade,
        validade_ok=True,
        alertas=alertas,
        citacoes=citacoes,
    )


def _executar_mock_offline(
    docs_brutos: list[DocumentoPDFBruto],
    data_referencia: date,
) -> ResultadoIngestao:
    if not docs_brutos:
        return ResultadoIngestao(
            extracao=None,
            documentos_brutos=[],
            documentos_triados_parciais=[],
            status_citacoes=[],
            erro_contrato="Nenhum arquivo PDF foi fornecido para extração.",
            provedor_usado="mock_offline",
            modelo_usado="regex-deterministico",
        )

    texto_agregado = _texto_pagina_compacto(
        " ".join(d.texto_completo for d in docs_brutos if d.legivel)
    )
    imovel_m = re.search(r"\b(IMOVEL-[A-Z0-9-]+)\b", texto_agregado)
    imovel_id = imovel_m.group(1) if imovel_m else "IMOVEL-NAO-IDENTIFICADO"

    ativo_m = re.search(
        r"(?<!do\s)\bAtivo\s*[:\-]\s*(.+?)(?=\s+Munic[íi]pio|\s+Data\s+de\s+Emiss|$)",
        texto_agregado,
        flags=re.IGNORECASE,
    )
    nome_ativo = ativo_m.group(1).strip() if ativo_m else "Ativo Imobiliário em Análise"

    dados_matricula: Optional[DadosMatricula] = None
    guia_pagamento: Optional[GuiaPagamento] = None

    for doc in docs_brutos:
        tipo = _classificar_documento(doc)
        if tipo == "MATRICULA" and dados_matricula is None:
            dados_matricula = _extrair_dados_matricula(doc)
        elif tipo == "GUIA_PAGAMENTO" and guia_pagamento is None:
            guia_pagamento = _extrair_guia_pagamento(doc)

    onus_lista = dados_matricula.onus_ativos if dados_matricula else []
    docs_triados = [
        _triar_documento_bruto(doc, imovel_id_referencia=imovel_id, onus_matricula=onus_lista)
        for doc in docs_brutos
    ]

    if dados_matricula is None:
        docs_por_nome = {d.arquivo: d for d in docs_brutos}
        triados_validados = [
            validar_validade_documento(doc, data_referencia=data_referencia)
            for doc in docs_triados
        ]
        citacoes_parciais = [
            verificar_citacao(cit, docs_por_nome, contexto=f"Triagem ({doc.arquivo})")
            for doc in triados_validados
            for cit in doc.citacoes
        ]
        return ResultadoIngestao(
            extracao=None,
            documentos_brutos=docs_brutos,
            documentos_triados_parciais=triados_validados,
            status_citacoes=citacoes_parciais,
            erro_contrato=(
                "Não foi encontrado um documento de MATRICULA legível com número, área (m²) e "
                "proprietário registrado. O contrato `ExtracaoOutput` exige `matricula` válida; "
                "`data/01_extracao.json` não foi sobrescrito."
            ),
            provedor_usado="mock_offline",
            modelo_usado="regex-deterministico",
        )

    extracao_bruta = ExtracaoOutput(
        modo_execucao="MOCK_OFFLINE",
        imovel_id=imovel_id,
        nome_ativo=nome_ativo,
        municipio_uf=dados_matricula.municipio_uf,
        documentos=docs_triados,
        matricula=dados_matricula,
        guia_pagamento=guia_pagamento,
    )

    extracao_validada, status_citacoes = aplicar_validacoes_deterministicas(
        extracao_bruta,
        docs_brutos=docs_brutos,
        data_referencia=data_referencia,
    )

    return ResultadoIngestao(
        extracao=extracao_validada,
        documentos_brutos=docs_brutos,
        documentos_triados_parciais=extracao_validada.documentos,
        status_citacoes=status_citacoes,
        erro_contrato=None,
        provedor_usado="mock_offline",
        modelo_usado="regex-deterministico",
    )


# =============================================================================
# ADAPTADOR LLM_REAL (OPENAI-COMPATIBLE / OPENROUTER-FIRST)
# =============================================================================


def _montar_prompt_extracao(docs_brutos: list[DocumentoPDFBruto]) -> str:
    blocos: list[str] = []
    for doc in docs_brutos:
        if not doc.legivel:
            blocos.append(
                f"=== ARQUIVO: {doc.arquivo} | PÁGINAS: {doc.total_paginas} | LEGÍVEL: NÃO ==="
            )
            continue
        for pagina in doc.paginas:
            blocos.append(
                f"=== ARQUIVO: {doc.arquivo} | PÁGINA {pagina.numero} ===\n{pagina.texto}"
            )

    return (
        "Extraia os dados estruturados dos documentos fundiários abaixo.\n"
        "Regras obrigatórias:\n"
        "1. Classifique cada arquivo em `tipo_documento` usando exatamente um de: "
        "MATRICULA, CERTIDAO_FISCAL_IPTU, GUIA_PAGAMENTO, ESCRITURA, OUTRO.\n"
        "2. Para cada `citacao` (`arquivo`, `pagina`, `trecho_literal`), copie uma substring "
        "LITERAL exata da página informada (nunca invente ou parafraseie).\n"
        "3. Converta datas encontradas para formato ISO `YYYY-MM-DD` (ou `null` se ausente).\n"
        "4. Se NÃO houver matrícula legível entre os arquivos, retorne `matricula: null`.\n"
        "5. Não invente dados ausentes.\n\n"
        "DOCUMENTOS:\n" + "\n\n".join(blocos)
    )


def _limpar_cercas_markdown(conteudo: str) -> str:
    texto = conteudo.strip()
    if texto.startswith("```"):
        texto = re.sub(r"^```(?:json)?\s*\n?", "", texto, flags=re.IGNORECASE)
        texto = re.sub(r"\n?```\s*$", "", texto)
    return texto.strip()


def _parse_data_iso_opcional(valor: Optional[str]) -> Optional[date]:
    if not valor:
        return None
    limpo = valor.strip()
    if not limpo:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(limpo, fmt).date()
        except ValueError:
            continue
    return None


def _converter_dto_para_resultado(
    dto: ExtracaoLLMDTO,
    docs_brutos: list[DocumentoPDFBruto],
    data_referencia: date,
    cfg: ConfiguracaoLLM,
) -> ResultadoIngestao:
    documentos_triados: list[DocumentoTriado] = []
    for doc_dto in dto.documentos:
        documentos_triados.append(
            DocumentoTriado(
                arquivo=doc_dto.arquivo,
                tipo_documento=doc_dto.tipo_documento,
                pertence_ao_imovel=doc_dto.pertence_ao_imovel,
                legivel=doc_dto.legivel,
                data_emissao=_parse_data_iso_opcional(doc_dto.data_emissao),
                data_validade=_parse_data_iso_opcional(doc_dto.data_validade),
                validade_ok=doc_dto.validade_ok,
                alertas=list(doc_dto.alertas),
                citacoes=[
                    CitacaoFonte(
                        arquivo=c.arquivo,
                        pagina=max(1, c.pagina),
                        trecho_literal=c.trecho_literal,
                    )
                    for c in doc_dto.citacoes
                ],
            )
        )

    if dto.matricula is None or dto.matricula.area_m2 <= 0 or not dto.matricula.numero.strip():
        docs_por_nome = {d.arquivo: d for d in docs_brutos}
        triados_validados = [
            validar_validade_documento(doc, data_referencia=data_referencia)
            for doc in documentos_triados
        ]
        citacoes_parciais = [
            verificar_citacao(cit, docs_por_nome, contexto=f"Triagem ({doc.arquivo})")
            for doc in triados_validados
            for cit in doc.citacoes
        ]
        return ResultadoIngestao(
            extracao=None,
            documentos_brutos=docs_brutos,
            documentos_triados_parciais=triados_validados,
            status_citacoes=citacoes_parciais,
            erro_contrato=(
                "O modelo não identificou uma MATRICULA válida nos PDFs enviados. "
                "`data/01_extracao.json` não foi sobrescrito."
            ),
            provedor_usado=cfg.provedor,
            modelo_usado=cfg.modelo,
        )

    matricula = DadosMatricula(
        numero=dto.matricula.numero,
        cartorio=dto.matricula.cartorio,
        municipio_uf=dto.matricula.municipio_uf,
        area_m2=dto.matricula.area_m2,
        proprietario_registrado=dto.matricula.proprietario_registrado,
        titularidade_petrobras=dto.matricula.titularidade_petrobras,
        observacao_posse=dto.matricula.observacao_posse,
        onus_ativos=[
            OnusAtivo(
                averbacao=o.averbacao,
                tipo=o.tipo,
                credor_ou_beneficiario=o.credor_ou_beneficiario,
                descricao=o.descricao,
                ativo=o.ativo,
                citacao=CitacaoFonte(
                    arquivo=o.citacao.arquivo,
                    pagina=max(1, o.citacao.pagina),
                    trecho_literal=o.citacao.trecho_literal,
                ),
            )
            for o in dto.matricula.onus_ativos
        ],
        citacao_pagina=CitacaoFonte(
            arquivo=dto.matricula.citacao_pagina.arquivo,
            pagina=max(1, dto.matricula.citacao_pagina.pagina),
            trecho_literal=dto.matricula.citacao_pagina.trecho_literal,
        ),
    )

    guia_pagamento: Optional[GuiaPagamento] = None
    if dto.guia_pagamento is not None:
        data_venc = _parse_data_iso_opcional(dto.guia_pagamento.data_vencimento)
        if data_venc is None:
            raise ErroExecucaoLLM(
                "Data de vencimento da guia retornada pelo LLM não está em formato válido."
            )
        guia_pagamento = GuiaPagamento(
            tipo_guia=dto.guia_pagamento.tipo_guia,
            codigo_barras=dto.guia_pagamento.codigo_barras,
            valor_brl=dto.guia_pagamento.valor_brl,
            data_vencimento=data_venc,
            dias_uteis_ate_vencimento=dto.guia_pagamento.dias_uteis_ate_vencimento,
            sla_minimo_dias_uteis=dto.guia_pagamento.sla_minimo_dias_uteis,
            sla_alerta=dto.guia_pagamento.sla_alerta,
            mensagem_sla=dto.guia_pagamento.mensagem_sla,
            citacao=CitacaoFonte(
                arquivo=dto.guia_pagamento.citacao.arquivo,
                pagina=max(1, dto.guia_pagamento.citacao.pagina),
                trecho_literal=dto.guia_pagamento.citacao.trecho_literal,
            ),
        )

    extracao_bruta = ExtracaoOutput(
        modo_execucao="LLM_REAL",
        imovel_id=dto.imovel_id,
        nome_ativo=dto.nome_ativo,
        municipio_uf=dto.municipio_uf,
        documentos=documentos_triados,
        matricula=matricula,
        guia_pagamento=guia_pagamento,
    )

    extracao_validada, status_citacoes = aplicar_validacoes_deterministicas(
        extracao_bruta,
        docs_brutos=docs_brutos,
        data_referencia=data_referencia,
    )

    return ResultadoIngestao(
        extracao=extracao_validada,
        documentos_brutos=docs_brutos,
        documentos_triados_parciais=extracao_validada.documentos,
        status_citacoes=status_citacoes,
        erro_contrato=None,
        provedor_usado=cfg.provedor,
        modelo_usado=cfg.modelo,
    )


def _erro_indica_json_schema_nao_suportado(exc: Exception) -> bool:
    msg = str(exc).casefold()
    return any(
        termo in msg
        for termo in ("json_schema", "response_format", "structured", "schema")
    )


def _executar_llm_real(
    docs_brutos: list[DocumentoPDFBruto],
    provedor: str,
    modelo_override: Optional[str],
    data_referencia: date,
    client_factory: Optional[Callable[[ConfiguracaoLLM], Any]],
) -> ResultadoIngestao:
    if not docs_brutos:
        return ResultadoIngestao(
            extracao=None,
            documentos_brutos=[],
            documentos_triados_parciais=[],
            status_citacoes=[],
            erro_contrato="Nenhum arquivo PDF foi fornecido para extração.",
        )

    cfg = resolver_configuracao_llm(provedor=provedor, modelo_override=modelo_override)

    if client_factory is not None:
        client = client_factory(cfg)
    else:
        client = OpenAI(
            api_key=cfg.api_key,
            base_url=cfg.base_url,
            default_headers=cfg.extra_headers or None,
        )

    schema_json = ExtracaoLLMDTO.model_json_schema()
    prompt_usuario = _montar_prompt_extracao(docs_brutos)
    mensagens = [
        {
            "role": "system",
            "content": (
                "Você é um extrator jurídico-imobiliário rigoroso. Responda exclusivamente em JSON "
                "válido aderente ao schema fornecido, citando trechos literais exatos das páginas."
            ),
        },
        {"role": "user", "content": prompt_usuario},
    ]

    try:
        try:
            resposta = client.chat.completions.create(
                model=cfg.modelo,
                messages=mensagens,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "extracao_fundiaria",
                        "strict": False,
                        "schema": schema_json,
                    },
                },
                temperature=0,
            )
        except Exception as exc:
            if not _erro_indica_json_schema_nao_suportado(exc):
                raise
            mensagens_fallback = [
                mensagens[0],
                {
                    "role": "user",
                    "content": (
                        prompt_usuario
                        + "\n\nRetorne APENAS um objeto JSON respeitando este JSON Schema:\n"
                        + json.dumps(schema_json, ensure_ascii=False)
                    ),
                },
            ]
            resposta = client.chat.completions.create(
                model=cfg.modelo,
                messages=mensagens_fallback,
                response_format={"type": "json_object"},
                temperature=0,
            )

        conteudo = resposta.choices[0].message.content or ""
        json_limpo = _limpar_cercas_markdown(conteudo)
        dto = ExtracaoLLMDTO.model_validate_json(json_limpo)
        return _converter_dto_para_resultado(
            dto=dto,
            docs_brutos=docs_brutos,
            data_referencia=data_referencia,
            cfg=cfg,
        )
    except (ErroConfiguracaoLLM, ErroExecucaoLLM):
        raise
    except Exception as exc:
        raise ErroExecucaoLLM(
            f"Falha ao executar extração em LLM_REAL ({cfg.provedor} / {cfg.modelo}): {exc}"
        ) from exc


# =============================================================================
# ORQUESTRADOR UNIFICADO
# =============================================================================


def executar_extracao(
    docs_brutos: list[DocumentoPDFBruto],
    modo: Literal["MOCK_OFFLINE", "LLM_REAL"] = "MOCK_OFFLINE",
    provedor: str = "auto",
    modelo_override: Optional[str] = None,
    data_referencia: Optional[date] = None,
    client_factory: Optional[Callable[[ConfiguracaoLLM], Any]] = None,
) -> ResultadoIngestao:
    """Executa ingestão e extração estruturada no modo selecionado e aplica pós-validação."""
    ref = data_referencia or date.today()
    if modo == "MOCK_OFFLINE":
        return _executar_mock_offline(docs_brutos=docs_brutos, data_referencia=ref)
    if modo == "LLM_REAL":
        return _executar_llm_real(
            docs_brutos=docs_brutos,
            provedor=provedor,
            modelo_override=modelo_override,
            data_referencia=ref,
            client_factory=client_factory,
        )
    raise ValueError(f"Modo de execução inválido: {modo}")
