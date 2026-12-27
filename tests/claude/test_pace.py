from datetime import UTC, datetime, timedelta

import pytest

from sys_stat_widgets.claude.pace import should_ask_backup

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def _ago(seconds):
    return None if seconds is None else NOW - timedelta(seconds=seconds)


@pytest.mark.parametrize(
    ("five_hour", "seven_day", "since_try", "model", "expected"),
    [
        (None, None, None, False, True),
        (300, 300, None, False, False),
        (700, 700, 100, False, False),
        (700, 700, 301, False, True),
        (60, 60, 901, True, True),
        (60, 60, 899, True, False),
        # One core window going stale is enough, whatever the other one's age.
        (3 * 3600, 20, None, False, True),
        (20, None, None, False, True),
        (3 * 3600, 20, 100, False, False),
        # Times in the future: the PC's clock was set back.
        (700, 700, -5000, False, True),
        (60, 60, -5000, True, True),
        (-5000, 20, None, False, True),
        (-5000, 20, 100, False, False),
    ],
)
def test_when_the_backup_is_asked(five_hour, seven_day, since_try, model, expected):
    captures = {"five_hour": _ago(five_hour), "seven_day": _ago(seven_day)}
    assert should_ask_backup(NOW, captures, _ago(since_try), model) is expected
