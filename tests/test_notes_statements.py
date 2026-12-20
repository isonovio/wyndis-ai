import unittest
from datetime import UTC, datetime, timedelta, timezone

from wyndis_ai.notes.statements import Statement, Subject

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))


class SubjectTests(unittest.TestCase):
    def test_a_viewer_is_named_like_a_twitch_login_and_a_topic_by_hyphenated_words(self) -> None:
        viewers = [Subject("viewer", "john_99"), Subject("viewer", "a")]
        topics = [Subject("topic", "running-jokes"), Subject("topic", "lan2026")]
        names = ["viewer john_99", "viewer a", "topic running-jokes", "topic lan2026"]
        self.assertEqual([str(subject) for subject in (*viewers, *topics)], names)

    def test_a_name_that_could_not_be_a_plain_file_name_is_rejected(self) -> None:
        viewers = ("", "John", "../john", "john.md", "jo hn", "john-doe", "a" * 26)
        topics = ("", "Running-Jokes", "running_jokes", "-jokes", "jokes-", "a/b", "..", "a-" * 20 + "a", "a" * 41)
        for kind, names in (("viewer", viewers), ("topic", topics), ("streamer", ("demo",))):
            for name in names:
                with self.subTest(kind=kind, name=name), self.assertRaisesRegex(ValueError, "not a subject"):
                    Subject(kind, name)  # pyright: ignore[reportArgumentType]

    def test_subjects_sort_by_kind_then_name(self) -> None:
        subjects = [Subject("viewer", "bob"), Subject("topic", "setup"), Subject("viewer", "alice")]
        self.assertEqual(
            sorted(subjects), [Subject("topic", "setup"), Subject("viewer", "alice"), Subject("viewer", "bob")]
        )


class StatementTests(unittest.TestCase):
    def test_renders_as_the_local_date_and_minute_then_the_text(self) -> None:
        statement = Statement(
            Subject("viewer", "john"), datetime(2026, 12, 1, 14, 20, 45, tzinfo=UTC), "comes from Germany"
        )
        self.assertEqual(statement.render(_ONE_HOUR_AHEAD), "2026-12-01 15:20 comes from Germany")
