from __future__ import annotations

from decimal import Decimal

from src.models import ItemPreco
from src.pdf_generator import gerar_pdf_bytes


def test_gerar_pdf_bytes_normal_oferta_e_caracteres_especiais():
    secoes = {
        "18 - FRIOS & LATICINIOS": [
            ItemPreco(
                secao="18 - FRIOS & LATICINIOS",
                cod="786",
                descricao="QUEIJO <PRATO> & PRESUNTO 200G",
                emb="PCT",
                preco_venda=Decimal("12.90"),
                preco_oferta=Decimal("9.99"),
            ),
            ItemPreco(
                secao="18 - FRIOS & LATICINIOS",
                cod="3686",
                descricao="LINGUICA CALABRESA KG",
                emb="KG",
                preco_venda=Decimal("26.20"),
            ),
        ],
        "24 - LIMPEZA": [
            ItemPreco(
                secao="24 - LIMPEZA",
                cod="80",
                descricao="VEJA MULTIUSO 500ML",
                emb="UN",
                preco_venda=Decimal("6.15"),
            )
        ],
    }

    pdf_continuo = gerar_pdf_bytes(
        empresa="SUPERMERCADO JEAN LTDA",
        data_ref="17/12/2026",
        secoes_itens=secoes,
        titulo_lote="1º LOTE DO DIA",
        forcar_quebra_secao=False,
    )
    assert pdf_continuo.startswith(b"%PDF-")
    assert len(pdf_continuo) > 1500

    pdf_quebrado = gerar_pdf_bytes(
        empresa="SUPERMERCADO JEAN LTDA",
        data_ref="17/12/2026",
        secoes_itens=secoes,
        titulo_lote="1º LOTE DO DIA",
        forcar_quebra_secao=True,
    )
    assert pdf_quebrado.startswith(b"%PDF-")
    assert len(pdf_quebrado) > 1500


def test_gerar_pdf_bytes_vazio_retorna_bytes_vazios():
    assert (
        gerar_pdf_bytes(
            empresa="SUPERMERCADO JEAN LTDA",
            data_ref="17/12/2026",
            secoes_itens={},
            titulo_lote="1º LOTE DO DIA",
        )
        == b""
    )
