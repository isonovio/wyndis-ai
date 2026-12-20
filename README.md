# Wyndis AI

## Config

`config.toml` has one table per layer (`[chat]`, `[notes]`, `[answer]`, `[server]`, `[claude]`, and `[backup]` to turn the backup on) and the list of channels. Each channel lists its `knowledge_files` under `prompts/`, next to the shared `prompts/instructions.md`; a file can be listed by more than one channel.

## Usage

```
uv run wyndis-ai replay --config config.toml --channel qiyarah "what rank is she?"
uv run wyndis-ai replay --config config.toml --channel qiyarah --at 2026-12-19T21:10:00 "what did I miss?"
uv run wyndis-ai run --config config.toml
```
