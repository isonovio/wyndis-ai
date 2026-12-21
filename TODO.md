# TODO

Steps in order; each is one reviewable change with its own check.

## Refactor into layers

- [ ] Records below the services: the chat message and the speech entry move down beside the journal, and the answer reads web page copies through a protocol of its own, so `chat`, `speech`, `answer` and `web_mirror` never import each other
- [ ] Server split: `server/http.py` keeps what any route needs (the config, building the app from routes, serving it), and `server/ask.py` holds the `/ask` route with its request body, renamed so it is not confused with the answer's `Question`
- [ ] State folder: the owners of files get a folder from `state` instead of a path; the lock is taken inside rewrites and deletes only; a delete leaves a marker that the backup carries out in the bucket and honours at restore; the consolidator and the backup stop taking the lock, and the import stops touching the bucket
- [ ] Review without knowledge of the files: readers skip a badly named or undecodable notes file with a warning; the import keeps only path hygiene and the fingerprint check, and skips the check for a file pushed unchanged
- [ ] Prompts: each service's prompt in its own `prompt.py`, the statement prompt with chat
- [ ] Supervisor split: `assembly` builds the services from the config, for `run` and for the one-shot commands, and `supervisor` only gathers their jobs and runs them, with the backup's restore before and last upload after

## Release

- [ ] Deploy: the app's bucket and its four secrets from `fly storage create -a <app>`, the Cloudflare account ID and token as secrets, Dockerfile, `fly.toml` with a `kill_timeout` that leaves time for the upload at shutdown and a restart policy that keeps restarting a start the backup refused, CI that tests then deploys; remove `capture-test/`
- [ ] `mise` tasks `memory:pull` and `memory:push` over `fly ssh`: pull `notes/` and the digests into a local git folder; push every pulled file still there with its pulled fingerprint, and new files with none, into a holding folder and run `wyndis-ai import-memory` on it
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
