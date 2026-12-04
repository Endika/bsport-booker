from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pytest

from bsport_booker.config import ConfigError, load, read_credentials

CLASS = '[[class]]\nname = "Yoga"\ndays = ["lunes"]\ntime = "9:30"\n'


def write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(body)
    return path


def head(extra: str = "") -> str:
    return f"company = 1\nestablishment = 2\n{extra}"


def test_defaults_apply_when_the_optional_keys_are_missing(tmp_path):
    config = load(write(tmp_path, head() + CLASS))

    assert (config.company, config.establishment) == (1, 2)
    assert (config.horizon_days, config.low_credits) == (60, 2)
    assert config.credentials == tmp_path / "credentials"
    assert config.state == tmp_path / "state.json"
    assert (config.slack_token, config.slack_channel) == ("", "")
    [wanted] = config.classes
    assert (wanted.name, wanted.time) == ("Yoga", dt.time(9, 30))
    assert wanted.days == frozenset({0})


def test_every_key_is_read_from_its_own_name(tmp_path):
    body = (
        head('horizon_days = 7\nlow_credits = 5\ncredentials = "c"\nstate = "/abs/s.json"\n')
        + '[slack]\ntoken = "tok"\nchannel = "chan"\n'
        + CLASS
    )

    config = load(write(tmp_path, body))

    assert (config.horizon_days, config.low_credits) == (7, 5)
    assert config.credentials == tmp_path / "c"
    assert config.state == Path("/abs/s.json")
    assert (config.slack_token, config.slack_channel) == ("tok", "chan")


@pytest.mark.parametrize("horizon", [1, 90])
def test_the_horizon_limits_are_accepted(tmp_path, horizon):
    assert (
        load(write(tmp_path, head(f"horizon_days = {horizon}\n") + CLASS)).horizon_days == horizon
    )


@pytest.mark.parametrize("horizon", [0, 91])
def test_a_horizon_outside_the_limits_is_rejected(tmp_path, horizon):
    path = write(tmp_path, head(f"horizon_days = {horizon}\n") + CLASS)

    with pytest.raises(ConfigError) as error:
        load(path)

    assert str(error.value) == f"{path}: `horizon_days` must be between 1 and 90"


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("this is not toml", None),
        (CLASS, "`company` and `establishment` must be numbers"),
        (
            head('horizon_days = "many"\n') + CLASS,
            "`horizon_days` and `low_credits` must be numbers",
        ),
        (head('low_credits = "few"\n') + CLASS, "`horizon_days` and `low_credits` must be numbers"),
        (head(), "add at least one [[class]]"),
        (head('class = ""\n'), "classes go in [[class]] blocks"),
        (head("class = [1]\n"), "classes go in [[class]] blocks"),
        (head('slack = "x"\n') + CLASS, "`slack` must be a table"),
    ],
)
def test_a_bad_file_is_a_config_error_that_names_the_problem(tmp_path, body, message):
    path = write(tmp_path, body)

    with pytest.raises(ConfigError) as error:
        load(path)

    assert str(error.value).startswith(f"{path}: ")
    if message:
        assert str(error.value) == f"{path}: {message}"


def test_a_missing_file_is_a_config_error(tmp_path):
    path = tmp_path / "nope.toml"

    with pytest.raises(ConfigError, match=f"^{re.escape(str(path))}: "):
        load(path)


@pytest.mark.parametrize(
    ("block", "message"),
    [
        ('days = ["lunes"]\ntime = "9:30"', "`name` is required"),
        ('name = "  "\ndays = ["lunes"]\ntime = "9:30"', "`name` is required"),
        ('name = "Y"\ntime = "9:30"', "`days` must be a non-empty list"),
        ('name = "Y"\ndays = "lunes"\ntime = "9:30"', "`days` must be a non-empty list"),
        ('name = "Y"\ndays = []\ntime = "9:30"', "`days` must be a non-empty list"),
        ('name = "Y"\ndays = ["funday"]\ntime = "9:30"', "unknown day 'funday'"),
        ('name = "Y"\ndays = ["lunes"]', "`time` must look like 11:00"),
        ('name = "Y"\ndays = ["lunes"]\ntime = "11h"', "`time` must look like 11:00"),
        ('name = "Y"\ndays = ["lunes"]\ntime = "25:00"', "hour must be in 0..23"),
    ],
)
def test_a_bad_class_names_its_block_and_the_problem(tmp_path, block, message):
    path = write(tmp_path, head(CLASS) + f"[[class]]\n{block}\n")

    with pytest.raises(ConfigError) as error:
        load(path)

    assert str(error.value).startswith(f"{path} [[class]] #2: ")
    assert message in str(error.value)


def test_days_are_matched_without_case_or_accents_and_in_english(tmp_path):
    block = '[[class]]\nname = "Y"\ndays = ["Miércoles", "SUNDAY"]\ntime = "11:00"\n'

    [wanted] = load(write(tmp_path, head(block))).classes

    assert wanted.days == frozenset({2, 6})


def test_credentials_keep_an_equals_sign_inside_the_password(tmp_path):
    path = tmp_path / "credentials"
    path.write_text("email = me@x.com \npassword=a=b=c\nnoise\n")

    assert read_credentials(path) == ("me@x.com", "a=b=c")


@pytest.mark.parametrize("text", ["password=p\n", "email=e\n", "email=  \npassword=p\n", ""])
def test_credentials_missing_a_part_are_rejected(tmp_path, text):
    path = tmp_path / "credentials"
    path.write_text(text)

    with pytest.raises(ConfigError) as error:
        read_credentials(path)

    assert str(error.value) == f"{path}: needs `email=` and `password=` lines"


def test_unreadable_credentials_are_a_config_error(tmp_path):
    with pytest.raises(ConfigError, match=r"^credentials: "):
        read_credentials(tmp_path / "missing")
