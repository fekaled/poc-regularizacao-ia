"""Gerador dos 3 PDFs sintéticos realistas do caso fio condutor IMOVEL-PB-0042."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from schemas import DATA_DIR
from src_demo1.validacoes import adicionar_dias_uteis

PDF_OUTPUT_DIR = DATA_DIR / "pdfs_sinteticos"

CANDIDATOS_FONTE_REGULAR = (
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
    Path("/Library/Fonts/DejaVuSans.ttf"),
    Path("C:/Windows/Fonts/DejaVuSans.ttf"),
)
CANDIDATOS_FONTE_BOLD = (
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
    Path("/Library/Fonts/DejaVuSans-Bold.ttf"),
    Path("C:/Windows/Fonts/DejaVuSans-Bold.ttf"),
)


def _localizar_fontes_dejavu() -> tuple[Optional[Path], Optional[Path]]:
    regular = next((p for p in CANDIDATOS_FONTE_REGULAR if p.exists()), None)
    bold = next((p for p in CANDIDATOS_FONTE_BOLD if p.exists()), None)
    if regular is not None and bold is not None:
        return regular, bold
    return None, None


class _DocumentoPDF(FPDF):
    """Wrapper FPDF com tipografia portátil UTF-8 (DejaVu) e fallback Helvetica."""

    def __init__(self) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.set_margins(left=18, top=18, right=18)
        self.set_auto_page_break(auto=True, margin=18)

        regular, bold = _localizar_fontes_dejavu()
        if regular is not None and bold is not None:
            self.add_font("DejaVu", "", str(regular))
            self.add_font("DejaVu", "B", str(bold))
            self.font_family_base = "DejaVu"
            self._usa_unicode = True
        else:
            self.font_family_base = "Helvetica"
            self._usa_unicode = False

    def t(self, texto: str) -> str:
        """Normaliza texto apenas quando em fallback Helvetica/Latin-1."""
        if self._usa_unicode:
            return texto
        adaptado = texto.replace("\u2014", "-").replace("\u2013", "-")
        return adaptado.encode("latin-1", "replace").decode("latin-1")

    def fonte(self, style: str = "", size: int = 10) -> None:
        self.set_font(self.font_family_base, style=style, size=size)

    def linha(
        self,
        texto: str,
        *,
        bold: bool = False,
        size: int = 10,
        altura: float = 5.5,
        espaco_apos: float = 1.5,
    ) -> None:
        self.fonte(style="B" if bold else "", size=size)
        self.multi_cell(
            w=0,
            h=altura,
            text=self.t(texto),
            align="L",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        if espaco_apos > 0:
            self.ln(espaco_apos)

    def cabecalho_institucional(self, titulo: str, subtitulo: str) -> None:
        self.set_fill_color(20, 46, 78)
        self.set_text_color(255, 255, 255)
        self.fonte(style="B", size=11)
        self.cell(
            w=0,
            h=9,
            text=self.t(titulo),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            align="C",
            fill=True,
        )
        self.set_fill_color(235, 240, 247)
        self.set_text_color(25, 40, 60)
        self.fonte(style="B", size=9)
        self.cell(
            w=0,
            h=7,
            text=self.t(subtitulo),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            align="C",
            fill=True,
        )
        self.set_text_color(20, 20, 20)
        self.ln(5)


def _fmt_data(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _gerar_matricula(destino: Path, ref: date) -> Path:
    emissao = ref - timedelta(days=14)
    validade = emissao + timedelta(days=30)

    pdf = _DocumentoPDF()

    # Página 1 — Qualificação, área, proprietária e posse
    pdf.add_page()
    pdf.cabecalho_institucional(
        "2º OFÍCIO DE REGISTRO DE IMÓVEIS DE DUQUE DE CAXIAS - RJ",
        "LIVRO 2 — REGISTRO GERAL — CERTIDÃO DE INTEIRO TEOR",
    )

    pdf.linha(
        "Matrícula nº 18.450 - Proprietária: Indústria Metalúrgica Guanabara Ltda. - Área: 12.500,00 m².",
        bold=True,
        size=9,
        espaco_apos=3,
    )

    pdf.set_fill_color(246, 248, 250)
    pdf.set_draw_color(190, 200, 215)
    y_box = pdf.get_y()
    pdf.rect(18, y_box, 174, 29, style="DF")
    pdf.set_xy(21, y_box + 2.5)
    pdf.linha("Referência do Ativo: IMOVEL-PB-0042", bold=True, size=9, altura=4.8, espaco_apos=0.5)
    pdf.set_x(21)
    pdf.linha(
        "Ativo: Terreno Urbano/Industrial - Estação de Válvulas / Apoio Operacional",
        size=9,
        altura=4.8,
        espaco_apos=0.5,
    )
    pdf.set_x(21)
    pdf.linha("Município/UF: Duque de Caxias - RJ", size=9, altura=4.8, espaco_apos=0.5)
    pdf.set_x(21)
    pdf.linha(
        f"Data de Emissão: {_fmt_data(emissao)} | Validade: 30 dias | Data de Validade: {_fmt_data(validade)}",
        size=9,
        altura=4.8,
        espaco_apos=0,
    )
    pdf.set_y(y_box + 33)

    pdf.linha("1. DESCRIÇÃO DO IMÓVEL", bold=True, size=10, espaco_apos=1)
    pdf.linha(
        "IMÓVEL: Terreno urbano com área total de 12.500,00 m², situado no Município de Duque de Caxias - RJ, "
        "confrontando ao Norte com Avenida Industrial, ao Sul com Faixa de Servidão de Dutos, a Leste com Lote 14 "
        "e a Oeste com Área Institucional.",
        size=9.5,
        espaco_apos=3,
    )

    pdf.linha("2. CADEIA DOMINIAL E POSSE", bold=True, size=10, espaco_apos=1)
    pdf.linha(
        "R. 01 - PROPRIETÁRIA REGISTRADA: Indústria Metalúrgica Guanabara Ltda., inscrita no CNPJ sob nº "
        "12.345.678/0001-90, adquiriu o imóvel por escritura pública lavrada no 4º Tabelionato de Notas.",
        size=9.5,
        espaco_apos=2,
    )
    pdf.linha(
        "OBSERVAÇÃO DE POSSE: Imóvel ocupado com base em Instrumento Particular de Promessa de Compra e Venda "
        "não averbado na matrícula.",
        size=9.5,
        espaco_apos=4,
    )

    pdf.set_font_size(8.5)
    pdf.set_text_color(90, 95, 105)
    pdf.linha(
        f"Certidão expedida em {_fmt_data(emissao)} com validade registral até {_fmt_data(validade)}. "
        "Continua na folha seguinte (Página 2/2).",
        size=8.5,
        espaco_apos=0,
    )
    pdf.set_text_color(20, 20, 20)

    # Página 2 — Averbações e Hipoteca Av. 04
    pdf.add_page()
    pdf.cabecalho_institucional(
        "2º OFÍCIO DE REGISTRO DE IMÓVEIS DE DUQUE DE CAXIAS - RJ",
        "CONTINUAÇÃO DA MATRÍCULA Nº 18.450 — HISTÓRICO DE AVERBAÇÕES (PÁGINA 2/2)",
    )

    pdf.linha(
        "Av. 02 - INSCRIÇÃO MUNICIPAL: Imóvel cadastrado sob inscrição imobiliária nº 0042.18450-9 "
        "junto à Prefeitura Municipal de Duque de Caxias - RJ.",
        size=9.5,
        espaco_apos=2.5,
    )
    pdf.linha(
        "Av. 03 - RETIFICAÇÃO DE LOGRADOURO: Atualizada a denominação da via frontal para Avenida Industrial, "
        "nº 1.450, Distrito Industrial.",
        size=9.5,
        espaco_apos=3,
    )

    pdf.set_fill_color(254, 242, 242)
    pdf.set_draw_color(185, 28, 28)
    y_av4 = pdf.get_y()
    pdf.rect(18, y_av4, 174, 22, style="DF")
    pdf.set_xy(21, y_av4 + 3)
    pdf.linha(
        "Av. 04 - HIPOTECA: Constituída hipoteca em favor do Banco Regional de Fomento S.A., "
        "sem averbação de cancelamento ou quitação.",
        bold=True,
        size=9.5,
        altura=5.2,
        espaco_apos=0,
    )
    pdf.set_y(y_av4 + 27)

    pdf.linha(
        f"Dou fé. Duque de Caxias - RJ, {_fmt_data(emissao)}. "
        "Selo Eletrônico de Fiscalização: RJ-2RGI-2026-18450-0042. Oficial Registrador Designado.",
        size=8.5,
        espaco_apos=0,
    )

    pdf.output(str(destino))
    return destino


def _gerar_certidao_iptu(destino: Path, ref: date) -> Path:
    emissao = ref - timedelta(days=210)
    validade = emissao + timedelta(days=180)

    pdf = _DocumentoPDF()
    pdf.add_page()
    pdf.cabecalho_institucional(
        "PREFEITURA MUNICIPAL DE DUQUE DE CAXIAS - SECRETARIA DE FAZENDA",
        "CERTIDÃO FISCAL IMOBILIÁRIA — IPTU E TAXAS FUNDIÁRIAS",
    )

    pdf.linha(
        "Referência do Ativo: IMOVEL-PB-0042 | Matrícula nº 18.450 | Município: Duque de Caxias - RJ",
        bold=True,
        size=9.5,
        espaco_apos=2,
    )
    pdf.linha(
        "Contribuinte Cadastrado: Indústria Metalúrgica Guanabara Ltda. | Inscrição Municipal: 0042.18450-9",
        size=9.5,
        espaco_apos=3,
    )

    pdf.set_fill_color(255, 247, 237)
    pdf.set_draw_color(194, 65, 12)
    y_box = pdf.get_y()
    pdf.rect(18, y_box, 174, 34, style="DF")
    pdf.set_xy(21, y_box + 3)
    pdf.linha(f"Data de Emissão: {_fmt_data(emissao)}", bold=True, size=9.5, altura=5, espaco_apos=0.5)
    pdf.set_x(21)
    pdf.linha("Validade: 180 dias", size=9.5, altura=5, espaco_apos=0.5)
    pdf.set_x(21)
    pdf.linha(f"Data de Validade: {_fmt_data(validade)}", bold=True, size=9.5, altura=5, espaco_apos=0.5)
    pdf.set_x(21)
    pdf.linha(
        "Situação Fiscal: CONSTA DÉBITO DE IPTU EM ABERTO referente ao exercício anterior.",
        bold=True,
        size=9.5,
        altura=5,
        espaco_apos=0,
    )
    pdf.set_y(y_box + 39)

    pdf.linha(
        f"Data de Emissão: {_fmt_data(emissao)} - Validade: 180 dias. "
        "Situação: CONSTA DÉBITO DE IPTU EM ABERTO.",
        bold=True,
        size=9.5,
        espaco_apos=3,
    )
    pdf.linha(
        "Certidão emitida para fins de conferência cadastral e regularização fundiária junto ao "
        "2º Ofício de Registro de Imóveis de Duque de Caxias - RJ. A regularização fiscal depende "
        "da quitação ou parcelamento formal dos débitos municipais apontados.",
        size=9,
        espaco_apos=0,
    )

    pdf.output(str(destino))
    return destino


def _gerar_guia_grerj(destino: Path, ref: date) -> Path:
    emissao = ref - timedelta(days=2)
    vencimento = adicionar_dias_uteis(ref, 3)
    codigo_barras = f"85810000018500000240{vencimento.strftime('%Y%m%d')}1845000000000042"

    pdf = _DocumentoPDF()
    pdf.add_page()
    pdf.cabecalho_institucional(
        "TRIBUNAL DE JUSTIÇA DO ESTADO DO RIO DE JANEIRO - GRERJ",
        "GUIA DE RECOLHIMENTO ELETRÔNICO — EMOLUMENTOS CARTORÁRIOS",
    )

    pdf.linha(
        "Referência do Ativo: IMOVEL-PB-0042 | Matrícula nº 18.450 | Município: Duque de Caxias - RJ",
        bold=True,
        size=9.5,
        espaco_apos=2,
    )
    pdf.linha("Tipo: GRERJ - Emolumentos Cartorários", size=9.5, espaco_apos=1)
    pdf.linha("Valor Total: R$ 1.850,00", bold=True, size=10.5, espaco_apos=1)
    pdf.linha(f"Data de Emissão: {_fmt_data(emissao)}", size=9.5, espaco_apos=1)
    pdf.linha(f"Vencimento: {_fmt_data(vencimento)}", bold=True, size=10, espaco_apos=3)

    pdf.linha(
        f"GRERJ - Emolumentos Cartorários - Valor Total: R$ 1.850,00 - Vencimento: {_fmt_data(vencimento)}.",
        bold=True,
        size=9.5,
        espaco_apos=4,
    )

    pdf.linha("Linha Digitável / Código de Barras (44 dígitos):", bold=True, size=9, espaco_apos=1)
    pdf.linha(f"Código de Barras: {codigo_barras}", size=9.5, espaco_apos=3)

    # Renderização visual estilizada de barras para apresentação executiva
    y_bar = pdf.get_y()
    x_bar = 18.0
    pdf.set_fill_color(20, 20, 20)
    for idx, ch in enumerate(codigo_barras):
        digit = int(ch) if ch.isdigit() else 1
        largura = 0.6 + (digit % 3) * 0.45
        if idx % 2 == 0 or digit >= 5:
            pdf.rect(x_bar, y_bar, largura, 13.0, style="F")
        x_bar += largura + 1.15
        if x_bar > 188:
            break

    pdf.set_y(y_bar + 18)
    pdf.linha(
        "Observação Operacional: Guia referente a custas de certidões e emolumentos registrais "
        "do 2º Ofício de Registro de Imóveis de Duque de Caxias - RJ.",
        size=8.5,
        espaco_apos=0,
    )

    pdf.output(str(destino))
    return destino


def gerar_pdfs_caso_imovel_pb_0042(
    output_dir: Path = PDF_OUTPUT_DIR,
    data_referencia: Optional[date] = None,
) -> list[Path]:
    """Gera os 3 PDFs sintéticos do caso IMOVEL-PB-0042 com datas dinâmicas."""
    ref = data_referencia or date.today()
    output_dir.mkdir(parents=True, exist_ok=True)

    caminhos = [
        _gerar_matricula(output_dir / "01_Matricula_18450_IMOVEL-PB-0042.pdf", ref),
        _gerar_certidao_iptu(output_dir / "02_Certidao_IPTU_IMOVEL-PB-0042.pdf", ref),
        _gerar_guia_grerj(output_dir / "03_Guia_GRERJ_IMOVEL-PB-0042.pdf", ref),
    ]
    return caminhos


if __name__ == "__main__":
    gerados = gerar_pdfs_caso_imovel_pb_0042()
    print(f"PDFs gerados em {PDF_OUTPUT_DIR}:")
    for caminho in gerados:
        print(f" - {caminho}")
