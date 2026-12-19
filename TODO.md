# TODO

Steps in order; each is one reviewable change with its own check.

- [ ] `records`: typed ChatDownloader line and compact `time name: message` rendering, with a fixture; add unittest to `mise run test`
- [ ] `segments`: per-channel layout on disk (open segment, closed segments, digests) and reading records up to a time T
- [ ] `capture`: one chat-downloader child per channel, restarted on exit, rotated on request
- [ ] `prompt`: compose instructions, knowledge, digests, sealed live blocks and the question; earlier blocks stay byte-identical as chat grows
- [ ] `replay` command: print the prompt for a data directory, channel, time and question
- [ ] Instructions and per-channel knowledge files
- [ ] `model`: Claude call and `replay --send`; confirm cache reads on a second call
- [ ] `status` and `digest`: streaming check and consolidation tick; real run on a test channel with a short interval
- [ ] `reply`: sanitiser and Nightbot poster
- [ ] `server`: internal `POST /ask`, audit log, daily cap
- [ ] `supervisor`: capture tasks, consolidation timer and server in one process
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
