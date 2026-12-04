import datetime as dt
from zoneinfo import ZoneInfo

from bsport_booker.application import messages
from bsport_booker.domain.models import Listing, Pack

MADRID = ZoneInfo("Europe/Madrid")
PACK = Pack(1, dt.date(2026, 9, 9), dt.date(2026, 10, 8), 3, False)


def listing(company: str, activity: str, when: str) -> Listing:
    return Listing(company, activity, dt.datetime.fromisoformat(when).replace(tzinfo=MADRID))


def test_the_picture_lists_every_class_and_the_last_published_day():
    when = dt.datetime(2026, 10, 24, 9, 0, tzinfo=MADRID)

    assert messages.picture(["a", "b"], "c", [], when) == (
        "bsport\na\nb\nc\nTus clases están publicadas hasta el sáb 24/10"
    )


def test_a_fatal_message_follows_the_notes_and_names_the_error_even_with_no_message():
    assert messages.fatal(["nota"], ValueError()) == (
        "nota\n❌ bsport: no he podido mirar las clases. ValueError"
    )


def test_a_studio_shows_its_ids_and_its_class_times_sorted_by_name_and_day():
    listings = [
        listing("", "Pilates", "2026-09-29T19:30"),
        listing("42", "Pilates", "2026-09-28T19:30"),
        listing("42", "Yoga", "2026-09-30T09:00"),
        listing("42", "Yoga", "2026-09-28T09:00"),
    ]

    assert messages.studio("Estudio", 7, listings) == (
        "Estudio\n  company = 42\n  establishment = 7\n"
        "  Pilates: lun 19:30, mar 19:30\n  Yoga: lun 09:00, mié 09:00"
    )


def test_a_studio_with_unnamed_company_and_activity_shows_question_marks():
    text = messages.studio("Estudio", 7, [listing("", "", "2026-09-28T09:00")])

    assert text == "Estudio\n  company = ?\n  establishment = 7\n  ?: lun 09:00"
