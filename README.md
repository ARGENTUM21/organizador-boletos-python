# Organizador de boletos em Python

![Organizador de Boletos](docs/capa.svg)

![Python](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white) ![dependências](https://img.shields.io/badge/depend%C3%AAncias-nenhuma-brightgreen) [![testes](https://github.com/ARGENTUM21/organizador-boletos-python/actions/workflows/testes.yml/badge.svg)](https://github.com/ARGENTUM21/organizador-boletos-python/actions/workflows/testes.yml) ![licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green) ![testes](https://img.shields.io/badge/testes-27%20testes-brightgreen)

Agenda de pagamentos a partir de um CSV de boletos/faturas: lista ordenada
por vencimento, alertas do que está vencido, vence hoje ou vence nos
próximos N dias, e total por mês. Também extrai beneficiário, vencimento
e valor de um texto de boleto colado/exportado — inclusive decodificando a
linha digitável, quando ela está no texto.

Só biblioteca padrão do Python: nenhum `pip install` é necessário.

Projeto de estudo/portfólio de Gianlucas Santos ([@ARGENTUM21](https://github.com/ARGENTUM21)),
desenvolvedor Python/ADS de Aracaju/SE, com foco em IA aplicada a finanças.
É uma demonstração honesta de estudo — não é um produto financeiro e não
paga boleto nenhum.

## O que faz

- **Lê CSV de boletos** com beneficiário, vencimento, valor e
  código/descrição. Separador `;` (padrão das planilhas em pt-BR) ou `,`,
  detectado pelo cabeçalho; nomes de coluna flexíveis (`beneficiario`,
  `favorecido`, `credor`...), com ou sem acento.
- **Valores em formato brasileiro ou ISO**: `R$ 1.234,56`, `89,90` e
  `1234.56` viram `Decimal` (nada de float para dinheiro).
- **Datas flexíveis**: `25/12/2026`, `25-12-2026`, `2026-12-25`.
- **Agenda ordenada** por vencimento, com quantos dias faltam (ou há
  quantos dias venceu).
- **Alertas**: vencidos, vencem hoje e próximos N dias, com subtotal de
  cada grupo. A data de referência é injetável (`--hoje`), o que também
  facilita testar e simular.
- **Total por mês** de vencimento e total geral.
- **Extração de texto de boleto**: procura os rótulos `Beneficiário`/
  `Cedente`/`Favorecido`, `Vencimento` e `Valor do documento`; se houver
  linha digitável no formato padrão (47 dígitos), decodifica o fator de
  vencimento e o valor direto dela.
- **Erros tratados sem derrubar tudo**: linha com data/valor inválido ou
  beneficiário vazio vira aviso com o número da linha e é ignorada;
  arquivo ausente ou coluna obrigatória faltando gera mensagem clara e
  código de saída 1.

## Como rodar

Requer Python 3.10+. Sem instalar nada:

```bash
python organizador_boletos.py listar
python organizador_boletos.py alertas --dias 7
python organizador_boletos.py resumo
python organizador_boletos.py extrair exemplo_boleto.txt
```

Sem argumento de arquivo, os comandos `listar`, `alertas` e `resumo` leem
`dados_exemplo.csv`. Para usar os seus dados, passe o caminho:
`python organizador_boletos.py alertas meus_boletos.csv --dias 15`.
O comando `extrair` lê um arquivo de texto ou, sem argumento (ou com `-`),
o texto colado na entrada padrão.

### Formato do CSV

```csv
beneficiario;vencimento;valor;descricao
Energia Elétrica;15/12/2026;R$ 187,42;fatura de energia
Internet Fibra;19/12/2026;R$ 99,90;plano mensal de internet
Plano de Saúde;05/01/2027;389.90;mensalidade do plano
```

A coluna `descricao` é opcional (serve para código de barras, linha
digitável ou qualquer observação).

## Exemplo de uso

Saídas reais com o `dados_exemplo.csv` incluído, usando
`--hoje 2026-12-19` como data de referência:

```bash
$ python organizador_boletos.py listar --hoje 2026-12-19
Agenda de pagamentos (6 boleto(s)):
  15/12/2026  Energia Elétrica                 R$ 187,42  fatura de energia  (vencido há 4 dia(s))
  19/12/2026  Internet Fibra                    R$ 99,90  plano mensal de internet  (vence hoje)
  23/12/2026  Condomínio                       R$ 463,29  taxa condominial  (em 4 dia(s))
  28/12/2026  Cartão de Crédito              R$ 1.284,57  fatura do cartão  (em 9 dia(s))
  05/01/2027  Plano de Saúde                   R$ 389,90  mensalidade do plano  (em 17 dia(s))
  10/01/2027  Aluguel                        R$ 1.500,00  aluguel do apartamento  (em 22 dia(s))
Total: R$ 3.925,08
```

```bash
$ python organizador_boletos.py alertas --dias 7 --hoje 2026-12-19
Alertas em 19/12/2026 (janela de 7 dia(s)):

VENCIDOS (1):
  15/12/2026  Energia Elétrica                 R$ 187,42  fatura de energia  (vencido há 4 dia(s))
  subtotal: R$ 187,42

VENCEM HOJE (1):
  19/12/2026  Internet Fibra                    R$ 99,90  plano mensal de internet  (vence hoje)
  subtotal: R$ 99,90

PRÓXIMOS 7 DIA(S) (1):
  23/12/2026  Condomínio                       R$ 463,29  taxa condominial  (em 4 dia(s))
  subtotal: R$ 463,29
```

```bash
$ python organizador_boletos.py resumo
Total por mês de vencimento:
  2026-12  4 boleto(s)   R$ 2.035,18
  2027-01  2 boleto(s)   R$ 1.889,90
Total geral: R$ 3.925,08 (6 boleto(s))
```

```bash
$ python organizador_boletos.py extrair exemplo_boleto.txt
Boleto extraído do texto:
  beneficiário: Companhia de Energia Exemplo S.A
  vencimento:   10/01/2027
  valor:        R$ 187,42
  linha digitável: 23793.38128 60007.827136 95000.063305 9 16870000018742
```

## Estrutura

```text
organizador-boletos-python/
├── organizador_boletos.py       # módulo único: parsing, agenda, alertas, CLI
├── test_organizador_boletos.py  # 27 testes (unittest)
├── dados_exemplo.csv            # CSV de exemplo
├── exemplo_boleto.txt           # texto de boleto de exemplo p/ o comando extrair
├── pyproject.toml
├── LICENSE                      # MIT
└── README.md
```

## Limitações honestas

- **Não lê PDF diretamente.** Extrair texto de PDF de forma confiável sem
  dependências não é viável (fontes codificadas, streams comprimidos,
  layout em colunas). O caminho principal é o CSV; para um boleto avulso,
  copie o texto do PDF/e-mail e use o comando `extrair` (arquivo `.txt`
  ou texto colado na entrada padrão).
- **A extração de texto é heurística.** Ela procura rótulos comuns e a
  linha digitável no formato padrão de cobrança (47 dígitos). Textos com
  layout muito diferente podem falhar — nesse caso o programa avisa o que
  não encontrou em vez de inventar dados. Contas de concessionárias
  (água, luz, telefone) usam outro formato de código (48 dígitos) e não
  são decodificadas.
- **Fator de vencimento no ciclo atual.** A decodificação da linha
  digitável assume o ciclo vigente desde 22/02/2025 (fator 1000 =
  22/02/2025). Boletos antigos, de ciclos anteriores, teriam a data
  interpretada incorretamente.
- **Sem juros, multa, desconto ou status de pagamento.** O organizador
  mostra vencimento e valor de face; não calcula encargos por atraso nem
  marca o que já foi pago.
- **Sem validação de dígitos verificadores** da linha digitável: ela é
  decodificada, não conferida.

## Testes

27 testes com `unittest` cobrindo parsing de valores/datas (formatos
brasileiro e ISO, inválidos, zero/negativo), leitura de CSV (separadores,
aliases de coluna, linhas inválidas, arquivo ausente), extração de texto
(rótulos e linha digitável), ordenação, alertas com data de referência
injetável e totais por mês:

```bash
python -m unittest -v
```

## Licença

MIT — veja [LICENSE](LICENSE).
