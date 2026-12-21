import logging
from pathlib import Path

_LOG = logging.getLogger(__name__)


def partial_file_for(file: Path) -> Path:
    """A dot file beside the file, so a state never counts it among its files."""
    return file.with_name(f".{file.name}.partial")


def write_in_one_rename(file: Path, content: bytes) -> None:
    """Writes the whole content beside the file and renames it into place, creating the folder if need be."""
    file.parent.mkdir(parents=True, exist_ok=True)
    partial = partial_file_for(file)
    partial.write_bytes(content)
    partial.replace(file)


def read_text(file: Path) -> str:
    """The file's text, empty for a missing file; bytes that are not UTF-8 read as replacement characters, with a
    warning, since anyone may have edited the file."""
    try:
        content = file.read_bytes()
    except FileNotFoundError:
        return ""
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError as error:
        _LOG.warning("%s: reading with replacement characters: %s", file, error)
        return content.decode("utf-8", errors="replace")
