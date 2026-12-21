# 共同基线 ada808f8b87bde2a 与交接说明

本页记录[总计划](../../completed/BACKEND_PROJECT_SPLIT_AND_SIMPLIFICATION_PLAN.md)阶段 0、1 的实际输入和证据。
以下为当时的交接说明。两份子计划后来增加了历史说明，核对交接单中的原始摘要时使用本机 `runtime/split-baselines/4A/source.tar.gz` 中对应文件。新仓和原仓的实施均已完成。
分发时给每个会话本页、对应的[助手交接单](assistant.md)或[任务交接单](celery.md)及指定子计划。
原仓负责监督，子会话不得编辑此目录。本次只完成准备，尚未建仓或授权移除原实现。

## 已冻结的输入

来源为 `/Users/lilinze/Developer/local-workspace/agent-backend`，分支 `main`，
`HEAD f3d8716fe7207fd70669c28637bb346152ba39bc`。冻结前无暂存、无冲突，26 个修改、361 个删除、
470 个未跟踪文件。两个目标路径在核查时均不存在，建仓前重新检查。基线先于本轮交接文档和总计划状态更新，
归档仅作为工程来源。**交接计划使用两份交接单指定的复核版**，归档中的计划是复核前历史版本，
不得覆盖交接版。若交接版或源码再变化，先核实差异。

**只读恢复包** 位于本机原仓 `runtime/split-baselines/ada808f8b87bde2a/source.tar.gz`。
同目录有 `SHA256SUMS`、`files.tsv`、`pkg.tsv`、`deleted.txt` 与 `untracked.txt`。目录权限 0500，
文件权限 0400。此目录受 `runtime/` 忽略规则保护，不随 Git 传输。它和工作区位于同一磁盘，不能防整盘丢失。
两仓独立验收前保留该目录，不执行忽略文件清理。换机或文件缺失时应先恢复同摘要副本，禁止以当时的 HEAD 替代。

| 对象 | SHA-256 |
| --- | --- |
| `source.tar.gz` | `b4b57c6ea78edb5d9e799ac01f3cf1e0036aa1fa847ce7a8bdc4067a0138ce5e` |
| [全部文件清单](files.tsv) | `ada808f8b87bde2af6ab1cad518d6a518525a7ff73b4ff4b1d3698cf939eb78f` |
| [公共包清单](pkg.tsv) | `9fe9743b24c5480d56d4eed0c6e2837c37079772983213b1620f4b2a10d6c9c7` |

两份 TSV 无标题行，每行依次为文件内容 SHA-256、四位八进制权限、基线根相对路径，按路径排序。
508 个普通文件包含 38 个跟踪文件和全部 470 个未跟踪文件。111 个 `backend/pkg/` 文件包含字典、文档、
源码及包内约束。清单仅含工作树实际存在的核准文件，禁止叠加到旧检出目录使 361 个删除项重新出现。
排除本地修改的 `configs/app.local.toml`、`logs/.gitkeep` 和 Git 忽略的凭据、运行文件、环境及缓存。
未读取本地运行配置。各应用只带 `configs/app.example.toml`、`.secrets.example` 等模板。
恢复范围限于交接工程文件，不覆盖旧运行环境和 Git 索引。

## 取用与恢复

从原仓根执行以下步骤，每个会话各自使用一个新目录。先比对上表的固定摘要，再校验目录内文件。
仅从还原副本按交接单取材，全量还原目录不直接作为新仓。命令失败时停止取用，向主会话报告差异。

```bash
set -eu
base="$PWD/runtime/split-baselines/ada808f8b87bde2a"
(cd "$base" && printf '%s  source.tar.gz\n' b4b57c6ea78edb5d9e799ac01f3cf1e0036aa1fa847ce7a8bdc4067a0138ce5e | shasum -a 256 -c -)
(cd "$base" && shasum -a 256 -c SHA256SUMS)
cmp plans/pending/split/files.tsv "$base/files.tsv"
cmp plans/pending/split/pkg.tsv "$base/pkg.tsv"
work=$(mktemp -d /tmp/agent-task.XXXXXX)
mkdir "$work/source"
tar -xzf "$base/source.tar.gz" -C "$work/source"
printf '%s\n' "$work/source"
```

原仓根保持为当前目录。以下只读检查逐项验证所有文件、额外项、模式及内容。A2/C2 首次复制完成后，
将输入目录替换为目标仓根、清单换成 `pkg.tsv`，重复检查。先复制再导入，避免缓存造成额外项。

```bash
python3 -B - "$work/source" "$base/files.tsv" <<'PY'
import hashlib, stat, sys
from pathlib import Path

root, manifest = map(Path, sys.argv[1:])
tree = root / "backend/pkg" if manifest.name == "pkg.tsv" else root
if root.is_symlink() or tree.is_symlink() or (root / "backend").is_symlink():
    raise SystemExit("linked root")
expected = {}
for row in manifest.read_text().splitlines():
    digest, mode, path = row.split("\t")
    if path in expected:
        raise SystemExit("duplicate path: " + path)
    expected[path] = (digest, int(mode, 8))
actual = {}
for p in tree.rglob("*"):
    if p.is_symlink() or not (p.is_file() or p.is_dir()):
        raise SystemExit("unexpected entry: " + str(p))
    if p.is_file():
        actual[p.relative_to(root).as_posix()] = (
            hashlib.sha256(p.read_bytes()).hexdigest(), stat.S_IMODE(p.stat().st_mode)
        )
if actual != expected:
    raise SystemExit("manifest mismatch")
print(len(actual), "files verified")
PY
```

本轮已从空目录还原并比对。若需回退，先从恢复包还原到新的隔离目录，逐项核对相关变更与后续用户工作，
只恢复已授权路径，保留其他修改。不能用整个副本覆盖原仓。每个会话只清理自身创建的临时资源。

## 基线验证

在全新恢复副本 `backend/` 中使用 Python 3.14.7、uv 0.13.15、pytest 9.0.2。
首次 uv 获取缓存锁受限，随后仅为隔离安装与收集使用现有缓存。以 `--locked --all-extras --group dev`
离线创建独立环境，安装 187 个包。下列后续检查使用相同环境和 `--no-sync`，无应用运行文件。
测试输出和临时环境不进入基线。没有连接真实模型、数据库或队列。

```bash
uv run --offline --locked --all-extras --group dev --link-mode copy python -m pytest --collect-only -q
uv run --offline --no-sync python -m pytest -m "not integration" -q -ra
uv run --offline --no-sync python -m pytest --collect-only -q -m integration -p no:cacheprovider
uv run --offline --no-sync ruff check .
uv run --offline --no-sync ruff format --check .
uv run --offline --no-sync mypy .
uv run --offline --no-sync black --check .
```

| 按源目录统计 | 收集 | 离线通过 | 集成仅收集 |
| --- | ---: | ---: | ---: |
| `tests/` 核心与公共包 | 1089 | 1059 | 30 |
| `examples/apps/ai_assistant/` | 224 | 213 | 11 |
| `examples/apps/celery_tasks/` | 148 | 135 | 13 |
| `examples/tests/` 共用装配和部署 | 15 | 15 | 0 |
| HTTP、Identity、独立 LLM | 55 | 52 | 3 |
| 合计 | 1531 | 1474 | 57 |

离线 42.24 秒，无失败或跳过，660 条警告，包括测试短密钥和 PyMilvus 弃用提示。
[质量对照](quality.tsv)记录 Ruff 0.15.15 规则通过，格式检查 36 文件不通过，Black 26.1.0
有 56 文件需调整，mypy 1.19.1 在 406 个源文件中报 366 个错误，涉及 50 个文件。格式列 1 表示需要调整，
mypy 记录行号及错误代码。仅列有问题的文件。迁移时先按路径映射核对，不全仓重排、不降低检查标准。
外部服务不属于本轮验收。当前 Docker context 指向本地 Unix socket，核查时 socket 不存在，镜像可用性未知。
A7/C7 之前重新检查本地引擎和镜像，缺前提时保留完整 pkg，不能用本轮离线结果代替。

## 共用输入与测试归属

[路由清单](routes.tsv)来自测试模板和合成凭据下三个 API 实际装配的 OpenAPI 与健康路由。
认证列由 `app/routers/api/auth.py`、`api.build_router`、`internal.build_router` 和各应用注册代码核定，
不包含文档 UI，未启动 lifespan 或真实认证后端。`entrypoints.api:app` 是原仓核心入口，独立历史为
`core_0001 → core_0002`。新仓只使用各自历史。不得带入原仓应用根下的运行配置。

| 基线来源 | 两仓目标与取舍 |
| --- | --- |
| `LICENSE`、`README.md`、忽略文件、`.gitattributes`、`scripts/{backend,deploy}`、`compose.yaml`、`.env.compose.example` | 保留许可、文件模式和结构，改写项目名、入口、脚本及编排。原仓归属人、前端占位、无关历史不照搬 |
| `backend/{.python-version,pyproject.toml,uv.lock,Dockerfile,.dockerignore,README.md}` | 保持相对路径。项目名变更同步 `ai`、`storage`、`mcp` 中所有保留的自引用和 `tool.fastapi.entrypoint`。仍用 `package = false`，不得隐式安装原仓 |
| `backend/pkg/` | 完整同路径复制，逐项校验。保留至本仓第 7 阶段通过。包括字典、惰性导入和可选组件，安装组合独立选择 |
| `backend/app/`、`backend/entrypoints/` | 同路径复用工厂、核心用户与认证、配置、生命周期、日志、迁移 helper、错误和中间件，逐文件合并业务。保留 `core_metadata()` 的用户表边界，应用 metadata 再显式选表 |
| `backend/conftest.py`、`backend/examples/conftest.py`、`backend/examples/tests/support.py` | 在本仓根测试配置与 `backend/tests/support/` 落实临时工程、回环服务、合成配置、拒绝不可信目标和子进程清理。调整 `request.path.parents[1]`、`source.name` 和包导入 |
| `backend/tests/`、`backend/examples/tests/` | 对照下表及子单拆出断言，特别是 `tests/config/test_config.py` 的模板辅助、`tests/support/deployment.py`、冷导入与独立消费者。检查硬编码旧路径和依赖禁止清单适用范围 |
| `docs/auth/auth_module_guide.md`、`docs/development/`、`docs/logging/`、`docs/opentelemetry/` | 提取适用说明至本仓并更新索引。核心配置迁移计划、原仓归档和其余非业务资料由主会话保管 |

[测试分配表](tests.tsv)以 `backend/` 为根，普通用例按文件汇总，跨仓装配、部署和两份 ORM 集成文件
细化至参数化节点。B 表示原仓，A 表示助手，C 表示任务。多方表示各自承接适用断言，按源行计一次。
保留能力对应的独立消费测试也要保留。原仓继续验证无示例登录、HTTP 和身份应用隔离，JSONB 自动生成
改用独立样例，错库测试用合成的外来历史。迁移后记录新节点及结果，不能按总数抵消缺失用例。

收到输入仅代表准备就绪。实施需另有对应授权。各自回报第 2、7、9 阶段的目标版本、验证证据、
新增差异、遗留风险和回退点。不得写其他仓库或使用跨仓路径依赖。由主会话独立复核后处理原仓。
