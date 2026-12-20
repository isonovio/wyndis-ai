import os
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

import obstore
from obstore.exceptions import BaseError
from obstore.store import ObjectStore, S3Store

_REGION = "auto"


class ObjectStorageError(Exception):
    pass


def _environment_variables(*names: str) -> list[str]:
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise ObjectStorageError(f"missing environment variables: {', '.join(missing)}")
    return [os.environ[name] for name in names]


def _endpoint_of_the_bucket(endpoint: str, bucket: str) -> str:
    """obstore sends a request for a bucket's own host to the endpoint as given, without adding the bucket."""
    parts = urlsplit(endpoint)
    return parts._replace(netloc=f"{bucket}.{parts.netloc}").geturl()


@contextmanager
def _obstore_errors_as_object_storage_errors() -> Generator[None]:
    try:
        yield
    except (BaseError, FileNotFoundError) as error:  # FileNotFoundError is how obstore reports a missing object
        raise ObjectStorageError(str(error).splitlines()[0]) from error


@dataclass(frozen=True)
class ObjectStorage:
    store: ObjectStore

    @classmethod
    def from_environment(cls) -> Self:
        bucket, endpoint, access_key_id, secret_access_key = _environment_variables(
            "BUCKET_NAME", "AWS_ENDPOINT_URL_S3", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"
        )
        with _obstore_errors_as_object_storage_errors():
            store = S3Store(
                bucket,
                aws_endpoint_url_s3=_endpoint_of_the_bucket(endpoint, bucket),
                virtual_hosted_style_request=True,
                access_key_id=access_key_id,
                secret_access_key=secret_access_key,
                region=_REGION,
            )
        return cls(store)

    async def list_keys(self) -> list[str]:
        with _obstore_errors_as_object_storage_errors():
            listed = await obstore.list(self.store).collect_async()  # pyright: ignore[reportUnknownMemberType]
        return [meta["path"] for meta in listed]

    async def upload_file(self, file: Path, key: str) -> None:
        with file.open("rb") as content, _obstore_errors_as_object_storage_errors():
            await obstore.put_async(self.store, key, content)

    async def download_file(self, key: str, file: Path) -> None:
        with file.open("wb") as output, _obstore_errors_as_object_storage_errors():
            result = await obstore.get_async(self.store, key)
            async for chunk in result.stream():
                output.write(chunk)
