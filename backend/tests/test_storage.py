import os

import pytest

from app.core.config import get_settings
from app.services.storage import FileNotStored, build_storage

EMULATOR = os.environ.get("TEST_BLOB_CONNECTION_STRING", "")
needs_emulator = pytest.mark.skipif(not EMULATOR, reason="TEST_BLOB_CONNECTION_STRING is not set")


def settings(tmp_path, kind):
    return get_settings().model_copy(
        update={
            "file_storage": kind,
            "local_storage_path": str(tmp_path),
            "blob_account_url": "",
            "blob_connection_string": EMULATOR,
        }
    )


@pytest.mark.parametrize(
    "kind", ["local", pytest.param("blob", marks=needs_emulator), pytest.param("both", marks=needs_emulator)]
)
async def test_save_read_delete(tmp_path, kind):
    service = build_storage(settings(tmp_path, kind))
    await service.save("org/doc.pdf", b"one")
    await service.save("org/doc.pdf", b"two")
    assert await service.read("org/doc.pdf") == b"two"
    await service.delete("org/doc.pdf")
    await service.delete("org/doc.pdf")
    with pytest.raises(FileNotStored):
        await service.read("org/doc.pdf")


@needs_emulator
async def test_both_reads_local_first_and_falls_back_to_blob(tmp_path):
    service = build_storage(settings(tmp_path, "both"))
    await service.save("org/a.txt", b"stored")
    (tmp_path / "org/a.txt").write_bytes(b"local copy")
    assert await service.read("org/a.txt") == b"local copy"
    (tmp_path / "org/a.txt").unlink()
    assert await service.read("org/a.txt") == b"stored"
    await service.delete("org/a.txt")


@pytest.mark.parametrize("key", ["", "../x", "a/../../x", "/etc/passwd", "a//b", "a/.hidden", "a\\b"])
async def test_unsafe_keys_are_refused(tmp_path, key):
    with pytest.raises(ValueError):
        await build_storage(settings(tmp_path, "local")).save(key, b"x")


@pytest.mark.parametrize("kind", ["local", "both"])
def test_production_accepts_only_blob(tmp_path, kind):
    with pytest.raises(RuntimeError):
        build_storage(settings(tmp_path, kind).model_copy(update={"app_env": "production"}))
