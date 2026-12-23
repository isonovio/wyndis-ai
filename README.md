# Wyndis AI

## Config

- `config.toml`: `[chat]`, `[notes]`, `[answer]`, `[server]`, `[claude]`, `[backup]`, `[alerts]`
- `prompts`: `instructions.md`, `knowledge_files/`

## Usage

```
uv run wyndis-ai replay --config config.toml --channel qiyarah "what rank is she?"
uv run wyndis-ai replay --config config.toml --channel qiyarah --at 2026-12-19T21:10:00 "what did I miss?"
uv run wyndis-ai run --config config.toml
```
