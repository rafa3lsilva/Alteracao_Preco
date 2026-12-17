from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.cloud_storage import EstadoDiaCloud
from src.models import PALAVRAS_CHAVE_PADRAO, ItemPreco, LoteRegistrado

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def _estado_mock_com_lotes() -> EstadoDiaCloud:
    lote1 = LoteRegistrado(
        lote_id="17122026-L01-120000",
        numero_lote=1,
        data_ref="17/12/2026",
        horario="12:00:00",
        empresa="SUPERMERCADO JEAN LTDA",
        fingerprint="abc123",
        itens=[
            ItemPreco(
                secao="3 - PERFUMARIA",
                cod="31555",
                descricao="CR DENTAL ORAL B 70G",
                emb="UN",
                preco_venda=Decimal("5.75"),
                preco_oferta=Decimal("4.99"),
            )
        ],
    )
    return EstadoDiaCloud(
        conectado=True,
        erro=None,
        lotes_ativos=[lote1],
        chaves_impressas_normalizadas={lote1.itens[0].chave_item},
    )


def test_app_renderiza_inicial_sem_erros():
    with (
        patch("src.cloud_storage.carregar_estado_dia", return_value=EstadoDiaCloud(conectado=True)),
        patch("src.cloud_storage.carregar_palavras_ignoradas", return_value=list(PALAVRAS_CHAVE_PADRAO)),
    ):
        at = AppTest.from_file(APP_PATH, default_timeout=10).run()
        assert not at.exception
        assert len(at.title) >= 1
        assert "alteração de preços" in at.title[0].value.lower()


def test_app_exibe_lotes_sidebar_e_abre_modais_confirmacao():
    estado = _estado_mock_com_lotes()
    with (
        patch("src.cloud_storage.carregar_estado_dia", return_value=estado),
        patch("src.cloud_storage.carregar_palavras_ignoradas", return_value=list(PALAVRAS_CHAVE_PADRAO)),
    ):
        at = AppTest.from_file(APP_PATH, default_timeout=10).run()
        assert not at.exception

        # Abre diálogo "Desfazer último lote"
        btn_desfazer = [b for b in at.sidebar.button if "Desfazer último lote" in b.label][0]
        btn_desfazer.click().run()
        assert not at.exception

        # Re-executa limpo e abre diálogo "Resetar memória do dia"
        at2 = AppTest.from_file(APP_PATH, default_timeout=10).run()
        btn_reset = [b for b in at2.sidebar.button if "Resetar memória do dia" in b.label][0]
        btn_reset.click().run()
        assert not at2.exception

        # Re-executa limpo e abre diálogo "Seções ignoradas"
        at3 = AppTest.from_file(APP_PATH, default_timeout=10).run()
        btn_regras = [b for b in at3.sidebar.button if "Seções ignoradas" in b.label][0]
        btn_regras.click().run()
        assert not at3.exception
