from __future__ import annotations

import io
import os
from decimal import Decimal

import openpyxl
import pytest

from src.models import PALAVRAS_CHAVE_PADRAO, parse_moeda_br
from src.parsers import extrair_dados_csv, extrair_dados_xlsx, secao_deve_ser_ignorada


def test_parse_moeda_br_formatos_variados():
    assert parse_moeda_br(5.75) == Decimal("5.75")
    assert parse_moeda_br(10) == Decimal("10.00")
    assert parse_moeda_br(Decimal("12.3")) == Decimal("12.30")
    assert parse_moeda_br("R$ 5,75") == Decimal("5.75")
    assert parse_moeda_br("1.234,56") == Decimal("1234.56")
    assert parse_moeda_br("5.75") == Decimal("5.75")
    assert parse_moeda_br("0,00") == Decimal("0.00")
    assert parse_moeda_br("") == Decimal("0.00")
    assert parse_moeda_br(None) == Decimal("0.00")


def test_secao_ignorada_normaliza_acentos():
    assert secao_deve_ser_ignorada("10 - AÇOUGUE BOVINO", ["ACOUGUE"])
    assert secao_deve_ser_ignorada("13 - HORTIFRUTI/GRANJEIRO", PALAVRAS_CHAVE_PADRAO)
    assert secao_deve_ser_ignorada("19 - FRIGORÍFICO", ["FRIGORIFICO"])
    assert not secao_deve_ser_ignorada("18 - SEMENTES & GRÃOS", PALAVRAS_CHAVE_PADRAO)


def test_extrair_dados_csv_ofertas_e_descartes():
    csv_conteudo = (
        "Quebra;Código do Produto;Descrição do Produto;Embalagem;Código da Situação Fiscal;"
        "Venda Anterior;Oferta Anterior;Funcionário Anterior;Venda Atual;Oferta Atual;Funcionário Atual\n"
        "Seção: 3 - PERFUMARIA;0031555;CR DENTAL ORAL B 70G;UN;14;;;;2,79;0,00;8\n"
        "Seção: 3 - PERFUMARIA;0000786;ARROZ TIO URBANO 1KG;PCT;14;;;;10,00;7,99;8\n"
        "Seção: 13 - HORTIFRUTI/GRANJEIRO;18971;AMORA BDJ;UN;4;;;;6,55;0,00;8\n"
        "Seção: 18 - FRIOS & LATICINIOS;3686;LINGUICA CALABRESA & BACON;KG;14;;;;0,00;0,00;86\n"
    ).encode("utf-8")

    res = extrair_dados_csv(csv_conteudo, palavras_ignoradas=PALAVRAS_CHAVE_PADRAO)

    assert res.origem_formato == "CSV"
    assert len(res.itens_validos) == 2
    assert len(res.descartados_secao) == 1
    assert res.descartados_secao[0].cod == "18971"
    assert res.descartados_secao[0].motivo == "SECAO_IGNORADA"
    assert len(res.descartados_preco_zero) == 1
    assert res.descartados_preco_zero[0].cod == "3686"
    assert res.descartados_preco_zero[0].motivo == "PRECO_ZERADO"

    normal = res.itens_validos[0]
    assert normal.cod == "31555"
    assert normal.em_oferta is False
    assert normal.preco_vigente == Decimal("2.79")
    assert normal.chave_item == "31555#NORMAL#2.79"

    oferta = res.itens_validos[1]
    assert oferta.cod == "786"
    assert oferta.emb == "PCT"
    assert oferta.em_oferta is True
    assert oferta.preco_venda == Decimal("10.00")
    assert oferta.preco_oferta == Decimal("7.99")
    assert oferta.preco_vigente == Decimal("7.99")
    assert oferta.chave_item == "786#OFERTA#7.99"


def _criar_xlsx_analitico_memoria() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Analitico"

    ws.cell(1, 1, "LISTAGEM DE PREÇOS - ANALITICO")
    ws.cell(2, 1, "SUPERMERCADO JEAN LTDA")
    ws.cell(3, 1, "Filtros:")
    ws.cell(3, 3, "Loja: [1]; Período: [04/09/2026 à 04/09/2026]; Tipo: [Preços Alterados];")

    ws.cell(5, 7, "Varejo - Anterior")
    ws.cell(5, 15, "Varejo - Atual")
    ws.cell(5, 21, "Variação")

    headers = {
        1: "Produto",
        4: "Emb.",
        5: "SF",
        7: "Venda",
        8: "Oferta",
        9: "Alteração",
        13: "Func.",
        15: "Venda",
        16: "Oferta",
        18: "Alteração",
        20: "Func.",
    }
    for col, txt in headers.items():
        ws.cell(6, col, txt)

    # Seção começando com "Se" para garantir que não corta o nome
    ws.cell(7, 1, "Seção:")
    ws.cell(7, 2, "18 - SEMENTES & GRÃOS")

    # Item 1: entrou em oferta (5,75 -> 5,19), Emb = PCT, Hora anterior = 16:08, Hora atual = 00:07
    ws.cell(8, 1, "00000000000786  -  ARROZ TIO URBANO ")
    ws.cell(8, 4, "PCT")
    ws.cell(8, 7, "R$ 5,75")
    ws.cell(8, 8, "R$ 0,00")
    ws.cell(8, 9, "02/09/26")
    ws.cell(8, 10, "16:08")
    ws.cell(8, 15, "R$ 5,75")
    ws.cell(8, 16, "R$ 5,19")
    ws.cell(8, 18, "04/09/26")
    ws.cell(8, 19, "00:07")

    # Item 2: saiu de oferta (Oferta ant = 6,49 -> Oferta atual = 0,00; Venda = 7,19)
    ws.cell(9, 1, "00000000021738  -  FEIJAO PRETO ")
    ws.cell(9, 4, "UN")
    ws.cell(9, 7, "R$ 7,19")
    ws.cell(9, 8, "R$ 6,49")
    ws.cell(9, 9, "03/09/26")
    ws.cell(9, 10, "14:04")
    ws.cell(9, 15, "R$ 7,19")
    ws.cell(9, 16, "R$ 0,00")
    ws.cell(9, 18, "04/09/26")
    ws.cell(9, 19, "00:08")

    # Seção ignorada (Açougue)
    ws.cell(10, 1, "Seção:")
    ws.cell(10, 2, "9 - AÇOUGUE")
    ws.cell(11, 1, "00000000009999 - PICANHA KG")
    ws.cell(11, 4, "KG")
    ws.cell(11, 15, "R$ 69,90")
    ws.cell(11, 16, "R$ 0,00")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_extrair_dados_xlsx_layout_analitico_corrigido():
    res = extrair_dados_xlsx(_criar_xlsx_analitico_memoria(), palavras_ignoradas=PALAVRAS_CHAVE_PADRAO)

    assert res.empresa == "SUPERMERCADO JEAN LTDA"
    assert res.data_referencia == "04/09/2026"
    assert res.alertas == []
    assert len(res.itens_validos) == 2
    assert len(res.descartados_secao) == 1
    assert res.descartados_secao[0].cod == "9999"

    arroz = res.itens_validos[0]
    assert arroz.secao == "18 - SEMENTES & GRÃOS"
    assert arroz.cod == "786"
    assert arroz.emb == "PCT"
    assert arroz.hora == "00:07"
    assert arroz.em_oferta is True
    assert arroz.preco_venda == Decimal("5.75")
    assert arroz.preco_oferta == Decimal("5.19")
    assert arroz.preco_vigente == Decimal("5.19")

    feijao = res.itens_validos[1]
    assert feijao.cod == "21738"
    assert feijao.em_oferta is False
    assert feijao.preco_vigente == Decimal("7.19")
    assert feijao.hora == "00:08"


@pytest.mark.skipif(
    not os.path.exists("relatorioDePreco.xls.xlsx"),
    reason="Arquivo de amostra real relatorioDePreco.xls.xlsx não presente",
)
def test_arquivo_real_xlsx_detecta_oferta_arroz_e_embalagens():
    with open("relatorioDePreco.xls.xlsx", "rb") as f:
        res = extrair_dados_xlsx(f.read(), palavras_ignoradas=PALAVRAS_CHAVE_PADRAO)

    arroz = next(it for it in res.itens_validos if it.cod == "786")
    assert arroz.em_oferta is True
    assert arroz.preco_venda == Decimal("5.75")
    assert arroz.preco_vigente == Decimal("5.19")
    assert arroz.hora == "00:07"

    feijao = next(it for it in res.itens_validos if it.cod == "21738")
    assert feijao.em_oferta is False
    assert feijao.preco_vigente == Decimal("7.19")


@pytest.mark.skipif(
    not os.path.exists("ALTERACAO_PRECO.csv"),
    reason="Arquivo de amostra real ALTERACAO_PRECO.csv não presente",
)
def test_arquivo_real_csv_descarta_hortifruti_com_transparencia():
    with open("ALTERACAO_PRECO.csv", "rb") as f:
        res = extrair_dados_csv(f.read(), palavras_ignoradas=PALAVRAS_CHAVE_PADRAO)

    assert len(res.itens_validos) > 50
    assert len(res.descartados_secao) >= 2
    assert all("HORTIFRUTI" not in it.secao.upper() for it in res.itens_validos)
