import os
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import obstore
from obstore.exceptions import BaseError
from obstore.store import ObjectStore, S3Store

_REGION = "auto"


class ObjectStorageError(Exception):
    pass


@dataclass(frozen=True)
class StoredObject:
    key: str
    etag: str | None


def _environment_variables(*names: str) -> list[str]:
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise ObjectStorageError(f"missing environment variables: {', '.join(missing)}")
    return [os.environ[name] for name in names]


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
                endpoint=endpoint,
                access_key_id=access_key_id,
                secret_access_key=secret_access_key,
                region=_REGION,
            )
        return cls(store)

    async def list_objects(self) -> list[StoredObject]:
        with _obstore_errors_as_object_storage_errors():
            listed = await obstore.list(self.store).collect_async()  # pyright: ignore[reportUnknownMemberType]
        return [StoredObject(meta["path"], meta["e_tag"]) for meta in listed]

    async def upload_file(self, file: Path, key: str) -> StoredObject:
        with file.open("rb") as content, _obstore_errors_as_object_storage_errors():
            result = await obstore.put_async(self.store, key, content)
        return StoredObject(key, result["e_tag"])

    async def download_file(self, key: str, file: Path) -> StoredObject:
        with file.open("wb") as output, _obstore_errors_as_object_storage_errors():
            result = await obstore.get_async(self.store, key)
            async for chunk in result.stream():
                output.write(chunk)
        return StoredObject(key, result.meta["e_tag"])
