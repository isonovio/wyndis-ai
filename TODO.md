# TODO

Steps in order; each is one reviewable change with its own check.

- [ ] `server`: internal `POST /ask` that finds the channel by its Twitch login and hands the question to `AnswerService` in the background; config gains each channel's URL
- [ ] `supervisor`: a `run` command with capture tasks, consolidation and the server in one process; config gains the consolidation settings (digest instructions file, check interval, quiet period) and `max_answers_per_day`; real run on a test channel with a short interval
- [ ] Deploy: Dockerfile, `fly.toml`, CI that tests then deploys; remove `capture-test/`
- [ ] `wyndis-api`: `/api/nightbot/ai` route that forwards and returns a single space; end-to-end test on the test channel

## Backlog

- [ ] Live audio and transcription: Streamlink `audio_only` in chunks of 30 s or less to hosted Whisper large-v3, matching the `-mc 0 -et 2.8` batch settings of the existing transcripts
- [ ] Digest backfill from the existing VOD transcripts
- [ ] Object storage sync for segments and digests
- [ ] Purge deleted messages and banned users; needs a sample of how ChatDownloader records them
- [ ] Cache keep-alive while live
- [ ] Spam collapsing
- [ ] Stream title, category and FACEIT results as context
