from pathlib import Path

from wyndis_ai.config import Channel, Config
from wyndis_ai.prompt import Prompt, PromptComposer, Question
from wyndis_ai.segments import Segments


def compose_channel_prompt(config: Config, channel: Channel, chat_block_ends: list[int], question: Question) -> Prompt:
    composer = PromptComposer(
        instructions=Path(config.instructions_file).read_text("utf-8").strip(),
        knowledge=[Path(file).read_text("utf-8").strip() for file in channel.knowledge_files],
        timezone=channel.zone_info,
        max_digest_characters=config.max_digest_characters,
    )
    segments = Segments(Path(config.data_dir) / channel.name)
    chat_digests = segments.chat_digests(question.asked_at)
    chat_messages = segments.live_chat_messages(question.asked_at)
    return composer.compose(chat_digests, chat_messages, chat_block_ends, question)
