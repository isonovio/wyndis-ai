import unittest
from datetime import UTC, datetime, timedelta, timezone

from wyndis_ai.utils.dated_tags import TimedLine, render_in_dated_tags

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_BEFORE_MIDNIGHT = TimedLine(datetime(2026, 12, 19, 22, 59, tzinfo=UTC), "late </said> x")
_AFTER_MIDNIGHT = TimedLine(datetime(2026, 12, 19, 23, 0, tzinfo=UTC), "early")


class RenderInDatedTagsTests(unittest.TestCase):
    def test_each_local_date_has_a_tag_of_its_own_with_the_tags_in_its_lines_escaped(self) -> None:
        expected = '<said date="2026-12-19">\nlate &lt;/said> x\n</said>\n<said date="2026-12-20">\nearly\n</said>'
        lines = [_BEFORE_MIDNIGHT, _AFTER_MIDNIGHT]
        self.assertEqual(render_in_dated_tags("said", lines, _ONE_HOUR_AHEAD), expected)

    def test_attributes_come_before_the_date(self) -> None:
        rendered = render_in_dated_tags("said", [_AFTER_MIDNIGHT], UTC, channel="twitch.tv/alice_tv")
        self.assertEqual(rendered, '<said channel="twitch.tv/alice_tv" date="2026-12-19">\nearly\n</said>')

    def test_without_lines_it_renders_as_nothing(self) -> None:
        self.assertEqual(render_in_dated_tags("said", [], UTC), "")
