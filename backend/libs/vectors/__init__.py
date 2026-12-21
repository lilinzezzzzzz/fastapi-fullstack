"""Vector package public exports."""

from __future__ import annotations

from typing import TYPE_CHECKING

from libs.vectors.backends import (
    BackendProvider,
    BaseVectorBackend,
    CollectionSpec,
    IsolationMode,
    MetricType,
    ScalarDataType,
    ScalarFieldSpec,
    VectorBackend,
    create_backend,
)
from libs.vectors.context_assembly import (
    AssembledContextChunk,
    AssembledContextWindow,
    AssembledDocumentContext,
    ContextAssemblyConfig,
    ContextAssemblyResult,
    ContextAssemblyStats,
    ContextBudgetConfig,
    ContextHeaderConfig,
    ContextWindowConfig,
    DocumentContextAssembler,
)
from libs.vectors.contracts import (
    ConsistencyLevel,
    FilterCondition,
    FilterOperator,
    SearchHit,
    SearchRequest,
    VectorRecord,
)
from libs.vectors.errors import (
    CapabilityNotSupportedError,
    CollectionSchemaMismatchError,
    InvalidEmbeddingDimensionError,
    RecordValidationError,
    UnsupportedFilterError,
    VectorCoreError,
)
from libs.vectors.post_retrieval import (
    CollapseConfig,
    CollapsedSearchHit,
    DedupConfig,
    DedupKeepStrategy,
    PostRetrievalConfig,
    PostRetrievalPipeline,
    PostRetrievalResult,
    PostRetrievalStats,
    ScoreAggregation,
)
from libs.vectors.repositories import BaseVectorRepository, ScopeValue

if TYPE_CHECKING:
    from libs.vectors.backends.milvus import MilvusBackend


def __getattr__(name: str) -> object:
    if name == "MilvusBackend":
        from libs.vectors.backends.milvus import MilvusBackend

        return MilvusBackend
    raise AttributeError(name)


__all__ = [
    "AssembledContextChunk",
    "AssembledContextWindow",
    "AssembledDocumentContext",
    "BackendProvider",
    "BaseVectorBackend",
    "BaseVectorRepository",
    "CapabilityNotSupportedError",
    "CollapseConfig",
    "CollapsedSearchHit",
    "CollectionSchemaMismatchError",
    "CollectionSpec",
    "ConsistencyLevel",
    "ContextAssemblyConfig",
    "ContextAssemblyResult",
    "ContextAssemblyStats",
    "ContextBudgetConfig",
    "ContextHeaderConfig",
    "ContextWindowConfig",
    "DedupConfig",
    "DedupKeepStrategy",
    "DocumentContextAssembler",
    "FilterCondition",
    "FilterOperator",
    "InvalidEmbeddingDimensionError",
    "IsolationMode",
    "MetricType",
    "MilvusBackend",
    "PostRetrievalConfig",
    "PostRetrievalPipeline",
    "PostRetrievalResult",
    "PostRetrievalStats",
    "RecordValidationError",
    "ScalarDataType",
    "ScalarFieldSpec",
    "ScopeValue",
    "ScoreAggregation",
    "SearchHit",
    "SearchRequest",
    "UnsupportedFilterError",
    "VectorBackend",
    "VectorCoreError",
    "VectorRecord",
    "create_backend",
]
