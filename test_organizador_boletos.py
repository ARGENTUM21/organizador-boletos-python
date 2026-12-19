"""Testes do organizador de boletos (unittest, só biblioteca padrão).

Rodar com:  python -m unittest -v
"""

import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from organizador_boletos import (
    Boleto,
    ErroDeLeitura,
    alertas,
    extrair_de_texto,
    formatar_valor,
    ler_csv,
    ordenar,
    parse_data,
    parse_valor,
    total_geral,
    total_por_mes,
)

REFERENCIA = date(2026, 12, 19)


def boleto(nome, vencimento, valor):
    return Boleto(nome, vencimento, Decimal(valor))


class TestParseValor(unittest.TestCase):
    def test_formato_brasileiro_com_rs_e_milhar(self):
        self.assertEqual(parse_valor("R$ 1.234,56"), Decimal("1234.56"))

    def test_formato_brasileiro_simples(self):
        self.assertEqual(parse_valor("89,90"), Decimal("89.90"))

    def test_formato_iso(self):
        self.assertEqual(parse_valor("1234.56"), Decimal("1234.56"))

    def test_inteiro_com_milhar(self):
        self.assertEqual(parse_valor("1.500"), Decimal("1500.00"))

    def test_espacos_nas_bordas(self):
        self.assertEqual(parse_valor("  R$ 99,90 "), Decimal("99.90"))

    def test_valor_invalido(self):
        for texto in ("abc", "", "R$", "1,234", "12.34.56,789"):
            with self.subTest(texto=texto):
                with self.assertRaises(ValueError):
                    parse_valor(texto)

    def test_zero_e_negativo_rejeitados(self):
        for texto in ("0,00", "-50,00", "R$ -10,00"):
            with self.subTest(texto=texto):
                with self.assertRaises(ValueError):
                    parse_valor(texto)


class TestParseData(unittest.TestCase):
    def test_formatos_aceitos(self):
        esperado = date(2026, 12, 25)
        self.assertEqual(parse_data("25/12/2026"), esperado)
        self.assertEqual(parse_data("25-12-2026"), esperado)
        self.assertEqual(parse_data("2026-12-25"), esperado)
        self.assertEqual(parse_data("25/12/26"), esperado)

    def test_data_impossivel(self):
        with self.assertRaises(ValueError):
            parse_data("31/02/2026")

    def test_data_invalida(self):
        for texto in ("", "amanhã", "2026/12/25", "25-13-2026"):
            with self.subTest(texto=texto):
                with self.assertRaises(ValueError):
                    parse_data(texto)


class TestFormatarValor(unittest.TestCase):
    def test_formatacao_brasileira(self):
        self.assertEqual(formatar_valor(Decimal("1234.56")), "R$ 1.234,56")
        self.assertEqual(formatar_valor(Decimal("89.90")), "R$ 89,90")
        self.assertEqual(formatar_valor(Decimal("1500000.00")), "R$ 1.500.000,00")


class TestLerCsv(unittest.TestCase):
    def escrever(self, conteudo):
        arquivo = tempfile.NamedTemporaryFile(
            "w", suffix=".csv", encoding="utf-8", delete=False)
        arquivo.write(conteudo)
        arquivo.close()
        self.addCleanup(Path(arquivo.name).unlink)
        return arquivo.name

    def test_csv_ponto_e_virgula(self):
        caminho = self.escrever(
            "beneficiario;vencimento;valor;descricao\n"
            "Energia;15/12/2026;R$ 187,42;fatura\n"
            "Internet;19/12/2026;99,90;plano\n"
        )
        boletos, erros = ler_csv(caminho)
        self.assertEqual(erros, [])
        self.assertEqual(len(boletos), 2)
        self.assertEqual(boletos[0].beneficiario, "Energia")
        self.assertEqual(boletos[0].valor, Decimal("187.42"))
        self.assertEqual(boletos[1].vencimento, date(2026, 12, 19))

    def test_csv_virgula_e_data_iso(self):
        caminho = self.escrever(
            "beneficiario,vencimento,valor\n"
            "Aluguel,2027-01-10,1500.00\n"
        )
        boletos, erros = ler_csv(caminho)
        self.assertEqual(erros, [])
        self.assertEqual(boletos[0].valor, Decimal("1500.00"))
        self.assertEqual(boletos[0].descricao, "")

    def test_cabecalho_com_acento_e_alias(self):
        caminho = self.escrever(
            "Beneficiário;Data de Vencimento;Valor\n"
            "Condomínio;23/12/2026;463,29\n"
        )
        boletos, erros = ler_csv(caminho)
        self.assertEqual(erros, [])
        self.assertEqual(boletos[0].beneficiario, "Condomínio")
        self.assertEqual(boletos[0].vencimento, date(2026, 12, 23))

    def test_linhas_invalidas_viram_avisos(self):
        caminho = self.escrever(
            "beneficiario;vencimento;valor\n"
            "Energia;15/12/2026;187,42\n"
            "Quebrado;31/02/2026;10,00\n"
            "SemValor;20/12/2026;abc\n"
            ";20/12/2026;10,00\n"
        )
        boletos, erros = ler_csv(caminho)
        self.assertEqual(len(boletos), 1)
        self.assertEqual(len(erros), 3)
        self.assertIn("linha 3", erros[0])
        self.assertIn("linha 4", erros[1])
        self.assertIn("linha 5", erros[2])

    def test_arquivo_ausente(self):
        with self.assertRaises(ErroDeLeitura):
            ler_csv("nao_existe_este_arquivo.csv")

    def test_coluna_obrigatoria_ausente(self):
        caminho = self.escrever("beneficiario;valor\nEnergia;10,00\n")
        with self.assertRaises(ErroDeLeitura):
            ler_csv(caminho)


class TestExtrairDeTexto(unittest.TestCase):
    def test_texto_com_rotulos(self):
        texto = (
            "Beneficiário: Companhia de Energia Exemplo S.A.  "
            "CNPJ 00.000.000/0001-00\n"
            "Vencimento: 10/01/2027\n"
            "Valor do documento: R$ 187,42\n"
        )
        boleto_extraido = extrair_de_texto(texto)
        self.assertEqual(boleto_extraido.beneficiario,
                         "Companhia de Energia Exemplo S.A")
        self.assertEqual(boleto_extraido.vencimento, date(2027, 1, 10))
        self.assertEqual(boleto_extraido.valor, Decimal("187.42"))

    def test_linha_digitavel_decodifica_vencimento_e_valor(self):
        # Fator 1687 no ciclo atual = 10/01/2027; valor codificado: 187,42.
        texto = (
            "Cedente: Companhia de Energia Exemplo S.A.\n"
            "23793.38128 60007.827136 95000.063305 9 16870000018742\n"
        )
        boleto_extraido = extrair_de_texto(texto)
        self.assertEqual(boleto_extraido.vencimento, date(2027, 1, 10))
        self.assertEqual(boleto_extraido.valor, Decimal("187.42"))
        self.assertIn("16870000018742", boleto_extraido.descricao)

    def test_sem_beneficiario_nao_inventa_nome(self):
        texto = "Vencimento: 05/01/2027\nValor: R$ 389,90\n"
        boleto_extraido = extrair_de_texto(texto)
        self.assertEqual(boleto_extraido.beneficiario, "(não identificado)")

    def test_texto_sem_vencimento_ou_valor(self):
        with self.assertRaises(ValueError):
            extrair_de_texto("Valor: R$ 10,00")
        with self.assertRaises(ValueError):
            extrair_de_texto("Vencimento: 10/01/2027")
        with self.assertRaises(ValueError):
            extrair_de_texto("   ")


class TestAgendaAlertasTotais(unittest.TestCase):
    def setUp(self):
        self.boletos = [
            boleto("Aluguel", date(2027, 1, 10), "1500.00"),
            boleto("Energia", date(2026, 12, 15), "187.42"),
            boleto("Internet", date(2026, 12, 19), "99.90"),
            boleto("Condomínio", date(2026, 12, 23), "463.29"),
            boleto("Cartão", date(2026, 12, 28), "1284.57"),
        ]

    def test_ordenacao_por_vencimento(self):
        nomes = [b.beneficiario for b in ordenar(self.boletos)]
        self.assertEqual(
            nomes, ["Energia", "Internet", "Condomínio", "Cartão", "Aluguel"])

    def test_alertas_com_referencia_injetavel(self):
        grupos = alertas(self.boletos, REFERENCIA, dias=7)
        self.assertEqual([b.beneficiario for b in grupos.vencidos], ["Energia"])
        self.assertEqual([b.beneficiario for b in grupos.vencem_hoje],
                         ["Internet"])
        self.assertEqual([b.beneficiario for b in grupos.proximos],
                         ["Condomínio"])
        self.assertEqual(grupos.total, 3)

    def test_alertas_janela_maior_inclui_mais(self):
        grupos = alertas(self.boletos, REFERENCIA, dias=30)
        self.assertEqual([b.beneficiario for b in grupos.proximos],
                         ["Condomínio", "Cartão", "Aluguel"])

    def test_alertas_dias_negativo(self):
        with self.assertRaises(ValueError):
            alertas(self.boletos, REFERENCIA, dias=-1)

    def test_total_por_mes(self):
        resultado = total_por_mes(self.boletos)
        self.assertEqual(resultado, [
            ("2026-12", 4, Decimal("2035.18")),
            ("2027-01", 1, Decimal("1500.00")),
        ])

    def test_total_geral(self):
        self.assertEqual(total_geral(self.boletos), Decimal("3535.18"))


if __name__ == "__main__":
    unittest.main()
