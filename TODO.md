# TODO

Steps in order; each is one reviewable change with its own check.

## Release

- [ ] Turn `!ai` on in both channels, with a cooldown of 15 seconds or more

## Private data, public code

- [ ] A setting that lets channels share one folder of notes, written by one channel at a time; merge what the twins have
- [ ] After that, move the twins' prompts to `prompts/twins/` in `ai-data`, by their paths in `config.toml`
- [ ] `prompts/twins/people.md` in `ai-data`: the regulars and moderators, how their names are spelled and misheard; the speech digest keeps personal details of the twins only
- [ ] Backfill of digests and notes from the streams since 23 October, oldest first; redo the two streams in `data/backfill/` before the rest
- [ ] Publish this repository as a new one, without the config and the prompts in its history

## Backlog

- [ ] A heartbeat to Healthchecks.io, for when the service is down altogether; decide after a week of alerts
