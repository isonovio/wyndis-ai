from pathlib import Path


def partial_file_for(file: Path) -> Path:
    return file.with_name(f".{file.name}.partial")


def write_in_one_rename(file: Path, content: bytes) -> None:
    partial = partial_file_for(file)
    partial.write_bytes(content)
    partial.replace(file)
