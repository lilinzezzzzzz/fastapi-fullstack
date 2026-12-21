from __future__ import annotations

from typing import TYPE_CHECKING, Literal, overload

from libs.oss.base import _STORAGE_REGISTRY, BaseStorage, StorageType, register_storage

if TYPE_CHECKING:
    from libs.oss.aliyun import AliyunOSSBackend
    from libs.oss.s3 import S3Backend


@overload
def get_storage_class(
    storage_type: Literal[StorageType.ALIYUN],
) -> type[AliyunOSSBackend]: ...


@overload
def get_storage_class(storage_type: Literal[StorageType.S3]) -> type[S3Backend]: ...


@overload
def get_storage_class(storage_type: StorageType) -> type[BaseStorage]: ...


def get_storage_class(storage_type: StorageType) -> type[BaseStorage]:
    """
    根据存储类型枚举获取对应的存储后端类。
    显式注册优先，内置后端在首次选中时导入，不覆盖自定义注册。
    """
    if storage_type in _STORAGE_REGISTRY:
        return _STORAGE_REGISTRY[storage_type]
    if storage_type == StorageType.ALIYUN:
        from libs.oss.aliyun import AliyunOSSBackend

        return AliyunOSSBackend
    if storage_type == StorageType.S3:
        from libs.oss.s3 import S3Backend

        return S3Backend
    raise NotImplementedError(
        f"Storage type <{storage_type}> is not registered or implemented."
    )


__all__ = ["BaseStorage", "StorageType", "get_storage_class", "register_storage"]
