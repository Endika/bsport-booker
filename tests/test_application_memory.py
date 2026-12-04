import datetime as dt
from collections.abc import Iterable

from bsport_booker.application.booking import Report
from bsport_booker.application.memory import FORGET_AFTER_DAYS, Topic, remember

TODAY = dt.date(2026, 9, 26)
YESTERDAY = "2026-09-25"


def run(state: dict[str, str], *, seen: Iterable[str] = (), news: Iterable[str] = ()) -> Report:
    report = Report(said=state)
    report.seen.update(seen)
    report.news.extend((key, "text") for key in news)
    return report


def test_anything_older_than_the_cutoff_is_pruned():
    edge = (TODAY - dt.timedelta(days=FORGET_AFTER_DAYS)).isoformat()
    older = (TODAY - dt.timedelta(days=FORGET_AFTER_DAYS + 1)).isoformat()
    state = {"booked:1": edge, "booked:2": older}

    assert remember(state, run(state), TODAY, announced=True) == {"booked:1": edge}


def test_keys_keep_the_shape_of_existing_state_files():
    assert Topic.NO_PACK.key() == "nopack:"
    assert Topic.ERROR.key(12, 400) == "error:12:400"
    assert Topic.BOOKED.key(7) == "booked:7"
    assert Topic.FATAL.key("2026-09-26", "ConfigError", "") == "fatal:2026-09-26:ConfigError:"
