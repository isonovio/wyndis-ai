# TODO

Steps in order; each is one reviewable change with its own check.

## Release

- [ ] End-to-end test of `/api/nightbot/ai` on the test channel, listed in both configs: does Nightbot post the answer?
- [ ] Find the asker's notes by the Twitch ID that `wyndis-api` sends as `asker_id`
- [ ] Turn `!ai` on in both channels, with a cooldown of 15 seconds or more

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
