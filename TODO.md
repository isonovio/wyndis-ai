# TODO

Steps in order; each is one reviewable change with its own check.

## Refactor into layers

- [ ] Web sources out of `state`: the web mirror, its service and `Sources` in a package of their own beside `journal` and `notes`
- [ ] Journal owns its bookkeeping: `Memory.digest(segment)` returns the entry and the consolidator files it and marks the segment; the journal's own error for a segment not remembered yet in place of the Claude error
- [ ] Prompts: each service's prompt in its own `prompt.py`, the statement prompt with chat, `render_chat_block` and `render_speech_block` out of `records` into the chat and speech prompts that use them, and notes rendered for a prompt in one place
- [ ] Supervisor split: `assembly` builds the services from the config, for `run` and for the one-shot commands, and `supervisor` only gathers their jobs and runs them, with the backup's restore before and last upload after

## Release

- [ ] Deploy: the app's bucket and its four secrets from `fly storage create -a <app>`, the Cloudflare account ID and token as secrets, Dockerfile, `fly.toml` with a `kill_timeout` that leaves time for the upload at shutdown and a restart policy that keeps restarting a start the backup refused, CI that tests then deploys; remove `capture-test/`
- [ ] `mise` tasks `memory:pull` and `memory:push` over `fly ssh`: pull `notes/` and the digests into a local git folder; push every pulled file still there with its pulled fingerprint, and new files with none, into a folder of changes and run `wyndis-ai merge <data_dir>/state <folder>` on it
- [ ] `wyndis-api`: `/api/nightbot/ai` route that forwards to `POST /ask` and returns a single space; end-to-end test on the test channel; forward the asker's Twitch ID so their notes are found by account

## Backlog

- [ ] Carry an utterance that runs into the end of a chunk over to the next chunk, so that no word is lost at a cut
- [ ] Cache keep-alive while live: once a question has been asked, one `max_tokens` 0 request before the hour runs out
- [ ] Digest backfill from the existing VOD transcripts
- [ ] `replay` refreshes the web mirror first, so it prints the web pages on a machine where the service never ran
- [ ] Retention: delete chat segments, and later speech transcripts, some time after they are digested, on disk and in the bucket; decide what the answer log keeps and for how long
- [ ] Trim `digest.md` to a window of recent entries
- [ ] Purge deleted messages and banned users; needs a sample of how ChatDownloader records them
- [ ] Spam collapsing
- [ ] Stream title, category and FACEIT results as context
- [ ] Answer log records with fields of their own in place of the Claude client's response
- [ ] Chat's closing rule learns whether the channel is live from something other than the speech capture
