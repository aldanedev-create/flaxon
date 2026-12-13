"""FileUpload.cleanup must actually close files before unlinking them."""

from __future__ import annotations

import warnings

import pytest

from flaxon.files.upload import FileUpload, UploadedFile


@pytest.mark.asyncio
async def test_cleanup_closes_and_removes_temporary_files(tmp_path):
    path = tmp_path / "upload.bin"
    handle = path.open("wb")
    handle.write(b"data")
    uploaded = UploadedFile(
        filename="upload.bin", content_type="application/octet-stream", size=4, file=handle
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error")  # a never-awaited close() coroutine raises RuntimeWarning
        await FileUpload().cleanup([uploaded])

    assert handle.closed
    assert not path.exists()
