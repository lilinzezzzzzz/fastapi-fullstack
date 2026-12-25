# 向量检索与 RAG 接入指南

> **适用状态**　当前实现。适用于本仓向量检索与上下文组装组件，业务接口由使用方提供。

本仓提供从文本向量化到上下文组装的 Python 组件。构建检索增强生成（RAG）应用时，需要自行接入文档源、
权限系统和回答模型。核心 API 仅挂载认证与健康检查，没有知识库管理、PDF 入库、问答路由或 Agent 执行器。

下文命令在 `backend/` 执行。可以先运行[离线示例](#离线示例)，观察三个命中如何变成一段有序的上下文。

## 选择接入层

| 已有的输入或目标 | 仓储入口 | 结果 |
| --- | --- | --- |
| 写入业务实体或已分块的文本 | `upsert_entity`、`upsert_records` | 由注入的 Embedder 批量补齐缺失的向量，再写入集合 |
| 检查原始召回 | `search_by_text`、`search_by_vector` | [SearchHit](../../backend/libs/vectors/contracts.py) 列表 |
| 按文档组织候选 | `retrieve_by_text`、`retrieve_by_vector` | 去重后的命中、聚合后的文档和数量统计 |
| 准备模型输入 | `assemble_context_by_text`、`assemble_context_by_vector` | `context_text`、结构化窗口、片段 ID 和截断统计 |

每个查询入口都会执行检索。已有命中时直接调用后处理和组装组件，避免再次向量化和查询。

## 准备索引与向量

1. 离线后处理只需核心依赖。接入 Milvus 选 `--extra vector`，同时使用 OpenAI 兼容向量化客户端选
   `--extra ai`。安装命令见[依赖选择](../development/uv_use_guide.md#选择依赖)。
2. 应用装配 [Embedder](../../backend/libs/embeddings/base.py) 和向量后端，注入
   [BaseVectorRepository](../../backend/libs/vectors/repositories/base.py) 子类。
   实现 `collection_spec` 描述集合，`to_records` 将实体转换为一条或多条 `VectorRecord`。
   使用正整数记录 ID，保存稳定的文档 ID、版本、片段顺序和可回查的来源。
3. 文档和问题应使用同一向量空间。记录模型、维度和预处理版本。更换模型时，即使维度相同，也应先在独立索引验证。
   应用负责分批写入、失败续跑、版本切换和淘汰旧片段。文档变短时，只覆盖同号片段会留下多余记录。
4. 过滤字段要声明为集合标量字段，并写入 `metadata`。按需选择 `output_fields` 和 `include_payload`，
   检查命中中是否含有组装所需字段。集合、索引和具体调用见 [Milvus 使用手册](../../backend/libs/vectors/backends/milvus/README.md)。

## 选择检索模式

查询运维手册时，“上传很慢”可以先用语义检索，精确的错误码可以试全文检索。
同时包含错误码和故障描述时，用同一组有标注的问题比较混合检索能否改善排序。

| 模式 | 输入与前提 | 行为 |
| --- | --- | --- |
| `DENSE` | 查询向量 | 稠密向量召回，适合语义匹配 |
| `FULL_TEXT` | 查询文本，集合启用 BM25 | 仓储文本入口跳过 `embed_query` |
| `HYBRID` | 查询向量和原文，集合启用 BM25 | 两路召回，默认使用 RRF 融合排名 |
| `AUTO` | 按输入选择 | Milvus 同时收到向量和文本时会选择混合检索，缺少 BM25 时会报错 |

**只有稠密索引时要显式指定模式。** 仓储的文本入口在默认模式下会生成查询向量并保留原文。
从 `libs.vectors.contracts` 导入 `RetrievalMode`，传入 `retrieval_mode=RetrievalMode.DENSE`。
使用向量入口做混合检索时还需传 `query_text`。

Milvus 混合检索中，`candidate_top_k` 限制每路候选数，省略时使用 `top_k`。
`top_k` 限制融合后的命中数。加权融合的两个权重依次对应稠密、全文分支。
不同模式的原始分数不能直接当作统一置信度。

## 过滤与权限

在调用向量化服务或检索前，根据已认证身份核定允许访问的集合和文档。授权范围为空时直接返回空结果，
不要将它转换为空过滤列表。客户端条件只能进一步收窄范围。

共享集合需要显式设置 `IsolationMode.SHARED_FILTER`，在仓储中实现 `scope_field`，
并注入与该标量字段匹配的 `scope_value`。仓储会为搜索、读取和删除追加范围过滤。
`build_default_search_filters()` 只参与搜索。写入记录时须另行校验作用域和主键归属，防止不同租户覆盖同一 ID。
直接调用向量后端会绕过仓储的过滤逻辑。文档级授权、版本有效性和撤权后的缓存失效仍由应用负责。

### 在服务层限制召回范围

假设集合已声明整数标量字段 `doc_id`，仓储绑定到已认证的租户。由服务端授权逻辑提供
`allowed_doc_ids`，只对已核准的小范围文档执行下面的查询。大规模权限集合应设计可在检索端执行的范围条件。

```python
from libs.vectors import BaseVectorRepository, FilterCondition, FilterOperator, SearchHit
from libs.vectors.contracts import RetrievalMode


async def search_allowed[T](
    repo: BaseVectorRepository[T],
    question: str,
    allowed_doc_ids: list[int],
) -> list[SearchHit]:
    if not allowed_doc_ids:
        return []

    scope = FilterCondition(
        field="doc_id",
        op=FilterOperator.IN,
        value=[doc_id for doc_id in allowed_doc_ids],
    )
    return await repo.search_by_text(
        query_text=question,
        retrieval_mode=RetrievalMode.DENSE,
        top_k=8,
        filters=[scope],
    )
```

返回值可以作为下例的 `hits` 输入。若向量化服务超时，应向调用方报告检索失败，避免误报为“没有匹配文档”。

## 离线示例

下面模拟同一文档的两个片段，其中一个被重复召回。准备好核心依赖后执行，无需 Milvus、数据库或模型凭据。

```bash
uv run --no-sync python - <<'PY'
import asyncio

from libs.vectors import (
    ContextAssemblyConfig,
    ContextBudgetConfig,
    DocumentContextAssembler,
    PostRetrievalPipeline,
    SearchHit,
)


async def main() -> None:
    first = SearchHit(
        id=101,
        text="先核对上传文件大小。",
        relevance_score=0.8,
        metadata={"doc_id": 7, "chunk_index": 0},
    )
    second = SearchHit(
        id=102,
        text="再检查网关超时设置。",
        relevance_score=0.9,
        metadata={"doc_id": 7, "chunk_index": 1},
    )
    result = await PostRetrievalPipeline().run(hits=[second, first, first])
    assert result.stats.input_hit_count == 3
    assert result.stats.deduped_hit_count == 2
    budget = ContextBudgetConfig(max_documents=1, max_total_chars=256)
    assembler = DocumentContextAssembler(config=ContextAssemblyConfig(budget=budget))
    context = assembler.assemble(result=result)
    assert len(context.documents) == 1
    assert context.documents[0].chunk_ids == [101, 102]
    assert len(context.context_text) <= 256
    print(context.context_text)


asyncio.run(main())
PY
```

两个句子应按原文顺序各出现一次。第二段分数更高，但阅读顺序由片段位置决定。
示例中 `doc_id` 在授权范围内唯一。若同一文档存在多个版本，应限定版本或使用能区分版本的文档键。

## 从命中到回答

1. [后处理](../../backend/libs/vectors/post_retrieval.py)默认按命中 ID 去重，保留更高分的记录。
   可注入片段重排函数，再聚合同文档命中，随后按需做文档重排。默认每份文档最多保留三个片段。
   `key_fields` 按顺序查找候选字段，取首个有效值。需要组合键时由应用预先构造。
2. [上下文组装](../../backend/libs/vectors/context_assembly.py)按片段位置排序并合并相邻片段。
   组装器只处理已召回内容。补查邻近片段时，沿用相同的权限与版本限制。
   限制文档数、单文档字符数和总字符数，再用目标模型的分词器核对输入预算，预留指令和回答空间。
3. 只将允许披露的证据传给模型，避免直接发送整个 `payload`。检索文本属于不可信资料，
   其中的指令不得改变权限或触发工具。引用须能回查到可见的原文、版本和片段。
   截断窗口的 `chunk_ids` 可能包含未完整展示的片段，需按实际送入模型的文本复核引用。
4. 证据不足时说明缺口。先验证单次检索，再按需要加入问题改写或多轮检索。
   多轮场景要限制轮数、耗时和调用成本，在证据重复或没有新增信息时停止。

## 验证与资源释放

在完整开发环境中离线验证仓储、后处理、上下文组装和 Milvus 适配逻辑。

```bash
uv run --no-sync python -m pytest -q tests/vector -m "not integration"
```

真实 Milvus 测试只使用[专用隔离实例](../../backend/README.md#测试与质量检查)。
对固定样本分别统计召回率、排序、引用正确率、无答案时的拒答率、延迟和成本。
加入跨租户、撤权、旧版本残留和截断用例。记录阶段计数和耗时，避免记录原始提问、正文或凭据。

资源由创建方释放。[OpenAI 兼容客户端](../../backend/libs/llm/README.md#embedding-客户端)支持异步上下文管理。
外部注入的 SDK 客户端由注入方关闭。Milvus 后端的 `close()` 允许后续重连，最终停用时调用 `shutdown()`。
