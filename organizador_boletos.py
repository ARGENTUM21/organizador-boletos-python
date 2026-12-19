#!/usr/bin/env python3
"""Organizador de boletos e faturas — agenda de pagamentos em Python puro.

Lê um CSV de boletos/faturas (beneficiário, vencimento, valor e
código/descrição), monta a agenda de pagamentos ordenada por vencimento,
aponta alertas (vencido, vence hoje, vence nos próximos N dias) e resume
os totais por mês. Também extrai beneficiário, vencimento e valor de um
texto de boleto colado/exportado — inclusive da linha digitável, quando
presente.

Só biblioteca padrão: nenhum `pip install` é necessário.

Projeto de estudo/portfólio de Gianlucas Santos (@ARGENTUM21),
desenvolvedor Python/ADS de Aracaju/SE, com foco em IA aplicada a finanças.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

__version__ = "1.0.0"

# ---------------------------------------------------------------------------
# Modelo
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Boleto:
    """Um boleto/fatura: quem recebe, quando vence e quanto custa."""

    beneficiario: str
    vencimento: date
    valor: Decimal
    descricao: str = ""

    def dias_para_vencer(self, referencia: date) -> int:
        """Dias entre a referência e o vencimento (negativo = já venceu)."""
        return (self.vencimento - referencia).days


@dataclass
class Alertas:
    """Boletos agrupados por urgência em relação a uma data de referência."""

    vencidos: list[Boleto] = field(default_factory=list)
    vencem_hoje: list[Boleto] = field(default_factory=list)
    proximos: list[Boleto] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.vencidos) + len(self.vencem_hoje) + len(self.proximos)


class ErroDeLeitura(Exception):
    """Erro amigável de leitura/parsing (arquivo ausente, CSV sem colunas...)."""


# ---------------------------------------------------------------------------
# Parsing de valores e datas (formato brasileiro e ISO)
# ---------------------------------------------------------------------------

_RE_VALOR = re.compile(r"^-?\s*(?:R\$\s*)?[\d.,]+$")


def parse_valor(texto: str) -> Decimal:
    """Converte um valor em texto para ``Decimal``.

    Aceita formato brasileiro (``R$ 1.234,56``, ``1.234,56``, ``89,90``)
    e formato ISO/internacional (``1234.56``). Levanta ``ValueError``
    para texto inválido, vazio, zero ou negativo.
    """
    if texto is None:
        raise ValueError("valor vazio")
    bruto = str(texto).strip()
    if not bruto or not _RE_VALOR.match(bruto):
        raise ValueError(f"valor inválido: {texto!r}")

    limpo = bruto.replace("R$", "").replace(" ", "")
    if limpo.startswith("-"):
        raise ValueError(f"valor negativo não é aceito: {texto!r}")

    if "," in limpo:
        # Brasileiro: ponto é separador de milhar, vírgula é decimal.
        inteiro, _, centavos = limpo.rpartition(",")
        inteiro = inteiro.replace(".", "")
        if not inteiro.isdigit() or not centavos.isdigit() or len(centavos) > 2:
            raise ValueError(f"valor inválido: {texto!r}")
        normalizado = f"{inteiro}.{centavos.ljust(2, '0')}"
    elif limpo.count(".") == 1 and len(limpo.rpartition(".")[2]) == 2:
        # ISO/internacional: 1234.56
        normalizado = limpo
    elif limpo.replace(".", "").isdigit():
        # Inteiro, com ou sem separador de milhar: 1500 ou 1.500
        normalizado = limpo.replace(".", "")
    else:
        raise ValueError(f"valor inválido: {texto!r}")

    try:
        valor = Decimal(normalizado)
    except InvalidOperation:
        raise ValueError(f"valor inválido: {texto!r}") from None
    if valor <= 0:
        raise ValueError(f"valor deve ser maior que zero: {texto!r}")
    return valor.quantize(Decimal("0.01"))


_FORMATOS_DATA = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y")


def parse_data(texto: str) -> date:
    """Converte uma data em texto para ``date``.

    Aceita ``25/12/2026``, ``25-12-2026``, ``2026-12-25`` (ISO) e
    ``25/12/26``. Levanta ``ValueError`` para qualquer outra coisa,
    inclusive datas impossíveis como ``31/02/2026``.
    """
    from datetime import datetime

    bruto = str(texto or "").strip()
    for formato in _FORMATOS_DATA:
        try:
            return datetime.strptime(bruto, formato).date()
        except ValueError:
            continue
    raise ValueError(f"data inválida: {texto!r} (use DD/MM/AAAA ou AAAA-MM-DD)")


def formatar_valor(valor: Decimal) -> str:
    """Formata ``Decimal('1234.56')`` como ``R$ 1.234,56``."""
    inteiro, _, centavos = f"{valor:.2f}".partition(".")
    sinal = ""
    if inteiro.startswith("-"):
        sinal, inteiro = "-", inteiro[1:]
    grupos = []
    while len(inteiro) > 3:
        grupos.append(inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.append(inteiro)
    return f"{sinal}R$ {'.'.join(reversed(grupos))},{centavos}"


def formatar_data(data: date) -> str:
    """Formata uma data como ``25/12/2026``."""
    return data.strftime("%d/%m/%Y")


# ---------------------------------------------------------------------------
# Leitura do CSV
# ---------------------------------------------------------------------------

# Nomes de coluna aceitos (sem acento, minúsculos) para cada campo.
_ALIASES = {
    "beneficiario": {"beneficiario", "favorecido", "credor", "empresa", "nome"},
    "vencimento": {"vencimento", "data_vencimento", "data_de_vencimento",
                   "data", "vence_em"},
    "valor": {"valor", "valor_documento", "preco", "quantia"},
    "descricao": {"descricao", "codigo", "codigo_barras", "linha_digitavel", "obs"},
}
_OBRIGATORIOS = ("beneficiario", "vencimento", "valor")


def _normalizar_cabecalho(nome: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", nome or "")
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return sem_acento.strip().lower().replace(" ", "_")


def ler_csv(caminho: str | Path) -> tuple[list[Boleto], list[str]]:
    """Lê o CSV de boletos e devolve ``(boletos, erros)``.

    O separador pode ser ``;`` (padrão das planilhas em pt-BR) ou ``,``;
    ele é detectado pelo cabeçalho. Linhas com data/valor inválidos ou
    beneficiário vazio não derrubam a leitura: são puladas e descritas
    na lista de erros, com o número da linha.

    Levanta ``ErroDeLeitura`` se o arquivo não existir ou se faltar
    alguma coluna obrigatória.
    """
    caminho = Path(caminho)
    if not caminho.is_file():
        raise ErroDeLeitura(f"arquivo não encontrado: {caminho}")

    texto = caminho.read_text(encoding="utf-8-sig")
    linhas = [linha for linha in texto.splitlines() if linha.strip()]
    if not linhas:
        raise ErroDeLeitura(f"arquivo vazio: {caminho}")

    separador = ";" if ";" in linhas[0] else ","
    leitor = csv.DictReader(linhas, delimiter=separador)
    if not leitor.fieldnames:
        raise ErroDeLeitura(f"CSV sem cabeçalho: {caminho}")

    mapa: dict[str, str] = {}
    for coluna in leitor.fieldnames:
        normalizada = _normalizar_cabecalho(coluna)
        for campo, aliases in _ALIASES.items():
            if normalizada in aliases and campo not in mapa:
                mapa[campo] = coluna
    faltando = [campo for campo in _OBRIGATORIOS if campo not in mapa]
    if faltando:
        raise ErroDeLeitura(
            "colunas obrigatórias ausentes no CSV: "
            + ", ".join(faltando)
            + " (esperado cabeçalho como: beneficiario;vencimento;valor;descricao)"
        )

    boletos: list[Boleto] = []
    erros: list[str] = []
    for numero, linha in enumerate(leitor, start=2):  # linha 1 = cabeçalho
        beneficiario = (linha.get(mapa["beneficiario"]) or "").strip()
        try:
            if not beneficiario:
                raise ValueError("beneficiário vazio")
            vencimento = parse_data(linha.get(mapa["vencimento"]) or "")
            valor = parse_valor(linha.get(mapa["valor"]) or "")
        except ValueError as exc:
            erros.append(f"linha {numero}: {exc}")
            continue
        descricao = ""
        if "descricao" in mapa:
            descricao = (linha.get(mapa["descricao"]) or "").strip()
        boletos.append(Boleto(beneficiario, vencimento, valor, descricao))
    return boletos, erros


# ---------------------------------------------------------------------------
# Extração de texto de boleto colado/exportado
# ---------------------------------------------------------------------------

_RE_DATA_TEXTO = re.compile(r"\b(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b")
_RE_VALOR_TEXTO = re.compile(r"R\$\s*([\d.]+,\d{2})")
_RE_LINHA_DIGITAVEL = re.compile(
    r"\b(\d{5}\.\d{5}\s+\d{5}\.\d{6}\s+\d{5}\.\d{6}\s+\d\s+\d{14})\b"
)

# Fator de vencimento da linha digitável: no ciclo atual (desde
# 22/02/2025) o fator 1000 corresponde a 22/02/2025 e cresce 1 por dia.
_BASE_FATOR = date(2025, 2, 22)


def _decodificar_linha_digitavel(digitos: str) -> tuple[date | None, Decimal | None]:
    """Extrai (vencimento, valor) dos 47 dígitos da linha digitável.

    O último campo traz o fator de vencimento (4 dígitos) seguido do
    valor (10 dígitos, com 2 casas decimais). Fator ``0000`` significa
    boleto sem vencimento definido.
    """
    if len(digitos) != 47 or not digitos.isdigit():
        return None, None
    fator = int(digitos[33:37])
    centavos = int(digitos[37:47])
    vencimento = None
    if fator >= 1000:
        vencimento = _BASE_FATOR + timedelta(days=fator - 1000)
    valor = (Decimal(centavos) / 100).quantize(Decimal("0.01")) if centavos else None
    return vencimento, valor


def _buscar_rotulo(texto: str, rotulos: tuple[str, ...]) -> str | None:
    """Devolve o restante da linha após um rótulo como ``Beneficiário:``."""
    for rotulo in rotulos:
        padrao = re.compile(
            rf"{rotulo}\s*[:\-]?\s*(.+)", re.IGNORECASE
        )
        achado = padrao.search(texto)
        if achado:
            valor = achado.group(1).strip(" \t|")
            if valor:
                return valor
    return None


def extrair_de_texto(texto: str) -> Boleto:
    """Extrai um boleto de um texto colado/exportado.

    Procura, nesta ordem de confiança: a linha digitável (vencimento e
    valor codificados nela), os rótulos ``Vencimento``/``Valor do
    documento``/``Beneficiário`` (ou ``Cedente``/``Favorecido``) e, como
    último recurso, a primeira data e o primeiro valor em ``R$`` do texto.

    Levanta ``ValueError`` se não encontrar vencimento ou valor — sem
    inventar dados. Beneficiário ausente vira ``"(não identificado)"``.
    """
    if not texto or not texto.strip():
        raise ValueError("texto vazio: nada para extrair")

    vencimento: date | None = None
    valor: Decimal | None = None
    descricao = ""

    linha = _RE_LINHA_DIGITAVEL.search(texto)
    if linha:
        descricao = linha.group(1)
        digitos = re.sub(r"\D", "", descricao)
        vencimento, valor = _decodificar_linha_digitavel(digitos)

    if vencimento is None:
        bruto = _buscar_rotulo(texto, (r"vencimento", r"data\s+de\s+vencimento"))
        achado = _RE_DATA_TEXTO.search(bruto or "")
        if achado:
            vencimento = parse_data(achado.group(1))
    if vencimento is None:
        achado = _RE_DATA_TEXTO.search(texto)
        if achado:
            vencimento = parse_data(achado.group(1))

    if valor is None:
        bruto = _buscar_rotulo(
            texto, (r"valor\s+do\s+documento", r"valor\s+a\s+pagar", r"valor")
        )
        achado = _RE_VALOR_TEXTO.search(bruto or "") or re.search(
            r"([\d.]+,\d{2})", bruto or ""
        )
        if achado:
            valor = parse_valor(achado.group(1))
    if valor is None:
        achado = _RE_VALOR_TEXTO.search(texto)
        if achado:
            valor = parse_valor(achado.group(1))

    beneficiario = _buscar_rotulo(
        texto, (r"benefici[aá]rio", r"cedente", r"favorecido")
    )
    if beneficiario:
        # Corta CNPJ/CPF e separadores que costumam vir depois do nome.
        beneficiario = re.split(r"\s{2,}|\||\bCNPJ\b|\bCPF\b", beneficiario)[0]
        beneficiario = beneficiario.strip(" .,-")
    if not beneficiario:
        beneficiario = "(não identificado)"

    if vencimento is None:
        raise ValueError("não encontrei a data de vencimento no texto")
    if valor is None:
        raise ValueError("não encontrei o valor (R$ ...) no texto")
    return Boleto(beneficiario, vencimento, valor, descricao)


# ---------------------------------------------------------------------------
# Agenda, alertas e totais
# ---------------------------------------------------------------------------


def ordenar(boletos: list[Boleto]) -> list[Boleto]:
    """Agenda ordenada por vencimento (desempate: beneficiário)."""
    return sorted(boletos, key=lambda b: (b.vencimento, b.beneficiario.lower()))


def alertas(boletos: list[Boleto], referencia: date, dias: int = 7) -> Alertas:
    """Agrupa os boletos em vencidos, vencem hoje e próximos ``dias`` dias.

    ``referencia`` é injetável para facilitar testes e simulações
    (na CLI, ``--hoje AAAA-MM-DD``).
    """
    if dias < 0:
        raise ValueError("o número de dias não pode ser negativo")
    resultado = Alertas()
    for boleto in ordenar(boletos):
        restantes = boleto.dias_para_vencer(referencia)
        if restantes < 0:
            resultado.vencidos.append(boleto)
        elif restantes == 0:
            resultado.vencem_hoje.append(boleto)
        elif restantes <= dias:
            resultado.proximos.append(boleto)
    return resultado


def total_por_mes(boletos: list[Boleto]) -> list[tuple[str, int, Decimal]]:
    """Totais agrupados por mês de vencimento: ``(AAAA-MM, qtd, total)``."""
    agrupado: dict[str, list] = {}
    for boleto in boletos:
        chave = boleto.vencimento.strftime("%Y-%m")
        qtd, total = agrupado.get(chave, (0, Decimal("0.00")))
        agrupado[chave] = (qtd + 1, total + boleto.valor)
    return [(mes, qtd, total) for mes, (qtd, total) in sorted(agrupado.items())]


def total_geral(boletos: list[Boleto]) -> Decimal:
    return sum((b.valor for b in boletos), Decimal("0.00"))


# ---------------------------------------------------------------------------
# Apresentação
# ---------------------------------------------------------------------------


def _linha_boleto(boleto: Boleto, referencia: date | None = None) -> str:
    texto = (
        f"{formatar_data(boleto.vencimento)}  "
        f"{boleto.beneficiario:<28}  {formatar_valor(boleto.valor):>12}"
    )
    if boleto.descricao:
        texto += f"  {boleto.descricao}"
    if referencia is not None:
        restantes = boleto.dias_para_vencer(referencia)
        if restantes < 0:
            texto += f"  (vencido há {-restantes} dia(s))"
        elif restantes == 0:
            texto += "  (vence hoje)"
        else:
            texto += f"  (em {restantes} dia(s))"
    return texto


def _imprimir_avisos(erros: list[str]) -> None:
    for erro in erros:
        print(f"aviso: {erro} — linha ignorada", file=sys.stderr)


def _carregar(caminho: str) -> list[Boleto]:
    boletos, erros = ler_csv(caminho)
    _imprimir_avisos(erros)
    if not boletos:
        raise ErroDeLeitura(f"nenhum boleto válido em {caminho}")
    return boletos


def cmd_listar(args: argparse.Namespace) -> int:
    boletos = ordenar(_carregar(args.arquivo))
    print(f"Agenda de pagamentos ({len(boletos)} boleto(s)):")
    for boleto in boletos:
        print("  " + _linha_boleto(boleto, args.hoje))
    print(f"Total: {formatar_valor(total_geral(boletos))}")
    return 0


def cmd_alertas(args: argparse.Namespace) -> int:
    boletos = _carregar(args.arquivo)
    grupos = alertas(boletos, args.hoje, dias=args.dias)
    print(f"Alertas em {formatar_data(args.hoje)} (janela de {args.dias} dia(s)):")
    secoes = (
        ("VENCIDOS", grupos.vencidos),
        ("VENCEM HOJE", grupos.vencem_hoje),
        (f"PRÓXIMOS {args.dias} DIA(S)", grupos.proximos),
    )
    for titulo, itens in secoes:
        print(f"\n{titulo} ({len(itens)}):")
        if not itens:
            print("  nenhum")
        for boleto in itens:
            print("  " + _linha_boleto(boleto, args.hoje))
        if itens:
            print(f"  subtotal: {formatar_valor(total_geral(itens))}")
    return 0


def cmd_resumo(args: argparse.Namespace) -> int:
    boletos = _carregar(args.arquivo)
    print("Total por mês de vencimento:")
    for mes, qtd, total in total_por_mes(boletos):
        print(f"  {mes}  {qtd} boleto(s)  {formatar_valor(total):>12}")
    print(f"Total geral: {formatar_valor(total_geral(boletos))} "
          f"({len(boletos)} boleto(s))")
    return 0


def cmd_extrair(args: argparse.Namespace) -> int:
    if args.arquivo == "-":
        texto = sys.stdin.read()
    else:
        caminho = Path(args.arquivo)
        if not caminho.is_file():
            raise ErroDeLeitura(f"arquivo não encontrado: {caminho}")
        texto = caminho.read_text(encoding="utf-8-sig")
    boleto = extrair_de_texto(texto)
    print("Boleto extraído do texto:")
    print(f"  beneficiário: {boleto.beneficiario}")
    print(f"  vencimento:   {formatar_data(boleto.vencimento)}")
    print(f"  valor:        {formatar_valor(boleto.valor)}")
    if boleto.descricao:
        print(f"  linha digitável: {boleto.descricao}")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_hoje(texto: str) -> date:
    try:
        return parse_data(texto)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="organizador_boletos.py",
        description="Organiza boletos/faturas de um CSV: agenda ordenada, "
                    "alertas de vencimento e totais por mês.",
    )
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="comando", required=True)

    def comum(p: argparse.ArgumentParser) -> None:
        p.add_argument("arquivo", nargs="?", default="dados_exemplo.csv",
                       help="CSV de boletos (padrão: dados_exemplo.csv)")

    p_listar = sub.add_parser("listar", help="agenda ordenada por vencimento")
    comum(p_listar)
    p_listar.add_argument("--hoje", type=_parse_hoje, default=date.today(),
                          metavar="AAAA-MM-DD",
                          help="data de referência (padrão: hoje)")
    p_listar.set_defaults(func=cmd_listar)

    p_alertas = sub.add_parser(
        "alertas", help="vencidos, vencem hoje e próximos N dias")
    comum(p_alertas)
    p_alertas.add_argument("--dias", type=int, default=7,
                           help="janela de dias à frente (padrão: 7)")
    p_alertas.add_argument("--hoje", type=_parse_hoje, default=date.today(),
                           metavar="AAAA-MM-DD",
                           help="data de referência (padrão: hoje)")
    p_alertas.set_defaults(func=cmd_alertas)

    p_resumo = sub.add_parser("resumo", help="totais por mês de vencimento")
    comum(p_resumo)
    p_resumo.set_defaults(func=cmd_resumo)

    p_extrair = sub.add_parser(
        "extrair",
        help="extrai beneficiário/vencimento/valor de um texto de boleto "
             "(arquivo .txt ou '-' para ler da entrada padrão)")
    p_extrair.add_argument("arquivo", nargs="?", default="-",
                           help="arquivo de texto, ou '-' para stdin (padrão)")
    p_extrair.set_defaults(func=cmd_extrair)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    try:
        return args.func(args)
    except ErroDeLeitura as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
