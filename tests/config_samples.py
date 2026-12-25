from pathlib import Path

CONFIG = """
[chat]
digest_instructions_file = "chat-digest.md"

[speech]
digest_instructions_file = "speech-digest.md"

[notes]
instructions_file = "notes.md"

[answer]
instructions_file = "instructions.md"

[[communities]]
name = "friends"
channels = [{ name = "alice", url = "https://www.twitch.tv/alice_tv" }]
knowledge_files = ["friends.md"]
timezone = "Europe/Amsterdam"
"""


def write_config(state_root: Path, config: str = CONFIG) -> Path:
    """A configuration in the folder of its state, with every file it names, whose text is its name."""
    state_root.mkdir(parents=True, exist_ok=True)
    for name in ("instructions.md", "chat-digest.md", "speech-digest.md", "notes.md", "friends.md"):
        (state_root / name).write_text(name, "utf-8")
    config_file = state_root / "config.toml"
    config_file.write_text(config, "utf-8")
    return config_file
