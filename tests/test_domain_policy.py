import datetime as dt
from dataclasses import replace
from zoneinfo import ZoneInfo

from bsport_booker.domain.models import Offer, Pack, Wanted
from bsport_booker.domain.policy import (
    due,
    in_force,
    pay_with,
    unused_at_expiry,
)

MADRID = ZoneInfo("Europe/Madrid")
NOW = dt.datetime(2026, 9, 26, 21, 0, tzinfo=MADRID)  # a Saturday
MON_WED_AT_11 = (Wanted("Functional training", frozenset({0, 2}), dt.time(11, 0)),)


def offer(
    when: str, name: str = "FUNCTIONAL TRAINING", *, id: int = 1, available: bool = True,
    full: bool = False, credits: int = 1,
) -> Offer:  # fmt: skip
    start = dt.datetime.fromisoformat(when).replace(tzinfo=MADRID)
    return Offer(id, name, start, available, full, credits)


def pack(
    start: str, end: str, credits: int | None, *, id: int = 10, disabled: bool = False
) -> Pack:
    return Pack(id, dt.date.fromisoformat(start), dt.date.fromisoformat(end), credits, disabled)


SEPTEMBER = pack("2026-09-09", "2026-10-08", 3)
AUTUMN = ("2026-09-01", "2026-12-31")
MONDAY = offer("2026-09-28T11:00")


def test_due_drops_a_class_that_has_started():
    started = MONDAY
    assert due([started], MON_WED_AT_11, started.start) == []


def test_even_a_free_class_needs_a_pack_with_credits_left():
    assert pay_with([pack(*AUTUMN, 0)], offer("2026-09-28T11:00", credits=0)) is None


def test_packs_in_force_leave_out_expired_and_disabled_ones_oldest_first():
    october = pack("2026-10-09", "2026-11-08", 12, id=2)
    expired = pack("2026-08-09", "2026-09-08", 4, id=3)
    disabled = pack("2026-09-01", "2026-12-31", 4, id=4, disabled=True)

    assert in_force([october, expired, disabled, SEPTEMBER], NOW.date()) == [SEPTEMBER, october]


PUBLISHED = ("2026-09-28T11:00", "2026-09-30T11:00", "2026-10-07T11:00")


def left(p: Pack, credits: int) -> tuple[Pack, int]:
    return replace(p, credits=credits), credits


def unused(
    packs: list[Pack],
    offers: list[Offer],
    *,
    booked: tuple[int, ...] | set[int] = (),
    cancelled: tuple[int, ...] | set[int] = (),
    until: str = "2026-09-30T11:00",
) -> list[tuple[Pack, int]]:
    published = dt.datetime.fromisoformat(until).replace(tzinfo=MADRID)
    return unused_at_expiry(packs, MON_WED_AT_11, offers, booked, cancelled, NOW, published)


def test_projection_starts_the_day_after_the_last_published_class():
    pack_for_the_week = pack("2026-09-09", "2026-10-01", 5)

    assert unused([pack_for_the_week], [], until="2026-09-29T11:00") == [left(pack_for_the_week, 4)]


def test_with_nothing_published_the_projection_starts_today_but_not_at_this_very_minute():
    monday = dt.datetime(2026, 9, 28, 11, 0, tzinfo=MADRID)
    ends_today = pack("2026-09-09", "2026-09-28", 1)

    assert unused_at_expiry([ends_today], MON_WED_AT_11, [], (), (), monday, None) == [
        left(ends_today, 1)
    ]
    assert (
        unused_at_expiry(
            [ends_today], MON_WED_AT_11, [], (), (), monday - dt.timedelta(minutes=1), None
        )
        == []
    )
