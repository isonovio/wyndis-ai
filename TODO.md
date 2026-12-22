# TODO

Steps in order; each is one reviewable change with its own check.

## Release

- [ ] Find the asker's notes by the Twitch ID that `wyndis-api` sends as `asker_id`
- [ ] Answer log records with fields of their own in place of the Claude client's response
- [ ] Turn `!ai` on in both channels, with a cooldown of 15 seconds or more

## Backlog

- [ ] Digest backfill from the existing VOD transcripts, written locally and added with `memory:push`; needs their location and how far back to go
- [ ] Cache keep-alive while live: once a question has been asked, one `max_tokens` 0 request before the hour runs out
- [ ] Retention: delete chat and speech segments some time after they are digested, on disk and in the bucket; decide that time, and what the answer log keeps and for how long
- [ ] Stream title and category as context, from a check that also tells chat's closing rule whether the channel is live
- [ ] `replay` refreshes the web mirror first, so it prints the web pages on a machine where the service never ran
- [ ] An alert when capture, digests or answers keep failing
