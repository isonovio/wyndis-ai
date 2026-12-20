# TODO

Steps in order; each is one reviewable change with its own check.

## Backup

- [ ] Retry a restore that failed at start, on the upload timer, until one succeeds
- [ ] Run against a real Tigris bucket and add `[backup]` to `config.toml`

## Memory

- [ ] Privacy rule in the answer instructions, and a filter that removes phone numbers, email addresses and long numbers from digests and answers; live check on made-up chat
- [ ] One digest file per channel: append each closed segment's entry to `digest.md` and move the digested segment to an archive folder
- [ ] Notes from chat: when a segment closes, extract dated statements into append-only files per viewer and topic, with the subject name and the time checked by code
- [ ] Notes in the answer prompt: all of them within a budget, otherwise whole subjects by relevance; the instructions say a later statement wins where two contradict
- [ ] Retention: move digest entries older than 30 days to the archive, and delete archived files after 30 days on disk and in the bucket
- [ ] `forget` command: remove a viewer's notes on disk and in the bucket

## Archive answers

- [ ] `archive-repo`: publish the `twins` data as one compact text file at build time
- [ ] Fetch it on a timer, keep the last good copy, and add it to the answer prompt after the channel notes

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
- [ ] `wyndis-api`: `/api/nightbot/ai` route that forwards to `POST /ask` and returns a single space; end-to-end test on the test channel

## Backlog

- [ ] Digest backfill from the existing VOD transcripts
- [ ] Purge deleted messages and banned users; needs a sample of how ChatDownloader records them
- [ ] Cache keep-alive while live
- [ ] Spam collapsing
- [ ] Stream title, category and FACEIT results as context
