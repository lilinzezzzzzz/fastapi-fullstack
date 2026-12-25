"""在 SDK 边界检查两个内置后端的上传参数，不访问对象存储服务。"""

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from starlette.datastructures import UploadFile

from libs.oss.aliyun import AliyunOSSBackend
from libs.oss.s3 import S3Backend


@pytest.mark.asyncio
@pytest.mark.parametrize("wrapped", [False, True])
async def test_upload_rewinds_binary_stream(wrapped: bool) -> None:
    with (
        patch("libs.oss.aliyun.oss2.Bucket") as bucket,
        patch("libs.oss.s3.boto3.client") as client,
        BytesIO(b"content") as stream,
    ):
        oss = AliyunOSSBackend(bucket_name="bucket", access_key="id", secret_key="key")
        s3 = S3Backend("bucket", "id", "key")
        source = UploadFile(stream) if wrapped else stream
        stream.seek(3)
        await oss.upload(source, "key", "text/plain")
        bucket.return_value.put_object.assert_called_once_with(
            "key",
            stream,
            headers={"Content-Type": "text/plain"},
        )
        assert stream.read() == b"content"

        await s3.upload(source, "key", "text/plain")
        client.return_value.upload_fileobj.assert_called_once_with(
            stream,
            "bucket",
            "key",
            ExtraArgs={"ContentType": "text/plain"},
        )
        assert stream.read() == b"content"


@pytest.mark.asyncio
async def test_upload_keeps_paths_separate_from_bytes() -> None:
    with (
        patch("libs.oss.aliyun.oss2.Bucket") as bucket,
        patch("libs.oss.s3.boto3.client") as client,
    ):
        oss = AliyunOSSBackend(bucket_name="bucket", access_key="id", secret_key="key")
        s3 = S3Backend("bucket", "id", "key")
        await oss.upload(Path("local.txt"), "key")
        await s3.upload("local.txt", "key")
        bucket.return_value.put_object_from_file.assert_called_once_with(
            "key",
            "local.txt",
            headers=None,
        )
        client.return_value.upload_file.assert_called_once_with(
            "local.txt",
            "bucket",
            "key",
            ExtraArgs={},
        )

        await oss.upload(b"content", "key")
        await s3.upload(b"content", "key")
        bucket.return_value.put_object.assert_called_once_with(
            "key",
            b"content",
            headers=None,
        )
        upload = client.return_value.upload_fileobj
        upload.assert_called_once()
        assert upload.call_args.args[0].read() == b"content"

        for backend in (oss, s3):
            with pytest.raises(TypeError, match="二进制流"):
                await backend.upload(SimpleNamespace(file="local.txt"), "key")
        bucket.return_value.put_object_from_file.assert_called_once()
        client.return_value.upload_file.assert_called_once()
