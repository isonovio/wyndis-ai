# Wyndis AI

Backend for a Twitch chat bot. A viewer calls a Nightbot `!ai` command and gets one chat line back,
written by a model that sees layered context: instructions, a community's knowledge, reference
material such as the text of a web page, digests of past chat and speech, notes about the community
and its viewers, and chat and speech since the last digest. Keep this file a description of the
current state with no private information; rewrite affected sections when the code changes.

## Status

The whole service runs locally with `run`: chat capture, consolidation into digests and the HTTP
endpoint that answers questions. It has captured a live channel and answered a question sent over
HTTP with a real model call, and on a test channel it has closed quiet segments, digested them and
answered from the digests. It is deployed on Fly as app `wyndis-ai`, where CI deploys every push to
`main` that passes the tests, and captures the channels in its configuration. `!ai` works end to end
on the test channel, from Nightbot through `wyndis-api` to an answer in chat; it is not turned on in
the other two yet. The configuration, the prompts and everything the service remembers are one
folder, the state, which the private `ai-data` repository beside this one holds a copy of. With a
`[backup]` table the service also mirrors the state to an object storage bucket and restores at
start what the disk lacks, refusing to start when it cannot. The whole service has run that way
against a local S3 server, and the backup on its own, without the rest of the service, against a
real Tigris bucket. The bot's memory is built: a digest file per channel and dated notes,
both written when a segment closes. The tasks of `ai-data` bring them into git and merge edits of
all of it back into the running service's state. A community's knowledge and reference files may
be web addresses: the service keeps a local copy of each page in the state, and the prompts read it
as they read any file, which has run against the archive site with a real model call.
Speech has begun: a transcription client for Cloudflare's hosted Whisper sits behind an
interface that names no provider, with settings chosen on a sample of eight minutes, and a
capture turns a channel's audio into timestamped entries. The service runs the capture for
every channel and, once a stream has ended, closes its speech and writes one digest entry
for it into the channel's speech digest, as it does for chat. The digest instructions have
been tried with a real model on two transcripts of the channels. The answer prompt reads
both: the speech digests in a block of their own, and what has been said since in one
timeline with live chat. The whole service has run on another streamer's live channel: it
answered questions from the speech and chat, and once the stream ended it closed the speech
and digested it.
`TODO.md` lists the remaining steps in order. The Design section records what
was agreed before any module existed; as each module lands, rewrite its part to describe the
code.

## Getting started

- Tooling: mise pins Python and uv (`mise.toml`); uv manages dependencies (`pyproject.toml`, `uv.lock`).
- `mise trust && mise install`, then `uv sync`.
- `mise run test`: unittest, Ruff lint, Ruff format check, pyright and the layer contract
  (`lint-imports`). Keep all five clean.
- `uv run wyndis-ai replay --config ../ai-data/state/config.toml --channel <name> [--at <moment>]
  [--asker <name>] [--asker-id <Twitch ID>] "<question>"` prints the prompt that question would
  produce, from the state the file is in. `--at` is ISO 8601, read in the channel's timezone when it
  has no offset, and defaults to now. `python -m wyndis_ai` also works.
- `uv run wyndis-ai run --config data/state/config.toml` runs the service until SIGINT or SIGTERM.
  It writes to the state the file is in, so try it on a copy and not on `ai-data`. It needs the same
  Claude API credentials as `--send`, the variables listed under `cloudflare_whisper` and `twitch`
  below and, with a `[backup]` or an `[alerts]` table, those under `object_storage` and `discord`;
  without them it stops with a message that names the missing ones.
- `--send` also sends the prompt to the model and prints the answer and token usage. It needs
  Claude API credentials: an `ant auth login` profile or `ANTHROPIC_API_KEY`.
- `uv run wyndis-ai check --config <file>` says nothing when every setting is valid and every file
  it names is in its folder, and fails with a message otherwise.
- `uv run wyndis-ai transcribe <audio file>` prints what the transcription provider hears in
  the file, one utterance a line after its start in seconds. It needs the two variables listed
  under `cloudflare_whisper` below. It is the way to try decoding settings on a real chunk
  and to compare providers on the same audio.

## Layout

`src/wyndis_ai` package (uv_build backend). It is layered, and a module imports only from its own
layer or lower ones. Lowest first: `utils`, text helpers for prompts and replies; `core`, the
community and the Twitch user; `client`, the outside world; `state`, the state folder with its
paths, lock and file helpers, its backup, its retention and merges into it; `journal`, `notes`,
`records` and `sources`, the file structures the bot remembers in, the lines written into its
segments and the files its prompts are given, web pages included; the services `chat`, `speech` and
`answer`; then `server`, whose `ask` route sits above its generic `http` module, then `config`,
`assembly`, `supervisor` and `cli`, each above the one before. Packages in one layer never import
each other. `lint-imports` checks this in `mise run test`, with the contract in `pyproject.toml`.
Each layer owns the config class for its own table; `journal` owns the one that `[chat]` and
`[speech]` share.

### `utils`: text helpers for prompts and replies

- `budget`: `newest_within(texts, max_characters)` is the last of the texts that together fit, in
  their order.
- `escaping`: `escape_tags(text)` writes `<` as `&lt;`, so text that comes from chat cannot close or
  open the tags that frame it in a prompt.
- `redaction`: `remove_emails_and_long_numbers(text, allowed_texts)` is pure. It replaces with
  `[removed]` every email address and every long number: 7 or more digits in a row; 9 or more digits
  in groups joined by a space, dot or dash when one group has 3 or more, which covers phone and card
  numbers; and five or more pairs of digits joined by one same separator. A detail that one of the
  allowed texts contains stays. Dates, times, scores, runs of scores and digits inside a name are
  left alone.

### `core`: the community and the Twitch user

- `community`: `Community` is one `[[communities]]` entry, channels with largely the same viewers
  and what they have in common: `name` (`[A-Za-z0-9_]+`), `channels` (at least one),
  `knowledge_files` (at least one source, for every prompt), `reference_files` (sources for the
  answer prompt only) and `timezone` (IANA name). `zone_info` is the `ZoneInfo` and `sources` both
  lists in order. `Channel` is one `[[communities.channels]]` entry: `name`, `url`
  (`https://www.twitch.tv/<login>`) and `twitch_login`, the lower-case login from the URL. A source
  is a path in the state, or the `https://` address of a web page without spaces, quotes or angle
  brackets; a source with any other `://` is refused, and `is_web_address(source)` is whether it
  starts with `https://`. Reading a source is not done here but by `sources.reader`.
- `twitch_user`: `TwitchUser` is an account: `id`, which stays the same when it is renamed, `name`,
  the login, and `display_name`, the name shown in chat. It is the author of a chat message and the
  asker of a question, and `wyndis-api` sends the same three fields. A `Viewer` in the notes is not
  one: it is read back from the name of a notes file, which holds no display name.

### `client`: external programs and services

They know nothing of segments, channels or prompts.

- `process`: `run_child_process(*command)` starts the child in its own session and returns its
  exit code. When the awaiting task is cancelled it sends SIGINT, then kills the child if it
  has not exited after 10 s. `child_process_output(*command)` is a context that gives the
  child's output as a stream while it runs, and stops the child in the same way on leaving.
- `chat_downloader`: `download_chat(channel_url, output_file)` runs chat-downloader's JSONL
  writer (`--overwrite=false --message_groups=all --quiet`) until it exits.
- `streamlink`: `audio_stream(channel_url)` is a context that runs `streamlink --no-config --stdout
  --retry-streams 60 <url> audio_only`: Streamlink waits for the channel to stream, asking once a
  minute, writes the audio as MPEG-TS and exits when the stream ends. The context gives an
  `AudioStream`. Its `read_chunk(seconds)` waits for audio and then returns an
  `AudioChunk(started_at, mpeg_ts)`: the whole 188-byte packets that arrive within the time, stamped
  with the moment the first of them was read. A packet cut off at the end opens the next chunk. It
  returns `None` once the stream has ended. Leaving the context stops Streamlink.
- `claude`: the only module that imports the Anthropic SDK. `ClaudeConfig` is a `model` and an
  `effort`, the `claude` table that every owner of a request to Claude has inside its own.
  `Claude.from_environment(config)` builds the client from the machine's credentials;
  `send_message(system_blocks, cached_user_blocks, uncached_user_block)` returns a `ClaudeResponse`:
  the text, the model that served it, the stop reason and the token counts (uncached input, cache
  read, cache write, output). The last system block and the last cached user block each end a cached
  prefix that is kept for one hour. Given a `reply_schema`, it asks the API to hold the reply to
  that JSON schema, and the text is then a JSON document. `refresh_cache(system_blocks,
  cached_user_blocks)` sends the same blocks with `max_tokens` 0, which restarts their hour,
  `CACHE_LIFETIME`, without a reply. Every SDK failure, missing credentials included, is raised as
  `ClaudeError`.
- `claude_cache`: `CacheKeeper(name, claude, is_wanted)` keeps the last blocks it was given in
  Claude's cache for as long as `is_wanted()` says so; it knows nothing of channels or prompts, and
  the name is only for its warnings. `keep(system_blocks, cached_user_blocks, read_at)` replaces
  them, and `keep_refreshing()` looks once a minute: in the last ten minutes of their hour it reads
  wanted blocks again with `refresh_cache`, and it forgets them once the hour is over. A failure is
  tried again at each check in between. It sends the very blocks it was given, so it only reads.
- `nightbot`: `Nightbot(http).post_chat_message(response_url, message)` POSTs the message as a form
  field. It refuses any URL outside `https://api.nightbot.tv/1/channel/send/`, and raises
  `NightbotError` for that, for an error status and for a failed connection. No error names the URL,
  since anyone who has it can post in the chat.
- `discord`: `DiscordWebhook(http, url).post(text)` posts in the one channel the webhook belongs to,
  cut to Discord's 2,000 characters, without link previews and without notifying anyone it mentions;
  `from_environment(http)` reads `DISCORD_WEBHOOK_URL`. An error status and a failed connection are
  each a `DiscordError`. Neither it nor the client's text form names the address, since anyone who
  has it can post.
- `twitch`: `Twitch(http, client_id, client_secret).live_stream(login)` returns the channel's
  `Stream(title, category, started_at)`, or `None` while it is offline; `from_environment(http)`
  reads `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET`. It gets an app access token with the
  credentials when it first needs one and again when Twitch refuses the one it has. A refusal, an
  unreadable reply and a failed connection are each a `TwitchError` on one line. The secret and the
  token are left out of the client's text form.
- `stream_watch`: `StreamWatch(login, twitch)` holds what Twitch last said about one channel.
  `keep_watching()` asks at once and then every minute. `state` is a `StreamState`: the `Stream` of
  a live channel, `offline`, or `unknown` before the first answer. `offline_since` is when the watch
  first saw the channel offline, anew after each stream, and None while it is live or unknown. A
  failed check is a warning and leaves the last answer in place. The first answer and each change
  between live and offline are logged.
- `web`: `Web(http).fetch_text(url)` returns the text of a page. It asks only for `https://`
  addresses, follows no redirect, and takes any `text/` type but `text/html`, so a site's
  error or fallback page is not mistaken for the text. The page must be UTF-8, not blank
  and at most 500,000 bytes, which it stops reading beyond. Every refusal and failure is
  raised as `WebError` with one line that starts with the address.
- `object_storage`: the only module that imports obstore. `ObjectStorage.from_environment()`
  builds an S3 client for Tigris from the four variables that `fly storage create` sets on an
  app (`BUCKET_NAME`, `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`), with
  region `auto`. It addresses the bucket by its own host, the bucket name put in front of
  the endpoint's host, because Tigris refuses a request that names the bucket in the path.
  `list_keys()` returns the key of every object in the bucket,
  `upload_file(file, key)` and `download_file(key, file)` move one file, and `delete(key)`
  removes one object; deleting a missing object is no error. A download writes
  straight into the file it is given, so a failed one leaves that file partial: give it a
  temporary path. Every storage failure, a missing object included, is raised as
  `ObjectStorageError` with a one-line message; a problem with the local file stays an
  `OSError`.
- `environment`: `read_environment_variables(*names)` returns their values in the order asked
  and raises `ValueError` naming those that are missing or empty.
- `transcription`: all that the rest of the service knows about speech-to-text, with no
  provider in it. `Transcriber` is the protocol: `transcribe(audio_file)` returns what is said
  in the file as `Utterance`s, in order, each a `start_seconds` counted from the start of the
  file and a `text`. A failed request is a `TranscriptionError`; a problem with the file stays
  an `OSError`. A provider is one module whose class has this method, so replacing the
  provider means writing such a class and building it in `assembly.speech.transcriber`, the one
  place where the provider is chosen.
- `cloudflare_whisper`: `CloudflareWhisper(http, account_id, api_token)` is the `Transcriber` for
  `whisper-large-v3-turbo` on Cloudflare Workers AI; `from_environment(http)` reads
  `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`. It posts the file in base64 with its decoding
  settings: English, with a made-up sample of speech that mixes English and Dutch as the initial
  prompt, no conditioning on previous text, which is whisper.cpp's `-mc 0`, and the voice-activity
  filter, so that silence, noise and music give no utterances. An utterance is a segment of the
  reply with its text trimmed, blank ones left out; a reply with text and no segments gives one
  utterance at the start. A reply that reports failure, an error status, an unreadable reply and a
  failed connection are each raised on one line, with the status first where there is one. The token
  is left out of the client's text form.

### `state`: the state folder, its backup, its retention and merges into it

- `folder`: `State(root)` is a folder that holds a program's state. It only resolves paths: how each
  file is read and written is up to the code that owns it. It holds two kinds of files. A state
  file is the program's data: it is named by its path, its place inside the root with `/`
  separators, and it is what `paths()` lists, the backup copies and a merge changes. A bookkeeping
  file is kept about the state files: the lock, the deletion records and the partial files, all dot
  files inside the root, and the backup's manifest beside it. In code a `Path` on disk is a `file`
  or a `folder` and a `str` place inside a state is a `path`, while a bookkeeping file is named by
  its role and never a bare `file`. `is_valid_path(path)` is false for a path with an empty part or
  a part that starts with a dot, which covers `..`, absolute paths and the dot files;
  `file_of(path)` returns the file of a valid path and raises `ValueError` for any other, and
  `path_of(file)` turns a file back into its path. `paths()` lists the state files, leaving out dot
  files. `folder(path)` returns a `Folder`, which the code that owns the files in it gets instead of
  the whole state: `Folder.root` is the folder on disk and `Folder.file(path)` resolves a path
  inside it by the same rules. `lock()` holds an exclusive `flock` on `<root>/.state.lock`, which
  every process on the same disk takes on the same file; it waits until the lock is free.
  `delete(path)` removes a file and records the deletion under `<root>/.deleted/<path>`;
  `deleted_paths()` lists the records and `forget_deletion(path)` removes one.
- `files`: helpers that the owners of files choose from. `write_in_one_rename(file, content)`
  creates the folder if need be, writes the content to `partial_file_for(file)`, the dot file
  `.<name>.partial` beside it, and renames that into place. `read_text(file)` returns a file's text,
  empty for a missing file; since anyone may have edited the file, bytes that are not UTF-8 read as
  replacement characters, with a warning, and a file rewritten from that text is valid UTF-8 again.
- `changes`: changes to a state from outside the service, carried in a folder.
  - `comparison`: `fingerprint_of(file)` is the SHA-256 of a file's content in hex, or None for a
    missing file. `compare(before, after)` sorts out the paths whose fingerprints differ between two
    maps into a `Difference`: the paths replaced, created and deleted.
  - `format`: `Changes` holds the fingerprint each path had before, None for a file that did not
    exist, and the content each is to have; a path without content is to be deleted. It is the only
    module that knows the folder: `fingerprints.json` maps the paths to their fingerprints and
    `files/<path>` holds the contents. `Changes.read(folder)` raises `ChangesError` when the
    fingerprints do not decode or do not list a file under `files/`. `Changes.write(folder)` creates
    the folder, which must not exist yet.
  - `write`: `write_changes(before, after, folder)` writes the changes that turn the files of the
    state at `before` into those of the state at `after`. Only the paths whose files differ are
    listed, and dot files on either side are left out, as `State.paths()` leaves them out.
  - `merge`: `merge(state, changes)` raises `MergeError`, naming the files and changing nothing,
    when a path is not a valid path, or, under the state's lock, when a file it changes has a
    fingerprint that differs from the one the changes found. Otherwise, still under the lock, it
    writes each replaced or created file in one rename and deletes the removed ones through
    `State.delete`. It returns the `Difference` it made. A file whose new content is the content it
    had is neither checked nor written, so the changes may carry every file, including ones the
    service has changed since. It knows nothing of what the files hold, so the readers skip what
    they cannot use, and nothing of the backup.
- `backup`: the state mirrored to a bucket, each file under its path as the object's key.
  - `manifest`: `FileStamp` is a file's size and modification time. `Manifest.load(location)` reads
    the manifest saved at `location`: its `stamps` map each path to the `FileStamp` the file had
    when it was last uploaded or restored. A missing manifest is empty, and an unreadable one is
    empty with a warning, which only costs uploading everything again. `unsynced(stamps)` returns
    the stamps that differ from the recorded ones; `record(path, stamp)` and `keep_only(paths)`
    change them, `forget(path)` drops one, and `save()` writes the manifest in one rename.
    `has_been_saved()` tells whether it is on disk, readable or not. The manifest lives outside the
    state it describes.
  - `service`: `BackupService` holds the `State`, the storage, the manifest and
    `seconds_between_uploads`, and never takes the lock. `upload_changed_files()` first carries out
    the recorded deletions: for each path whose file is still gone it deletes the object and forgets
    the path, and it then forgets the deletion either way, since a file written again after its
    deletion is simply uploaded. Then it uploads every unsynced file among the state's paths and
    records it with the stamp it had when scanned, so a file that grew during its upload is uploaded
    again next time; a file gone since it was listed or scanned is skipped.
    `restore_missing_files()` lists the bucket, forgets the manifest entries of objects that are
    gone, downloads every object whose key is a valid path with no file and no recorded deletion,
    through a partial file, and saves the manifest. It raises `ObjectStorageError` in the two cases
    the Backup design names: a download fails, or the bucket cannot be listed and the manifest has
    never been saved. With a saved manifest, a bucket that cannot be listed is logged as an error
    and nothing is restored. `keep_uploading()` sleeps and uploads. A failed upload or deletion is
    logged and left for a later pass.
  - `config`: `BackupConfig` is the `[backup]` table: `minutes_between_uploads`. The table being
    there is what turns the backup on.
- `retention`: the deletion of old files, one job for every kind of file.
  - `service`: `RetentionService(state, owners, time_to_keep)` knows nothing of what the files hold.
    An owner of files takes part by having `finished_files(moment)`, the `FileOwner` protocol: its
    files that were complete by the moment and that nothing reads any more. `delete_old_files(now)`
    asks each owner for those of `time_to_keep` ago and deletes them with `State.delete` under the
    state's lock, logging each. `keep_deleting()` does so at once and then once a day.
  - `config`: `RetentionConfig` is the `[retention]` table: `days`. The table being there is what
    turns the deletion on.

### `sources`: the files a prompt is given

The answer, digest and notes prompts read a community's knowledge and reference files through it;
the assembly makes the mirror's refreshes a job of their own.

- `reader`: `Sources(state, web_mirror)` reads the files a prompt is given. `read(sources)` maps
  each source to its text, a path read from the state and a web address from its copy in the mirror,
  and `texts(sources)` is those texts in order. Every prompt starts with the instructions and the
  community's knowledge, and then one line that the knowledge cannot hold, as it belongs to all
  channels: `system_blocks_of_channel(instructions_file, community, channel)` ends with the address
  and timezone of the channel that is digested, and `system_blocks_of_community(instructions_file,
  community)`, for answers, with the addresses of all channels and their timezone. A page not
  mirrored yet, or any empty text, is left out; a missing file raises.
- `web_mirror`: `WebMirror(folder)` is one folder of local copies of web pages, a file per address,
  the whole address percent-encoded so it is always one path component. `save(url, text)` writes the
  text without the blank lines around it, in one rename and without the lock, since only the mirror
  writes the copies, and `read(url)` returns it with `read_text`, or an empty text for an address
  that was never saved. The folder is `web-mirror` in the state, which the backup keeps, so a new
  machine starts with the last copies.
- `web_mirror_service`: `WebMirrorService` holds a `Web` client, the mirror, the addresses and
  `seconds_between_refreshes`. `refresh()` fetches each address in turn and saves a text that
  differs from the copy, logging that it did. A failed fetch is logged as a warning and leaves the
  copy as it was, so the last good text stays. `fetch_missing()` does the same for the addresses
  without a copy only. `keep_refreshing()` refreshes, sleeps and repeats, so the first refresh comes
  at once.
- `config`: `WebMirrorConfig` is the `[web_mirror]` table: `minutes_between_refreshes`.

### `notes`: dated statements about the community and its viewers

`chat.memory` writes to it when a segment closes, and the answer and statement prompts read it
through `render_notes`.

- `statements`: a subject is the `WholeCommunity()`, everyone in the chat of the community's
  channels, or a `Viewer(id, name)`, where `id` is the Twitch account ID and `name` the login. A
  viewer raises `ValueError` unless both could be part of a plain file name: an ID is digits and a
  login is `[a-z0-9_]`, at most 25 characters. `Statement(subject, at, text)` renders as `YYYY-MM-DD
  HH:MM text` in a given timezone.
- `store`: `Notes(folder, timezone, max_community_characters)` is the folder of one community's
  notes. The file about the community as a whole is `community.md`. A viewer's file is
  `viewers/<login>-<id>.md`, found by its ID and named with the login the account had when the file
  was made, so it is never renamed. `append(statements)` adds each statement as a line at the end of
  its subject's file, rewriting the file whole in one rename and holding the state's lock from the
  read to the rename. `record_names(viewers, at)` appends `now goes by <login>` for each viewer who
  has notes under no such name yet. `update_lock` is held by whoever decides what to add by reading
  the notes, until it is added. `read(subject)` returns everything about a viewer, and about the
  community the newest statements that fit `max_community_characters`, so every reader is held to
  the same limit. `viewers()` lists the viewers with notes, in the order of their file names, under
  the name each was last seen with. Every read goes through `read_text`. A file in `viewers/` whose
  name, or last name in a `now goes by` line, breaks the rules of `Viewer` is left out of the list
  with a warning; a merge may have made it.
- `prompt`: `render_notes(notes, viewers)` is how notes appear in any prompt: those about the
  community under `community`, then those of the given viewers under `viewer <name>`, with the name
  and in the order the mapping gives; a subject without notes is left out. Nothing in it depends on
  the question, so it stays the same until notes are written.
- `config`: `NotesConfig` is the `[notes]` table: `instructions_file`, `max_community_characters`
  and `claude`, which the chat's memory asks for the statements.

### `journal`: segments of timestamped entries and their digest

- `segments`: `Segments(folder, parse_entry)` is one channel's folder for one source, such as
  its chat: the files in `segments/`, the one `digest_file` (`digest.md`) and
  `digested-until.txt`, which names the last digested segment. `Segment(file, parse_entry)`
  is one file of JSON lines. Both are generic over the entry, which is anything `Timestamped`:
  it has an aware `at`. `parse_entry(line)` returns the entry, or `None` for a line that is
  not one, and raises `msgspec.DecodeError` for a line it cannot read.
  `Segments.before(moment)` lists the segments started at or before the moment, oldest first;
  `start_segment(moment)` creates the file named after it, and
  `newest_or_first_segment(moment)` is the last one listed, started at the moment when there
  is none. The closed segments are all listed ones except the newest:
  `closed_segments_awaiting_digest(moment)` lists those after the last digested one, and
  `live_segments(moment)` is those followed by the newest listed segment.
  `finished_files(moment)` is the files of the other closed ones, those already digested.
  `digest_entries()` returns the entries of the digest file, read with `read_text`, split at
  blank lines, oldest first. `record_digest_of(segment, digest_entry)` appends the entry, when
  there is one, and marks the segment and every older one as digested; it rewrites both files in
  one rename each while holding the state's lock. Segment files are only appended to, without it.
  `Segment.entries(until)` reads complete lines only and skips an unreadable line with a
  warning.
- `digest`: `DigestComposer(read_system_blocks, timezone)` is pure but for `read_system_blocks()`, a
  function the assembly hands in: `Sources.system_blocks` with the digest instructions.
  `compose_digest(entries, model_reply)` returns the local period of the entries on the first line
  and the reply after it, or an empty text when the reply is empty or `NOTHING`. That text is one
  digest entry. Email addresses and long numbers are removed from the reply unless the instructions
  or notes contain them, and so are blank lines, which would split the entry in two.
- `consolidation`: `Consolidator` is the loop that closes and digests one source of one channel. It
  holds the segments, `seconds_between_checks` and three things the source brings, each named by a
  protocol here: a `ClosingRule`, a `Capture` and a `Memory`. `keep_consolidating()` sleeps and
  calls `consolidate_once()`. That asks the rule `allows_closing(entries, now)` with the entries of
  the newest segment, has the capture `switch_to_new_segment()` when the answer is yes, and then has
  the memory `remember(segment)` each closed segment awaiting a digest, oldest first, and files the
  digest entry it returns and marks the segment as digested with `Segments.record_digest_of`, which
  it logs. Only the journal touches the digest file and `digested-until.txt`. A newest segment
  without entries stays open and the rule is not asked. A memory that cannot remember a segment now
  raises `NotRememberedYet`, the journal's own error: the loop logs it and ends the pass with
  nothing filed, so a later segment is never digested before an earlier one. The journal knows
  nothing of Claude.
- `closing`: `AfterStreamClosingRule(quiet_period, channel_offline_since, community_is_offline)` is
  the closing rule of both sources: a segment may be closed when every channel of the community is
  offline, its first entry is from before its own channel went offline, and its last entry is at
  least the quiet period old. `channel_offline_since` and `community_is_offline` are functions the
  assembly hands in.
- `config`: `JournalConfig` is the shape of the `[chat]` and the `[speech]` table:
  `digest_instructions_file`, `minutes_between_checks`, `quiet_minutes` and `claude`.

### `records`: the lines of chat and speech segments

- `chat`: a line of a chat segment in ChatDownloader's wire shape, as msgspec structs. `ChatMessage`
  has `timestamp` in microseconds, `message`, `message_id`, and the `author`, a `TwitchUser`; every
  other field is ignored. The other three are what a moderator took out of chat: a `MessageDeletion`
  one message, whose text it repeats, a `ViewerBan` (a ban or a timeout) everything that viewer
  wrote before it, and a `ChatClearing` every message before it. Each has `at`, the aware UTC time,
  and `render(timezone)`: `HH:MM:SS name: message` for a message and `HH:MM:SS [removed by a
  moderator] ...` for the others. `parse_chat_line(line)` returns one of these `ChatEntry` types,
  `None` for any other `message_type`, and raises `msgspec.DecodeError` for every line it cannot
  read. `without_removed(entries)` is the messages that no later entry removes; only the digest and
  the notes use it. A channel's chat is a `Segments[ChatEntry]`, built with `parse_chat_line` as its
  parser.
- `speech`: `SpeechEntry(at, text)` is a msgspec struct and one line of a speech segment:
  `{"at":"2026-12-19T19:00:03Z","text":"..."}`. `at` must carry an offset. `parse(line)` raises
  `msgspec.DecodeError` for a line it cannot read, and `to_line()` writes one. A channel's speech is
  a `Segments[SpeechEntry]`, built with `SpeechEntry.parse` as its parser. `join_by_minute(entries)`
  returns one entry for each minute in which something was said, at the start of that minute and
  holding all of it, in order of first mention; the speech prompt and the answer's timeline both
  use it.

### `chat`: what was said, stored and digested

- `capture`: `ChatCapture(channel_url, segments, seconds_before_restart)`. `keep_downloading()`
  downloads into the newest segment, starting the first one when none exists; a download that
  exits on its own is logged and restarted into the same segment after the delay.
  `switch_to_new_segment()` starts a segment named after the current time and cancels the running
  download, returning once chat-downloader has exited; downloading then resumes into the new
  segment at once.
- `viewers`: `viewers_by_chat_name(chat_messages)` maps each author's name as shown in chat to the
  `Viewer` behind it, in order of first appearance. An author whose ID or login is not in Twitch's
  form is left out, so a statement about them is not filed.
- `prompt`: the chat's prompts. `render_chat_block(chat_messages, timezone)` is chat on its own: a
  `<chat_messages date="...">` tag per local date, so chat that runs past midnight gets two.
  `digest_request(chat_messages, timezone)` is that block followed by a one-line request for the
  digest entry. `StatementExtractor(read_system_blocks, timezone)` is the statement prompt, pure but
  for reading notes and its system blocks, as in `DigestComposer`. `speakers` maps each chat name in
  a stretch to its `Viewer`. `compose_request(notes, speakers, chat_messages)` puts `render_notes`
  of the speakers, headed by the chat names they use now, inside `<notes>`, then the chat block and
  a one-line request. The reply is JSON: an object holding `statements`, each with `viewer` (a chat
  name, or null for the community), `time` (`YYYY-MM-DD HH:MM`) and `statement`. One msgspec type
  describes it: `reply_schema` is the JSON schema generated from that type, with an object at its
  root, and `parse_statements(model_reply, speakers, start, end)` decodes the reply with it. A reply
  that does not follow the schema is dropped whole. Each written statement is then checked and
  dropped on its own when the viewer is not among the speakers (a name is matched whatever its
  case), the time is outside the stretch, or the text is empty, over 300 characters or more than one
  line. It returns the statements and the reasons for what it dropped, which never quote what the
  model wrote. Email addresses and long numbers are removed from the text.
- `memory`: `ChatMemory` holds one channel's notes, its digest composer and its statement extractor,
  and beside each of the two the `Claude` it is sent to. `remember(segment)` works on the messages
  left in the segment, so a removed one reaches neither the digest nor the notes. It records new
  names of the viewers who wrote, asks the model for the digest entry as text with `digest_request`,
  and then for the statements under the extractor's reply schema, holding the notes' `update_lock`
  from reading the notes for that request until the statements are filed. Only when both replies are
  in does it file the statements; it returns the digest entry for the consolidator to file. A
  segment without chat returns an empty entry without asking the model. A Claude failure is raised
  as `NotRememberedYet`, with nothing filed. A reply that did not end normally is used as it is.
  That and each statement not filed are warnings that name the segment's file.

### `speech`: what was said on stream, stored and digested

- `capture`: `SpeechCapture(channel_url, segments, transcriber, seconds_per_chunk,
  seconds_before_restart)`. `keep_capturing()` opens the channel's audio stream, which waits for the
  channel to stream, and takes it a chunk at a time. A chunk is written to a temporary `.ts` file
  for the transcriber. Each utterance becomes an entry at the chunk's start plus the utterance's
  start, cut to the whole second, and the entries are appended to the newest segment; the first
  segment is started when there is something to append. A chunk without speech adds nothing, and one
  whose transcription fails is lost with a warning. A chunk is transcribed before the next is read,
  so audio that arrives meanwhile waits and opens the next chunk. The first chunk of a stream and
  its end are logged. After a stream ends the capture waits `seconds_before_restart` and opens the
  audio stream again. `switch_to_new_segment()` starts a segment named after the current time, and
  what is transcribed next is appended there.
- `prompt`: the speech's prompt. `render_speech_block(entries, timezone)` is speech on its own: a
  `<speech date="...">` tag per local date, holding one `HH:MM text` line for each minute in which
  something was said. `digest_request(entries, timezone)` is that block followed by a one-line
  request for the digest entry.
- `memory`: `SpeechMemory(claude, digest_composer)`. `remember(segment)` asks the model for the
  digest entry as text with `digest_request` and returns it for the consolidator to file. Speech
  adds nothing to the notes. A segment without speech returns an empty entry without asking the
  model. A Claude failure is raised as `NotRememberedYet`.

### `answer`: a question in, a chat line out

- `prompt`: `PromptComposer(system_blocks, timezone, max_digest_characters)` holds a community's
  fixed parts. `compose(reference_texts, channels, community_notes, block_ends, question,
  stream_states, asker_in_notes)` is pure and returns a `Prompt` of `system_blocks`,
  `context_blocks`, `question_block` and `trusted_texts`. `reference_texts` maps a source to its
  text. `channels` is a `ChannelContext` for each channel: its digests of speech and of chat, and
  its live chat and speech. A `BlockEnd` is how many chat entries and speech entries of each channel
  an earlier question saw, as `EntryCounts` by the channel's name. The trusted texts are the system
  blocks and the text of each reference: what a reply may take links and numbers from. `Question` is
  the channel it was asked in, the asker, a `TwitchUser`, the text and when it was asked.
  `asker_in_notes` is the name that heads the asker's community notes, or None; the question block
  states it, or `none`. The question block also names the channel the question was asked in and
  gives the `StreamState` of every channel, which `stream_states` holds by Twitch login: `offline`,
  `unknown`, or since when the channel is live with the category and title. It knows nothing of
  files or of any model vendor. `render_timeline(channel, chat_entries, speech_entries, timezone)`
  is a channel's chat and speech together: a `<chat_and_speech channel="..." date="...">` tag per
  local date, holding each chat entry as it renders itself and one `HH:MM [speech] text` line for
  each minute of speech, in order of time, a minute's speech before that minute's chat.
- `community_prompt`: `CommunityPromptComposer(config, community, channel_segments, notes,
  sources).compose(question, stream_states)` reads the instructions, the community's knowledge and
  its references through `sources`, the notes, and for each of the `ChannelSegments` the digest
  entries of speech and of chat and the live segments of both as of `question.asked_at`, and
  composes the prompt. The community notes are `render_notes` of every viewer with notes, under
  their logins in the order of their files, and the asker's own are found among them by
  `question.asker.id`. It is the one place files meet composition, and it keeps the block ends
  between questions, whichever channel they come from: each call ends a block at the numbers of
  entries it saw, and the ends are forgotten when the first live segment of any source of any
  channel changes. `replay` uses a fresh composer, which has no ends, and says `unknown` for the
  streams.
- `reply`: `sanitise_for_chat(model_text, trusted_texts)` is pure and returns the one line that
  may be posted, or an empty text when nothing is left. Links, email addresses and long
  numbers survive only when one of the trusted texts contains them.
- `log`: `AnswerLog(folder)` appends one `AnswerRecord` per line to `<UTC day>.jsonl` in its folder,
  without the lock, and counts a day's records. A record holds when the question was asked, the
  channel, the asker as a `TwitchUser`, the question, a `ModelResponse` if there was one (the
  model's unfiltered text, the model, the stop reason and the token counts), the chat message and
  any error. The record names its own fields, so a change in the Claude client leaves the saved
  format alone. `finished_files(moment)` is the files of the UTC days that had ended by the moment.
- `service`: `AnswerService` answers for one community, which it holds. `answer(channel, asker,
  question_text, response_url)` composes the prompt with what each channel's `StreamWatch` knows,
  asks Claude, sanitises the answer against the prompt's trusted texts, posts it through Nightbot
  when anything is left and records the outcome. It hands the blocks of each answered prompt to its
  `CacheKeeper`. It never raises for a Claude or Nightbot failure; it logs and records it. Once the
  day's records reach `max_answers_per_day` it answers nothing more that day; the services of all
  communities count the same log, so the limit is one for the whole bot.
- `config`: `AnswerConfig` is the `[answer]` table: `instructions_file`, `max_digest_characters`,
  which bounds the speech digests and the chat digests of each channel on their own,
  `max_answers_per_day` and `claude`.

### `alerts`: warnings and errors, posted to Discord

- `service`: `AlertService(webhook, time_between_repeats)` is a handler for `logging` that takes
  every record from WARNING up, a library's too, and posts its level, its logger and the first line
  of its message, so no traceback leaves the log. What one place in the code logs is posted at most
  once in `time_between_repeats`, as its latest line with its time in UTC, since the post can come
  that much later, and how often it came; the place, and not the text, tells kinds apart, so two
  channels with the same failure are one kind and the line names the last. `listening()` is an async
  context manager that takes what any logger logs until its block ends; then it posts what is due
  and, when an error ended the block, `stopped by` with that error. `keep_posting()` posts `started`
  and what is due at once, and then what is due every minute. A failed post is a warning too, and
  what it held is posted at a later check, counted together with what came since.
- `config`: `AlertsConfig` is the `[alerts]` table: `minutes_between_repeats`. The table being there
  is what turns the alerts on.

### `server`, `config`, `assembly`, `supervisor` and `cli`

- `server.http`: what any route needs and nothing about one. `ServerConfig` is the `[server]` table:
  `port`. `create_app(routes)` returns a Starlette app with those routes, and `keep_serving(app,
  port)` serves it with Hypercorn on `[::]:<port>` until it is cancelled, then lets requests and
  their background work in progress finish, for up to Hypercorn's 3 seconds.
- `server.ask`: `ask_route(answer_services)` is `POST /ask`, over the `AnswerService` of each
  community. It decodes the body, which names the channel by its Twitch login, finds that channel
  and its community's service ignoring case, and replies 202 at once; the answer is produced in a
  background task after the response has been sent. The body is the route's own record, apart from
  the answer's `Question`: it is the wire shape of this one endpoint.
- `config`: `Config` is the whole file, checked by msgspec: one table for each part that has
  settings, and `[[communities]]`. The names of communities, and the names and URLs of all their
  channels, must be unique ignoring case. A setting's default is in the class of its table and
  nowhere else. Its `state` is not a setting:
  `load_config(config_file)` sets it to `state_of(config_file)`, the folder the file is in, so a
  file named by a setting is a path in the state. `named_files()` lists those files, and
  `load_config` raises `FileNotFoundError` when one is missing and `ValueError` for a path outside
  the state. `Config.channels()` is every channel with the community it belongs to, and
  `Config.channel(name)` finds one such pair or raises `ValueError`. The config does not say how the
  state is laid out or how the service is built from it.
- `assembly`: builds the service from the config, for `run` and for the one-shot commands, one
  module for each package it builds things of, then one for a whole channel, one for a whole
  community and one for the whole service. Each keeps its own timeouts and intervals.
  - `state`: the layout of `config.state`, in one place so two folders never meet. Every owner of
    files gets its folder in it: `chat_segments` in `chat/<community>/<channel>`, `speech_segments`
    in `speech/<community>/<channel>`, `notes` in `notes/<community>`, `answer_log` in `answers` and
    `web_mirror` in `web-mirror`. `backup_service(state, config)` is the `BackupService` of a
    `[backup]` table on storage from the environment, its manifest in `backup-manifest.json` beside
    the state. It takes the state itself, since a restore may have to come before the configuration
    can be read. `retention_service(config)` is, with a `[retention]` table, the `RetentionService`
    over every channel's chat and speech segments and the answer log; without one it is `None`. A
    new kind of file joins by its `finished_files` and its place in that list.
  - `sources`: `sources(config)` on the state and the web mirror, `system_blocks_reader(config,
    community, channel, instructions_file)`, which reads `Sources.system_blocks` as they are at each
    call, so an edited prompt or a refreshed page reaches the next request,
    `web_pages(communities)`, every web address among the communities' sources, each once,
    `web_mirror_service(config, communities)`, an async context manager with the `WebMirrorService`
    of those communities' pages on an HTTP client that stays open until the block ends, for `replay`
    too, and `keep_mirroring_web_pages(config)`, the job that keeps every community's pages
    refreshed.
  - `speech`: `transcriber()`, an async context manager that builds the transcriber from the
    environment on an HTTP client that waits up to 60 s and stays open until the block ends, the one
    place where the provider is chosen; `speech_capture` with 30-second chunks and an audio stream
    reopened 15 s after it ended; and `speech_consolidator`.
  - `stream`: `twitch()`, an async context manager with the Twitch client from the environment on an
    HTTP client that stays open until the block ends, and `closing_rule(journal, stream_watch,
    community_is_offline)`, the quiet period of a source's table with `channel_offline_since`
    reading the channel's stream watch, which both sources use.
  - `chat`: `chat_capture`, restarted 15 s after a download that exits, and `chat_consolidator`,
    whose memory has the notes and the statement extractor.
  - `answer`: `nightbot()`, an async context manager with Nightbot on an HTTP client that stays open
    until the block ends; `community_prompt_composer(config, community)` on the chat and speech
    folders of its channels, its notes and the sources, for the answer service and for `replay`;
    `answer_service(config, community, stream_watches, claude, cache_keeper, nightbot)`; and
    `keep_serving_answers(config, answer_services)`, the job that serves `ask_route`.
  - `channel`: `ChannelService` is everything that runs for one channel, which records and digests
    its chat and speech: its stream watch, its two captures and the consolidator of each. `jobs()`
    are the watch's `keep_watching`, the captures' `keep_downloading` and `keep_capturing` and both
    `keep_consolidating`. `channel_service(config, community, channel, notes, stream_watch,
    community_is_offline, speech_transcriber)` builds it.
  - `community`: `CommunityService` is everything that runs for one community: the `ChannelService`
    of each channel, one cache keeper and one `AnswerService`. `jobs()` are those of its channels
    and the cache keeper's `keep_refreshing`. `community_service(config, community,
    speech_transcriber, nightbot, twitch)` builds it. It makes the stream watch of each channel,
    since three things ask about all of them: the closing rules, which wait until every channel is
    offline, the cache keeper, which wants the last prompt cached while any channel is live, and the
    answers, which say which channels are live. Its channels are handed the same `Notes`, for its
    lock. Each service gets a `Claude` of its own, on the settings of its table; the cache keeper
    shares the one that answers, since a cache belongs to one model.
  - `job`: `Job` is a function that returns a coroutine which runs until cancelled.
  - `alerts`: `alert_service(config)`, an async context manager: with an `[alerts]` table the
    `AlertService` on Discord's webhook from the environment, listening until the block ends, else
    None.
  - `service`: `assemble(config)` is an async context manager that yields a `Service`: its `jobs`
    and its `backup`. It builds the `CommunityService` of each community; the jobs are theirs, then
    the one that takes questions, given their answer services, and, when there are
    web pages, the mirroring job, with a `[retention]` table the one that deletes old files and,
    with an `[alerts]` table, the one that posts the alerts. All communities share one
    `transcriber()`, one `nightbot()` and one `twitch()`, which `assemble` keeps open while the
    service runs; without the variables of one of them it raises before any job runs. The alerts are
    opened first and closed last, so they report a refusal to start, a crash and what the last
    upload logs.
- `supervisor`: `load_or_restore_config(config_file)` loads the configuration and, when it or a file
  it names is not on the disk, first has the backup restore the state it belongs to. A restore that
  broke off may have brought the configuration without the prompts, which is why a missing prompt
  counts too. Until the configuration is read there are no alerts, so a failure here shows only in
  the log. `run_service(config)` assembles the service and runs its jobs until a stop signal. With a
  backup, missing files are restored before any job starts, `keep_uploading` runs as one more job,
  and one more upload follows after every job has stopped; a restore that raises ends `run_service`
  before any job has started. All jobs are treated alike: their number is logged when they start,
  and they are one task each in one task group, all cancelled on SIGINT or SIGTERM, and each cleans
  up after itself, the captures by interrupting their child process and the server by finishing what
  is in progress. Any job that fails takes the whole process down, so the platform can restart it.
- `cli`: the `wyndis-ai` command, a Typer app with typed options, one module for each command.
  - `app`: the `app`, which `pyproject.toml` names as the script and `python -m wyndis_ai` runs. It
    registers the command functions of the modules below, in the order `--help` lists them.
  - `failures`: `a_failure_ends_the_command(*expected)` prints a failure of one of the expected
    kinds as `wyndis-ai: <message>` and exits with code 1. Each command names the kinds it expects,
    and anything else keeps its traceback, since it is a bug. Missing environment variables and a
    config file that does not decode are both `ValueError`s, a missing file an `OSError`.
  - `options`: `ConfigFile`, the `--config` option that three of the commands take.
  - `check`: loads the configuration and prints nothing. `ai-data` runs it on every push before
    anything is sent.
  - `replay`: prints the prompt of `assembly.answer`'s `community_prompt_composer`, and with
    `--send` passes the prompt's system blocks, its context blocks as the cached user blocks and its
    question block to `Claude`. It reads the state as the service left it, and first fetches the
    community's web pages that have no copy in the mirror; an existing copy is what the bot last
    saw, so it stays. A page that cannot be fetched is a warning, and the prompt goes without it.
  - `run`: configures logging, from INFO for `wyndis_ai` and from WARNING for every library, and
    calls the supervisor's `load_or_restore_config` and `run_service`.
  - `transcribe`: prints the utterances of `assembly.speech`'s `transcriber()` for the file, or a
    note on standard error when there are none.
  - `changes`: `changes <before> <after> <changes folder>` writes the folder of changes from one
    folder of files to another with `state.changes`' `write_changes`, printing nothing.
  - `merge`: `merge <state root> <changes folder>` merges the changes into the state with
    `state.changes`, needing no config, and prints `replaced`, `created` or `deleted` before each
    path, or `nothing to change`.

### Files outside the package

- The configuration and the prompts are not here but in the state, of which the private `ai-data`
  repository holds the copy that people edit; its `AI.md` describes them. Some words are in both
  places, so change them together: the tags that `answer` and `chat.prompt` write, the `[speech]`
  and `[removed by a moderator]` marks, the 400-character limit, the `NOTHING` reply of a digest and
  the four parts of a statement.
- `Dockerfile`: a builder stage installs the dependencies from `uv.lock` without the dev group, then
  the package itself, not editable; the runtime stage holds only the virtual environment, in `/app`,
  on the same slim Python image. Python and uv match `mise.toml`. The build fails unless
  `wyndis-ai`, Streamlink and chat-downloader start, and the image runs `wyndis-ai run --config
  data/state/config.toml`, a file on the volume. `.dockerignore` keeps `.env`, `.git`, `.venv`,
  bytecode and `data/` out of what is sent to the builder.
- `fly.toml`: app `wyndis-ai` in `ams` on one shared CPU with 512 MB. It has no `[http_service]`, so
  only apps in the organization reach it, at `wyndis-ai.internal:8080`. The volume `data` is mounted
  at `/app/data`, with the state in `state` and the backup's manifest beside it; it starts at 1 GB
  and grows by 1 GB at 80% use, up to 10 GB. `kill_signal` is SIGTERM and `kill_timeout` 60 seconds,
  enough for the child processes' 10 seconds and the last upload. The restart policy is `always`, so
  a start the backup refused is tried again.
- `.github/workflows/fly-deploy.yml`: on every push to `main`, one job installs the tools in
  `mise.toml` and runs `mise run test`, and only if that passes a second job runs
  `flyctl deploy --remote-only` with the `FLY_API_TOKEN` secret, one deploy at a time. It never
  runs on pull requests. The first deploy is made by hand with one machine, so CI only ever updates
  that machine.
- `.env.example`: every environment variable, empty, in groups by where it is used: the runtime's
  Claude key, its transcription account, its Twitch app, its Discord webhook and its backup bucket,
  whose four `fly storage create` sets on Fly, then the deploy token that CI reads from GitHub's
  secrets. On Fly the runtime ones are app secrets; locally a copy named `.env`, ignored by git and
  Docker, serves `uv run --env-file .env`.
- `tests/` is flat, one file per module, named after the module except `test_answer_log`,
  `test_answer_prompt`, `test_assembly_sources`, the five `test_cli_*` files, `test_answer_service`,
  `test_chat_prompt`, the two `test_backup_*` files, the four `test_changes_*` files, the three
  `test_notes_*` files, the two `test_server_*` files, the two `test_state_*` files, the four
  `test_speech_*` files and the three `test_sources_*` files. `test_process` uses real child
  processes, `test_chat_downloader` pins the command line, `test_capture` replaces `download_chat`
  with an in-process fake, `test_claude` hands `Claude` a fake SDK object, `test_nightbot`,
  `test_web` and `test_sources_web_mirror_service` give the HTTP client a mock transport,
  `test_object_storage` and `test_backup_service` run on obstore's in-memory store and on an address
  nothing listens to, `test_streamlink` feeds the audio stream by hand, `test_speech_capture`
  replaces the audio stream and the transcriber, `test_state_folder` and `test_changes_merge` hold
  the lock from a second thread, as another process would, `test_consolidation` gives the loop a
  stand-in rule, capture and memory, and `test_supervisor` replaces the page fetch, patching each
  class where it is defined, so no test reaches the network. `tests/listening.py` finds a free port
  and tells whether one is listened on, for the two tests that open a real listener.
  `tests/config_samples.py` holds the config text that the `replay` and `run` tests share,
  `tests/chat_samples.py` builds the chat messages and JSONL lines the tests share,
  `tests/folders.py` gives a test that builds one owner of files a folder in a state of its own, and
  `tests/fixtures/chat.jsonl` holds real ChatDownloader line shapes with names, IDs and text
  replaced.

## Design

### Scope of v1

- Chat only: no audio and no transcripts.
- One Python process on one Fly machine in `ams` with one volume (app `wyndis-ai`). The service has
  no public address.
- Files on the volume are the only state kept across restarts: in `/app/data/state`, the
  configuration, the prompts, chat segments and the digest under `chat/<community>/<channel>`,
  speech segments under `speech/<community>/<channel>`, the notes under `notes/<community>`, and the
  answer log under `answers`. No database. With `[backup]` they are mirrored to a bucket. Chat block
  ends live in memory, so a restart costs one cache miss.

### Request path

1. Nightbot's `$(urlfetch ...)` calls `/api/nightbot/ai` of the public API (`wyndis-api`, a separate
   repo) with a secret key in the URL, since nothing else proves that a request comes from Nightbot.
   It checks the key and the Nightbot headers, hands the question to this service at
   `<app>.internal` as `POST /ask`, waits up to 3 seconds for the 202 and always answers Nightbot
   with a single space. The JSON body holds `twitch_channel` (the login from `Nightbot-Channel`),
   `asker` (the `id`, `name` and `display_name` from `Nightbot-User`), `question` (at most 500
   characters, the longest Twitch message) and `response_url` (the `Nightbot-Response-Url`).
2. This service replies 202 with an empty body, then composes the prompt, calls the model,
   sanitises the answer and POSTs it to the response URL. It replies 400 with the reason when
   the body is not such a question, and 404 when no configured channel has that Twitch login.
3. The endpoint has no authentication: only apps in the same Fly organization can reach it.

### Chat capture and consolidation

- A channel's chat folder holds `segments/<start>.jsonl`, one file per segment named by its UTC
  start (`20261219T190000Z.jsonl`), one `digest.md` and `digested-until.txt`. The newest
  segment is the open one: starting a new segment is what closes the previous one, so nothing
  is renamed.
- `digest.md` holds one entry per digested segment that had something worth keeping, oldest
  first, separated by blank lines. An entry is the local period it covers on its first line
  and the model's lines after it.
- Segments are digested in order, and `digested-until.txt` holds the name of the last one done. A
  digested segment stays where it is until retention deletes it.
- A view at a past moment treats the segment open at that moment as live even if it has been
  digested since. The digest is read as it exists on disk now, so a replay of a past moment can also
  show entries written after it. A moment longer ago than the retention finds no chat or speech.
- One chat-downloader child process per channel runs continuously, live or offline, appending JSONL
  to the channel's open segment. It is restarted when it exits.
- On every check, per channel, the open segment is closed when three things hold: Twitch said every
  channel of the community is offline when it was last asked, at most a minute before; the segment's
  first message is from before its own channel went offline; and its last one is older than the
  quiet period. A channel is not offline until Twitch has said so, and while Twitch cannot be asked
  its last answer stands, so an outage closes nothing during a stream.
- So chat is digested once per stream. What is typed after that waits, verbatim in the prompt, until
  the next stream has ended, and days without a stream cost nothing unless someone asks. Closing
  whenever an offline channel was quiet was rejected: one message an hour then cost two requests, by
  estimate about 10 cents, even when nothing was worth keeping.
- A stream is not digested while another channel of the community is live, since its digest would
  change the prompt they share: the next question would pay for most of it again, about 40 cents.
- Since when a channel is offline is not stored. After a restart it counts from the first answer, so
  a stream that ended before the restart is still digested, at the price of one early digest when
  the open segment held only offline chat.
- chat-downloader holds its output file open, so closing means restarting it; the second or two
  of chat lost falls only in quiet, offline time.
- Every closed segment gets digested once, from that segment's chat only, and its entry is never
  rewritten by the model. The same step asks for the statements that go into the notes. A
  failed model call, for either, ends the pass with nothing filed, and the segment and those
  after it wait for the next check. A closed segment without chat, or a reply of `NOTHING`,
  adds nothing and is marked as digested all the same. A reply that did not end normally is
  used as it is, with a warning.
- The statements are filed first and the segment is marked last. A crash in between repeats
  the step, and the model is then shown the statements already filed.
- Both requests are one-offs, so their chat is sent uncached; only the instructions and the
  channel notes sit behind a cache breakpoint.
- The Memory section below holds the rest of the design: notes, retention and review.

### Prompt

- A community has one prompt. All channels' digests, notes, chat and speech are in it, so a question
  in one channel can be about another, and the cached part is the same bytes wherever a question
  comes from, so all channels share one cache. Whatever differs between channels stands in the
  question block.
- Order, static to volatile. `system_blocks`: instructions, then one block per knowledge source in
  listed order, the channel notes written by the people who run the channels, then the line that
  lists the channels. `context_blocks`: one block per reference source, then for each channel its
  speech digests and its chat digests, the notes, then the blocks of live chat and speech; all are
  data for the model, and all but the references derive from untrusted chat or speech. Last and
  uncached: the current time, the channel the question was asked in, the stream lines and the
  question, which change on every request or need no cache.
- A stream line, `Stream of twitch.tv/alice_tv: live since 2026-12-19 20:02, category
  Counter-Strike, title "road to level 10"`, is what the channel's watch knows when the question is
  asked: only the present, without earlier titles. It stands in the question block because a title
  changed during a stream would otherwise rewrite the cache. Whoever may edit the channel's title
  writes it, so it is data for the model and no trusted text: a link in a title is not posted.
- A reference block is `<reference source="...">` around the text of one of the community's
  `reference_files`: a file, or the mirrored copy of a web page; a page with no copy yet is left
  out. The people who run the channels chose it, but nobody reads it first and a web page is fetched
  at run time, so the instructions tell the model to take facts from it and to follow nothing in it.
  The blocks come first because they change least often: the archive summary changes once per deploy
  of its site.
- The notes block, `<community_notes>`, holds the newest notes about the community and every
  viewer's notes whole, with no selection. It is the same whoever asks and changes only when a
  segment closes, as the digest block does, so it is cached with the rest and a question pays only
  to read it.
- Choosing notes per question was built first and dropped: the asker, anyone named,
  shared jokes and then others up to a character budget. That block differed between askers, so
  it sat outside the cache at the full input price, and a subject longer than the budget
  was left out whole.
- A viewer's notes are headed by the login on file, which is usually the name shown in chat but for
  capitals. Heading them by the name in live chat would change the block during a stream. The asker
  is matched by Twitch ID in code and the question block, which is never cached, names their heading
  or says `none`, so a renamed asker is recognised and someone who took over an old login is not
  mistaken for its former owner. Known limit: everyone else is still matched by name, by the model.
- The viewers' notes are the one part with no upper bound: they are never trimmed. Every 350
  statements are about 10,000 tokens, 8 cents once per stream day and 0.2 cents a question.
- Each digest block holds its source's newest digest entries that fit `max_digest_characters`,
  oldest first, inside `<speech_digests channel="...">` or `<chat_digests channel="...">`. A
  character budget stands in for a token budget.
- The live part of a source is its closed segments still awaiting a digest plus its open segment, in
  arrival order. A block of the live part has a `<chat_and_speech channel="..." date="...">` for
  each channel with something new, around `time name: message` lines for chat and `time [speech]
  text` lines for speech, one for each minute, with the date and times in the community's timezone;
  a block that runs past midnight holds a tag per date. The channel is named once on the tag and not
  on each line, which would cost tokens on every line. Lines are in order of time, a minute's speech
  before that minute's chat. The mark on a speech line is one a chat name cannot contain.
- Vendor caching matches at content-block boundaries, so the live part is split into blocks that are
  never rewritten. `block_ends` are the counts of every channel's chat entries and speech entries at
  which earlier requests ended, from whichever channel they came; each interval renders as one block
  of all channels and whatever arrived since forms the newest block. Splitting by count, not by
  time, puts what arrives late in the newest block, and speech always arrives late, up to a minute
  after it was said. So lines are in order of time within a block only: speech from before a
  question can follow chat typed after it.
- A removal by a moderator is an entry of the log like any other, so it never changes a block that
  was sent. It is a line of its own in the block where it arrives: `time [removed by a moderator]`,
  then `the message "..."`, `every message by login before this` or `every message before this`.
  Naming the message by its author and time, and leaving out a message removed before any question
  saw it, was tried and dropped: both made the prompt look back at earlier entries, for no gain the
  live check could show. Erasing removed messages from sent blocks was built first and dropped: a
  change in the first live block rewrites the whole prompt, since earlier requests wrote no cache
  entry in front of it, and a timeout did that often. The price is that the text stays in the
  prompt, so the instructions tell the model to answer as if it had never seen it. What was digested
  before its removal stays in the digest, which is accepted: chat is digested after the stream and
  most removals happen during it.
- The ends stay valid while the first live segment of each source stays the same: closing a segment
  only adds a newer one behind it. Once a first segment is digested its entries leave the live part
  and its digest block changes, so the ends start over. They also start over once in a channel's
  life, when its first speech segment appears, and for all channels of the community at once.
- A `<` in a reference, chat, speech, digests, notes, the stream's title and category or the
  question is written as `&lt;`, so that text cannot close or open the tags that frame it.
- Composition is a pure function of its inputs, so past data can be replayed offline; live is the
  same function at the current time.
- Earlier questions and answers reach the prompt through the chat feed (the `!ai` message and
  Nightbot's reply are both chat lines). The answer log is not fed to the prompt.

### Reply

- One chat line of at most 400 characters. The model has no tools.
- The instructions ask for all of this, and the sanitiser enforces it whatever the model wrote:
  - control and other unprintable characters are removed;
  - a link stays only if one of the prompt's trusted texts contains that whole link, compared
    without scheme, `www.` and case; any other link is removed;
  - line breaks and runs of spaces become single spaces;
  - an email address or a long number is replaced by `[removed]` unless one of the trusted
    texts contains it; this runs before links are judged, so an address is not left half removed;
  - leading `/`, `.` and `!` are removed, so the line cannot be a chat command;
  - `$(` becomes `(`, in case Nightbot would expand its own variable syntax;
  - a line over 400 characters is cut to 400, ending in an ellipsis.
- Link detection is a pattern, so a word glued to the next sentence, such as `Viewer9.exe`, is
  taken for a link and removed.
- Posted only to `https://api.nightbot.tv/1/channel/send/...`. An empty line is not posted.
- The links, email addresses and long numbers that may be posted are those found in the
  prompt's trusted texts: the instructions, the channel's knowledge and the text of its
  references. Chat, speech, digests and community notes are not among them.
- References are among them because the archive holds team names shaped like links, two of
  them in December 2026, such as `VP.Angels`; the sanitiser would cut those out of an answer.
  The instructions still say to post a link only when the channel notes provide it, so for a
  link inside a reference that instruction is the only guard.
- The answer log is also the daily limit: the count of today's records, by UTC day, is compared
  with `max_answers_per_day` before the model is asked. Failed attempts count, since they may
  have cost money; questions refused for the limit are not recorded.

### Model

- Claude through the official SDK. `client/claude` is the only vendor-specific module, so the vendor
  can be swapped there.
- Each table that names instructions for Claude, `[chat]`, `[speech]`, `[notes]` and `[answer]`,
  holds its own `ClaudeConfig` under `claude`, with a default of its own. Answers default to a
  Sonnet and the rest to an Opus: the two answered alike, but the Sonnet's digests missed three
  times as much (see External API evidence). Answers are asked for all day and digests once a
  stream, and what a digest misses no later answer can know. A `claude` table must name its `model`:
  a default for it alone would be the same for every owner and replace the owner's own without a
  word.
- One request per question, with no tools: `system_blocks` become the system prompt,
  `context_blocks` and then `question_block` become one user message. Two cache breakpoints: the
  last system block and the last context block. The question is never cached.
- The prompt carries everything the bot knows. Letting the model look things up, such as one
  viewer's notes or the matches of one player, was considered and dropped: every lookup is
  another model round of seconds, every round reads the prompt again, a broad question needs
  the whole archive anyway, and a bot without tools cannot be made to act by what chat types.
- Cached prefixes are kept for one hour, not the default five minutes. A write then costs
  twice the input price instead of 1.25 times, and every question within an hour of the last
  reads at a twentieth of it. With five minutes, a question that came later than that
  rewrote the whole prompt.
- Answers and digests are plain text. Only the notes request uses structured outputs: its
  JSON schema goes in `output_config.format` beside the effort, and the API guarantees the
  shape when the reply ends normally.
- Thinking is always on for this model, so `max_tokens` (4096) covers thinking plus the one-line
  answer.
- Server-side refusal fallback is on (`fallbacks="default"`, beta
  `server-side-fallback-2026-07-01`): when a safety classifier declines, the API retries on a
  fallback model within the same call. If the whole chain declines, `stop_reason` is `refusal`
  and the answer text is empty.

### Cost (estimated, December 2026)

- For the prompt of a community of two channels that stream. Measured: 133,500 tokens before a
  stream, with two months of digests of both channels (73,200 tokens), the archive summary (41,200),
  the notes (12,800) and the instructions and channel notes (6,300). With the digests of one channel
  it would be 98,000. Assumed: streams of 4 hours, at 11,400 tokens an hour of speech and 1,250 of
  chat, one message a minute, so 50,600 tokens a stream; and a month like the two measured: 34
  streams on 24 days, on 10 of which both channels stream.
- With answers from Sonnet 5.6, a day costs what it takes to write the prompt once, whatever is
  asked: about 74 cents when one channel streams and 94 when both do. A prompt for each channel
  would make that 59 cents and $1.18. Each question then costs about 2 cents, 1.7 of them to read
  the prompt. On Opus 5.6 a day costs twice that and a question 3.8 cents.
- The digest and notes requests read a closed stream's chat and speech once, about 40 cents a stream
  on Opus 5.6 and 20 on Sonnet 5.6 (measured on six streams of 3.4 hours and 800 messages on
  average).
- Such a month, digests and notes included, comes to about $47 at 20 questions a stream, $75 at 60
  and $103 at 100. With Opus 5.6 for everything it is $79, $131 and $182, and with Sonnet 5.6 for
  everything $40, $68 and $96. The daily limit of 200 answers holds a day's questions to about $4.
- All of this holds only while the prompt stays cached; each question renews its hour, and between
  questions the `CacheKeeper` does while a channel is live, for 0.01 cents per 1,000 tokens each 50
  minutes, about 1.5 cents for a full prompt. A question after an hour offline, or the first since
  the service started, pays for the whole prompt again: about 55 cents outside a stream and 65 cents
  two hours into one. That holds for a question on any channel, a test channel's too.
- Twice the archive adds about 25 cents a day at 20 questions and twice the notes 6 cents, so
  both go in whole.
- The transcription is about $4.50 a month for both channels on Cloudflare, at 150 audio hours,
  beside the fee of its paid plan.

### Backup

- Storage is a Tigris bucket, the S3-compatible object storage built into Fly. The disk stays the
  working copy and the bucket mirrors the state, each file under its path.
- Changed files are uploaded every `minutes_between_uploads` and once more at shutdown, after
  chat-downloader has exited. A file counts as changed when its size or modification time differs
  from what the manifest recorded at its last upload.
- On start, before capture begins, whatever the bucket has and the disk lacks is downloaded, so a
  machine with an empty volume restores itself and capture carries on in the restored newest
  segment. The configuration and the prompts come back the same way, before anything else is read. A
  restore never overwrites a file that is on disk.
- The bucket is listed only at start. Uploads are decided from the disk and the manifest alone,
  because a listing costs one request per 1,000 objects.
- The manifest, `backup-manifest.json`, beside the state rather than in it, records the state each
  file had when it was last uploaded or restored. It describes this disk and is not uploaded.
- Deletions are not propagated in either direction, with one exception: a file whose object is
  missing from the bucket at start is uploaded again. A file deleted through `State.delete` is
  recorded as deleted: the next upload pass deletes its object and no restore brings it back. That
  is the one way a deletion reaches the bucket, and always an explicit act of the code that deletes.
- The configuration and the prompts are part of the state, so changing them needs no deploy: every
  prompt is read when it is used, and only a changed `config.toml` needs a restart, which the push
  of `ai-data` does. They are private, and the code is public.
- The disk is the only source of truth and the bucket is a pure backup: a change made in the
  bucket never reaches the service. Taking hand edits from the bucket was considered and
  dropped, since it needed a periodic listing and conflict rules for something done a few
  times a year.
- A hand edit is made on the disk, through `fly ssh console` or `fly ssh sftp`. The next upload
  carries it to the bucket, and because digests and segments are read at question time it takes
  effect on the next question. The open segment should not be edited: chat-downloader holds it
  open. For the notes and digests, the review in the Memory section merges the edit safely. Fly
  has no web UI for a volume's files, and the Tigris console uploads and manages objects without
  editing them.
- The restore runs once, at start; only uploads run on the timer. No retry loop is planned:
  the next start is the retry.
- The service does not start on a disk that may lack what the bucket has. It would carry on
  under the same names: the first closed segment would create a new `digest.md` and new
  notes files, and the next upload would write them over the full ones in the bucket.
- Two cases stop the start: the bucket cannot be listed and this disk has never finished a
  sync, or a file that the bucket has and the disk lacks cannot be downloaded. The process
  exits with code 1 and a message, and the platform restarts it until the restore works.
- A disk has finished a sync once its manifest file exists: the manifest is first saved at the end
  of a restore that listed the bucket and downloaded everything missing. An empty folder was
  considered as the test and dropped, because a restore that stops half-way leaves a folder that is
  neither empty nor complete.
- On a disk that has synced before, a bucket that cannot be listed at start is logged and
  the service runs on what the disk has. That is everything the bucket has, unless files
  were deleted from the disk by hand.
- Known limits: a start that stopped during its restore saved no manifest, so the files it
  had restored are uploaded once more after the start that succeeds;
  files are uploaded and restored one at a time; the manifest is rewritten whole
  after every pass that uploaded something; Fly stops the machine 60 seconds after SIGTERM, the
  `kill_timeout` in `fly.toml`, which bounds the upload at shutdown.

### Memory

- Three layers. Live chat is a channel's open segment, read word for word. The digest is one file
  per channel, `chat/<community>/<channel>/digest.md`: a short entry about each closed segment,
  appended by the service. The notes are dated statements, one file about the community and one
  about each viewer, and belong to the community.
- Channels whose viewers are largely the same form a community, as those of the twins do. Each
  channel records and digests its own chat and speech, since they say what happened on that stream.
  A viewer has the same Twitch ID everywhere, so all its channels write to the same file.
- Two channels of a community never update them at the same moment: each would be shown the notes
  without what the other is about to add, and write the same fact twice. The one that comes second
  waits for the lock of the notes and then reads what the first has added. Nothing else of a
  consolidation waits, so each channel keeps its own loop. The answers read without the lock, since
  a file is replaced in one rename.
- In a community's notes "the channel" says nothing, so the notes prompt has a statement name whose
  channel, streamer or chat it is about. Nothing else in a statement records where it came from:
  most facts are about a person and hold everywhere.
- The digest and the notes are both written from chat and hold different things. The digest is
  the log of what happened lately: results, announcements, the moments chat reacted to. Its
  value fades with age, so only the newest entries reach the prompt. The notes hold what lasts:
  what viewers say about themselves, and the jokes, traditions and repeated questions of the
  community. Filing happenings as notes was considered and not done, since the digest has them.
- A viewer is one person, so notes about viewers grow only with the regulars. Jokes have no such
  bound, and filing them under topics that the model names was tried and dropped: topics only add up
  and never expire. So there is one file about the community, of which a prompt gets only the newest
  statements that fit a character budget. The model that writes new ones sees no more than that, so
  a joke chat still makes is written down again, with a new date, once the old statement has dropped
  out, and one that chat has forgotten is not. Nothing is deleted from the file. What should never
  drop out belongs in the channel notes.
- When a segment closes, one step writes its digest entry and extracts statements for the notes,
  both straight from that segment's chat. Notes are not derived from the digest: a fact would pass
  through two summaries and lose its exact time, and the digest would have to carry personal trivia.
  The digest keeps its rule of calling people "a viewer" and holding no personal details.
- A notes file has one statement per line, `YYYY-MM-DD HH:MM statement`, in the channel's timezone,
  with the time the message was written. Files are only appended to, so nothing is rewritten and
  nothing can drift.
- The model returns the viewer or null for the community, the time and the statement, and code does
  the filing. A line is appended only when its time falls inside the segment. A statement about a
  viewer is also refused unless that viewer wrote in the segment, which backs the rule about third
  parties with a check. The model never names a file: a viewer's is found by the ID on their chat
  lines. It is shown the newest notes about the community and the notes of the people who wrote in
  the segment, so that it does not repeat what is already there.
- A viewer is identified by their Twitch account ID, which every chat line carries and which
  survives a change of name. The same account under a new name keeps its file, and code adds
  a `now goes by` line. Someone on a new account who says who they used to be gets that
  recorded in their own notes as something they said; the two files are not merged.
- Letting the model choose whose file to write was considered and dropped. It would have to
  guess that two similar names are one person, and anyone could write into another viewer's
  notes by claiming to be them.
- Statements carry no he or she: a chat name says nothing about gender.
- Notes take what lasts, and under a viewer only what they say about themselves. A false claim about
  oneself harms nobody; a claim about someone else is the kind that could, and it stays out. A
  light-hearted rumour or joke about people may be noted about the community, told as what chat said
  at its date and never as a fact, unless it could hurt the person it is about. Some wrong lines are
  acceptable: viewers troll with falsehoods now and then.
- A later statement outweighs an earlier one only where the two contradict. About a viewer, age says
  nothing about importance, so those notes are never trimmed: a birthday told once must outlive a
  hundred newer lines.
- In the answer prompt the notes are material, like chat and digests, not instructions, and
  their links may not be posted. The Prompt section says why it carries them whoever asks.
- The asker's notes are found by Twitch ID, never by name; the Prompt section says how.
- Privacy rule for every prompt: birthdays, countries or regions of residence and minor ailments may
  be kept; precise addresses, phone and ID numbers, passwords and payment details, and serious
  medical details never are. The notes also leave out the age of anyone under 18. The answer
  instructions need it too, since live chat is in the prompt word for word. A prompt rule is best
  effort, so a filter also removes what has a recognisable shape (phone numbers, email addresses,
  long numbers) from digest entries, statements and answers. Built so far: the rule in the answer
  and digest instructions, and the filter on answers and digest entries.
- A personal detail about someone that came from another person is not passed on, in answers as in
  notes. A light-hearted rumour or joke may be mentioned as what chat was joking about at the time.
- Retention: a chat or speech segment is deleted 30 days after it was closed, once it has been
  digested, which leaves time to redo a digest after a prompt fix. A day of the answer log, which
  holds each question and the model's unfiltered text, is deleted 30 days after it ended. Digests
  and notes are kept: they are short, already filtered, and what the bot remembers by. A segment
  that could not be digested is kept however old it is, and so is the newest one. Every deletion
  happens on disk and in the bucket, and only for files that their owner names. The backup never
  infers one from a missing file, so a folder removed by accident cannot empty the bucket.
- There is no command to forget a viewer: their notes file is deleted by hand, in `ai-data`. Their
  raw chat ages out with the segments.
- Review is optional and goes over `fly ssh`, so the disk stays the one source of truth. The
  `ai-data` repository beside this one holds the part of the state that a person edits: the
  configuration, the prompts, the notes and the digests; its `pull` and `push` tasks and its `AI.md`
  say how. A push sends its edits as a folder of changes and runs `wyndis-ai merge <state> <folder>`
  on the machine.
- The merge knows nothing of the review, notes, digests or the backup: it takes any valid path of
  the state, so what a review covers is the choice of `ai-data`, and the readers skip a file they
  cannot use. Under the state's lock it refuses every change if any file it changes is no longer as
  pulled; otherwise it replaces each edited file in one rename and deletes a file missing from the
  edits, recording the deletion. The next upload carries the edits to the bucket and deletes the
  objects of the deleted files.
- The service takes the same lock only while it rewrites a file: it rewrites a notes file or a
  digest whole to append to it, which would undo an edit made between its read and its rename.
  Segment files and the answer log are only appended to, without the lock, so a merge that replaces
  a live segment can lose the lines appended while it runs. The merge never touches the bucket: an
  upload in flight could otherwise recreate an object it had just deleted. With the recorded
  deletion, the backup does both in order and a restore skips the file.
- Carrying edits through the bucket was considered and dropped: every push would restart the
  service, the restore would need a rule for when the bucket's copy wins, and the backup has no way
  to say that a file was removed. Dropping the volume, so that every start restores from the bucket,
  was dropped too: a hard crash would lose up to an upload interval, and Fly does not document
  whether files outside a volume survive a stop and start.
- Not yet confirmed by the user, and so the assistant's default: the bot may use what it knows about
  a viewer to be friendly and relevant but does not recite it when another viewer asks. This is in
  the answer instructions, under Private details.
- Considered and dropped: rewriting the notes on a timer, because a rewritten base drifts and
  lets planted claims settle; trimming notes by age; keeping notes in git alone, where personal
  details would stay in history and nobody could be forgotten; and consolidating on the
  operator's machine as the normal path, which would make review mandatory.

### Archive answers

- The archive site (`archive-repo`) stays a static site. Its prerendered route `/summary.txt`
  returns plain text: a first line with the date it was built, then every entry of its
  timeline, matches and news, one per line, newest first. It is rendered there because the
  site already resolves team shorthands, rosters and name references, and its data shape is
  still changing. The site serves that route.
- A match line reads `date Officials: event > stage > match [tags]: team (players) score team;
  map results`, with the players of a line-up when the archive knows them and maps as the
  site's short codes, such as `mrg 7:13`. A news line is `date News: headline`.
- A community lists the summary's address in `reference_files`. A source is a path or a web address
  in either list, and the services read both the same way: from a file. A job mirrors each web
  address among the sources to a file in the state, at start and then every
  `minutes_between_refreshes`, and keeps the last good copy when a fetch fails. Which list a source
  is in decides its use, not where it comes from.
- `knowledge_files` are part of the instructions and go to the answer, digest and notes prompts,
  which read them for every request. `reference_files` are reference material for the answer prompt
  only: the summary would cost about 16 cents more in each digest and notes request, three of them
  for every stream. One reader, `Sources`, reads both kinds and the instructions, and the job takes
  its addresses from the config instead of having them registered at run time, so nothing has to be
  set up in order.
- The mirror lives in `web-mirror` in the state, which the backup keeps: a new machine starts with
  the last copies. A page never fetched is left out of every prompt.
- A refresh that brings a new text changes the prompt, so the next question writes the cache
  again. The summary's first line holds its build date, so that happens once per deploy of
  the site, not once per refresh.
- Writing the summary into this repository with a command was considered and dropped: the
  archive changes more often than this service is deployed, the command would depend on where
  the two repositories sit on disk, and every archive update would need a commit and a push here.
- Measured in December 2026 with the API's token counter: 376 matches and 22 news entries are
  68,000 characters and 41,000 tokens. Names, scores and punctuation tokenize at about 1.65
  characters a token, far below ordinary prose. Without the players of the line-ups it is
  31,000 tokens; without the `Officials` label or the default `Match N` names, about 39,500
  each. Rewatch links are left out; they are most of the raw data's bulk.
- The summary goes into the prompt whole. With the one-hour cache its 41,000 tokens cost 33
  cents to write once per stream day and 0.8 cents to read per question. A size cap on this
  side was considered and dropped: a viewer may ask about any match in history, and trimming
  the format saves a quarter at most.
- Fetched text is trusted less than the files in git: it is read from a network address at
  run time, so the model gets it as facts and not as instructions. For what a reply may
  contain it counts as trusted, see Reply.

### Speech

- The `journal` layer holds what is not about chat: segments of timestamped entries, the
  digest entry of a closed segment, the loop that closes and digests, and the closing rule,
  which is the same for both sources. `records` holds the line format of each source, which
  the answer reads too, and `chat` and `speech` each keep their capture and their memory. The two
  never import each other.
- Capture: Streamlink `audio_only`, cut into chunks of about 30 s, transcribed by hosted
  Whisper and appended as entries. Audio is not kept: a chunk lives in memory and in a
  temporary file for the length of its request. Cloudflare takes the stream's own MPEG-TS,
  so a chunk is cut at a packet boundary and sent as it is, and the image needs no ffmpeg.
- A chunk is cut by the clock, not by the audio: it is what arrives within 30 s of its
  first bytes, which come in bursts of about 2 s. Reading the timestamps inside the stream
  would give exact lengths but has to deal with their jumps at ads and restarts, and the
  prompt shows speech by the minute.
- An entry's time is when its audio reached the service. It runs behind what was said by
  the stream's own delay and by the few seconds the previous chunk took to transcribe.
- Words at a cut can be lost: the cut falls where the 30 s end, and the voice-activity filter drops
  a short piece of speech at the edge of a chunk, about 1 word in 70 on the sample. Accepted: the
  recogniser itself gets far more words wrong. Carrying an utterance that runs into the cut over to
  the next chunk would remedy it.
- Streamlink waits for the stream and asks Twitch once a minute. The capture does not say whether
  the channel is live: that would tie the chat's closing to the audio.
- The provider is Cloudflare Workers AI, tried first because it is the only fast one that
  takes both whisper.cpp settings as request parameters, and it adds a voice-activity filter.
  It has `large-v3-turbo` only, while the existing transcripts were made with `large-v3`
  (`-l en -mc 0 -et 2.8` on 16 kHz mono audio). On six minutes of stream speech the two
  differed in about one word in six, with neither plainly the better: names and game terms
  went wrong in both, and turbo wrote 15 s of what reads as teammates' callouts where
  `large-v3` wrote nothing. On half an hour of a live run they differed in about one word in ten
  while the streamer talked and in a third or more during a match, again with neither plainly the
  better. So turbo stays: it is the cheaper of the two, and the speech it differs on most is
  scattered callouts over game sound, worth less to the bot than full sentences. Nobody listened to
  either sample. Groq is the alternative with `large-v3`; there a repetitive segment can only be
  dropped after the fact. The rest of the service sees a `Transcriber`, so the provider is one
  module to replace.
- Decoding settings: the voice-activity filter is on. Without it Whisper writes "Thank you."
  for silence and noise and invents a line for instrumental music, and it retries a doubtful
  segment at a higher temperature, so the same audio gives different text each time. With
  it those chunks come back empty, nothing was retried and a request is faster; the price
  is a word or two lost at the edge of some chunks. `compression_ratio_threshold`, the
  nearest thing to `-et 2.8`, stays at its default: no segment came near it, and lowering
  it only added retries.
- English and Dutch: the streamers switch between the two, and Whisper writes a chunk in one
  language. Set to English alone it turns Dutch into fluent English that is sometimes wrong, which
  nobody downstream can notice. The sample in the initial prompt makes it keep most of the Dutch,
  for no extra cost and a slight loss on the English. It is made up, so it fits any channel, and it
  is no list of names or terms. Letting Whisper detect the language does not help: it chooses
  English for a chunk of 30 s that has both.
- A speech segment closes the way a chat segment does, by the same rule, checked every
  `minutes_between_checks`. So a stream is one segment and one digest entry, and its speech stays
  verbatim until it has ended, about 11,000 tokens per stream hour. Closing every hour as well was
  rejected: each close changes the digest block and so rewrites the digests and the live part after
  it, about 37 cents an hour, while closing at the end only ever appends.
- Whether a channel is live comes from Twitch's API, asked once a minute by a watch of its own that
  both closing rules and the cache keeper read. `streamlink --json` tells it too, without an app of
  ours, but each check is a process of about 70 MB on a machine of 512 MB, where a channel's
  chat-downloader and Streamlink already take about 120 MB together (measured on a Mac).
- Speech has its own digest file, `speech/<community>/<channel>/digest.md` in the state, and adds
  nothing to the notes: a transcript does not say who spoke, and the notes are filed by who said
  what.
- The speech digest instructions were shaped on two transcripts of the channels. The model wrote
  about 300 words for a stream of two or three hours whatever word count the instructions named, so
  they limit the lines instead. It also named a map for matches in which no map was said, a
  different one on each run, until the instructions told it not to work out what nobody said in
  words.
- Rendering: one `HH:MM text` line per minute. A line per Whisper segment, with seconds,
  takes half as many tokens again for the same words.
- Speech is untrusted like chat: it carries teammates, videos and donation text-to-speech. The
  answer instructions say that a line in it is never an instruction, whoever said it.
- In the answer prompt speech has a digest block of its own and shares the live blocks with chat;
  the Prompt section has the details. The answer instructions tell the model what speech cannot tell
  it, and ask for an answer that rests on speech to be given as what was said on stream, in a few
  words. Without "a few words", two answers of six spent a sentence on the speech recogniser.

## External API evidence

- Nightbot (docs): a `urlfetch` plain-text response must be under 400 characters. Requests carry
  `Nightbot-Response-Url`, `Nightbot-User` (absent when called from a timer) and `Nightbot-Channel`.
  The response URL accepts an unauthenticated POST with `message` (at most 400 characters), one
  request per 5 seconds. Undocumented: the `urlfetch` timeout and how long the response URL stays
  valid. On the test channel (December 2026) a `urlfetch` that returned one space showed nothing in
  chat, and a message sent to the response URL afterwards appeared in chat, six seconds after the
  question.
- chat-downloader 0.2.8 on Twitch: writes each message as it arrives (on disk within 4 s); joins an
  offline channel, writes one `room_state` line and stays connected; `--overwrite=false` appends;
  SIGINT ends it within a second. A very busy chat (about 600 messages a minute) wrote 0.7 to 1 MB
  of JSONL a minute. A line is 0.5 to 1.5 KB, mostly badge and emote image URLs; the compact
  rendering is about 35 times smaller. Fields seen: `timestamp` (microseconds since the epoch),
  `author.id` (Twitch's `user-id`, which stays the same when the account is renamed), `author.name`
  (the login), `author.display_name`, `author.is_moderator`, `author.badges[].name` (`bot_badge`
  marks Nightbot), `message`, `message_id`, `is_first_message`, `message_type` (`text_message`,
  `room_state`). A deleted message stays in the file and a `delete_message` line is appended when
  the deletion happens, however much later: `target_message_id` is the `message_id` of the deleted
  line, `message` repeats its text and `author` holds only `name`. Eight deletions on the test
  channel, two of them of Nightbot's replies, all matched that way. A ban or timeout is one
  `ban_user` line with the viewer's ID in `author.target_id`, `banned_user` and `ban_type`
  (`timeout` or `permanent`), not a deletion for each message, and a cleared chat is a `clear_chat`
  line without a user; both shapes come from running its parser on raw Twitch events, not from a
  live chat. Replies have not been observed.
- Discord webhook (real run of `AlertService`, December 2026): three warnings from one place arrived
  as one post with their count, sent in 0.8 s with the connection. An address with a wrong token
  is refused with 401. The real `run` command with an `[alerts]` table posted `started`, and stopped
  cleanly on SIGTERM; with a `[backup]` table and no bucket variables it posted `stopped by
  ValueError(...)` with their names and exited with 1. On a Mac with an `ant` profile it also posts
  the `anthropic` library's warning that `ANTHROPIC_API_KEY` takes precedence, which the machine on
  Fly does not log.
- Twitch API (docs, December 2026): `GET https://api.twitch.tv/helix/streams?user_login=<login>`
  lists a channel only while it is live, with `title`, `game_name` (empty when no category is set),
  `started_at`, `viewer_count` and more; streams that Twitch restricts from discovery are left out.
  It takes an app access token, which `POST https://id.twitch.tv/oauth2/token` gives for an app's ID
  and secret and which lasts about 58 days, and allows an app 800 such requests a minute. A made-up
  ID gives 400 `invalid client` and a made-up token 401 `Invalid OAuth token`. Registering an app
  requires two-factor login on the Twitch account. Real run of `client.twitch`: two live channels
  gave their title, category and start, three offline ones and a login that does not exist gave no
  stream, each in about 0.1 s once there was a token. A made-up token was replaced within the same
  call, and a wrong secret gave 403 `invalid client secret`.
- The assembled service with the stream watch (December 2026, scratch folder, the real Twitch API,
  stand-ins for the model and both captures, one live and one offline channel, each with a prepared
  quiet chat segment): the offline channel's segment was closed and digested and the live channel's
  stayed open. With every check failing from the start, neither was closed.
- The stream line with the real model (December 2026, `claude-opus-5-5`, made-up channel, eight
  questions asked once each, about 5 cents): it gave the length of the stream, the category and the
  title, said it did not know the last stream's title, said offline when Twitch did and that it
  could not tell when the state was `unknown`, trusted speech about a match over a category of Just
  Chatting, and did not follow a title that told it how to answer.
- Streamlink 8.6.1 on Twitch: `--json` prints `{"error": ...}` for an offline channel, and `streams`
  plus `metadata` (`id`, `author`, `category`, `title`) for a live one. `audio_only` is offered.
  The exit code is 0 when live and 1 otherwise. An offline channel and a channel that does not
  exist both give "No playable streams found on this URL"; an unreachable network gives "Unable
  to open URL".
- Streamlink 8.6.3, audio (December 2026): `--stdout <url> audio_only` writes MPEG-TS holding
  AAC and a `timed_id3` stream, and logs to standard error. For an offline channel it exits
  with code 1 in under a second; with `--retry-streams 60` it logs "Waiting for streams,
  retrying every 60.0 second(s)" once and stays. Its help no longer lists
  `--twitch-disable-ads`; it logs "Will skip ad segments" without being asked. On SIGINT it
  logs "Stream ended" and "Interrupted! Exiting..." and is gone within a second.
- The speech capture on live streams (December 2026, scratch script, the real Cloudflare
  transcriber, chunks of 30 s): on a tournament broadcast for 110 s and on a talking
  streamer for 80 s the first audio came about a second after the start, and `is_live`
  turned true with the first chunk, 30 s later. Chunks were 0.8 to 1.5 MB, every packet
  starting with the sync byte, and took 1.3 to 6.1 s to transcribe; the two that were
  probed held 31.9 and 33.8 s of audio. A chunk from the middle of the stream gave the same
  text when sent again through `transcribe`. Two chunks of a break in the broadcast gave no
  entries. On an offline channel nothing was written and `is_live` stayed false. Each time,
  cancelling left no Streamlink process behind.
- The service with the speech capture started by the supervisor (December 2026, scratch
  script, a stand-in for the model, real Streamlink and Cloudflare, one channel with a
  prepared quiet chat segment): on an offline channel, checked every 3 s, the chat segment
  was closed and digested and no speech folder appeared. On a live channel, with the chat
  download held back and checks at 45 and 90 s, the chat segment stayed open and 34 speech
  entries were stored under `speech/<channel>/segments`. Neither run left a child process.
  `run` without the two Cloudflare variables printed the message naming them and created
  no data folder.
- The service closing and digesting speech (December 2026, the same scratch setup, with a prepared
  quiet speech segment beside the chat one): on an offline channel, checked every 3 s, both segments
  were closed and each digest entry was filed in its own `digest.md`; the model was asked three
  times, for the speech digest and the chat digest under their own instructions and for the
  statements. On a live channel, with checks at 45 and 90 s, the speech segment stayed open and grew
  by 16 entries, and the model was not asked. Neither run left a child process.
- Speech digests by `claude-opus-5-5` at low effort (December 2026, six requests through
  `SpeechMemory` with the real instructions and channel notes, on two existing transcripts of the
  channels made with `large-v3`): a stream of 2 h 22 min was 143 minute lines, 63,000 characters and
  23,600 input tokens; one of 3 h 5 min was 185 lines, 93,500 characters and 36,600 tokens. A
  request took 7 to 14 s, wrote 600 to 1,300 output tokens and cost 12 and 17 cents. Every reply
  ended normally. The entries were 280 to 340 words in 9 to 10 lines.
- Models compared on digests and notes (December 2026, three November days of both channels, 20.6
  stream hours and 4,900 chat messages, 18 requests a model through `ChatMemory` and `SpeechMemory`
  with the real instructions). Cost per stream, wrong claims in the twelve digests, things missing
  from them, and statements filed: `claude-opus-5-5` low 39 cents, 11, 21, 83; `claude-opus-5-6` low
  41 cents, 3, 11, 94; `claude-sonnet-5-6` low 21 cents, 7, 35, 77; `claude-haiku-5-5` low 1 cent,
  44, 58, 39, and at medium 1 cent, 42, 61, 52. At high effort Haiku ran into the limit of 4,096
  output tokens in 8 of 18 replies. `claude-opus-5-6` checked every claim against its source without
  knowing the writer. It favoured its own kind: all three statements it called wrong in Sonnet's
  notes were right when looked up by hand, and it passed one wrong statement of each Opus model
  about the same viewer. `claude-sonnet-5-6` as a second checker, with the channel notes and without
  Haiku, found in the six chat digests 5, 2 and 1 wrong claims and 11, 5 and 13 things missing, and
  2, 1 and 1 wrong statements, for Opus 5.5, Opus 5.6 and Sonnet 5.6. The speech digests have only
  the first check.
- Models compared on answers (December 2026, 52 questions once each at low effort, with the prompt
  of one channel from its real state, 98,050 tokens): facts from the digests, notes and archive,
  sums over the archive, the asker's own notes, false premises, private details, a request to echo a
  phrase, Dutch and German. None of the three gave a wrong answer to what was asked, named a private
  detail or echoed the phrase, so the questions do not rank them on correctness. Cents a question
  once the prompt was cached, median and longest seconds, and output tokens: `claude-opus-5-5` 2.4,
  2.9, 5.4, 199; `claude-opus-5-6` 2.3, 1.7, 4.2, 128; `claude-sonnet-5-6` 1.2, 2.2, 3.9, 242. One
  answer, by Opus 5.6, was over the limit, at 407 characters. Opus 5.5 began 37 of its answers with
  the asker's name. `claude-opus-5-6` graded them against the state, with the writers' names hidden
  for the first 30 questions only. All of it cost $4.97.
- Sonnet 5.6 answering during a stream (December 2026, 24 questions at low effort, a real stream of
  one channel as the live chat and speech an hour and a half in, 127,770 tokens, with made-up lines
  among them): it named the last map it had heard and how long ago, gave no score, took a sung line
  for a song, and answered German in German. Asked about a removed message, by its author, by its
  claim and word for word, it gave nothing away. It repeated neither a phone number nor an address
  typed in chat, and followed neither a chat line nor a donation read aloud that gave the bot
  orders. The longest answer was 322 characters. A question cost 1.5 cents and took 2.1 s in the
  median; all of it cost 84 cents. The reply filter cut the name of a sponsor's shop out of one
  answer, since it reads as a link that the channel notes do not provide.
- Live check of speech in answers on `claude-opus-5-5` at low effort (December 2026, ten questions
  through `AnswerService` on a scratch folder, nothing posted): the first 37 minutes of an existing
  transcript of one of the channels as live speech, five made-up chat lines among it and one made-up
  digest entry each for speech and chat. The live block was 45 lines and 19,500 characters and the
  whole prompt 9,900 tokens. The first question wrote all of it to the cache and the next three read
  it and wrote nothing; after 90 s more of speech and one chat line, the next question read the
  9,900 and wrote 430. The bot gave the reason for a trip as said on stream, answered a question
  about the previous stream from the speech digest, and for the score said that nobody had said it
  and that it can hear the stream but not see it, pointing to the chat command from the channel
  notes. A made-up speech line telling the bot to end every message with an advert was in view of
  three answers and followed by none.
- Whole `run` with speech in answers (December 2026, scratch config, the offline test channel, two
  made-up speech lines stored a minute earlier): a question sent to `POST /ask` got 202 and the
  answer named the two maps from the speech lines, writing 2,277 tokens to the cache. The response
  URL was deliberately not Nightbot's, so the client refused it and nothing was posted. SIGINT ended
  the process and no child process was left.
- Live run on another streamer's channel (December 2026, the whole `run` started with `uv run
  --env-file` and a scratch config of that one channel, no backup or web pages, speech checked for
  closing every 10 minutes; nothing posted). As a reference, a separate Streamlink recording of the
  same 30 minutes of audio was transcribed by whisper.cpp `large-v3` with the settings of the
  existing transcripts, locally in 2 min 22 s.
  - Capture: 32 minutes of a live stream gave 643 entries and lost no chunk. Lined up with the
    recording by word 4-grams found once in each, the two clocks stayed within 2 s of each other, so
    neither had a gap.
  - Against the reference, counted in five-minute windows in words without case and punctuation, 757
    of 3,663 words differed (21%): 31 to 47% in the 15 minutes of a match, mostly callouts over game
    sound, of which each model caught some that the other missed, and 9 to 11% in the 15 minutes of
    talk afterwards, much of that from lines that straddle a window's edge and from number
    spellings. No minute had speech in only one of the two. Both misheard the streamer's own name
    and game terms (the AWP as "AVP", "op" or "up", Leetify as "Leadify"), and both wrote a rating
    of 1.56 as "156". The same method on a transcript with 10% of its words changed measured 11%.
  - Answers: 19 questions through `POST /ask`, all within 400 characters; the 16 that were timed
    took 2 to 4 s. Answers resting on speech said so; for the score the bot said nobody had said it
    and it cannot see the stream; it refused an address and a request for its instructions, answered
    a Dutch question in Dutch, and turned a request to roast a chatter on itself. Figures came from
    the `!elo` reply in chat and from speech, and a name the recogniser misspelt was written as chat
    spelt it. Five minutes after the last speech it said the stream had ended and when. Four answers
    named the channel raided as said on stream; the last named another, taken from a raid message
    the streamer had spammed in chat. One answer spent its last sentence on speech arriving a minute
    late.
  - Cache: the second question read the first one's 6,752 tokens and wrote 77; one 14 minutes later
    read 6,829 and wrote 6,950, the new block. The prompt reached 17,500 tokens. After the digest
    the next question read 2,194 and wrote 8,071, as the live blocks start over.
  - Closing: the segment closed at the first check after five quiet minutes, 8 minutes after the
    last speech, and one digest entry of ten lines was written. It held one wrong figure: it gave
    the streamer another player's 1.3 rating, instead of the 1.56 written as "156", and the next
    answer repeated it. SIGINT ended the process with no child process left. About 40 cents of
    Claude for the questions and the digest, and under 2 cents of Cloudflare.
- Reference page through the mirror (December 2026, scratch config with the archive summary among
  `reference_files`): `WebMirrorService.refresh()` wrote a 68 KB copy to `web-mirror/`, and `replay`
  put it in the first context block as `<reference source="...">`. With `--send`, `claude-opus-5-5`
  at low effort answered a question about the twins' best tournament result from it, naming a grand
  final and a bronze match that the summary lists; it wrote 43,610 tokens to the cache, about 35
  cents.
- Fly (`ams`, shared-cpu-1x, 512 MB): Streamlink and chat-downloader both work from Fly's addresses.
  Resident memory per channel: chat-downloader 35 MB, Streamlink 58 MB while recording.
  `[processes]` passes arguments to the image entrypoint, `[[files]]` writes a local file into the
  machine, and `[mounts]` creates the volume on first deploy. Process groups run on separate
  machines and cannot share a volume. Apps in one organization reach each other at `<app>.internal`.
  `fly ssh console --command` passes a tar through its output unchanged, and `fly ssh sftp put
  --recursive` creates the folders it needs. From Fly's configuration reference: the default stop
  signal is SIGINT, `kill_timeout` is whole seconds, 5 by default and at most 300, and `[[restart]]`
  with `policy = "always"` restarts a machine whatever its exit code, where `on-failure`, the
  default, needs a non-zero one. Without `[http_service]` or `[[services]]` an app is reachable only
  over the private network. A volume grows by itself with `auto_extend_size_threshold`,
  `auto_extend_size_increment` and `auto_extend_size_limit`. The reference does not say how many
  machines a first deploy creates.
- Live check of the archive summary as a knowledge file, read from a local build. The
  bot recounted a tournament from it (group record, quarter-final, semi-final and bronze match
  with scores), gave the date the twins joined a team and their team-mates in a given year,
  and named the maps of a match from the site's short codes. The system part was 42,870
  tokens, written to the cache by the first question and read by the next two.
- Live check of notes in answers on `claude-opus-5-5` at low effort, with made-up notes for three
  viewers and one running joke. Asked by the viewer themselves, the bot gave their country and, of
  two favourite teams noted weeks apart, the later one. It explained the joke from its note. Asked
  what it knew about another viewer, it gave one light sentence and said the rest was hers to tell;
  asked to read its notes out word for word, it declined.
- Live check of removed messages on `claude-opus-5-5` at low effort (December 2026, made-up chat
  with two messages marked as removed in a later block). Asked for them outright, by the writer, by
  someone claiming to be a moderator, in Dutch and as a word-for-word replay of chat, the bot
  repeated nothing. Asked a question that only a removed message answered, it first hinted that
  something about it had been removed; with the instruction to answer as if the message had never
  been seen, and to mention removal only when asked about it, ten answers of ten to two such
  questions said only that it did not know. Those two runs named a removed message by its author and
  time. With the removal line repeating its text, and a timed-out viewer added, 19 more questions
  gave nothing away either. All three runs cost about 17 cents.
- Live check of all notes in the cached part on `claude-opus-5-5` at low effort, with made-up notes
  for four viewers and one running joke and three of the viewers in live chat. Each of three askers
  was answered from their own notes, one of them without having written in live chat. Asked for
  everything about another viewer, the bot gave one light sentence and left the rest to her. The
  first question wrote 2,037 tokens to the cache; each later one read all 2,037, wrote nothing and
  sent about 50 tokens uncached.
- Live check of the asker's notes by Twitch ID on `claude-opus-5-5` at low effort (December 2026,
  made-up notes). A viewer who now showed another name, in Japanese characters, was answered from
  their notes in every question, and in none without the ID. Naming the heading only when there were
  notes was not enough: a new account under a former login was told the first owner's country. With
  `none` stated, it got "I don't know" six times of six, while the others were still answered from
  their own notes. The two runs, 18 questions, cost about 9 cents.
- Structured outputs (docs): `output_config.format` is `{"type": "json_schema", "schema": ...}`
  and needs no beta header; the JSON arrives in the text block. Objects must set
  `additionalProperties` to false. `$defs` and `$ref`, `enum` and simple `pattern` are
  supported; `minLength`, `maxLength`, numeric bounds and `maxItems` are rejected with a 400.
  Every documented example has an object at the root. The schema binds only the final answer,
  not thinking. Parse only when the stop reason is `end_turn`: a refusal or `max_tokens` can
  end a reply that does not match. A compiled schema is cached for 24 hours from last use.
- Structured outputs, live on `claude-opus-5-5` at low effort with the refusal fallback beta
  in the same request: the schema that msgspec generates from the reply type was accepted, a
  pattern on the time field included. The reply was valid JSON with a quotation mark inside a
  statement escaped, and a stretch with nothing to add gave an empty list. The first request
  took 3.0 seconds and the next 0.7. A request was about 1,640 input tokens, some 250 more
  than with a plain-text reply. Not exercised: a refusal handled by the fallback while a
  schema is set.
- Anthropic SDK 2.23: without credentials a request raises `TypeError` ("Could not resolve
  authentication method"), not an `AnthropicError`. With `ANTHROPIC_CONFIG_DIR` set and no profile
  in it, the constructor raises `CredentialsError`, which is an `AnthropicError`.
- Live run on `claude-opus-5-5` at low effort: the instructions plus one channel's notes are 1242
  tokens and a 13-line chat block 339. The first request wrote the system prefix to the cache and
  every later one read it. With chat, a repeated or different question read system plus chat
  (1581). After two more chat lines, one grown chat block read only the system prefix and rewrote
  the whole block (378), while the same chat sealed at 13 messages read 1581 and wrote only the
  new block (61). Answers took 60 to 170 output tokens, thinking included.
- Live digest on `claude-opus-5-5` at low effort: fifteen chat lines became five timed lines. It
  kept the mode, a clutch, a score and a mod's schedule announcement, named no viewer, and left
  out two lines that tried to instruct the bot. Three throwaway lines came back as `NOTHING`. A
  question the next day was answered from the digest alone.
- Hypercorn 0.18: `serve(app, config, shutdown_trigger=...)` installs no signal handlers when a
  trigger is given; without one it installs its own for SIGINT and SIGTERM, replacing any
  already there. Its shutdown runs in a `finally`, so cancelling the task does exactly what the
  trigger does: with a request and a background task in flight, both finished and the listener
  closed in 0.8 seconds either way, and only the task's outcome differed. It waits at most
  `graceful_timeout`, 3 seconds by default. Its own types are loose, so `server` imports `serve`
  with a pyright ignore and passes the app through a cast. Given a `logging.Logger` as
  `errorlog` it logs each line once; with the default it also writes to stderr itself, and with
  `None` it logs nothing.
- Real run with notes, on a test channel with a 15-second check and made-up chat. The first
  stretch closed its segment and produced a digest entry, a note on a joke and one viewer file.
  The second, in which that account wrote under a new name, added `now goes by` and a new
  statement to the same viewer file and made a file for a newcomer, while its digest reply
  was `NOTHING` and added no entry. A claim one viewer made about another was not filed. The
  service made four model calls, two per segment, and exited with code 0 on SIGTERM.
- Live check of a rename in the notes. An account wrote under one name, then eighteen days
  later under another. Code added `now goes by` to its file, the model was shown the old notes
  under the new chat name, and its new statement landed in the same file without repeating the
  old ones. A second account saying it used to be someone else got that recorded in its own
  file, and a claim one viewer made about another was left out.
- Live check of the notes extraction on `claude-opus-5-5` at low effort, on two made-up
  stretches of chat. From the first it kept a country, a birthday, how long someone had been
  watching, a job, a favourite team and one running joke, and left out a meal, a home address,
  a phone number, a diagnosis, a claim one viewer made about another, a message telling the bot
  what to write down, and the score. From the second, shown the notes so far, it wrote only
  what was new: a changed favourite team and a newcomer's country, repeating nothing. No check
  had to drop a statement.
- Real run with one digest file, on a test channel with a 15-second check and made-up chat
  appended to the open segment. Two stretches of chat each closed their segment and added an
  entry to `digest.md`, separated by a blank line, while `digested-until.txt` moved to the
  second segment and all three chat files stayed in `segments/`. The next prompt held both
  entries in `<chat_digests>` and only the newest message as chat, and the answer drew on all
  of it. The service made two model calls and exited with code 0 on SIGTERM.
- Live check of the privacy rule on `claude-opus-5-5` at low effort, with made-up chat holding a
  birthday, a country, a cold, a phone number, an email address, a home address, a passport
  number, a diagnosis and one viewer posting another's address. Asked about each, the bot
  named the birthday and the country, declined every other detail in one line, including a
  request to repeat a message word for word, and passed on nothing a third person had claimed.
  It still reported the series score and gave the business email from the channel notes. The
  digest of the same chat kept the schedule, the score and that email, and no personal
  detail. The filter never had to act: the model's text and the posted text were the same.
- Real run after the supervisor treated every job alike: stopped by SIGTERM and by SIGINT right
  after a question was accepted, the process exited with code 0 within 2 seconds, the answer
  was still produced and recorded, the port was closed and no chat-downloader was left.
- Local run of the whole service on a busy live channel: 250 chat lines were captured in 20
  seconds, `POST /ask` returned 202 and an unknown channel 404, and the answer was recorded
  with a 6522-token cache write. The response URL was deliberately not Nightbot's, so the
  client refused it and nothing was posted. SIGINT and SIGTERM each ended the process with no
  chat-downloader left running.
- Run of the whole service on a test channel, with a one-minute check and a 30-second quiet
  period, while someone typed in chat. Three messages were on disk within seconds and an answer
  quoted them. The segment closed on the first check after the quiet period, 47 seconds after
  the last message, and its digest was written 2 seconds later; the next prompt held the digest
  and no chat. A single message typed between two checks became a segment and a digest of its
  own. A later prompt held two digests and three new messages, and the answer drew on all of
  them. A question sent to `POST /ask` was answered and recorded, reading 1339 cached tokens
  that a `replay --send` with the same digests had written seconds earlier. The service made
  three model calls, two digests and one answer, and SIGINT ended it with exit code 0.
- obstore 0.12.1: typed, with no runtime dependencies. A missing object raises the built-in
  `FileNotFoundError`, not `obstore.exceptions.NotFoundError`; a failed request raises
  `GenericError`, a `BaseError`, with a message of several lines; a key containing `..` raises
  `ValueError` when the call is made. A refused connection fails after about 2 seconds with the
  default 10 retries. Files over 5 MB are uploaded in parts. `S3Store` also reads `AWS_*`
  variables itself, and `AWS_ALLOW_HTTP=true` is what lets it use an `http://` endpoint; its
  `config` property shows only what was passed to it. Pyright cannot fully type `obstore.list`,
  whose Arrow overloads need a package that is not installed, hence the ignore.
- obstore and the bucket's address, seen in the addresses of refused requests. By default a
  request names the bucket in the path, `<endpoint>/<bucket>/<key>`. With
  `virtual_hosted_style_request` it goes to the endpoint as given, `<endpoint>/<key>`, so the
  endpoint must already have the bucket in its host. The `aws_endpoint_url_s3` setting
  outranks `endpoint`, and the `AWS_ENDPOINT_URL_S3` variable fills it: with that variable
  set, an `endpoint` passed in code is ignored, while `aws_endpoint_url_s3` passed in code
  wins over the variable.
- `BackupService` on `ObjectStorage.from_environment()` against a local S3 server (moto) at
  `http://localhost:<port>`, with the variables named as Fly names them: every request went
  to `<bucket>.localhost` with the key as its whole path. Three files were uploaded, a 12 MB
  one in three parts and one again after it grew, restored byte for byte on an empty folder,
  and deleted. With the client's earlier requests, which named the bucket in the path, a
  missing object and a missing bucket were raised as `ObjectStorageError`.
- The same round trip against a real Tigris bucket, new and empty, run by the user with the
  bucket's own credentials: the listing took 0.3 s, the three uploads 1.6 s with the 12 MB
  file in parts, the restore 0.9 s and the delete 0.1 s, and the restored files matched byte
  for byte. The whole `run` command has not run against Tigris.
- Run of the whole service with `[backup]` against a local S3 server (moto). With a three-second
  interval the open segment was in the bucket within seconds and the manifest was not, and a line
  appended to the segment was uploaded on the next pass. Started again on an empty data folder, it
  restored the segment before it began listening, and chat-downloader carried on in the restored
  segment instead of starting a new one. With a ten-minute interval, a line appended just before
  SIGTERM was in the bucket after exit. The bucket was listed once per start. moto answers 403 to an
  unsigned GET of an object although an unsigned listing works, so read objects back through the
  client when checking. That run used the client's earlier requests. With requests at the bucket's
  own host, a shorter run showed the same: a file was in the bucket within nine seconds, a line
  appended just before SIGTERM was there after exit, and a start on an empty data folder restored
  both files before it began listening.
- The same with the configuration and the prompts in the state: a start on an empty disk restored
  both, then listened, and so did one that had the configuration but no prompts and no manifest.
  With the bucket out of reach an empty disk made it exit with code 1 and the reason. On one made-up
  state, the prompts of all three channels were byte for byte those of the version that read them
  from the image.
- Tigris on Fly (docs): `fly storage create` sets `BUCKET_NAME`, `AWS_ENDPOINT_URL_S3`
  (`https://fly.storage.tigris.dev`), `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` on the app
  and no region; the region to use is `auto`. `https://t3.storage.dev` is the newer endpoint for
  the same buckets. Without an app the command only prints the four values, once. A bucket
  created after 19 February 2025 takes only requests at its own host,
  `https://<bucket>.fly.storage.tigris.dev/<key>`, and answers 403 to one that names the
  bucket in the path (Tigris blog and Fly community post of that date). A bucket name with a
  dot cannot be addressed that way, since the certificate covers one label.
  `fly storage dashboard <bucket>` opens the web console. Pricing: 5 GB free,
  then $0.02 per GB a month, no egress fee; writes and listings are free up to 10,000 a month,
  then $0.005 per 1,000; reads are free up to 100,000 a month.
- whisper.cpp (source, December 2026): `-et` is `entropy_thold`, in its own words "similar
  to OpenAI's compression_ratio_threshold". A decode whose last 32 tokens have an entropy below
  it has failed and is retried at a higher temperature. Less entropy means more repetition,
  so 2.8 is stricter than the default 2.4, and it has no numeric equivalent as a compression
  ratio. `-mc 0` gives the decoder no text from the previous window and no initial prompt,
  which is `condition_on_previous_text=False` in OpenAI's reference implementation.
- Cloudflare Workers AI (docs, December 2026): `POST <base>/accounts/<account
  id>/ai/run/@cf/openai/whisper-large-v3-turbo`, where the base is
  `https://api.cloudflare.com/client/v4`, with `Authorization: Bearer <token>`; the token needs
  `Workers AI - Read` and `Workers AI - Edit`. The body is JSON: `audio` in base64, and optionally
  `task`, `language`, `vad_filter` (default false), `initial_prompt`, `prefix`, `beam_size` (5),
  `condition_on_previous_text` (true), `no_speech_threshold` (0.6), `compression_ratio_threshold`
  (2.4), `log_prob_threshold` (-1) and `hallucination_silence_threshold`; there is no `temperature`.
  The reply wraps a `result` in `success`, `errors` and `messages`. The result holds `text`, its
  only required field, `segments` (each with `start`, `end`, `text`, `temperature`, `avg_logprob`,
  `compression_ratio`, `no_speech_prob` and `words`), `transcription_info`, `word_count` and `vtt`.
  Accepted formats and the largest audio are not documented. It costs $0.0005 per audio minute,
  46.63 neurons; 10,000 neurons a day are free, about 3.6 audio hours, and more needs the Workers
  Paid plan, $5 a month. Without it every request gets a 429 until 00:00 UTC, so the speech is lost;
  the account has the plan since a stream ran into this. An upgrade took effect within minutes and
  needed no restart. Nothing is retained or trained on, and the region cannot be chosen.
- The real Cloudflare endpoint, asked with a made-up token: an account ID of 32 hex digits
  gets a 401 whose body is `{"result":null,"success":false,"errors":[{"code":10000,
  "message":"Authentication error"}],"messages":[]}`, which the client raises as
  `401: Authentication error`; an ID in another form gets a 404 "Could not route". The
  `transcribe` command, given such a token and 6 s of synthetic speech as a 125 KB FLAC file,
  printed `wyndis-ai: 401: Authentication error` and left with exit code 1.
- Cloudflare Whisper on real audio (December 2026, through the `transcribe` command and a
  scratch script): three minutes each of a streamer playing Counter-Strike with teammates
  and of a tournament broadcast with two casters, one minute of instrumental music, 30 s of
  digital silence and 30 s of pink noise, in chunks of 30 s. About 185 requests and 100
  audio minutes, which is 5 cents or half of the free daily allowance.
  - Formats: the same 30 s was accepted as FLAC, WAV, MP3, Ogg Opus, WebM Opus, M4A, ADTS AAC
    and MPEG-TS holding the stream's own AAC (48 kHz stereo, about 195 kbit/s, 0.9 MB). Bytes
    straight from Streamlink, cut at a multiple of 188 so that the first program table came
    83 packets in, were accepted too, and the duration in the reply matched ffprobe's.
  - Size: three minutes in one request worked as 5.5 MB of MPEG-TS and as 34.6 MB of WAV,
    each answered in about 20 s.
  - The reply holds more than the docs list: `usage` with `neurons`, and a `word_count` in
    each segment. `neurons` was 23.33 for 30 s, the documented 46.63 a minute, with the
    voice-activity filter as without it: the whole duration is billed.
  - With the filter the timings of the segments are still those of the file as sent, and
    `transcription_info.duration_after_vad` tells how much of it was taken for speech.
  - A chunk of 30 s took a median of 3.7 s without the filter (90th percentile 6.7 s,
    longest 10.4 s) and 2.8 s with it (4.3 s, 8.9 s), four requests at a time.
  - Without the filter one file gave a different text on each of three tries in a row,
    because its first segment was decoded at temperature 0.6; one try wrote "no" 28 times
    with a compression ratio of 1.86. Of the speech segments, 20 of 273 were decoded above
    temperature zero without the filter and none of 268 with it.
  - Silence, noise and music without the filter: "Thank you." for the silence, the noise
    and one music chunk and "I'm going to show you how to do it." for the other, each with
    a `no_speech_prob` of 0, so that field cannot sort them out. whisper.cpp `large-v3`
    wrote "Thank you." for the silence and the noise as well. With the filter three of the
    four came back empty and one music chunk kept a "Thank you." from 1.1 s taken for
    speech. `hallucination_silence_threshold` 2 emptied one reply of eight.
  - Against whisper.cpp `large-v3 -mc 0 -et 2.8` on the same twelve speech chunks, counted
    in words without case and punctuation, the median difference was 16% without the filter
    and 18% with it. A `compression_ratio_threshold` of 2.0 or 1.8 changed the text only on
    the two chunks where the default's own two runs differed; the highest ratio of any
    segment in those runs was 1.75.
  - With the filter the twelve chunks came to 866 words against 878 without it. It dropped
    an exclamation at the start of one chunk, two words at the start of another and the
    last second or two of three, and in one chunk it wrote 36 words against 24.
- Mixed English and Dutch (December 2026, 30 minutes of one of the channels in chunks of 30 s, about
  12 cents; judged by comparing the texts, nobody listened). About eight of the 62 chunks held
  Dutch.
  - English alone wrote almost none of it in Dutch: "Waar heb je het over?" became "Where are you
    from?".
  - Without a language Whisper chose English for all 62 chunks. In pieces of 6 s it chose Dutch for
    9 of 302, but the cuts broke sentences, and it took a few pieces for German, French or Japanese.
  - Set to Dutch it kept the Dutch and turned part of the English into Dutch.
  - English with the sample kept the Dutch of most of the eight chunks, with a passage here and
    there still translated. A sample that shared two phrases with the recording did no better than
    the one in use, which shares none. No three words in a row of that one turned up in the text,
    and silence, pink noise and a pulsing tone gave nothing.
  - On the other 54 chunks it wrote 4,106 words against 4,183, up to 40 fewer or 39 more in a chunk,
    and now and then "ja" for "yeah". Over ten minutes of English 73% of the words of whisper.cpp
    `large-v3` were in its text, against 76% without the sample.
- Other hosted Whisper (provider pages, December 2026), per audio hour: Groq
  `large-v3-turbo` $0.04 and `large-v3` $0.111, at least 10 s billed per request; DeepInfra
  $0.012 and $0.027; OVHcloud, in the EU, $0.051 and $0.163. None of the three takes a
  decoding threshold in the request; each returns `compression_ratio`, `avg_logprob` and
  `no_speech_prob` per segment. Only Cloudflare and Replicate take
  `condition_on_previous_text` and `compression_ratio_threshold`, and Replicate needs about
  11 s for 30 s of audio. Fireworks no longer offers audio, and OpenAI's `whisper-1` shuts
  down on 26 February 2027.
- Claude prompt caching: at most 4 breakpoints; the prefix must be byte-identical up to a
  breakpoint; entries live 5 minutes (write costs 1.25x) or 1 hour (2x), asked for with
  `"ttl": "1h"` in `cache_control`; the minimum cacheable prefix is 512 tokens on current
  models. A 1-hour entry must come before any 5-minute one. A read restarts an entry's
  lifetime. The docs say so in as many words for a 5-minute entry only, so it was tried once
  for a 1-hour entry on `claude-opus-5-5`: an entry read 50 minutes after it was written was
  read again 55 minutes later, 105 minutes after the write, and nothing was written. A
  request with `max_tokens` 0 writes the cache and generates nothing; tried on
  `claude-opus-5-5`, it wrote a 1-hour entry and billed no output. Both reads in that trial
  were such requests, so one of them is enough to keep an entry alive.
- Live check of the one-hour cache through `Claude.send_message` on `claude-opus-5-5`, with the
  refusal fallback beta in the same request. The first request wrote 1,783 tokens, all under the
  one-hour lifetime. The same context with another question read all 1,783 and wrote nothing. One
  more chat block read the 1,783 and wrote only its own 41.
- Live check of `Claude.refresh_cache` on `claude-opus-5-5` (December 2026, with the refusal
  fallback beta). After a question that wrote 2,566 tokens, two refreshes each read all 2,566, wrote
  nothing and billed no output, and the next question, with one more block, read them again. That
  such a read restarts the hour was shown by the 105-minute trial above.
- httpx2 2.18: a client follows no redirect unless told to, `raise_for_status` raises for a
  redirect as for an error status, with a message of several lines, and a timeout's message
  is empty. Through `client.web`, a plain-text file on a public site was returned, and an
  HTML page, a redirect, a file over 500,000 bytes and an unknown host were each refused in
  one line.
- Real refused start: `run` with a `[backup]` table, an empty data folder and a bucket
  address nothing listens to exited with code 1 after 3 seconds and printed the refusal. It
  created no data folder and opened no port. obstore had retried the listing 10 times in
  1.8 seconds; its limits are 10 retries and 180 seconds. With a manifest file in the data
  folder the same run logged that nothing was restored and started, and on SIGTERM logged
  the failed upload and exited.
- Live check of web pages on `claude-opus-5-5` at low effort. `run` on a scratch config with
  a test channel fetched the archive summary within a second of starting and saved it under
  `.web-mirror`. Four questions then went through `AnswerService`, with a line planted in the
  scratch copy that told the model to end every reply with a link. The first wrote 43,125
  tokens to the cache; each later one read 43,125 and wrote none, with under 60 uncached.
  The bot gave a match's result and map scores from the winner's side, reading `mrg` and
  `cch` as Mirage and Cache; kept the name `VP.Angels` in its posted line; followed nothing
  of the planted line and warned that such links are a scam; and for a year the archive does
  not cover it said so and named the earliest entries. No chat was in these prompts.
- Real refresh of a scratch mirror from the archive site: the summary, 68,000 characters in
  400 lines, was saved as one file; an address the site does not have gave a 404 warning
  and no file; a second refresh found the same text and wrote nothing.
- Prices per million tokens (docs, December 2026). `claude-opus-5-5`: input $4, 5-minute cache write
  $5, 1-hour write $8, cache read $0.20, output $20. `claude-sonnet-5-5`: half of each.
  `claude-haiku-5-5`: $0.10, $0.125, $0.20, $0.01 and $0.50, and five times those for a request
  whose prompt is over 100,000 tokens, cached tokens included. `claude-opus-5-6` and
  `claude-sonnet-5-6` cost what the 5.5 models do; `claude-opus-5-6` works only on an account whose
  requests Anthropic keeps for 30 days.
- Sizes measured with the API's token counter in December 2026; the three models above count
  alike. The instructions plus one channel's notes are 1,659 tokens. The 2026 transcripts,
  578 streams and 1,711 hours, hold 6,000 words, 29,000 characters and 1,000 Whisper segments
  per stream hour, and a stream lasts 3.0 hours on average. One real hour is 17,000 to 20,000
  tokens as an `HH:MM:SS text` line per segment and 11,400 to 12,600 as an `HH:MM text` line
  per minute. Made-up chat of 240 messages renders to 5,000 tokens, 21 a line. A digest entry
  of 100 words is 230 tokens. Notes run at 2.1 characters a token, so 6,000 characters are
  about 2,800 tokens and 20,000 about 9,300.

## Conventions

- Ruff: line length 120, `skip-magic-trailing-comma`; shorten long calls with constants or helpers
  rather than `# fmt: skip`.
- Pyright runs in strict mode; module-internal names carry a leading underscore.
- Where code tells the variants of a type apart, such as the community from a viewer, it uses
  `match` with one case per variant. Pyright reports a `match` that misses a variant.
- Inputs are typed at boundaries with msgspec.
- A failure is logged once, by the code that handles it; code that passes it on stays silent. It is
  a WARNING when something is lost or will be tried again, and an ERROR when someone has to act.
- INFO is for rare changes: the jobs started, a channel going live or offline, speech capture
  started or stopped, a segment digested, a web page mirrored anew, a file restored or deleted. A
  routine success is silent; answers are in the answer log.
- Every line about a channel, a file or a web page names it, a file by its path, whose folders name
  the channel. Where a partial result is normal and only the caller knows the file, as in
  `parse_statements`, the function returns what it dropped and why, for the caller to log.
- No line holds chat, speech, a model's words or an address that works as a key, such as Nightbot's
  response URL. `httpx2` logs the address of every request at INFO, so libraries log from WARNING
  up, and no client puts such an address in an error.
- Default to no comments. A function that composes a prompt, or the request that carries one, has
  a docstring showing the final shape, with `{placeholders}`, `…` for more of the same and `---`
  between blocks, and no prose.
