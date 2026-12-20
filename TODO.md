# TODO

Steps in order; each is one reviewable change with its own check.

## Backup

- [ ] Hand edits: list the bucket on a timer and take its copy of a file when that changed since the last upload and the local file did not; the same listing retries a restore that failed at start
- [ ] Run against a real Tigris bucket and add `[backup]` to `config.toml`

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
- [ ] `wyndis-api`: `/api/nightbot/ai` route that forwards to `POST /ask` and returns a single space; end-to-end test on the test channel

## Backlog

- [ ] Digest backfill from the existing VOD transcripts
- [ ] Purge deleted messages and banned users; needs a sample of how ChatDownloader records them
- [ ] Cache keep-alive while live
- [ ] Spam collapsing
- [ ] Stream title, category and FACEIT results as context
