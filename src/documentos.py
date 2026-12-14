"""Preparação do arquivo enviado: descobre o tipo e o transforma no que o modelo recebe.

- imagem: corrige a rotação da câmera, reduz o tamanho e vira JPEG em base64;
- PDF digital: envia só o texto extraído (os números não passam por leitura de imagem);
- PDF escaneado: envia as páginas como imagem.
"""
import base64
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps, UnidentifiedImageError

from src.config import LADO_MAX

EXTENSOES_IMAGEM = {".png", ".jpg", ".jpeg", ".webp"}
MIN_CARACTERES = 200                            # abaixo disso a página é tratada como escaneada
MAX_PAGINAS = 2                                 # uma conta de consumo costuma ter uma ou duas páginas


class ArquivoInvalido(ValueError):
    """O arquivo não serve. A mensagem já é própria para mostrar na tela."""


@dataclass
class Documento:
    texto: str = ""                              # texto extraído do PDF digital
    imagens: list = field(default_factory=list)  # imagens PIL enviadas ao modelo
    vista: object = None                         # imagem mostrada na tela
    leitura: str = ""                            # como o arquivo foi lido, em palavras


def reduzir(imagem, lado_max=LADO_MAX):
    """Corrige a orientação gravada pela câmera e reduz o lado maior (sem ampliar)."""
    img = ImageOps.exif_transpose(imagem).convert("RGB")
    img.thumbnail((lado_max, lado_max))
    return img


def abrir(caminho, lado_max=LADO_MAX, pdf_como_imagem=False):
    """Lê o arquivo enviado e devolve um Documento. Levanta ArquivoInvalido com uma mensagem clara."""
    extensao = Path(str(caminho)).suffix.lower()
    if extensao in EXTENSOES_IMAGEM:
        try:
            img = reduzir(Image.open(caminho), lado_max)
        except (UnidentifiedImageError, OSError) as erro:
            raise ArquivoInvalido("Não consegui abrir esta imagem. Ela pode estar corrompida; envie outra.") from erro
        return Documento(imagens=[img], vista=img, leitura="imagem")
    if extensao == ".pdf":
        return _abrir_pdf(caminho, lado_max, pdf_como_imagem)
    raise ArquivoInvalido("Formato não aceito. Envie a conta em JPG, PNG, WEBP ou PDF.")


def _abrir_pdf(caminho, lado_max, como_imagem):
    """Escolhe entre texto e imagem conforme a quantidade de texto digital da primeira página."""
    try:
        pdf = pymupdf.open(str(caminho))
    except Exception as erro:
        raise ArquivoInvalido("Não consegui abrir este PDF. Ele pode estar corrompido; baixe-o de novo.") from erro
    with pdf:
        if pdf.needs_pass:
            raise ArquivoInvalido("Este PDF tem senha. Salve uma cópia sem senha e envie de novo.")
        paginas = [pdf[i] for i in range(min(len(pdf), MAX_PAGINAS))]
        textos = [p.get_text().strip() for p in paginas]
        imagens = [reduzir(Image.open(io.BytesIO(p.get_pixmap(dpi=130).tobytes("png"))), lado_max) for p in paginas]
    if not imagens:
        raise ArquivoInvalido("Este PDF não tem páginas.")
    if len(textos[0]) >= MIN_CARACTERES and not como_imagem:
        return Documento(texto=mascarar("\n".join(textos)), vista=imagens[0], leitura="texto do PDF")
    return Documento(imagens=imagens, vista=imagens[0], leitura="PDF como imagem")


def mascarar(texto):
    """Esconde CPF, e-mail e CEP antes de o texto sair do computador. Não funciona em imagens."""
    texto = re.sub(r"\b\d{3}\.?\d{3}\.?\d{3}-\d{2}\b", "[CPF]", texto)
    texto = re.sub(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", "[E-MAIL]", texto)
    return re.sub(r"\b\d{5}-\d{3}\b", "[CEP]", texto)


def parte_imagem(img):
    """Converte uma imagem PIL na parte 'image_url' da mensagem, em base64."""
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    dados = base64.b64encode(buf.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{dados}"}}
