import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner, Result

from config_samples import CONFIG
from wyndis_ai.cli.app import app


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name) / "config.toml"
        self.config.write_text(CONFIG + "[backup]\n", "utf-8")
        for name in ("instructions.md", "chat-digest.md", "speech-digest.md", "notes.md", "alice.md"):
            (self.config.parent / name).write_text(name, "utf-8")

    def run_with(self, environment: dict[str, str]) -> Result:
        with (
            patch("wyndis_ai.cli.run.logging.basicConfig"),
            patch("wyndis_ai.client.claude.Claude.from_environment"),
            patch.dict(os.environ, environment, clear=True),
        ):
            return CliRunner().invoke(app, ["run", "--config", str(self.config)])

    def test_without_the_transcription_provider_s_environment_variables_it_fails_with_a_message(self) -> None:
        result = self.run_with({})
        self.assertEqual(result.exit_code, 1)
        missing = "CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN"
        self.assertEqual(result.output, f"wyndis-ai: missing environment variables: {missing}\n")

    def test_a_backup_without_its_environment_variables_fails_with_a_message(self) -> None:
        result = self.run_with({"CLOUDFLARE_ACCOUNT_ID": "test-account", "CLOUDFLARE_API_TOKEN": "test-token"})
        self.assertEqual(result.exit_code, 1)
        self.assertIn("wyndis-ai: missing environment variables: BUCKET_NAME", result.output)
        self.assertNotIn("Traceback", result.output)
