"""Histórico das contas: guardar, trocar e colocar em ordem.

O histórico é uma lista de dicionários (um por conta), que o navegador de cada pessoa guarda.
Nada aqui usa variável global: cada função recebe a lista e devolve uma lista nova.
"""
import json

from src.config import PASTA_DADOS
from src.esquemas import TIPOS, Conta


def ordem(mes):
    """'11/2026' -> (2026, 11), para comparar meses."""
    m, a = mes.split("/")
    return int(a), int(m)


def chave(conta):
    """O que identifica uma conta: tipo, fornecedor e mês de referência."""
    return conta["tipo"], (conta["fornecedor"] or "").strip().lower(), conta["mes_referencia"]


def ja_existe(historico, conta):
    """Diz se há conta salva com o mesmo tipo, fornecedor e mês."""
    return any(chave(c) == chave(conta) for c in historico)


def salvar(historico, conta):
    """Acrescenta a conta (ou troca a do mesmo tipo, fornecedor e mês) e devolve a lista em ordem de mês."""
    conta = Conta.model_validate(conta).model_dump()          # só entra no histórico o que é válido
    if conta["tipo"] not in TIPOS or not conta["mes_referencia"] or conta["valor_total"] is None:
        raise ValueError("Para salvar, a conta precisa de tipo, mês de referência e total a pagar.")
    from src.validacao import soma_diferente                   # importado aqui para evitar ciclo (validacao → alertas → historico)
    if diferenca := soma_diferente(Conta.model_validate(conta)):
        raise ValueError(f"Não salvei: {diferenca}. Confira o total e os itens na conta e corrija o que estiver errado.")
    nova = [c for c in historico if chave(c) != chave(conta)] + [conta]
    return sorted(nova, key=lambda c: (ordem(c["mes_referencia"]), c["tipo"]))


def de_exemplo():
    """Histórico fictício de junho a outubro de 2026, para experimentar o aplicativo."""
    contas = json.loads((PASTA_DADOS / "exemplos" / "historico_exemplo.json").read_text(encoding="utf-8"))
    lista = []
    for c in contas:
        lista = salvar(lista, c)
    return lista


def apagar(historico, posicao):
    """Devolve a lista sem a conta daquela posição. Sem escolha, devolve a mesma lista."""
    return [c for i, c in enumerate(historico) if i != posicao]
