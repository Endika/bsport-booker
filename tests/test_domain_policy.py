import datetime as dt
from dataclasses import replace
from zoneinfo import ZoneInfo

from bsport_booker.domain.models import Offer, Pack, Wanted
from bsport_booker.domain.policy import (
    Book,
    Reason,
    Skip,
    decide,
    due,
    in_force,
    pay_with,
    published_until,
    spend,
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


def test_due_keeps_the_wanted_day_hour_and_name_soonest_first():
    wednesday = offer("2026-09-30T11:00", id=2)
    monday = offer("2026-09-28T11:00", id=1)
    others = [
        offer("2026-09-29T11:00", id=3),  # a Tuesday
        offer("2026-09-30T12:00", id=4),  # the wrong hour
        offer("2026-09-30T11:00", "PILATES", id=5),
    ]

    assert due([wednesday, *others, monday], MON_WED_AT_11, NOW) == [monday, wednesday]


def test_due_ignores_accents_and_case_in_the_class_name():
    accented = offer("2026-09-28T11:00", "FÚNCTIONAL TRAINING ")
    assert due([accented], MON_WED_AT_11, NOW) == [accented]


def test_due_drops_a_class_that_has_started():
    started = MONDAY
    assert due([started], MON_WED_AT_11, started.start) == []


def test_due_matches_the_studio_wall_clock_across_the_change_to_winter_time():
    stamp = dt.datetime.fromisoformat("2026-10-26T11:00+01:00")
    after_the_change = replace(offer("2026-10-26T11:00"), start=stamp)
    assert due([after_the_change], MON_WED_AT_11, NOW) == [after_the_change]


def test_a_booked_class_is_skipped_before_anything_else_is_looked_at():
    full_and_booked = offer("2026-09-28T11:00", full=True, available=False)

    assert decide(full_and_booked, [SEPTEMBER], {1}) == Skip(full_and_booked, Reason.BOOKED)


def test_a_cancelled_class_is_not_booked_again_while_it_is_open():
    assert decide(MONDAY, [SEPTEMBER], set(), {1}) == Skip(MONDAY, Reason.CANCELLED)


def test_a_cancelled_class_booked_again_by_hand_counts_as_booked():
    assert decide(MONDAY, [SEPTEMBER], {1}, {1}) == Skip(MONDAY, Reason.BOOKED)


def test_unavailable_is_said_before_full():
    both = offer("2026-09-28T11:00", full=True, available=False)
    assert decide(both, [SEPTEMBER], set()) == Skip(both, Reason.UNAVAILABLE)


def test_a_full_class_is_skipped():
    full = offer("2026-09-28T11:00", full=True)
    assert decide(full, [SEPTEMBER], set()) == Skip(full, Reason.FULL)


def test_an_open_class_is_booked_with_a_pack_that_covers_its_day():
    monday = offer("2026-09-28T11:00")
    assert decide(monday, [SEPTEMBER], set()) == Book(monday, SEPTEMBER)


def test_a_full_pack_for_next_month_cannot_pay_for_this_month():
    empty = pack("2026-09-09", "2026-10-08", 0, id=1)
    october = pack("2026-10-09", "2026-11-08", 12, id=2)
    wednesday = offer("2026-10-07T11:00")

    assert decide(wednesday, [empty, october], set()) == Skip(wednesday, Reason.NO_CREDITS)


def test_the_pack_that_expires_first_pays():
    late = pack("2026-09-01", "2026-12-31", 10, id=1)
    soon = pack("2026-09-20", "2026-10-01", 10, id=2)
    assert pay_with([late, soon], MONDAY) == soon


def test_a_pack_pays_on_its_first_and_its_last_day():
    september = pack("2026-09-09", "2026-10-08", 3)

    assert pay_with([september], offer("2026-09-09T11:00")) == september
    assert pay_with([september], offer("2026-10-08T11:00")) == september


def test_a_disabled_pack_never_pays():
    assert pay_with([pack(*AUTUMN, 10, disabled=True)], MONDAY) is None


def test_a_pack_short_of_the_price_does_not_pay():
    assert pay_with([pack(*AUTUMN, 1)], offer("2026-09-28T11:00", credits=2)) is None


def test_even_a_free_class_needs_a_pack_with_credits_left():
    assert pay_with([pack(*AUTUMN, 0)], offer("2026-09-28T11:00", credits=0)) is None


def test_an_unlimited_pack_always_pays():
    unlimited = pack(*AUTUMN, None)
    assert pay_with([unlimited], offer("2026-09-28T11:00", credits=5)) == unlimited


def test_spending_takes_the_price_from_that_pack_only():
    other = pack("2026-10-09", "2026-11-08", 12, id=20)
    monday = offer("2026-09-28T11:00", credits=2)

    after = spend([SEPTEMBER, other], Book(monday, SEPTEMBER))

    assert [p.credits for p in after] == [1, 12]


def test_spending_from_an_unlimited_pack_changes_nothing():
    unlimited = pack(*AUTUMN, None)
    assert spend([unlimited], Book(MONDAY, unlimited)) == [unlimited]


def test_what_is_spent_in_a_run_is_not_there_for_the_next_class():
    one_left = pack("2026-09-09", "2026-10-08", 1)
    monday, wednesday = offer("2026-09-28T11:00", id=1), offer("2026-09-30T11:00", id=2)

    first = decide(monday, [one_left], set())
    assert isinstance(first, Book)
    packs = spend([one_left], first)

    assert decide(wednesday, packs, {monday.id}) == Skip(wednesday, Reason.NO_CREDITS)


def test_packs_in_force_leave_out_expired_and_disabled_ones_oldest_first():
    october = pack("2026-10-09", "2026-11-08", 12, id=2)
    expired = pack("2026-08-09", "2026-09-08", 4, id=3)
    disabled = pack("2026-09-01", "2026-12-31", 4, id=4, disabled=True)

    assert in_force([october, expired, disabled, SEPTEMBER], NOW.date()) == [SEPTEMBER, october]


def test_a_pack_that_ends_today_is_still_in_force():
    ends_today = pack("2026-09-01", "2026-09-26", 4)

    assert in_force([ends_today], NOW.date()) == [ends_today]


def test_published_until_counts_your_classes_at_any_day_or_hour_and_nobody_else_s():
    saturday = offer("2026-10-24T09:00")
    others = offer("2026-11-25T10:00", "ENTRENAMIENTO PERSONAL")

    assert published_until([offer("2026-10-21T11:00"), saturday, others], MON_WED_AT_11) == (
        saturday.start
    )


def test_published_until_is_none_when_none_of_yours_is_out():
    assert published_until([offer("2026-10-21T11:00", "PILATES")], MON_WED_AT_11) is None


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


def test_a_closed_day_inside_the_published_range_is_not_counted():
    # Mon 5/10 is a holiday inside the published range.
    published = [offer(d, id=i) for i, d in enumerate(PUBLISHED, 1)]
    short = pack("2026-09-09", "2026-10-08", 6)

    assert unused([short], published, until="2026-10-07T11:00") == [left(short, 3)]


def test_a_cancelled_class_leaves_its_credit_unused():
    published = [offer(d, id=i) for i, d in enumerate(PUBLISHED, 1)]
    short = pack("2026-09-09", "2026-10-08", 6)

    assert unused([short], published, cancelled={1}, until="2026-10-07T11:00") == [left(short, 4)]


def test_a_class_already_booked_is_not_counted_again():
    booked_one = offer("2026-09-28T11:00", id=1)
    short = pack("2026-09-09", "2026-10-08", 5)  # its credit for id=1 is already gone

    assert unused([short], [booked_one], booked={1}, until="2026-09-28T11:00") == [left(short, 2)]


def test_the_pack_that_ends_first_is_spent_first():
    early = pack("2026-09-09", "2026-10-01", 2, id=10)
    late = pack("2026-09-09", "2026-10-08", 20, id=11)
    published = [offer("2026-09-28T11:00", id=1), offer("2026-09-30T11:00", id=2)]

    assert unused([early, late], published) == [left(late, 18)]


def test_an_unlimited_pack_is_ignored():
    assert unused([pack("2026-09-09", "2026-10-08", None)], []) == []


def test_a_pack_that_the_pace_empties_leaves_nothing():
    exact = pack("2026-09-09", "2026-10-08", 4)
    published = [offer("2026-09-28T11:00", id=1), offer("2026-09-30T11:00", id=2)]

    assert unused([exact], published) == []


def test_a_single_credit_left_is_still_reported():
    last_credit = pack("2026-09-09", "2026-10-08", 1)

    assert unused([last_credit], [], until="2026-10-07T11:00") == [left(last_credit, 1)]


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


def test_without_packs_nothing_is_unused():
    assert unused([], []) == []
