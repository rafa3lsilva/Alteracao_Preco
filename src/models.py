from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal

PALAVRAS_CHAVE_PADRAO: list[str] = [
    "HORTIFRUTI",
    "HORTIFRUT",
    "HORTFRUT",
    "FLV",
    "HORTI FRUTI",
    "HORTI-FRUTI",
    "HORTIFRUTICOLA",
    "AÇOUGUE",
    "FRIGORIFICO",
    "FRIGORIFICOS",
    "ACOUGUE",
    "CARNES",
    "CARNE",
    "BOVINO",
    "AVES",
    "SUINO",
    "PEIXARIA",
]

ZERO = Decimal("0.00")


def parse_moeda_br(valor: object) -> Decimal:
    """Converte valores monetários BR (str, float, int ou Decimal) para Decimal(0.00)."""
    if valor is None:
        return ZERO

    if isinstance(valor, Decimal):
        return valor.quantize(ZERO, rounding=ROUND_HALF_UP)

    if isinstance(valor, (int, float)):
        try:
            return Decimal(str(valor)).quantize(ZERO, rounding=ROUND_HALF_UP)
        except InvalidOperation:
            return ZERO

    s = str(valor).strip()
    if not s:
        return ZERO

    s = s.replace("R$", "").replace("\u00a0", "").replace(" ", "").strip()
    if not s:
        return ZERO

    # Formato brasileiro com vírgula decimal (ex: "1.234,56" ou "5,75")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")

    try:
        return Decimal(s).quantize(ZERO, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return ZERO


def formatar_moeda_br(valor: Decimal) -> str:
    """Formata Decimal como 'R$ 1.234,56'."""
    quant = valor.quantize(ZERO, rounding=ROUND_HALF_UP)
    return f"R$ {quant:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def limpar_codigo(cod_raw: object) -> str:
    txt = str(cod_raw or "").strip()
    if txt.isdigit():
        return str(int(txt))
    return txt


@dataclass(frozen=True)
class ItemPreco:
    secao: str
    cod: str
    descricao: str
    emb: str
    preco_venda: Decimal
    preco_oferta: Decimal = ZERO
    hora: str = ""

    @property
    def em_oferta(self) -> bool:
        return self.preco_oferta > ZERO and (
            self.preco_venda <= ZERO or self.preco_oferta < self.preco_venda
        )

    @property
    def preco_vigente(self) -> Decimal:
        return self.preco_oferta if self.em_oferta else self.preco_venda

    @property
    def preco_zerado(self) -> bool:
        return self.preco_vigente <= ZERO

    @property
    def tipo_preco(self) -> Literal["OFERTA", "NORMAL"]:
        return "OFERTA" if self.em_oferta else "NORMAL"

    @property
    def chave_item(self) -> str:
        return f"{self.cod}#{self.tipo_preco}#{self.preco_vigente:.2f}"

    @property
    def preco_vigente_fmt(self) -> str:
        return formatar_moeda_br(self.preco_vigente)

    @property
    def preco_venda_fmt(self) -> str:
        return formatar_moeda_br(self.preco_venda)

    @property
    def preco_oferta_fmt(self) -> str:
        return formatar_moeda_br(self.preco_oferta)


@dataclass(frozen=True)
class ItemDescartado:
    secao: str
    cod: str
    descricao: str
    motivo: Literal["SECAO_IGNORADA", "PRECO_ZERADO"]


@dataclass
class ResultadoExtracao:
    empresa: str
    data_referencia: str
    origem_formato: Literal["CSV", "XLSX"]
    itens_validos: list[ItemPreco] = field(default_factory=list)
    descartados_secao: list[ItemDescartado] = field(default_factory=list)
    descartados_preco_zero: list[ItemDescartado] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)

    @property
    def secoes_ordenadas(self) -> list[str]:
        return list(dict.fromkeys(it.secao for it in self.itens_validos))


@dataclass
class LoteRegistrado:
    lote_id: str
    numero_lote: int
    data_ref: str
    horario: str
    empresa: str
    fingerprint: str
    itens: list[ItemPreco] = field(default_factory=list)
