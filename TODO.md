# TODO

Steps in order; each is one reviewable change with its own check.

## Memory

- [ ] `forget` command: remove a viewer's notes on disk and in the bucket

## Speech

- [ ] Move the loop that closes and digests from `chat` into `journal`, leaving `chat` its closing rule, with no change in behaviour
- [ ] `transcribe` command that prints a file's utterances; then, with a Cloudflare token, find on real chunks the settings that stand in for `-et 2.8` and the audio formats and sizes Cloudflare takes
- [ ] Speech capture: Streamlink `audio_only` in chunks of 30 s or less, transcribed and appended as entries; it reports whether the channel is live
- [ ] Speech closing rule and digest instructions; capture and consolidation in the supervisor
- [ ] Answer prompt: digests per source and one live timeline of chat and speech
- [ ] Run on a live channel

## Release

- [ ] Deploy: the app's bucket and its four secrets from `fly storage create -a <app>`, the Cloudflare account ID and token as secrets, Dockerfile, `fly.toml` with a `kill_timeout` that leaves time for the upload at shutdown and a restart policy that keeps restarting a start the backup refused, CI that tests then deploys; remove `capture-test/`
- [ ] `mise` tasks to review memory: fetch the notes and the digest into a local git folder; push one file back under a hidden temporary name, refusing when it changed on the machine since the fetch
- [ ] `wyndis-api`: `/api/nightbot/ai` route that forwards to `POST /ask` and returns a single space; end-to-end test on the test channel; forward the asker's Twitch ID so their notes are found by account

## Backlog

- [ ] Cache keep-alive while live: once a question has been asked, one `max_tokens` 0 request before the hour runs out
- [ ] Digest backfill from the existing VOD transcripts
- [ ] `replay` refreshes the web mirror first, so it prints the web pages on a machine where the service never ran
- [ ] Retention: delete chat segments, and later speech transcripts, some time after they are digested, on disk and in the bucket; decide what the answer log keeps and for how long
- [ ] Trim `digest.md` to a window of recent entries
- [ ] Purge deleted messages and banned users; needs a sample of how ChatDownloader records them
- [ ] Spam collapsing
- [ ] Stream title, category and FACEIT results as context
