from abc import ABC, abstractmethod
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO, Protocol, runtime_checkable


@runtime_checkable
class UploadFileLike(Protocol):
    """支持读取 UploadFile 的同步文件流，无需依赖 Web 框架。"""

    @property
    def file(self) -> BinaryIO: ...


type UploadSource = str | Path | bytes | BinaryIO | UploadFileLike


def prepare_upload(source: UploadSource) -> str | bytes | BinaryIO:
    """在上传工作线程中提取文件流，将支持定位的流重置到起点。"""
    if isinstance(source, (str, Path)):
        return str(source)
    stream = source.file if isinstance(source, UploadFileLike) else source
    if isinstance(stream, bytes):
        return stream
    # 包装对象的 file 只能提供内容，不能被当成本地路径。
    if not callable(getattr(stream, "read", None)):
        raise TypeError("上传文件必须提供可读的二进制流")
    if hasattr(stream, "seek"):
        stream.seek(0)
    return stream


class StorageType(StrEnum):
    ALIYUN = "aliyun"
    S3 = "s3"


_STORAGE_REGISTRY: dict[StorageType, type[BaseStorage]] = {}


def register_storage(storage_type: StorageType):
    """
    装饰器：将存储实现类注册到全局注册表中。
    """

    def decorator(cls):
        _STORAGE_REGISTRY[storage_type] = cls
        return cls

    return decorator


class BaseStorage(ABC):
    async def close(self) -> None:
        """使用结束后由创建方调用。无连接的自定义实现无需覆盖。"""

    @abstractmethod
    async def upload(
        self,
        file_obj: BinaryIO | bytes | str,
        path: str,
        content_type: str | None = None,
    ) -> str:
        pass

    @abstractmethod
    async def generate_presigned_url(self, path: str, expiration: int = 3600) -> str:
        pass

    @abstractmethod
    async def delete(self, path: str) -> bool:
        pass

    @abstractmethod
    async def exists(self, path: str) -> bool:
        pass
