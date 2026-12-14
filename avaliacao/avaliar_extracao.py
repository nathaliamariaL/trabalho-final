"""Mede a extração: compara o que o modelo leu com o gabarito das contas fictícias.

    python avaliacao/avaliar_extracao.py                                  (prompt em uso)
    python avaliacao/avaliar_extracao.py --prompts extracao_v1 extracao_v2
    python avaliacao/avaliar_extracao.py --lado 768                       (imagem menor)
    python avaliacao/avaliar_extracao.py --pdf-como-imagem                (não usa o texto do PDF)
    python avaliacao/avaliar_extracao.py --modelo gemini:gemini-3.8-flash (exige a chave do provedor)

Critério de sucesso, por conta: todos os campos iguais ao gabarito. Um campo errado que a conferência
(src/validacao.py) não aponta é um erro silencioso, o mais perigoso: a pessoa não é avisada.
Cada execução grava os detalhes em avaliacao/resultados/extracao_<nome>.csv. Falta de cota do plano gratuito
não conta como erro do modelo: a avaliação para, guarda o que já mediu e continua na próxima execução.
Para medir tudo de novo, use --recomecar.
"""
import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import pandas as pd  # noqa: E402

from src.config import LADO_MAX, MODELOS, PROMPT_EXTRACAO  # noqa: E402
from src.extracao import ler_conta  # noqa: E402

CAMPOS = ["tipo", "fornecedor", "mes_referencia", "vencimento", "valor_total", "consumo", "itens", "historico"]


def iguais(lido, esperado):
    """Compara dois valores: números com tolerância de 1 centavo, textos sem diferença de maiúsculas."""
    if isinstance(esperado, list):
        return len(lido) == len(esperado) and all(iguais(a[k], b[k]) for a, b in zip(lido, esperado) for k in b)
    if isinstance(esperado, (int, float)) and isinstance(lido, (int, float)):
        return abs(lido - esperado) < 0.011
    if isinstance(esperado, str) and isinstance(lido, str):
        return lido.strip().lower() == esperado.strip().lower()
    return lido == esperado


def avaliar_caso(caso, prompt, **opcoes):
    """Lê uma conta e devolve a linha de resultado."""
    linha = {"arquivo": caso["arquivo"], "testa": caso["testa"]}
    try:
        leitura = ler_conta(RAIZ / "dados" / "exemplos" / caso["arquivo"], prompt, usar_cache=False, **opcoes)
    except RuntimeError as erro:
        if "limite de uso" in str(erro) or "conectar" in str(erro):
            raise                                        # problema de acesso, não de leitura
        return linha | {"certos": 0, "campos": len(caso["esperado"]), "tudo_certo": False, "erro": str(erro)}
    lido, esperado, r = leitura.conta.model_dump(), caso["esperado"], leitura.resposta
    errados = [c for c in CAMPOS if c in esperado and not iguais(lido[c], esperado[c])]
    return linha | {
        "certos": len(esperado) - len(errados), "campos": len(esperado), "tudo_certo": not errados,
        "silencioso": bool(errados) and not leitura.problemas,
        "errados": "; ".join(f"{c}: leu {json.dumps(lido[c], ensure_ascii=False)}" for c in errados),
        "conferencia": "; ".join(leitura.problemas), "correcoes": r.correcoes, "leitura": leitura.documento.leitura,
        "tok_entrada": r.tok_entrada, "tok_saida": r.tok_saida, "latencia_s": round(r.latencia, 2), "custo_usd": round(r.custo, 6)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--prompts", nargs="+", default=[PROMPT_EXTRACAO])
    p.add_argument("--modelo", default=MODELOS["visao"][0])
    p.add_argument("--lado", type=int, default=LADO_MAX)
    p.add_argument("--pdf-como-imagem", action="store_true")
    p.add_argument("--recomecar", action="store_true", help="ignora o que já foi medido")
    p.add_argument("--so", help="só os arquivos cujo nome contém este texto")
    a = p.parse_args()
    casos = json.loads((RAIZ / "avaliacao" / "gabarito.json").read_text(encoding="utf-8"))
    casos = [c for c in casos if not a.so or a.so in c["arquivo"]]
    resumo = []
    for prompt in a.prompts:
        print(f"\n== {prompt} | {a.modelo} | lado {a.lado} px{' | PDF como imagem' if a.pdf_como_imagem else ''}")
        nome = "_".join([prompt.replace("extracao_", ""), a.modelo.split("/")[-1].split(":")[-1], str(a.lado)]
                        + (["pdfimagem"] if a.pdf_como_imagem else []))
        arquivo = RAIZ / "avaliacao" / "resultados" / f"extracao_{nome}.csv"
        medidos = [] if a.recomecar or not arquivo.exists() else pd.read_csv(arquivo).to_dict("records")
        linhas = [m for m in medidos if m["arquivo"] in {c["arquivo"] for c in casos}]
        feitos = {m["arquivo"] for m in medidos}
        for caso in casos:
            if caso["arquivo"] in feitos:
                continue
            try:
                linha = avaliar_caso(caso, prompt, modelo=a.modelo, lado_max=a.lado, pdf_como_imagem=a.pdf_como_imagem)
            except RuntimeError as erro:
                print(f"PAROU em {caso['arquivo']}: {erro} Rode o mesmo comando depois para continuar.")
                break
            linhas.append(linha)
            medidos.append(linha)
            pd.DataFrame(medidos).to_csv(arquivo, index=False, encoding="utf-8-sig")
            print(f"{'ok  ' if linha['tudo_certo'] else 'ERRO'} {linha['arquivo']:<30} {linha['certos']}/{linha['campos']}"
                  f"  {linha.get('errados') or linha.get('erro') or ''}{'  [SILENCIOSO]' if linha.get('silencioso') else ''}", flush=True)
        if not linhas:
            continue
        t = pd.DataFrame(linhas)
        resumo.append({"configuracao": nome, "campos_certos": f"{t.certos.sum()}/{t.campos.sum()} ({t.certos.sum() / t.campos.sum():.0%})",
                       "contas_certas": f"{t.tudo_certo.sum()}/{len(t)}" + ("" if len(t) == len(casos) else f" (faltam {len(casos) - len(t)})"), "silenciosos": int(t.get("silencioso", pd.Series()).eq(True).sum()),
                       "correcoes": int(t.correcoes.sum()), "tok_entrada": round(t.tok_entrada.mean()), "tok_saida": round(t.tok_saida.mean()),
                       "latencia_s": round(t.latencia_s.mean(), 2), "custo_usd": round(t.custo_usd.mean(), 5)})
    print("\nMÉDIAS POR CONTA\n" + pd.DataFrame(resumo).to_string(index=False))


if __name__ == "__main__":
    main()
