"""The only code that reads or writes original files. Blob Storage, a local folder, or both."""

import asyncio
import os
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import Settings, get_settings

BACKEND_DIR = Path(__file__).resolve().parents[2]


class FileNotStored(Exception):
    """No file is stored under this key."""


class Backend(Protocol):
    async def save(self, key: str, data: bytes) -> None: ...
    async def read(self, key: str) -> bytes: ...
    async def delete(self, key: str) -> None: ...


def _check_key(key: str) -> str:
    parts = key.split("/")
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
    if not key or len(key) > 500 or any(not p or p.startswith(".") or not set(p) <= allowed for p in parts):
        raise ValueError("Invalid storage key")
    return key


class LocalBackend:
    def __init__(self, root: str | Path):
        self._root = Path(root)
        if not self._root.is_absolute():
            self._root = BACKEND_DIR / self._root

    def _write(self, key: str, data: bytes) -> None:
        path = self._root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.part")
        temporary.write_bytes(data)
        os.replace(temporary, path)

    async def save(self, key: str, data: bytes) -> None:
        await asyncio.to_thread(self._write, key, data)

    async def read(self, key: str) -> bytes:
        try:
            return await asyncio.to_thread((self._root / key).read_bytes)
        except FileNotFoundError as exc:
            raise FileNotStored(key) from exc

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(lambda: (self._root / key).unlink(missing_ok=True))


class BlobBackend:
    def __init__(self, settings: Settings):
        self._settings = settings

    def _client(self):
        from azure.identity.aio import DefaultAzureCredential
        from azure.storage.blob.aio import BlobServiceClient

        if self._settings.blob_connection_string:
            return BlobServiceClient.from_connection_string(self._settings.blob_connection_string), None
        credential = DefaultAzureCredential()
        return BlobServiceClient(self._settings.blob_account_url, credential=credential), credential

    async def _run(self, key: str, action):
        client, credential = self._client()
        try:
            async with client:
                return await action(client.get_blob_client(self._settings.blob_container, key), client)
        finally:
            if credential:
                await credential.close()

    async def save(self, key: str, data: bytes) -> None:
        from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

        async def action(blob, client):
            try:
                await blob.upload_blob(data, overwrite=True)
            except ResourceNotFoundError:
                try:
                    await client.create_container(self._settings.blob_container)
                except ResourceExistsError:
                    pass
                await blob.upload_blob(data, overwrite=True)

        await self._run(key, action)

    async def read(self, key: str) -> bytes:
        from azure.core.exceptions import ResourceNotFoundError

        async def action(blob, _client):
            return await (await blob.download_blob()).readall()

        try:
            return await self._run(key, action)
        except ResourceNotFoundError as exc:
            raise FileNotStored(key) from exc

    async def delete(self, key: str) -> None:
        from azure.core.exceptions import ResourceNotFoundError

        async def action(blob, _client):
            await blob.delete_blob()

        try:
            await self._run(key, action)
        except ResourceNotFoundError:
            pass


class StorageService:
    """Writes to every selected backend and reads from the first that has the file, the local one first."""

    def __init__(self, backends: list[Backend], location: str):
        self._backends = backends
        self.location = location

    async def save(self, key: str, data: bytes) -> None:
        _check_key(key)
        for backend in self._backends:
            await backend.save(key, data)

    async def read(self, key: str) -> bytes:
        _check_key(key)
        for backend in self._backends:
            try:
                return await backend.read(key)
            except FileNotStored:
                continue
        raise FileNotStored(key)

    async def delete(self, key: str) -> None:
        _check_key(key)
        for backend in self._backends:
            await backend.delete(key)


def build_storage(settings: Settings) -> StorageService:
    choice = settings.file_storage
    if choice != "blob" and settings.is_production:
        raise RuntimeError("Production accepts only FILE_STORAGE=blob")
    backends: list[Backend] = []
    if choice != "blob":
        backends.append(LocalBackend(settings.local_storage_path))
    if choice != "local":
        backends.append(BlobBackend(settings))
    return StorageService(backends, choice)


@lru_cache
def get_storage() -> StorageService:
    return build_storage(get_settings())


async def save(key: str, data: bytes) -> None:
    await get_storage().save(key, data)


async def read(key: str) -> bytes:
    return await get_storage().read(key)


async def delete(key: str) -> None:
    await get_storage().delete(key)
