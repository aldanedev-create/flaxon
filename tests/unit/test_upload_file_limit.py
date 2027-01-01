import pytest

from flaxon.exceptions import BadRequest
from flaxon.files.upload import FileUpload


def multipart(count):
    part = '--x\r\nContent-Disposition: form-data; name="f"; filename="a.txt"\r\n\r\nhi\r\n'
    return (part * count + "--x--\r\n").encode()


@pytest.mark.asyncio
async def test_exactly_max_files_is_accepted():
    files = await FileUpload(max_files=1)._parse_multipart(multipart(1), "x")
    assert len(files) == 1
    await FileUpload().cleanup(files)


@pytest.mark.asyncio
async def test_more_than_max_files_is_refused():
    with pytest.raises(BadRequest):
        await FileUpload(max_files=1)._parse_multipart(multipart(2), "x")
