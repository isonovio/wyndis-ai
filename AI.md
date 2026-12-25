# Wyndis AI

Backend for a Twitch chat bot. A viewer types Nightbot's `!ai <question>` and gets one chat line
back, written by Claude from layered context: instructions, what the channels' own people wrote down
about them, reference material such as a web page, digests of past chat and speech, notes about the
community and its viewers, and the chat and speech since the last digest.

It is one Python process on one Fly machine, app `wyndis-ai` in `ams`. It records every channel in
its configuration all the time and answers questions from any of them.

This file holds what the code does not say: how the parts fit together, the rules that several of
them rely on, why it is built this way, what was tried and dropped, and how the outside services
behave. It repeats no signatures, settings or defaults, keeps no log of runs or edits, and holds no
private information. Rewrite the affected part when something changes.

## Getting started

- `mise trust && mise install`, then `uv sync`. mise pins Python and uv.
- `mise run test` runs the tests, Ruff's lint and format checks, pyright and the layer contract.
  Keep all five clean.
- `uv run wyndis-ai --help` lists the commands. `replay` prints the prompt a question would produce,
  now or at a past moment, and with `--send` also asks the model, which costs money. `check` tells
  whether a configuration is valid. `transcribe` prints what the transcription provider hears in a
  file, the way to try decoding settings or another provider. `changes` and `merge` serve `ai-data`.
- `run` is the service. It writes to the state its configuration is in, so try it on a copy and
  never on `ai-data`. It stops with a message that names the variables it lacks, except for a
  missing Claude key, which shows only at the first request. `.env.example` lists them all. A copy
  named `.env` serves `uv run --env-file .env`.

## Layout

`src/wyndis_ai` is layered: a module imports only from its own layer or a lower one, and packages in
one layer never import each other. The contract is in `pyproject.toml`. Lowest first:

- `utils`: text helpers for prompts and replies. `core`: the community, its channels and the Twitch
  user.
- `client`: the outside world, one module for each program or service, and each service with one
  error type of its own. They know nothing of segments or prompts. Only `claude` imports the
  Anthropic SDK and only `object_storage` imports obstore. `transcription` is what the rest sees of
  speech-to-text and names no provider; `cloudflare_whisper` is the one in use.
- `state`: the state folder, its lock, its backup, its retention, and merges into it.
- `streams`: what Twitch last said about each channel's stream. The closing rules, the cache and the
  answers all ask the one `CommunityStreams` of their community.
- `journal`: segments of timestamped entries, the digest of each, and the loop that closes and
  digests them, the same for chat and speech. `records`: the line format of each. `notes`: dated
  statements. `sources`: the files and web pages a prompt is given.
- `chat` and `speech` record and digest their source, `answer` turns a question into a chat line,
  and `alerts` posts warnings to Discord.
- `server`: the HTTP endpoint. `config`: the whole configuration file. `assembly`: builds everything
  from it. `supervisor`: runs the jobs. `cli`: one module for each command.
- `assembly.clients` alone opens the services on the network and chooses the speech-to-text
  provider. It builds each on first use, so a command needs the credentials only of what it uses,
  and a missing one is met after the alerts have started.

The class for a table of the configuration is in the package that uses it, defaults included.

## The state

Everything kept across restarts is in one folder, `/app/data/state` on the machine. There is no
database. The private `ai-data` repository beside this one holds the part of it that people edit.

| Path | What it holds |
|---|---|
| `config.toml` | The settings. A file it names is a path in this folder. |
| `prompts/` | Instructions and channel notes, read anew each time they are used. |
| `chat/<community>/<channel>/segments/<UTC start>.jsonl` | Chat as chat-downloader wrote it. The newest file is the open one. |
| `chat/<community>/<channel>/digest.md` | One entry for each digested segment worth keeping, oldest first, a blank line between them. The first line of an entry is its period. |
| `chat/<community>/<channel>/digested-until.txt` | The name of the last segment digested. |
| `speech/<community>/<channel>/` | The same three for speech, a line for each utterance. |
| `notes/<community>/community.md` | Dated statements about the community as a whole. |
| `notes/<community>/viewers/<login>-<Twitch ID>.md` | Dated statements about one viewer, under the login they had when the file was made. |
| `answers/<UTC day>.jsonl` | Each question, the model's unfiltered reply, its tokens, what was posted and any error. |
| `web-mirror/` | The last good copy of each web page, named by its address. |
| `.state.lock`, `.deleted/<path>`, `.<name>.partial` | Bookkeeping: never listed, backed up or merged. |

The rules for every file in it:

- In code a `Path` on disk is a `file` or a `folder`, and a string that names a place inside the
  state is a `path`. No part of a valid path is empty or starts with a dot.
- Where each folder lies is decided in `assembly.state` alone. The code that owns a folder gets a
  `Folder` and not the whole state.
- Whoever rewrites a file another process may edit holds the state's lock from the read to the
  rename, and replaces the file in one rename. Segments and the answer log are only appended to,
  without the lock.
- A file is deleted on purpose only through `State.delete`, which records it, so that the backup
  deletes its copy and no restore brings it back.
- Anyone may have edited a file, so readers skip what they cannot use, with a warning.

## Design

### Request path

1. Nightbot calls `/api/nightbot/ai` of the public API, `wyndis-api` in a repository of its own,
   with a secret key in the URL, since nothing else proves that a request comes from Nightbot. The
   API hands the question to `POST /ask` here, waits for the 202 and answers Nightbot with one
   space, which shows nothing in chat.
2. This service replies 202, then composes the prompt, asks the model, sanitises the answer and
   posts it to the response URL that Nightbot gave.

The endpoint has no authentication: it has no public address, and only apps of the same Fly
organization reach it. Never give it an `[http_service]` without adding some. The body of `/ask` is
a contract with `wyndis-api`.

The answer log is also the daily limit, one for all communities. Failed attempts count, since they
may have cost money; refused questions are not logged.

### Communities

Channels with largely the same viewers form a community. Each channel records and digests its own
chat and speech, since they say what happened on that stream. Knowledge, references, notes,
timezone, prompt and cache belong to the community, so a question in one channel can be about
another. A viewer has the same Twitch ID everywhere, so all its channels write to the same notes.

### Recording and closing

- A child process for each channel appends chat to the open segment, live or offline. Starting a new
  segment is what closes the one before, so nothing is ever renamed.
- The open segment is closed when three things hold: every channel of the community is offline, the
  segment's first entry is from before its own channel went offline, and its last entry is older
  than the quiet period. One rule serves chat and speech.
- So each source is digested once a stream. What is typed after a stream waits, word for word in the
  prompt, until the next stream has ended, and days without a stream cost nothing unless someone
  asks. Closing whenever an offline channel was quiet was dropped: a message an hour then cost two
  requests, worth keeping or not.
- The rule waits for all channels because a new digest changes the prompt they share, and the next
  question would pay for most of it again.
- Twitch's API is asked once a minute whether a channel is live; asking through Streamlink would be
  a process of about 70 MB each time. While it cannot be asked its last answer stands, and before
  its first answer nothing closes, so an outage closes nothing during a stream. When a channel went
  offline is not stored: after a restart it counts from the first answer, which can cost one early
  digest.
- Closing restarts chat-downloader, which holds its file open. The second or two of chat lost falls
  in quiet, offline time.
- Segments are digested in order. A failed model call files nothing and leaves that segment and the
  later ones for the next check. The statements are filed first and the segment is marked last;
  after a crash in between, the step repeats with the filed statements in the model's view.

### Memory

Three layers: the live chat and speech word for word, a digest for each channel and source, and the
notes of the community.

- The digest is the log of what happened lately. Its value fades, so only the newest entries that
  fit a budget reach the prompt. The notes hold what lasts: what viewers say about themselves, and
  the jokes, traditions and repeated questions of the community.
- Both are written straight from a closed segment, without the chat a moderator removed. Notes are
  not derived from the digest, or a fact would pass through two summaries. They come from chat
  alone, since a transcript of speech does not say who spoke.
- Notes are only appended to, one dated line for each statement, so nothing drifts. They are not
  rewritten on a timer, which would let planted claims settle.
- The model returns a viewer or nobody, a time and a statement; code does the filing. It drops a
  statement timed outside the segment, or about a viewer who did not write in it. The model never
  names a file, or anyone could write into another viewer's notes by claiming to be them.
- A viewer is their Twitch ID. After a change of name the file stays and code adds a `now goes by`
  line. Whoever says they used to be another account gets that noted as something they said.
- Notes about a viewer are never trimmed: a birthday told once must outlive a hundred newer lines.
  Notes about the community have no natural bound, so readers get only the newest that fit a budget.
  The model that writes new ones sees no more than that, so a joke still alive is written down again
  once its old line has dropped out. Filing jokes by topic was dropped, as topics only add up. What
  must never drop out belongs in the channel notes.
- Two channels of a community must not update the notes at once, or each would write what the other
  is adding. They share one `Notes`, whose `update_lock` is held from reading for the request until
  the statements are filed.
- Privacy rule, for every prompt: birthdays, countries or regions of residence and minor ailments
  may be kept. Precise addresses, phone and ID numbers, passwords, payment details and serious
  medical details never are, and the notes also leave out the age of anyone under 18. A personal
  detail about someone that came from another person is not passed on. A light-hearted rumour or
  joke may be, told as what chat said at its date and never as a fact, unless it could hurt the
  person it is about. A prompt is best effort, so a filter also removes email addresses and long
  numbers from digests, statements and answers.
- The bot may use what it knows about a viewer to be friendly, but does not recite it to others.
  That is the assistant's default, not yet confirmed by the user.
- Retention deletes a digested segment, and a finished day of the answer log, once its time is over.
  Digests and notes stay, and so does a segment that could not be digested. There is no command to
  forget a viewer: their notes file is deleted by hand in `ai-data`.

### Speech

- Streamlink waits for each channel to stream and writes its audio. The audio is cut by the clock
  into chunks, each sent to the transcriber as it is, so the image needs no ffmpeg. No audio is
  kept, and a chunk whose transcription fails is lost.
- An entry's time is when its audio reached the service, which is later than it was said by the
  stream's delay. Words at a cut can be lost, about 1 in 70 on a sample, far fewer than are
  misheard. The prompt shows one line a minute; a line for each utterance took half as many tokens
  again.
- The voice-activity filter is on, because without it Whisper writes "Thank you." for silence and
  gives a different text on each try.
- The streamers switch between English and Dutch, and Whisper writes a chunk in one language. Set to
  English alone it turns Dutch into fluent, sometimes wrong English, which nobody can notice later.
  The made-up mixed sample in the initial prompt keeps most of the Dutch. Detecting the language
  does not help: it chose English for every mixed chunk.
- Speech is as untrusted as chat, since it carries teammates, videos and donations read aloud. It
  also gets names wrong, and says nothing of what is on screen. The instructions tell the model so.

### Sources

- A source is a path in the state or an `https://` address. `knowledge_files` are part of the
  instructions and go into every prompt. `reference_files` go into the answer prompt only, as facts
  to use and nothing to follow, since nobody reads a page before the model does.
- A job copies each web page into the mirror and keeps the last good copy when a fetch fails. A page
  never fetched yet is left out of the prompt.
- The archive site's `/summary.txt` is such a reference: every match and news item, one a line. It
  goes in whole, as a viewer may ask about any match. Its first line holds its build date, so it
  changes the prompt once for each deploy of that site.

### Prompt

The docstring of `PromptComposer.compose` shows the whole shape. What it is built for:

- The cached part is the same bytes whichever channel a question comes from and whoever asks. All
  that differs, such as the asker, the time and what is live, is in the question block, which is
  never cached. Order runs from what changes least to what changes most.
- Claude's cache matches whole blocks, so the live chat and speech are split into blocks that are
  never rewritten. Each question ends a block at the number of entries it saw, and what has come
  since is the newest block. Splitting is by count and not by time, since speech arrives up to a
  minute late; lines are therefore in order of time within a block only.
- The ends are kept in memory. They start over after a restart, when a first live segment is
  digested and when a channel's first speech appears.
- What a moderator removed is an entry of its own where it arrives, and the removed text stays in
  the prompt, with the instruction to answer as if it had never been seen. Erasing it from blocks
  already sent was dropped: it rewrote the whole prompt each time.
- Every viewer's notes go in for every question. Choosing among them was dropped: that part differed
  between askers, so it was never cached. The asker's notes are found by Twitch ID in code, and the
  question block names their heading or says `none`, so nobody is taken for the former owner of a
  login. Everyone else is matched by name, by the model.
- A `<` in any text from outside is written as `&lt;`, so it cannot open or close a tag. A stream
  title is written by whoever may edit the channel, so it is data too.
- Composing is pure once the files are read, so `replay` can show a past moment. It reads the
  digests and notes of today, and says `unknown` for the streams.

### Reply

- One chat line of at most 400 characters, Nightbot's limit. The sanitiser enforces what the
  instructions ask for: no line breaks or control characters, no leading `/`, `.` or `!` that would
  make it a command, and no `$(` that Nightbot might expand.
- A link, an email address or a long number survives only when a trusted text contains it: the
  instructions, the knowledge and the references, never chat, speech, digests or notes.
- Words joined by a dot are a link only with `http`, `www`, a slash or one of a short list of
  endings. Counting them all cost names such as `Skin.Club` and words around a full stop without a
  space. The price is that a bare address with an ending outside the list, such as `.club`, passes.
- The response URL lets anyone who has it post in the chat, so the client posts only to Nightbot's
  own address and no error names the URL.

### Model

- One request for each question, without tools. Letting the model look things up was dropped: each
  lookup is seconds and another read of the prompt, and a bot without tools cannot be made to act by
  what chat types.
- Each table that names instructions has its own Claude settings, which must name a model, since one
  default for all would silently replace the table's own. Answers default to a Sonnet and digests
  and notes to an Opus. On 52 questions the two answered alike. Over the same twelve digests Sonnet
  5.6 left out 35 things and got 7 wrong, against 11 and 3 for Opus 5.6, and what a digest misses no
  later answer can know. Haiku 5.5 left out 58 and got 44 wrong.
- Two prefixes are cached, the system blocks and the context blocks, for an hour instead of the
  usual five minutes. A write costs twice the input price and a read a twentieth of it, and every
  read starts the hour again. While a channel is live the `CacheKeeper` reads the last prompt again
  before its hour ends.
- Only the statements use structured outputs. When a safety classifier declines a request, the API
  itself tries a fallback model.

### Cost

Measured or estimated in December 2026, for two channels that stream:

- The full prompt is about 133,500 tokens: 73,200 of digests, 41,200 of archive summary, 12,800 of
  notes and 6,300 of instructions and channel notes. A stream adds about 11,400 an hour of speech
  and 1,250 of chat.
- With answers from Sonnet 5.6, a question that finds nothing in the cache, such as the first after
  a restart or a quiet hour offline, costs about 55 cents, or 65 two hours into a stream. Each one
  after it costs about 2 cents. That holds for a test channel too, since it shares the prompt. Opus
  5.6 costs twice as much.
- The digests and notes of a stream cost about 40 cents on Opus 5.6. Transcription is about $4.50 a
  month for 150 hours, beside the $5 plan.
- A month of 34 streams comes to about $47 at 20 questions a stream and $103 at 100.

### Backup

- The disk is the only source of truth, and the bucket a copy of the state under the same paths. A
  change made in the bucket never reaches the service.
- Files whose size or time changed are uploaded on a timer and once more after every job has
  stopped. The manifest beside the state, `backup-manifest.json`, records what this disk last
  uploaded or restored; it is not uploaded.
- At start, before any job and even before the configuration can be read, whatever the bucket has
  and the disk lacks is downloaded. A file on the disk is never overwritten. A file missing from the
  disk without a deletion record therefore comes back, so moving a folder by hand needs a record in
  `.deleted/` for each old path.
- The service refuses to start on a disk that may lack what the bucket has: when a download fails,
  or when the bucket cannot be listed and this disk never finished a restore. It would otherwise
  start new files under the same names and upload them over the full ones. The platform restarts it
  until the restore works.

### Edits from `ai-data`

- `ai-data` pulls the state over `fly ssh`, and pushes edits as a folder of changes that `merge`
  applies on the machine. All changes are made or none: none when a file is no longer as it was
  pulled. The bot reads prompts, notes and digests when it needs them; only a new `config.toml`
  needs a restart.
- Sending edits through the bucket was dropped: every push would need a restart, and a rule for when
  the bucket's copy wins.
- `ai-data` and the code name some of the same things, so change them together: the tags and marks
  in the prompts, the 400 characters, the `NOTHING` reply of a digest and the shape of a statement.

### Running

- Every job runs until it is cancelled, and all are treated alike: if one fails the process ends and
  the platform restarts it. On a stop signal each cleans up after itself, the captures by
  interrupting their child process and the server by finishing what is in progress, for at most 3
  seconds.
- The alerts start first and stop last, so they report a refused start, a crash and the last upload.
  Until the configuration is read there are none, and a failure shows only in the log.
- An alert is told apart by its place in the code and not by its text, so the same failure on two
  channels is one alert, which names the later one.
- `fly.toml` gives the process a minute to stop, which bounds the last upload. The volume grows by
  itself. The first deploy was made by hand with one machine; since then CI deploys every push to
  `main` that passes the tests.
- The image build fails unless the service, Streamlink and chat-downloader start. Python and uv have
  the same versions in the `Dockerfile` and in `mise.toml`, so change them together.

### Tests

One file for each module, and no test reaches the network: HTTP clients get a mock transport,
storage is in memory, and `test_supervisor` hands the service a stand-in for `Clients`.
`test_process` runs real child processes. `tests/fixtures/chat.jsonl` holds real lines of
chat-downloader with the names, IDs and texts replaced.

## Outside services

What the code relies on, from the documentation or seen in December 2026.

- **Nightbot** sends `Nightbot-Response-Url`, `Nightbot-User` (absent for a timer) and
  `Nightbot-Channel`. The response URL takes one `message` of at most 400 characters every 5
  seconds, without authentication. How long it stays valid is not documented; six seconds was fine.
- **Twitch** lists a stream only while it is live, with an empty category when none is set. The app
  token lasts about 58 days and is renewed when Twitch refuses it with a 401.
- **chat-downloader 0.2.8** writes a message within 4 seconds, stays connected to an offline channel
  and exits within a second of SIGINT. A line is 0.5 to 1.5 KB, mostly image addresses, about 35
  times what the prompt shows of it. A deleted message stays, and a `delete_message` line with its
  `target_message_id` follows, however much later. A ban or timeout is one `ban_user` line with the
  viewer in `author.target_id`, and a cleared chat one `clear_chat` line; these two were seen only
  by running its parser on raw events.
- **Streamlink 8.6** with `--retry-streams` waits for an offline channel, writes MPEG-TS in packets
  of 188 bytes, skips ads by itself and exits when the stream ends.
- **Cloudflare Whisper** takes a chunk of MPEG-TS cut at any packet. With the filter, a chunk of 30
  seconds takes about 3 seconds, 9 at the longest. The whole duration is billed, $0.0005 a minute.
  The free allowance covers about 3.6 hours a day and every request after it gets a 429 until 00:00
  UTC, so the account has the paid plan. The token needs `Workers AI - Read` and
  `Workers AI - Edit`. Cloudflare was chosen as the only fast provider that takes both the filter
  and `condition_on_previous_text`. It has only `large-v3-turbo`, which differed from `large-v3` in
  about one word in ten of plain talk and in a third or more during a match, neither plainly better.
  Groq has `large-v3`.
- **Claude's cache** takes at most 4 breakpoints. A request with `max_tokens` 0 generates nothing
  and still restarts the hour, tried 105 minutes after the write. Structured outputs reject length
  and number limits in the schema, so code checks those, and a refusal or `max_tokens` can end a
  reply that does not fit the schema. Thinking counts towards `max_tokens`. `claude-opus-5-6` works
  only on an account whose requests Anthropic keeps for 30 days.
- **Anthropic SDK 2.23** raises a `TypeError` for missing credentials, not an `AnthropicError`.
- **Tigris** takes requests only at the bucket's own host for a new bucket, never with the bucket in
  the path, and a bucket name must not hold a dot. The region is `auto`. `fly storage create` sets
  the four variables on the app.
- **obstore 0.12** sends a request for a bucket's own host to the endpoint as given, so the bucket
  must already be in it. The `AWS_ENDPOINT_URL_S3` variable outranks an `endpoint` passed in code,
  but not `aws_endpoint_url_s3`. A missing object is a `FileNotFoundError`. It tries 10 times before
  it fails. `AWS_ALLOW_HTTP=true` lets it use a local S3 server for a trial.
- **Hypercorn 0.18** leaves the signal handlers alone when it is given a `shutdown_trigger`.
  Cancelling it stops it as gracefully as the trigger would, waiting at most 3 seconds.
- **httpx2** follows no redirect unless told to, and logs the address of every request at INFO.
- **Fly**: apps of one organization reach each other at `<app>.internal`. Processes on separate
  machines cannot share a volume. Of the machine's 512 MB, each channel takes about 60 for
  Streamlink and chat-downloader while it is offline, and more while it streams.

## Conventions

- Default to no comments. A function that composes a prompt, or the request that carries one, has a
  docstring that shows the final shape, with `{placeholders}`, `…` for more of the same and `---`
  between blocks, and no prose.
- Module-internal names carry a leading underscore. Inputs are typed at the boundary with msgspec.
  Where code tells the variants of a type apart it uses `match` with one case for each, so that
  pyright reports a missing one.
- Shorten a long call with constants or helpers rather than `# fmt: skip`.
- A failure is logged once, by the code that handles it: a WARNING when something is lost or will be
  tried again, an ERROR when someone has to act. INFO is for rare changes, such as a channel going
  live or a segment digested. A routine success is silent.
- Every line about a channel, a file or a web page names it. No line holds chat, speech, a model's
  words or an address that works as a key. Libraries log from WARNING up for that reason.
