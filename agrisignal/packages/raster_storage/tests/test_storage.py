"""Tests for the raster storage abstraction (ADR-0008)."""

from __future__ import annotations

import pytest

from raster_storage import (
    IntegrityError,
    InvalidObjectKey,
    LocalFileSystemStorage,
    ObjectNotFound,
    build_object_key,
    sha256_bytes,
    validate_object_key,
)


@pytest.fixture()
def storage(tmp_path) -> LocalFileSystemStorage:
    return LocalFileSystemStorage(tmp_path / "raster")


def test_put_and_get_roundtrip(storage: LocalFileSystemStorage) -> None:
    payload = b"not-a-real-raster-but-bytes-are-bytes"
    stored = storage.put_bytes("power/product/abcdef0123456789.tif", payload)

    assert stored.size == len(payload)
    assert stored.checksum_sha256 == sha256_bytes(payload)
    assert storage.get_bytes("power/product/abcdef0123456789.tif") == payload


def test_get_missing_object_raises(storage: LocalFileSystemStorage) -> None:
    with pytest.raises(ObjectNotFound):
        storage.get_bytes("power/product/missing.tif")


def test_checksum_mismatch_is_detected(storage: LocalFileSystemStorage) -> None:
    key = "power/product/abcdef0123456789.tif"
    storage.put_bytes(key, b"original")

    path = storage._path_for(key)  # noqa: SLF001 - deliberate corruption in a test
    path.write_bytes(b"tampered")

    with pytest.raises(IntegrityError):
        storage.get_bytes(key)


def test_verify_returns_current_checksum(storage: LocalFileSystemStorage) -> None:
    key = "power/product/abcdef0123456789.tif"
    payload = b"original"
    storage.put_bytes(key, payload)

    verified = storage.verify(key)
    assert verified.checksum_sha256 == sha256_bytes(payload)


def test_metadata_is_persisted(storage: LocalFileSystemStorage) -> None:
    key = "power/product/abcdef0123456789.tif"
    storage.put_bytes(key, b"payload", metadata={"dataset_code": "POWER_AG_DAILY"})

    head = storage.head(key)
    assert head.metadata["dataset_code"] == "POWER_AG_DAILY"
    assert head.metadata["checksum_sha256"] == sha256_bytes(b"payload")


def test_exists_and_delete(storage: LocalFileSystemStorage) -> None:
    key = "power/product/abcdef0123456789.tif"
    storage.put_bytes(key, b"payload")
    assert storage.exists(key) is True

    storage.delete(key)
    assert storage.exists(key) is False
    # Deleting again is not an error.
    storage.delete(key)


@pytest.mark.parametrize(
    "key",
    [
        "../escape.tif",
        "power/../../escape.tif",
        "/absolute/path.tif",
        "C:/windows/path.tif",
        "power\\windows\\path.tif",
        "power/./relative.tif",
        "",
        "power//double.tif",
        "power/product/with space.tif",
    ],
)
def test_unsafe_keys_are_rejected(storage: LocalFileSystemStorage, key: str) -> None:
    with pytest.raises(InvalidObjectKey):
        storage.put_bytes(key, b"payload")


def test_unsafe_key_cannot_escape_the_root(storage: LocalFileSystemStorage, tmp_path) -> None:
    """Even a key that bypasses validation cannot write outside the root."""
    with pytest.raises(ValueError):
        storage._path_for("../outside.tif")  # noqa: SLF001 - defensive check


def test_object_key_is_deterministic_and_unique() -> None:
    checksum_a = sha256_bytes(b"a")
    checksum_b = sha256_bytes(b"b")

    key_a = build_object_key("POWER_AG_DAILY", "scene-1", checksum_a)
    key_b = build_object_key("POWER_AG_DAILY", "scene-1", checksum_b)

    assert key_a == build_object_key("POWER_AG_DAILY", "scene-1", checksum_a)
    assert key_a != key_b
    assert validate_object_key(key_a) == key_a


def test_object_key_sanitises_unsafe_segments() -> None:
    key = build_object_key("POWER AG", "../evil", sha256_bytes(b"x"))
    assert ".." not in key
    assert key.startswith("POWER_AG/")
