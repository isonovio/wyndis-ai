import tempfile
import unittest
from pathlib import Path

from typer.testing import CliRunner, Result

from config_samples import CONFIG, write_config
from wyndis_ai.cli.app import app


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = write_config(Path(temp.name))

    def check(self) -> Result:
        return CliRunner().invoke(app, ["check", "--config", str(self.config)])

    def test_says_nothing_about_a_valid_configuration(self) -> None:
        result = self.check()
        self.assertEqual((result.exit_code, result.output), (0, ""))

    def test_fails_with_a_message_when_a_named_file_is_missing(self) -> None:
        (self.config.parent / "friends.md").unlink()
        result = self.check()
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(
            result.output, f"wyndis-ai: {self.config} names files that are not in its folder: friends.md\n"
        )

    def test_fails_with_a_message_when_a_setting_is_not_valid_or_the_file_is_not_toml(self) -> None:
        for config in (CONFIG.replace("Europe/Amsterdam", "Mars/Olympus"), CONFIG + "[server]\nport = 0\n", "[chat"):
            with self.subTest(config=config):
                self.config.write_text(config, "utf-8")
                result = self.check()
                self.assertEqual(result.exit_code, 1)
                self.assertTrue(result.output.startswith("wyndis-ai: "), result.output)
