from dataclasses import dataclass

import httpx2

_MOST_BYTES = 500_000


class WebError(Exception):
    pass


def _reason(error: httpx2.HTTPError) -> str:
    return (str(error) or type(error).__name__).splitlines()[0]


def _require_text_that_is_not_a_web_page(response: httpx2.Response) -> None:
    content_type = response.headers.get("content-type", "")
    if not content_type.startswith("text/") or content_type.startswith("text/html"):
        raise WebError(f"{response.url}: expected plain text, got {content_type or 'no content type'}")


async def _read_at_most(response: httpx2.Response, most_bytes: int) -> bytes:
    content = b""
    async for chunk in response.aiter_bytes():
        content += chunk
        if len(content) > most_bytes:
            raise WebError(f"{response.url}: longer than {most_bytes:,} bytes")
    return content


def _decode(content: bytes, url: str) -> str:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise WebError(f"{url}: not UTF-8 text") from None
    if not text.strip():
        raise WebError(f"{url}: empty")
    return text


@dataclass(frozen=True)
class Web:
    http: httpx2.AsyncClient

    async def fetch_text(self, url: str) -> str:
        if not url.startswith("https://"):
            raise WebError(f"{url}: not an https:// address")
        try:
            async with self.http.stream("GET", url) as response:
                response.raise_for_status()
                _require_text_that_is_not_a_web_page(response)
                content = await _read_at_most(response, _MOST_BYTES)
        except httpx2.HTTPError as error:
            raise WebError(f"{url}: {_reason(error)}") from error
        return _decode(content, url)
