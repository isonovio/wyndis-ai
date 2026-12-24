from wyndis_ai.cli.failures import a_failure_ends_the_command
from wyndis_ai.cli.options import ConfigFile
from wyndis_ai.config import load_config


def check(config_file: ConfigFile) -> None:
    """Fail unless every setting is valid and every file it names is there."""
    with a_failure_ends_the_command(OSError, ValueError):
        load_config(config_file)
