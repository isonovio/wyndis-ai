import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from wyndis_ai.answer.community_prompt import CommunityPromptComposer
from wyndis_ai.answer.log import AnswerLog, AnswerRecord, ModelResponse
from wyndis_ai.answer.prompt import Question
from wyndis_ai.answer.reply import sanitise_for_chat
from wyndis_ai.client.claude import Claude, ClaudeError, ClaudeResponse
from wyndis_ai.client.claude_cache import CacheKeeper
from wyndis_ai.client.nightbot import Nightbot, NightbotError
from wyndis_ai.client.stream_watch import StreamState, StreamWatch
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.core.twitch_user import TwitchUser

_LOG = logging.getLogger(__name__)


def _to_log(response: ClaudeResponse) -> ModelResponse:
    return ModelResponse(
        text=response.text,
        model=response.model,
        stop_reason=response.stop_reason,
        uncached_input_tokens=response.uncached_input_tokens,
        cache_read_tokens=response.cache_read_tokens,
        cache_write_tokens=response.cache_write_tokens,
        output_tokens=response.output_tokens,
    )


@dataclass(frozen=True)
class AnswerService:
    """Answers the questions of one community; the daily limit counts the answers of every channel in the log."""

    community: Community
    stream_watches: list[StreamWatch]
    prompt_composer: CommunityPromptComposer
    claude: Claude
    cache_keeper: CacheKeeper
    nightbot: Nightbot
    answer_log: AnswerLog
    max_answers_per_day: int

    async def answer(self, channel: Channel, asker: TwitchUser, question_text: str, response_url: str) -> None:
        question = Question(channel, asker, question_text, datetime.now(UTC))
        if self.answer_log.count_on(question.asked_at.date()) >= self.max_answers_per_day:
            _LOG.warning("%s: daily limit of %s answers reached", channel.name, self.max_answers_per_day)
            return
        response, chat_message, error = await self._answer_in_chat(question, response_url)
        self.answer_log.append(
            AnswerRecord(
                asked_at=question.asked_at,
                channel=channel.name,
                asker=asker,
                question=question_text,
                response=_to_log(response) if response else None,
                chat_message=chat_message,
                error=error,
            )
        )

    async def _answer_in_chat(
        self, question: Question, response_url: str
    ) -> tuple[ClaudeResponse | None, str, str | None]:
        stream_states: dict[str, StreamState] = {watch.login: watch.state for watch in self.stream_watches}
        prompt = self.prompt_composer.compose(question, stream_states)
        response, chat_message = None, ""
        try:
            response = await self.claude.send_message(
                system_blocks=prompt.system_blocks,
                cached_user_blocks=prompt.context_blocks,
                uncached_user_block=prompt.question_block,
            )
            self.cache_keeper.keep(prompt.system_blocks, prompt.context_blocks, question.asked_at)
            chat_message = sanitise_for_chat(response.text, prompt.trusted_texts)
            if chat_message:
                await self.nightbot.post_chat_message(response_url, chat_message)
        except (ClaudeError, NightbotError) as failure:
            _LOG.warning("%s: no answer posted: %s", question.channel.name, failure)
            return response, chat_message, str(failure)
        return response, chat_message, None
