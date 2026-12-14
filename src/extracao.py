"""Extração: do arquivo enviado ao objeto Conta, com a conferência das regras.

Junta documentos (preparo), prompts, cliente (modelo) e validacao (regras).
"""
from dataclasses import dataclass

from src.cliente import Resposta, extrair
from src.config import LADO_MAX, PROMPT_EXTRACAO
from src.documentos import Documento, abrir, parte_imagem
from src.esquemas import Conta
from src.prompts import carregar
from src.validacao import conferir


@dataclass
class Leitura:
    conta: Conta
    problemas: list           # o que a pessoa precisa conferir antes de salvar
    documento: Documento
    resposta: Resposta


def ler_conta(caminho, prompt=PROMPT_EXTRACAO, modelo=None, lado_max=LADO_MAX, pdf_como_imagem=False, usar_cache=True):
    """Lê uma conta de consumo em imagem ou PDF e devolve uma Leitura."""
    documento = abrir(caminho, lado_max, pdf_como_imagem)
    sistema, pedido = carregar(prompt)
    if documento.texto:
        pedido += f"\n\n<documento>\n{documento.texto}\n</documento>"
    conteudo = [parte_imagem(i) for i in documento.imagens] + [{"type": "text", "text": pedido}]
    resposta = extrair(conteudo if documento.imagens else pedido, Conta, sistema, modelo=modelo, usar_cache=usar_cache)
    return Leitura(resposta.conteudo, conferir(resposta.conteudo), documento, resposta)
