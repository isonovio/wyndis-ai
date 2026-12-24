import unittest
from datetime import UTC, datetime, timedelta, timezone

from wyndis_ai.notes.statements import Statement, Viewer

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))


class ViewerTests(unittest.TestCase):
    def test_a_viewer_is_a_twitch_account_id_and_a_login(self) -> None:
        viewer = Viewer("48213377", "john_123")
        self.assertEqual((viewer.id, viewer.name), ("48213377", "john_123"))

    def test_an_id_or_a_login_that_could_not_be_part_of_a_file_name_is_rejected(self) -> None:
        for viewer_id, name in (
            ("", "john"),
            ("12a", "john"),
            ("../1", "john"),
            ("1", ""),
            ("1", "John"),
            ("1", "jo-hn"),
        ):
            with self.subTest(id=viewer_id, name=name), self.assertRaisesRegex(ValueError, "not a viewer"):
                Viewer(viewer_id, name)

    def test_the_same_account_under_another_name_is_another_value(self) -> None:
        self.assertNotEqual(Viewer("1", "john123"), Viewer("1", "john246"))


class StatementTests(unittest.TestCase):
    def test_renders_as_the_local_date_and_minute_then_the_text(self) -> None:
        at = datetime(2026, 12, 1, 14, 20, 45, tzinfo=UTC)
        statement = Statement(Viewer("48213377", "john"), at, "comes from Germany")
        self.assertEqual(statement.render(_ONE_HOUR_AHEAD), "2026-12-01 15:20 comes from Germany")
