"""Esquema Pydantic da conta: o contrato entre o modelo e o resto do aplicativo.

Duas decisões que evitam erro silencioso:
- nenhum campo tem valor padrão: se o modelo esquecer uma chave, a validação falha e ele é chamado a corrigir;
  para dizer "não encontrei", ele precisa escrever null;
- nome, CPF, endereço e código do cliente não existem no esquema (e chaves extras são recusadas),
  então não há campo para esses dados no que o aplicativo guarda.
"""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TIPOS = {"energia": "Energia", "agua": "Água", "internet": "Internet"}
UNIDADES = {"energia": "kWh", "agua": "m³", "internet": ""}


def ler_numero(valor):
    """Converte '1.234,56', 'R$ 98,82', '318 kWh' ou 318 em número. Devolve None para vazio.

    Texto sem número ('duzentos', 'ilegível') é recusado: virar None em silêncio esconderia o erro.
    """
    if valor is None or isinstance(valor, (int, float)):
        return valor
    texto = re.sub(r"[^\d,.\-]", "", str(valor).replace("m³", "").replace("m3", ""))
    if "," in texto:                            # formato brasileiro: ponto é milhar, vírgula é decimal
        texto = texto.replace(".", "").replace(",", ".")
    if not re.search(r"\d", texto):
        if re.search(r"[a-z]", str(valor).lower()):
            raise ValueError("use um número")
        return None
    return float(texto)


def ler_mes(valor):
    """Converte '11/2026', '2026-11', '10/11/2026' ou 'NOV/2026' em 'MM/AAAA'. Devolve None para vazio."""
    if not valor:
        return None
    texto = str(valor).strip().lower()
    nomes = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
    iso = re.fullmatch(r"(\d{4})-(\d{1,2})(-\d{1,2})?", texto)
    numero = re.fullmatch(r"(?:\d{1,2}/)?(\d{1,2})/(\d{4}|\d{2})", texto)
    nome = re.fullmatch(r"([a-zç]{3})[a-zç]*\W*(?:de\s+)?(\d{4}|\d{2})", texto)
    if iso:
        ano, mes = iso.group(1), int(iso.group(2))
    elif numero:
        mes, ano = int(numero.group(1)), numero.group(2)
    elif nome and nome.group(1) in nomes:
        mes, ano = nomes.index(nome.group(1)) + 1, nome.group(2)
    else:
        raise ValueError("use o formato MM/AAAA")
    if not 1 <= mes <= 12:
        raise ValueError("o mês precisa estar entre 01 e 12")
    return f"{mes:02d}/{ano if len(ano) == 4 else '20' + ano}"


def ler_data(valor):
    """Converte '10/12/2026', '10.12.26' ou '2026-12-10' em 'DD/MM/AAAA'. Devolve None para vazio."""
    if not valor:
        return None
    texto = str(valor)
    iso = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", texto)
    br = re.search(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})\b", texto)
    if iso:
        ano, mes, dia = iso.groups()
    elif br:
        dia, mes, ano = br.groups()
    else:
        raise ValueError("use o formato DD/MM/AAAA")
    return f"{int(dia):02d}/{int(mes):02d}/{ano if len(ano) == 4 else '20' + ano}"


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    descricao: str = Field(description="descrição da linha, como aparece na conta")
    valor: float | None = Field(description="valor da linha em reais; negativo para desconto; null se ilegível")

    _numero = field_validator("valor", mode="before")(ler_numero)


class ConsumoMes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mes: str = Field(description="mês da barra ou linha do histórico, no formato MM/AAAA")
    consumo: float | None = Field(description="consumo daquele mês; null se ilegível")

    _mes = field_validator("mes", mode="before")(ler_mes)
    _numero = field_validator("consumo", mode="before")(ler_numero)


class Conta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tipo: Literal["energia", "agua", "internet", "outro"] = Field(
        description="'outro' para qualquer documento que não seja conta de energia, água ou internet")
    fornecedor: str | None = Field(description="nome da empresa que emitiu a conta")
    mes_referencia: str | None = Field(description="mês de referência da conta, no formato MM/AAAA")
    vencimento: str | None = Field(description="data de vencimento, no formato DD/MM/AAAA")
    valor_total: float | None = Field(description="total a pagar desta conta, em reais, com ponto decimal")
    consumo: float | None = Field(description="consumo medido no mês: kWh na energia, m³ na água; null na internet")
    itens: list[Item] = Field(description="linhas que compõem o valor, na ordem da conta, sem a linha de total")
    historico: list[ConsumoMes] = Field(description="consumo dos meses anteriores (tabela ou gráfico); [] se não houver")

    _numeros = field_validator("valor_total", "consumo", mode="before")(ler_numero)
    _mes = field_validator("mes_referencia", mode="before")(ler_mes)
    _data = field_validator("vencimento", mode="before")(ler_data)
