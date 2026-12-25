import io

import boto3
from botocore.exceptions import ClientError

from libs.concurrency import anyio_run_in_thread
from libs.oss.base import BaseStorage, UploadSource, prepare_upload


class S3Backend(BaseStorage):
    """
    AWS S3 / S3 兼容存储后端实现。
    """

    def __init__(
        self,
        bucket_name: str,
        access_key: str,
        secret_key: str,
        endpoint: str | None = None,
        region: str | None = None,
    ):
        self.bucket_name = bucket_name
        self.endpoint = endpoint
        self.client = boto3.client(
            "s3",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            endpoint_url=endpoint,
        )

    async def close(self) -> None:
        await anyio_run_in_thread(self.client.close)

    async def upload(
        self,
        file_obj: UploadSource,
        path: str,
        content_type: str | None = None,
    ) -> str:
        extra_args = {}
        if content_type:
            extra_args["ContentType"] = content_type

        def _sync_upload() -> None:
            try:
                source = prepare_upload(file_obj)
                if isinstance(source, str):
                    self.client.upload_file(
                        source,
                        self.bucket_name,
                        path,
                        ExtraArgs=extra_args,
                    )
                else:
                    stream = io.BytesIO(source) if isinstance(source, bytes) else source
                    self.client.upload_fileobj(
                        stream,
                        self.bucket_name,
                        path,
                        ExtraArgs=extra_args,
                    )
            except ClientError as e:
                raise Exception(f"S3 Upload failed: {e!s}") from e

        await anyio_run_in_thread(_sync_upload)

        # 返回逻辑
        if self.endpoint:
            return f"{self.endpoint}/{self.bucket_name}/{path}"
        return f"https://{self.bucket_name}.s3.amazonaws.com/{path}"

    async def generate_presigned_url(self, path: str, expiration: int = 3600) -> str:
        def _gen():
            return self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket_name, "Key": path},
                ExpiresIn=expiration,
            )

        return await anyio_run_in_thread(_gen)

    async def delete(self, path: str) -> bool:
        await anyio_run_in_thread(
            self.client.delete_object, Bucket=self.bucket_name, Key=path
        )
        return True

    async def exists(self, path: str) -> bool:
        try:
            await anyio_run_in_thread(
                self.client.head_object, Bucket=self.bucket_name, Key=path
            )
            return True
        except ClientError:
            return False
