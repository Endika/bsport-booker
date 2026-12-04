import datetime as dt
import json
import re
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from bsport_booker.adapters.bsport import parsing
from bsport_booker.adapters.bsport.http import API, LOGIN, MAX_PAGES, BsportGateway
from bsport_booker.adapters.http import Response
from bsport_booker.ports import BsportError

from .fakes import COMPANY, ESTABLISHMENT, FakeBsport, Scripted, Unreachable, json_response

MADRID = ZoneInfo("Europe/Madrid")
MEMBER = f"{API}/core-data/v1/member/?me=true"
OCTOBER = (dt.date(2026, 10, 1), dt.date(2026, 10, 31))


def exactly(text: str) -> str:
    return f"^{re.escape(text)}$"


def logged_in(transport: FakeBsport | Scripted) -> BsportGateway:
    gateway = BsportGateway(transport, lambda: ("me@example.org", "s3cret"))
    gateway.login()
    return gateway


def scripted(**pages: Response) -> Scripted:
    return Scripted({LOGIN: json_response({"token": "tok-abc"}), **pages})


def test_a_utc_start_is_moved_to_the_zone_the_studio_names_not_to_the_local_one():
    start = parsing.local_start("2026-09-28T09:00:00Z", "Atlantic/Canary")

    assert (start.hour, start.utcoffset()) == (10, dt.timedelta(hours=1))


def test_a_start_with_no_offset_is_read_in_the_studio_zone_or_madrid():
    canary = parsing.local_start("2026-09-28T11:00:00", "Atlantic/Canary")
    unnamed = parsing.local_start("2026-09-28T11:00:00", None)

    assert canary.tzinfo == ZoneInfo("Atlantic/Canary")
    assert unnamed.tzinfo == MADRID
    assert canary.hour == unnamed.hour == 11


def test_an_unknown_zone_keeps_the_offset_bsport_wrote():
    start = parsing.local_start("2026-10-26T11:00:00+05:00", "")

    assert (start.hour, start.utcoffset()) == (11, dt.timedelta(hours=5))


def test_offers_read_prices_as_decimals_and_missing_fields_as_no():
    [offer] = parsing.offers(
        [{"id": "7", "date_start": "2026-09-28T11:00:00+02:00", "credit_price": "1.00"}]
    )

    assert (offer.id, offer.name, offer.credits) == (7, "", 1)
    assert not offer.available
    assert not offer.full


def test_a_free_offer_costs_nothing():
    [offer] = parsing.offers(
        [{"id": 1, "date_start": "2026-09-28T11:00:00+02:00", "credit_price": None}]
    )

    assert offer.credits == 0


def test_packs_without_dates_are_dropped_and_a_missing_count_means_unlimited():
    rows: list[dict[str, Any]] = [
        {
            "id": 1,
            "starting_date": "2026-09-09",
            "ending_date": "2026-10-08",
            "available_credits": None,
        },
        {
            "id": 2,
            "starting_date": "2026-10-09",
            "ending_date": "2026-11-08",
            "available_credits": "3.0",
        },
        {"id": 3, "starting_date": None, "ending_date": "2026-11-08", "available_credits": 5},
    ]

    assert [(p.id, p.credits) for p in parsing.packs(rows)] == [(1, None), (2, 3)]


def test_a_pack_is_disabled_only_when_bsport_says_so():
    rows: list[dict[str, Any]] = [
        {"id": 1, "starting_date": "2026-09-09", "ending_date": "2026-10-08", "disabled": True},
        {"id": 2, "starting_date": "2026-09-09", "ending_date": "2026-10-08"},
    ]

    assert [p.disabled for p in parsing.packs(rows)] == [True, False]


def test_only_live_bookings_count_as_booked():
    rows: list[dict[str, Any]] = [
        {"offer": 1, "date_canceled": None, "is_deleted": False},
        {"offer": 2, "date_canceled": "2026-11-18T12:57:29+01:00", "is_deleted": False},
        {"offer": 3, "date_canceled": None, "is_deleted": True},
    ]

    assert parsing.booked(rows) == {1}


def test_studios_are_titled_by_id():
    rows: list[dict[str, Any]] = [
        {"id": 5678, "title": "Estudio Demo"},
        {"id": 9, "title": None},
        {"id": 10},
        {"id": None},
    ]

    assert parsing.studios(rows) == {5678: "Estudio Demo", 9: "", 10: ""}


def test_an_error_detail_keeps_accents_and_stops_at_200_characters():
    body = json.dumps({"detail": "ñ" + "x" * 300}).encode()

    assert parsing.detail(Response(400, body)) == '{"detail": "ñ' + "x" * 187


def test_listings_leave_a_missing_company_and_activity_blank():
    [listing] = parsing.listings([{"date_start": "2026-09-28T11:00:00+02:00"}])

    assert (listing.company, listing.activity) == ("", "")


def test_the_detail_of_an_error_that_is_not_json_is_its_first_120_characters():
    assert parsing.detail(Response(502, b"  <html>" + b"x" * 200)) == "<html>" + "x" * 112


def test_a_list_shorter_than_its_count_raises():
    bsport = FakeBsport(page_size=2, hide_next=True)
    for day in (9, 14, 16):
        bsport.offer(f"2026-10-{day:02d}T11:00")

    with pytest.raises(
        BsportError, match=exactly("offers: HTTP 200 read 2 of 3 and found no next page")
    ):
        logged_in(bsport).offers(COMPANY, ESTABLISHMENT, *OCTOBER)


def test_pages_that_never_end_are_cut_off():
    endless = scripted(**{MEMBER: json_response({"results": [], "next": MEMBER})})

    with pytest.raises(BsportError, match=exactly(f"member: HTTP 200 more than {MAX_PAGES} pages")):
        logged_in(endless).member_id()


def test_a_page_of_an_unexpected_shape_raises():
    page = {"results": None}
    with pytest.raises(BsportError, match=exactly("member: HTTP 200 unexpected shape")):
        logged_in(scripted(**{MEMBER: json_response(page)})).member_id()


def test_a_body_that_is_not_json_raises_with_its_first_120_characters():
    garbled = scripted(**{MEMBER: Response(200, b"<html>" + b"x" * 200)})

    with pytest.raises(BsportError) as caught:
        logged_in(garbled).member_id()

    assert str(caught.value) == f"member: HTTP 200 not JSON: {'<html>' + 'x' * 114!r}"


def test_a_network_failure_is_a_bsport_error_with_status_zero():
    with pytest.raises(BsportError, match="login: HTTP 0 network: timed out") as caught:
        BsportGateway(Unreachable(), lambda: ("me@example.org", "s3cret")).login()

    assert caught.value.status == 0


def test_a_login_answer_without_a_token_raises():
    with pytest.raises(BsportError, match=exactly("login: HTTP 200 no token in the answer")):
        BsportGateway(
            Scripted({LOGIN: json_response({"detail": "ok"})}), lambda: ("a", "b")
        ).login()


def test_a_login_answer_that_is_not_an_object_raises():
    answer = Response(200, b"[]")
    with pytest.raises(BsportError, match=exactly("login: HTTP 200 no token in the answer")):
        BsportGateway(Scripted({LOGIN: answer}), lambda: ("a", "b")).login()


def test_every_call_after_login_carries_the_token():
    transport = scripted(**{MEMBER: json_response({"results": [{"id": 7}]})})

    assert logged_in(transport).member_id() == 7

    _, _, headers, _ = transport.requests[-1]
    assert headers["Authorization"] == "Token tok-abc"


def test_more_than_one_member_is_refused():
    two = scripted(**{MEMBER: json_response({"results": [{"id": 7}, {"id": 8}]})})

    with pytest.raises(BsportError, match=exactly("member: HTTP 200 expected one member, got 2")):
        logged_in(two).member_id()


BOOKINGS = f"{API}/book/v1/booking/?member=7&min_date=2026-10-01&page_size=100"
OFFERS = "min_date=2026-10-01&max_date=2026-10-31&page_size=300"


def test_the_login_goes_out_with_the_browser_headers_and_no_token():
    transport = scripted()

    logged_in(transport)

    [(method, url, headers, body)] = transport.requests
    assert (method, url, body) == ("POST", LOGIN, {"email": "me@example.org", "password": "s3cret"})
    assert headers == {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) bsport-booker",
        "Accept": "application/json",
        "Origin": "https://backoffice.bsport.io",
        "Content-Type": "application/json",
    }


def test_a_read_sends_no_body_and_no_content_type():
    transport = scripted(**{MEMBER: json_response({"results": [{"id": 7}]})})

    logged_in(transport).member_id()

    assert transport.raw_bodies[-1] is None
    assert "Content-Type" not in transport.requests[-1][2]


def test_a_booking_answered_with_an_empty_body_is_a_success():
    book_url = f"{API}/buyable/v1/payment-pack/consumer-payment-pack/10/register_booking/"
    transport = scripted(**{book_url: Response(201, b"")})
    offer = parsing.offers([{"id": 5, "date_start": "2026-10-12T11:00:00+02:00"}])[0]
    pack = parsing.packs([{"id": 10, "starting_date": "2026-10-01", "ending_date": "2026-10-31"}])[
        0
    ]

    logged_in(transport).book(pack, offer)

    assert transport.requests[-1][3] == {"offer": 5}


def test_a_redirect_status_is_an_error_not_an_answer():
    redirected = scripted(**{MEMBER: Response(300, b"")})

    with pytest.raises(BsportError, match=exactly("member: HTTP 300")):
        logged_in(redirected).member_id()


def test_the_offers_of_a_studio_are_asked_for_by_company_establishment_and_dates():
    url = f"{API}/book/v1/offer/?company=1234&establishment=5678&{OFFERS}"
    transport = scripted(**{url: json_response({"results": []})})

    assert logged_in(transport).offers(COMPANY, ESTABLISHMENT, *OCTOBER) == []


def test_every_studio_of_your_bookings_is_asked_for_in_one_call():
    rows = [{"offer": 1, "establishment": 6}, {"offer": 2, "establishment": 5}]
    studios = f"{API}/core-data/v1/establishment/?id__in=5%2C6"
    transport = scripted(
        **{
            BOOKINGS: json_response({"results": rows}),
            studios: json_response({"results": [{"id": 5, "title": "A"}, {"id": 6, "title": "B"}]}),
        }
    )

    assert logged_in(transport).studios(7, OCTOBER[0]) == {5: "A", 6: "B"}


@pytest.mark.parametrize(
    ("call", "what"),
    [
        (lambda g: g.packs(7), "packs"),
        (lambda g: g.studios(7, OCTOBER[0]), "studios"),
    ],
)
def test_a_failure_names_the_thing_being_read(call, what):
    bookings = json_response({"results": [{"offer": 1, "establishment": 5}]})
    gateway = logged_in(scripted(**{BOOKINGS: bookings}))

    with pytest.raises(BsportError, match=f"^{what}: HTTP 404 "):
        call(gateway)


def test_a_failure_reading_bookings_says_so():
    with pytest.raises(BsportError, match=r"^bookings: HTTP 404 "):
        logged_in(scripted()).booked_offers(7, OCTOBER[0])
