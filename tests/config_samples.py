CONFIG = """
data_dir = "data"

[chat]
digest_instructions_file = "chat-digest.md"

[speech]
digest_instructions_file = "speech-digest.md"

[notes]
instructions_file = "notes.md"

[answer]
instructions_file = "instructions.md"

[[channels]]
name = "alice"
url = "https://www.twitch.tv/alice_tv"
knowledge_files = ["alice.md"]
timezone = "Europe/Amsterdam"
"""
