"""Registro de uso: uma linha por chamada em logs/uso.csv, com tokens, latência e custo.

Só entram números e o nome da tarefa: nenhum conteúdo de conta ou de conversa vai para o log.
"""
import csv
from datetime import datetime

from src.config import PASTA_LOGS, PRECOS, PRECOS_AUDIO

ARQUIVO = PASTA_LOGS / "uso.csv"
COLUNAS = ["quando", "provedor", "modelo", "tok_entrada", "tok_saida", "latencia_s", "custo_usd", "status", "etiqueta"]


def custo(modelo, tok_entrada, tok_saida):
    """Custo em US$: tokens de entrada e de saída vezes os preços por milhão do modelo."""
    p_entrada, p_saida = PRECOS.get(modelo, (0.0, 0.0))
    return (tok_entrada * p_entrada + tok_saida * p_saida) / 1_000_000


def custo_audio(modelo, segundos):
    """Custo em US$ da transcrição: preço por hora, com mínimo de 10 segundos."""
    return max(segundos, 10) / 3600 * PRECOS_AUDIO.get(modelo, 0.0) if segundos else 0.0


def registrar(provedor, modelo, tok_entrada, tok_saida, latencia, status="ok", etiqueta="", valor=None):
    """Acrescenta uma linha ao registro. 'valor' substitui o custo por tokens (usado na transcrição)."""
    valor = custo(modelo, tok_entrada, tok_saida) if valor is None else valor
    PASTA_LOGS.mkdir(exist_ok=True)
    novo = not ARQUIVO.exists()
    with open(ARQUIVO, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(COLUNAS)
        w.writerow([datetime.now().isoformat(timespec="seconds"), provedor, modelo, tok_entrada, tok_saida,
                    round(latencia, 2), f"{valor:.6f}", status, etiqueta])
