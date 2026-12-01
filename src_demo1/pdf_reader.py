"""Leitura e extração de texto bruto por página de arquivos PDF via pypdf."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from pypdf import PdfReader


@dataclass
class PaginaPDF:
    """Representa uma página extraída de um arquivo PDF (indexação base 1)."""

    numero: int
    texto: str


@dataclass
class DocumentoPDFBruto:
    """Metadados e conteúdo textual bruto extraído de um PDF."""

    arquivo: str
    caminho: Optional[Path]
    tamanho_bytes: int
    total_paginas: int
    paginas: list[PaginaPDF]
    legivel: bool
    erro_leitura: Optional[str] = None
    conteudo_bytes: Optional[bytes] = None

    @property
    def texto_completo(self) -> str:
        """Retorna todo o texto das páginas concatenado com quebras de página."""
        return "\n\n".join(p.texto for p in self.paginas if p.texto)


def ler_pdf_bytes(
    nome_arquivo: str,
    conteudo: bytes,
    caminho: Optional[Path] = None,
    min_chars_legivel: int = 20,
) -> DocumentoPDFBruto:
    """Lê um PDF a partir de bytes em memória e avalia sua legibilidade textual."""
    tamanho = len(conteudo)
    try:
        reader = PdfReader(io.BytesIO(conteudo))
        paginas: list[PaginaPDF] = []
        total_chars_nao_espaco = 0

        for idx, page in enumerate(reader.pages, start=1):
            texto = (page.extract_text() or "").strip()
            total_chars_nao_espaco += len("".join(texto.split()))
            paginas.append(PaginaPDF(numero=idx, texto=texto))

        legivel = total_chars_nao_espaco >= min_chars_legivel
        return DocumentoPDFBruto(
            arquivo=nome_arquivo,
            caminho=caminho,
            tamanho_bytes=tamanho,
            total_paginas=len(paginas),
            paginas=paginas,
            legivel=legivel,
            erro_leitura=None,
            conteudo_bytes=conteudo,
        )
    except Exception as exc:
        return DocumentoPDFBruto(
            arquivo=nome_arquivo,
            caminho=caminho,
            tamanho_bytes=tamanho,
            total_paginas=0,
            paginas=[],
            legivel=False,
            erro_leitura=str(exc),
            conteudo_bytes=conteudo,
        )


def ler_pdf_arquivo(caminho: Path, min_chars_legivel: int = 20) -> DocumentoPDFBruto:
    """Lê um arquivo PDF do disco e extrai seu conteúdo página a página."""
    conteudo = caminho.read_bytes()
    return ler_pdf_bytes(
        nome_arquivo=caminho.name,
        conteudo=conteudo,
        caminho=caminho,
        min_chars_legivel=min_chars_legivel,
    )


def ler_pdfs_diretorio(
    diretorio: Path,
    min_chars_legivel: int = 20,
) -> list[DocumentoPDFBruto]:
    """Lê todos os arquivos `.pdf` de um diretório ordenados pelo nome."""
    if not diretorio.exists():
        return []
    arquivos = sorted(diretorio.glob("*.pdf"), key=lambda p: p.name.lower())
    return [ler_pdf_arquivo(caminho, min_chars_legivel=min_chars_legivel) for caminho in arquivos]
