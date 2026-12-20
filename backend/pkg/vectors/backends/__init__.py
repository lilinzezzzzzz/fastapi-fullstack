from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pkg.vectors.backends.base import (
    BackendProvider,
    BaseVectorBackend,
    CollectionSpec,
    IsolationMode,
    MetricType,
    ScalarDataType,
    ScalarFieldSpec,
    VectorBackend,
)
from pkg.vectors.contracts import ConsistencyLevel

if TYPE_CHECKING:
    from pkg.vectors.backends.milvus import (
        FullTextSearchSpec,
        MilvusBackend,
        MilvusCollectionSpec,
        create_milvus_backend,
    )


def __getattr__(name: str) -> object:
    if name in {
        "FullTextSearchSpec",
        "MilvusBackend",
        "MilvusCollectionSpec",
        "create_milvus_backend",
    }:
        from pkg.vectors.backends import milvus

        return getattr(milvus, name)
    raise AttributeError(name)


def create_backend(*, provider: BackendProvider, **kwargs: Any) -> VectorBackend:
    provider_enum = BackendProvider.is_valid(provider)
    if provider_enum == BackendProvider.MILVUS:
        from pkg.vectors.backends.milvus import create_milvus_backend

        return create_milvus_backend(**kwargs)
    raise ValueError(f"unsupported backend provider: {provider_enum}")


__all__ = [
    "BackendProvider",
    "BaseVectorBackend",
    "CollectionSpec",
    "ConsistencyLevel",
    "FullTextSearchSpec",
    "IsolationMode",
    "MetricType",
    "MilvusBackend",
    "MilvusCollectionSpec",
    "ScalarDataType",
    "ScalarFieldSpec",
    "VectorBackend",
    "create_backend",
    "create_milvus_backend",
]
