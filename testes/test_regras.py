"""Testes das regras em Python (não chamam o modelo e não gastam tokens).

    python -m unittest discover testes
"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError  # noqa: E402

from src.alertas import avaliar  # noqa: E402
from src.conversa import montar_contexto, recortar  # noqa: E402
from src.documentos import ArquivoInvalido, abrir, mascarar  # noqa: E402
from src.esquemas import Conta, ler_data, ler_mes, ler_numero  # noqa: E402
from src import tela  # noqa: E402
from src.historico import apagar, de_exemplo, salvar  # noqa: E402
from src.validacao import conferir  # noqa: E402

HOJE = date(2026, 12, 14)


def conta(**mudancas):
    """Conta de energia válida de 11/2026, com as mudanças pedidas."""
    base = dict(tipo="energia", fornecedor="Energia Exemplo S.A.", mes_referencia="11/2026", vencimento="10/12/2026",
                valor_total=206.80, consumo=194, historico=[],
                itens=[{"descricao": "Consumo de energia elétrica", "valor": 184.30},
                       {"descricao": "Contribuição de iluminação pública", "valor": 22.50}])
    return base | mudancas


def textos(c, historico=None):
    """Os alertas da conta em um texto só, comparada com o histórico de exemplo."""
    return " | ".join(a["texto"] for a in avaliar(de_exemplo() if historico is None else historico, c))


class Formatos(unittest.TestCase):
    def test_numeros_brasileiros(self):
        self.assertEqual([ler_numero(v) for v in ("1.234,56", "R$ 98,82", "318 kWh", "37 m³", -20, None)],
                         [1234.56, 98.82, 318, 37, -20, None])

    def test_meses_e_datas(self):
        self.assertEqual([ler_mes(v) for v in ("11/2026", "2026-11", "NOV/26", "novembro de 2026")], ["11/2026"] * 4)
        self.assertEqual([ler_data(v) for v in ("10/12/2026", "2026-12-10", "10.12.26")], ["10/12/2026"] * 3)

    def test_chave_ausente_ou_extra_e_recusada(self):
        sem_itens = conta()
        del sem_itens["itens"]
        for errada in (sem_itens, conta(cpf="000.000.000-00")):
            with self.assertRaises(ValidationError):
                Conta.model_validate(errada)


class Conferencia(unittest.TestCase):
    def problemas(self, **mudancas):
        return " | ".join(conferir(Conta.model_validate(conta(**mudancas)), HOJE))

    def test_conta_correta_passa(self):
        self.assertEqual(self.problemas(), "")

    def test_problemas_sao_apontados(self):
        self.assertIn("soma dos itens", self.problemas(valor_total=1.00))
        self.assertIn("total a pagar não encontrado", self.problemas(valor_total=None))
        self.assertIn("consumo do mês não encontrado", self.problemas(consumo=None))
        self.assertIn("futuro", self.problemas(mes_referencia="03/2027", vencimento="10/04/2027"))
        self.assertIn("vencimento", self.problemas(vencimento="31/02/2026"))
        self.assertIn("não parece ser uma conta", self.problemas(tipo="outro"))


class Alertas(unittest.TestCase):
    def test_mes_normal_nao_gera_alerta(self):
        self.assertEqual(textos(conta()), "")

    def test_consumo_alto(self):
        c = conta(consumo=318, valor_total=324.60)
        self.assertIn("Consumo muito acima", textos(c))
        self.assertIn("+67%", textos(c))

    def test_preco_maior_com_consumo_igual(self):
        self.assertIn("mais caro", textos(conta(valor_total=250.00)))

    def test_multa_e_item_novo(self):
        c = conta(itens=conta()["itens"] + [{"descricao": "Multa por atraso", "valor": 4.1},
                                            {"descricao": "Seguro", "valor": 9.9}])
        self.assertIn("atraso: Multa", textos(c))
        self.assertIn("não aparecia antes: Seguro", textos(c))

    def test_primeira_conta(self):
        self.assertIn("não há meses suficientes", textos(conta(), []))

    def test_primeira_conta_usa_o_grafico_impresso(self):
        meses = [{"mes": f"{m:02d}/2026", "consumo": 100} for m in range(5, 11)]
        self.assertIn("Consumo muito acima", textos(conta(historico=meses), []))


class HistoricoEConversa(unittest.TestCase):
    def test_mesma_conta_e_trocada_e_nao_duplicada(self):
        lista = salvar(salvar(de_exemplo(), conta()), conta(valor_total=300, itens=[{"descricao": "Consumo", "valor": 300}]))
        self.assertEqual(len(lista), 16)
        self.assertEqual(lista[-1]["valor_total"], 300)

    def test_conta_incompleta_nao_entra(self):
        with self.assertRaises(ValueError):
            salvar([], conta(valor_total=None))

    def test_total_que_nao_bate_com_os_itens_nao_entra(self):
        with self.assertRaisesRegex(ValueError, "soma dos itens"):
            salvar([], conta(valor_total=300))

    def test_contexto_traz_totais_calculados(self):
        texto = montar_contexto(de_exemplo())
        self.assertIn("ENERGIA: 5 contas", texto)
        self.assertIn("INTERNET: 5 contas, soma R$ 499,50", texto)

    def test_contexto_explica_a_mudanca_item_a_item(self):
        itens = [{"descricao": "Consumo de energia elétrica", "valor": 302.10}, {"descricao": "Bandeira", "valor": 14.31},
                 {"descricao": "Contribuição de iluminação pública", "valor": 22.50}]
        texto = montar_contexto(salvar(de_exemplo(), conta(valor_total=338.91, consumo=318, itens=itens)))
        self.assertIn("total +R$ 132,11: Consumo de energia elétrica +R$ 117,80 (de R$ 184,30 para R$ 302,10); "
                      "Bandeira +R$ 14,31 (item novo)", texto)

    def test_memoria(self):
        conversa = [{"role": p, "content": str(i)} for i in range(6) for p in ("user", "assistant")]
        self.assertEqual([len(recortar(conversa, m)) for m in ("Janela (últimas 4 trocas)", "Completa", "Nenhuma")],
                         [8, 12, 0])


class Arquivos(unittest.TestCase):
    def test_formato_errado_tem_mensagem_clara(self):
        with self.assertRaisesRegex(ArquivoInvalido, "Formato não aceito"):
            abrir("planilha.xlsx")

    def test_pdf_digital_vai_como_texto(self):
        pasta = Path(__file__).resolve().parents[1] / "dados" / "exemplos"
        self.assertIn("201 kWh", abrir(pasta / "luz_digital.pdf").texto)
        self.assertEqual(abrir(pasta / "luz_escaneada.pdf").texto, "")

    def test_dados_pessoais_sao_mascarados_no_texto(self):
        self.assertEqual(mascarar("CPF 123.456.789-09, a@b.com, 30000-000"), "CPF [CPF], [E-MAIL], [CEP]")


class Tela(unittest.TestCase):
    def test_formulario_vai_e_volta_sem_perder_dados(self):
        original = conta(valor_total=1234.5, consumo=12.5)
        self.assertEqual(tela.do_formulario(*tela.para_formulario(original)), original)

    def test_formulario_com_valor_invalido_diz_o_campo(self):
        campos = list(tela.para_formulario(conta()))
        campos[4] = "duzentos"
        with self.assertRaises(ValueError) as caso:
            tela.do_formulario(*campos)
        self.assertIn("Total a pagar", tela.erro_do_formulario(caso.exception))

    def test_pergunta_falada_entra_na_memoria_como_texto(self):
        chat = [{"role": "user", "content": [{"file": "a.wav"}]},
                {"role": "assistant", "content": "_Entendi:_ «quanto gastei?»\n\nR$ 10,00"}]
        self.assertEqual(tela.mensagens_de_texto(chat), [{"role": "user", "content": "quanto gastei?"},
                                                         {"role": "assistant", "content": "R$ 10,00"}])

    def test_apagar_uma_conta(self):
        lista = de_exemplo()
        self.assertEqual(len(apagar(lista, 0)), len(lista) - 1)
        self.assertEqual(apagar(lista, None), lista)


if __name__ == "__main__":
    unittest.main()
