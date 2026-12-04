"""From bsport's JSON to domain values. Pure functions."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterable
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ...config import TZ
from ...domain.models import Listing, Offer, Pack
from ..http import Response

Row = dict[str, Any]


def local_start(stamp: str, zone: object) -> dt.datetime:
    """The class start on the studio's wall clock, whatever offset bsport wrote it in."""
    start = dt.datetime.fromisoformat(stamp)
    try:
        tz = ZoneInfo(str(zone))
    except (ZoneInfoNotFoundError, ValueError):
        # only truthiness of tz is read below, so None and "" behave the same
        tz = None  # pragma: no mutate
    if start.tzinfo is None:
        return start.replace(tzinfo=tz or TZ)
    return start.astimezone(tz) if tz else start


def _number(value: Any) -> int:
    return int(float(value))


def offers(rows: Iterable[Row]) -> list[Offer]:
    return [
        Offer(
            id=int(o["id"]),
            name=str(o.get("activity_name") or ""),
            start=local_start(o["date_start"], o.get("timezone_name")),
            available=bool(o.get("available")),
            full=bool(o.get("full")),
            credits=_number(o.get("credit_price") or 0),
        )
        for o in rows
    ]


def packs(rows: Iterable[Row]) -> list[Pack]:
    return [
        Pack(
            id=int(p["id"]),
            start=dt.date.fromisoformat(p["starting_date"]),
            end=dt.date.fromisoformat(p["ending_date"]),
            credits=None if p.get("available_credits") is None else _number(p["available_credits"]),
            disabled=bool(p.get("disabled")),
        )
        for p in rows
        if p.get("starting_date") and p.get("ending_date")
    ]


def listings(rows: Iterable[Row]) -> list[Listing]:
    return [
        Listing(
            company=str(o.get("company") or ""),
            activity=str(o.get("activity_name") or ""),
            start=local_start(o["date_start"], o.get("timezone_name")),
        )
        for o in rows
    ]


def booked(rows: Iterable[Row]) -> set[int]:
    return {int(b["offer"]) for b in rows if not b.get("date_canceled") and not b.get("is_deleted")}


def establishments(rows: Iterable[Row]) -> set[int]:
    return {int(b["establishment"]) for b in rows if b.get("establishment")}


def studios(rows: Iterable[Row]) -> dict[int, str]:
    return {int(e["id"]): str(e.get("title") or "") for e in rows if e.get("id")}


def detail(res: Response) -> str:
    try:
        payload = json.loads(res.body)
    except ValueError:
        return res.text()[:120].strip()
    # None and False both leave non-ASCII letters as they are
    text = json.dumps(payload, ensure_ascii=False)  # pragma: no mutate
    return text[:200]
