"""Regras de conferência: o Pydantic garante o formato; aqui se confere se os valores fazem sentido juntos.

Nenhuma conta é salva sem a pessoa confirmar. Estas regras dizem onde ela deve olhar com mais atenção.
soma_diferente também é usada por historico.salvar: conta cuja soma dos itens não bate com o total não é salva.
"""
from datetime import date, datetime

from src.alertas import reais
from src.esquemas import UNIDADES, Conta

TOLERANCIA = 0.05                               # diferença aceita entre o total e a soma dos itens


def soma_diferente(conta: Conta) -> str | None:
    """Frase com a diferença entre a soma dos itens e o total; None quando batem ou não dá para somar."""
    valores = [i.valor for i in conta.itens]
    if not valores or None in valores or conta.valor_total is None:
        return None
    if abs(sum(valores) - conta.valor_total) <= TOLERANCIA:
        return None
    return f"a soma dos itens ({reais(sum(valores))}) é diferente do total ({reais(conta.valor_total)})"


def conferir(conta: Conta, hoje=None) -> list[str]:
    """Devolve a lista de problemas da conta; lista vazia = nada suspeito."""
    if conta.tipo == "outro":
        return ["este documento não parece ser uma conta de energia, água ou internet"]
    hoje, problemas = hoje or date.today(), []
    if not conta.fornecedor:
        problemas.append("fornecedor não encontrado")
    if conta.valor_total is None:
        problemas.append("total a pagar não encontrado")
    elif conta.valor_total <= 0:
        problemas.append("total a pagar zerado ou negativo")
    if conta.consumo is None and UNIDADES[conta.tipo]:
        problemas.append("consumo do mês não encontrado")

    valores = [i.valor for i in conta.itens]
    if not valores:
        problemas.append("nenhum item da conta foi encontrado")
    elif None in valores:
        problemas.append("há item sem valor legível")
    elif diferenca := soma_diferente(conta):
        problemas.append(diferenca)

    referencia = None
    if conta.mes_referencia is None:
        problemas.append("mês de referência não encontrado")
    else:
        referencia = datetime.strptime(conta.mes_referencia, "%m/%Y").date()
        if referencia > hoje:
            problemas.append("mês de referência no futuro")
    try:
        vencimento = datetime.strptime(conta.vencimento or "", "%d/%m/%Y").date()
        if referencia and not -31 <= (vencimento - referencia).days <= 120:
            problemas.append("o vencimento está longe demais do mês de referência")
    except ValueError:
        problemas.append("vencimento ausente ou inválido")
    return problemas
