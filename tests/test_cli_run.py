import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner, Result

from config_samples import CONFIG, write_config
from wyndis_ai.cli.app import app

_CLOUDFLARE = {"CLOUDFLARE_ACCOUNT_ID": "test-account", "CLOUDFLARE_API_TOKEN": "test-token"}
_TWITCH = {"TWITCH_CLIENT_ID": "test-client", "TWITCH_CLIENT_SECRET": "test-secret"}


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = write_config(Path(temp.name) / "state", CONFIG + "[backup]\n")

    def run_with(self, environment: dict[str, str]) -> Result:
        with (
            patch("wyndis_ai.cli.run._configure_logging"),
            patch("wyndis_ai.client.claude.Claude.from_environment"),
            patch.dict(os.environ, environment, clear=True),
        ):
            return CliRunner().invoke(app, ["run", "--config", str(self.config)])

    def test_libraries_log_from_warning_up_and_the_service_from_info(self) -> None:
        for logger in (logging.root, logging.getLogger("wyndis_ai")):
            self.addCleanup(logger.setLevel, logger.level)
        with (
            patch.object(logging.root, "handlers", []),
            patch("wyndis_ai.client.claude.Claude.from_environment"),
            patch.dict(os.environ, {}, clear=True),
        ):
            CliRunner().invoke(app, ["run", "--config", str(self.config)])
        levels = [logging.getLogger(name).getEffectiveLevel() for name in ("httpx2", "hypercorn", "wyndis_ai.chat")]
        self.assertEqual(levels, [logging.WARNING, logging.WARNING, logging.INFO])

    def test_without_the_transcription_provider_s_environment_variables_it_fails_with_a_message(self) -> None:
        result = self.run_with(_TWITCH)
        self.assertEqual(result.exit_code, 1)
        missing = "CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN"
        self.assertEqual(result.output, f"wyndis-ai: missing environment variables: {missing}\n")

    def test_without_the_twitch_app_s_environment_variables_it_fails_with_a_message(self) -> None:
        result = self.run_with(_CLOUDFLARE)
        self.assertEqual(result.exit_code, 1)
        missing = "TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET"
        self.assertEqual(result.output, f"wyndis-ai: missing environment variables: {missing}\n")

    def test_a_backup_without_its_environment_variables_fails_with_a_message(self) -> None:
        result = self.run_with({**_CLOUDFLARE, **_TWITCH})
        self.assertEqual(result.exit_code, 1)
        self.assertIn("wyndis-ai: missing environment variables: BUCKET_NAME", result.output)
        self.assertNotIn("Traceback", result.output)

    def test_without_a_config_and_without_a_backup_to_restore_it_from_it_fails_with_a_message(self) -> None:
        self.config.unlink()
        with self.assertLogs("wyndis_ai.supervisor", "WARNING") as logs:
            result = self.run_with({})
        self.assertEqual(result.exit_code, 1)
        self.assertIn("config.toml", logs.output[0])
        self.assertIn("wyndis-ai: missing environment variables: BUCKET_NAME", result.output)
        self.assertNotIn("Traceback", result.output)
