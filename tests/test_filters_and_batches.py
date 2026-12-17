from __future__ import annotations

from decimal import Decimal

import gspread

from src.cloud_storage import (
    ABA_CONFIG,
    ABA_LOTES,
    _carregar_estado_dia_da_planilha,
    _carregar_palavras_da_planilha,
    _desfazer_ultimo_lote_na_planilha,
    _registrar_novo_lote_na_planilha,
    _resetar_lotes_dia_na_planilha,
    _salvar_palavras_na_planilha,
)
from src.filters import (
    calcular_fingerprint_itens,
    filtrar_itens_operacao,
    normalizar_chave_comparacao,
)
from src.models import ItemPreco


class FakeWorksheet:
    def __init__(self, title: str, rows: list[list[str]] | None = None):
        self.title = title
        self._rows: list[list[str]] = rows[:] if rows else []

    def row_values(self, index: int) -> list[str]:
        if 1 <= index <= len(self._rows):
            return list(self._rows[index - 1])
        return []

    def get_all_values(self) -> list[list[str]]:
        return [list(r) for r in self._rows]

    def append_row(self, row: list[str], value_input_option: str = "RAW") -> None:
        self._rows.append([str(c) for c in row])

    def append_rows(self, rows: list[list[str]], value_input_option: str = "RAW") -> None:
        for r in rows:
            self._rows.append([str(c) for c in r])

    def batch_update(self, updates: list[dict]) -> None:
        for upd in updates:
            rng = upd["range"]
            values = upd["values"]
            start_cell = rng.split(":")[0]
            col_letters = "".join(ch for ch in start_cell if ch.isalpha())
            row_num = int("".join(ch for ch in start_cell if ch.isdigit()))
            start_col = 0
            for ch in col_letters:
                start_col = start_col * 26 + (ord(ch.upper()) - ord("A") + 1)
            start_col -= 1

            for r_off, val_row in enumerate(values):
                target_r = row_num - 1 + r_off
                while len(self._rows) <= target_r:
                    self._rows.append([])
                for c_off, val in enumerate(val_row):
                    target_c = start_col + c_off
                    while len(self._rows[target_r]) <= target_c:
                        self._rows[target_r].append("")
                    self._rows[target_r][target_c] = str(val)


class FakeSpreadsheet:
    def __init__(self):
        self._sheets: dict[str, FakeWorksheet] = {
            "Sheet1": FakeWorksheet("Sheet1", [["data", "horario", "tipo", "chave_item"]])
        }

    @property
    def sheet1(self) -> FakeWorksheet:
        return next(iter(self._sheets.values()))

    def worksheet(self, title: str) -> FakeWorksheet:
        if title not in self._sheets:
            raise gspread.exceptions.WorksheetNotFound(title)
        return self._sheets[title]

    def add_worksheet(self, title: str, rows: int = 1000, cols: int = 16) -> FakeWorksheet:
        ws = FakeWorksheet(title)
        self._sheets[title] = ws
        return ws


def test_normalizacao_chaves_novas_e_legadas():
    assert normalizar_chave_comparacao("786#OFERTA#5.19") == "786#OFERTA#5.19"
    assert normalizar_chave_comparacao("000786#NORMAL#5.75") == "786#NORMAL#5.75"
    assert normalizar_chave_comparacao("786#R$ 5,75") == "786#NORMAL#5.75"
    assert normalizar_chave_comparacao("786#11:25#R$ 5,75") == "786#NORMAL#5.75"


def test_transicao_ofertas_e_impressao_parcial_entre_lotes():
    arroz_normal = ItemPreco("MERCEARIA", "786", "ARROZ", "UN", Decimal("5.75"))
    arroz_oferta = ItemPreco("MERCEARIA", "786", "ARROZ", "UN", Decimal("5.75"), Decimal("5.19"))
    sabao = ItemPreco("LIMPEZA", "100", "SABAO", "UN", Decimal("12.00"))

    # Lote 1 imprimiu apenas MERCEARIA (arroz_normal), deixando LIMPEZA pendente
    impressas_lote_1 = {arroz_normal.chave_item}

    # No Lote 2, arroz entrou em oferta e sabao ainda não foi impresso
    candidatos, visiveis = filtrar_itens_operacao(
        itens_validos=[arroz_oferta, sabao],
        chaves_ja_impressas=impressas_lote_1,
        modo="ineditos",
    )
    assert len(candidatos) == 2
    assert len(visiveis) == 2

    # Se no Lote 3 arroz sair de oferta voltando ao preço normal, deve sair novamente
    impressas_lote_2 = {arroz_oferta.chave_item, sabao.chave_item}
    candidatos_l3, _ = filtrar_itens_operacao(
        itens_validos=[arroz_normal, sabao],
        chaves_ja_impressas=impressas_lote_2,
        modo="ineditos",
    )
    assert [it.chave_item for it in candidatos_l3] == [arroz_normal.chave_item]


def test_fingerprint_independente_da_ordem():
    a = ItemPreco("SEC1", "1", "PROD A", "UN", Decimal("5.00"))
    b = ItemPreco("SEC2", "2", "PROD B", "UN", Decimal("9.50"), Decimal("7.99"))
    assert calcular_fingerprint_itens("17/12/2026", [a, b]) == calcular_fingerprint_itens(
        "17/12/2026", [b, a]
    )


def test_cloud_storage_lotes_antiduplicidade_desfazer_e_reset_seguro():
    sheet = FakeSpreadsheet()
    item1 = ItemPreco("PERFUMARIA", "31555", "CR DENTAL", "UN", Decimal("2.79"))
    item2 = ItemPreco("MERCEARIA", "786", "ARROZ", "PCT", Decimal("5.75"), Decimal("5.19"))
    item_outro_dia = ItemPreco("LIMPEZA", "80", "VEJA", "UN", Decimal("6.15"))

    # Registro de outro dia (não pode ser apagado quando resetar hoje)
    ok_ant, _, num_ant = _registrar_novo_lote_na_planilha(
        sheet, "16/12/2026", "SUPERMERCADO JEAN LTDA", [item_outro_dia]
    )
    assert ok_ant and num_ant == 1
    assert ABA_LOTES in sheet._sheets
    assert ABA_CONFIG in sheet._sheets

    # Lote 1 de hoje
    ok1, _, num1 = _registrar_novo_lote_na_planilha(
        sheet, "17/12/2026", "SUPERMERCADO JEAN LTDA", [item1]
    )
    assert ok1 and num1 == 1

    # Tentativa de duplicata exata bloqueada por fingerprint
    ok_dup, msg_dup, num_dup = _registrar_novo_lote_na_planilha(
        sheet, "17/12/2026", "SUPERMERCADO JEAN LTDA", [item1]
    )
    assert ok_dup is False
    assert num_dup == 1
    assert "já está salvo" in msg_dup

    # Lote 2 de hoje (com oferta)
    ok2, _, num2 = _registrar_novo_lote_na_planilha(
        sheet, "17/12/2026", "SUPERMERCADO JEAN LTDA", [item2]
    )
    assert ok2 and num2 == 2

    estado = _carregar_estado_dia_da_planilha(sheet, "17/12/2026")
    assert len(estado.lotes_ativos) == 2
    assert estado.lotes_ativos[1].itens[0].em_oferta is True
    assert estado.lotes_ativos[1].itens[0].preco_vigente == Decimal("5.19")

    # Desfazer apenas o último lote (Lote 2) mantendo Lote 1 ativo
    ok_undo, _ = _desfazer_ultimo_lote_na_planilha(sheet, "17/12/2026")
    assert ok_undo is True
    estado_pos_undo = _carregar_estado_dia_da_planilha(sheet, "17/12/2026")
    assert len(estado_pos_undo.lotes_ativos) == 1
    assert estado_pos_undo.lotes_ativos[0].numero_lote == 1

    # Resetar dia 17/12/2026 não pode afetar 16/12/2026
    ok_reset, _ = _resetar_lotes_dia_na_planilha(sheet, "17/12/2026")
    assert ok_reset is True
    assert len(_carregar_estado_dia_da_planilha(sheet, "17/12/2026").lotes_ativos) == 0
    assert len(_carregar_estado_dia_da_planilha(sheet, "16/12/2026").lotes_ativos) == 1

    # Persistência de palavras-chave ignoradas
    padrao = _carregar_palavras_da_planilha(sheet)
    assert "HORTIFRUTI" in padrao
    ok_cfg, _ = _salvar_palavras_na_planilha(sheet, ["hortifruti", "padaria", "PADARIA"])
    assert ok_cfg is True
    assert _carregar_palavras_da_planilha(sheet) == ["HORTIFRUTI", "PADARIA"]
