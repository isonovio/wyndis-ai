FROM python:3.13.12-slim-trixie AS builder
COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable


FROM python:3.13.12-slim-trixie AS runtime
WORKDIR /app
COPY --from=builder /app/.venv ./.venv
COPY config.toml ./
COPY prompts ./prompts
ENV PATH="/app/.venv/bin:$PATH"
RUN wyndis-ai --help > /dev/null \
    && python -m streamlink --version > /dev/null \
    && python -m chat_downloader --help > /dev/null
CMD ["wyndis-ai", "run", "--config", "config.toml"]
