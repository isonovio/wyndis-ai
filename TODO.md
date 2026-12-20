# TODO

Steps in order; each is one reviewable change with its own check.

## Backup

- [ ] On an empty data folder, refuse to start when the bucket cannot be listed, so a fresh machine never writes new files over the same names in its backup; the platform's restart is the retry
- [ ] Run against a real Tigris bucket and add `[backup]` to `config.toml`

## Memory

- [ ] `forget` command: remove a viewer's notes on disk and in the bucket

## Archive answers

- [ ] Web mirror: each listed `https://` address is fetched into a file under the data folder at start and on a timer, written in one rename; a failed fetch keeps the last good copy
- [ ] A knowledge entry may be an `https://` address: its mirror goes into the answer prompt as reference material, not as instructions, and its links may not be posted; the mirror job in the supervisor; the archive summary listed for both channels

## Speech

- [ ] Move segments, digest and consolidation from `chat` into a `journal` layer, with no change in behaviour
- [ ] Transcription client for hosted Whisper: choose the provider and find the equivalent of `-mc 0 -et 2.8` on a real chunk
- [ ] Speech capture: Streamlink `audio_only` in chunks of 30 s or less, transcribed and appended as entries; it reports whether the channel is live
- [ ] Speech closing rule and digest instructions; capture and consolidation in the supervisor
- [ ] Answer prompt: digests per source and one live timeline of chat and speech
- [ ] Run on a live channel

## Release

- [ ] Deploy: Dockerfile, `fly.toml` with a `kill_timeout` that leaves time for the upload at shutdown, CI that tests then deploys; remove `capture-test/`
- [ ] `mise` tasks to review memory: fetch the notes and the digest into a local git folder; push one file back under a hidden temporary name, refusing when it changed on the machine since the fetch
- [ ] `wyndis-api`: `/api/nightbot/ai` route that forwards to `POST /ask` and returns a single space; end-to-end test on the test channel; forward the asker's Twitch ID so their notes are found by account

## Backlog

- [ ] Cache keep-alive while live: once a question has been asked, one `max_tokens` 0 request before the hour runs out
- [ ] Digest backfill from the existing VOD transcripts
- [ ] Retention: delete chat segments, and later speech transcripts, some time after they are digested, on disk and in the bucket; decide what the answer log keeps and for how long
- [ ] Trim `digest.md` to a window of recent entries
- [ ] Purge deleted messages and banned users; needs a sample of how ChatDownloader records them
- [ ] Spam collapsing
- [ ] Stream title, category and FACEIT results as context
