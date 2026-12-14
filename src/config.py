"""Configuração: modelos por tarefa, preços e leitura das chaves. Nenhuma chave é escrita aqui.

As chaves ficam no .env desta pasta. Se ele não existir, vale o .env da pasta de cima
(é o caso de quem guarda este projeto dentro do projeto da disciplina).
"""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
load_dotenv(RAIZ / ".env")
load_dotenv(RAIZ.parent / ".env")               # não sobrescreve o que já foi lido

# Todos aceitam o formato da API da OpenAI: mudam o endereço e a chave.
PROVEDORES = {
    "groq": {"base_url": "https://api.groq.com/openai/v1", "chave": "GROQ_API_KEY"},
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "chave": "GEMINI_API_KEY"},
    "openai": {"base_url": None, "chave": "OPENAI_API_KEY"},
}

# Para cada tarefa, os modelos na ordem de preferência: o primeiro é o principal, os outros são reserva.
# Só entram os provedores que têm chave. A escolha está justificada em avaliacao/ e no relatório.
MODELOS = {
    "visao": ["groq:qwen/qwen3.8-27b", "gemini:gemini-3.8-flash", "openai:gpt-4o-mini"],
    "conversa": ["groq:openai/gpt-oss-120b", "groq:qwen/qwen3.8-27b", "gemini:gemini-3.8-flash", "openai:gpt-4o-mini"],
    "transcricao": ["groq:whisper-large-v3-turbo", "openai:gpt-4o-mini-transcribe"],
}

# US$ por milhão de tokens (entrada, saída), no plano pago. Os do Groq vêm da própria API (GET /models, 14/12/2026).
PRECOS = {
    "qwen/qwen3.8-27b": (0.80, 4.00),
    "openai/gpt-oss-120b": (0.33, 0.71),
    "openai/gpt-oss-20b": (0.17, 0.36),
    "gemini-3.8-flash": (0.75, 3.75),
    "gpt-4o-mini": (0.15, 0.60),
}
# US$ por hora de áudio transcrito; cobra-se no mínimo 10 segundos por pedido.
PRECOS_AUDIO = {"whisper-large-v3-turbo": 0.04, "gpt-4o-mini-transcribe": 0.18}

PROMPT_EXTRACAO = "extracao_v1"                 # a v2 só entra em uso depois de medida nas 21 contas (ver avaliacao/)
PROMPT_CONVERSA = "conversa_v2"
LADO_MAX = 1280                                 # lado maior da imagem enviada, em pixels
VOZ = "pt-BR-FranciscaNeural"

PASTA_LOGS = RAIZ / "logs"
PASTA_DADOS = RAIZ / "dados"
PASTA_PROMPTS = RAIZ / "prompts"


def ler_chave(nome):
    """Lê uma chave das variáveis de ambiente. Nunca imprime o valor."""
    return os.getenv(nome) or None


def segredo_do_navegador():
    """Chave que cifra as contas guardadas no navegador. Criada na primeira execução, fora do repositório.

    Sem um valor fixo, o Gradio sorteia outro a cada início e as contas salvas ficariam ilegíveis.
    """
    import secrets
    arquivo = PASTA_DADOS / "privados" / "segredo_navegador.txt"
    if not arquivo.exists():
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return arquivo.read_text(encoding="utf-8").strip()
