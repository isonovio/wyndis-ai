import os
import unittest
from unittest.mock import patch

from wyndis_ai.client.environment import read_environment_variables


class ReadEnvironmentVariablesTests(unittest.TestCase):
    def test_returns_the_values_in_the_order_asked(self) -> None:
        with patch.dict(os.environ, {"FIRST": "one", "SECOND": "two"}, clear=True):
            self.assertEqual(read_environment_variables("SECOND", "FIRST"), ["two", "one"])

    def test_names_the_variables_that_are_missing_or_empty(self) -> None:
        message = "missing environment variables: SECOND, THIRD"
        environment = {"FIRST": "one", "SECOND": ""}
        with patch.dict(os.environ, environment, clear=True), self.assertRaisesRegex(ValueError, message):
            read_environment_variables("FIRST", "SECOND", "THIRD")
