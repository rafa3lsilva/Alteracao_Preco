from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def obter_tz_brasil():
    """Retorna o fuso horário oficial de Brasília (America/Sao_Paulo, UTC-3)."""
    try:
        return ZoneInfo("America/Sao_Paulo")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=-3))


def agora_br() -> datetime:
    return datetime.now(obter_tz_brasil())


def hoje_br_date() -> date:
    return agora_br().date()


def hoje_br_str() -> str:
    return agora_br().strftime("%d/%m/%Y")


def hora_br_str() -> str:
    return agora_br().strftime("%H:%M:%S")


def data_hora_rodape_br() -> str:
    return agora_br().strftime("%d/%m/%Y às %H:%M")
