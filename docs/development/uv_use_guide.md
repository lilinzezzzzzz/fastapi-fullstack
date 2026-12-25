# fastapi-fullstack 的 uv 工作流

> **适用状态**　当前实现。适用于 backend 下的 uv 工程和仓库根目录的开发命令。

Python 工程位于 `backend/`。从仓库根执行 `./scripts/backend <参数>` 等同于进入 `backend/` 后执行
`uv <参数>`。下文命令默认在 `backend/` 执行。运行核心无需安装 Node.js。

## 首次安装

项目要求 Python 3.14，开发解释器版本见 [.python-version](../../backend/.python-version)。
项目沿用 uv 的 Python 下载策略。离线环境应提前准备匹配的解释器和依赖缓存。

`uv sync` 默认会移除所选组合之外的包。下面的安装方式按需选一种。
验证最小安装时，请在单独的干净工程副本执行。

只运行核心或 HTTP 示例时，使用默认依赖。

```bash
uv sync --locked
uv run --no-sync python tests/check_install.py core
```

日常开发和全量非集成测试使用完整环境。

```bash
uv sync --locked --all-extras --group dev
uv run --no-sync python -m pytest -m "not integration"
```

安装依赖不会创建应用配置、初始化数据库或启动服务。启动前按[后端快速开始](../../backend/README.md#快速开始)
准备配置和独立的数据库、Redis。HTTP 示例有[单独的启动步骤](../../backend/examples/api/README.md)。

## 选择依赖

[pyproject.toml](../../backend/pyproject.toml) 的 `tool.uv.default-groups = []` 关闭了默认开发组。

| 目的 | 同步命令 | 选择范围 |
| --- | --- | --- |
| 核心开发 | `uv sync --locked --group dev` | 核心与测试工具、Ruff、Pyright |
| 模型和向量组件 | `uv sync --locked --extra ai` | 核心加 `llm` 与 `vector` |
| 队列与调度组件 | `uv sync --locked --extra celery` | 核心加 Celery 客户端与调度依赖 |
| 字符匹配 | `uv sync --locked --extra chars` | 使用预生成字典 |
| [拼音字典重建](../../backend/libs/README.md#重建拼音字典) | `uv sync --locked --extra chars-rebuild` | 字符匹配、简繁转换和中文词频 |
| 完整开发 | `uv sync --locked --all-extras --group dev` | 全部可选组件和开发工具 |

`--extra` 选择 `[project.optional-dependencies]`，`--group` 选择 `[dependency-groups]`。
`--all-groups` 不会启用全部 extras。其他组合见[安装依赖](../../backend/README.md#1-安装依赖)。

以下命令在独立副本验证只选 `ai` 时需要的 SDK 和实际调用边界。

```bash
uv sync --locked --extra ai
uv run --no-sync python tests/check_install.py ai
```

`tests/check_install.py` 会检查多装和漏装的可选依赖。仅带单个公共库运行的验证见
[复现最小安装](../../backend/libs/README.md#复现最小安装)。

异步测试由 pytest-asyncio 或 AnyIO 各自执行。为异步用例显式选择 `@pytest.mark.asyncio` 或
`@pytest.mark.anyio`，避免混用。当前测试使用 asyncio 事件循环。

## 锁文件与 CI

- `uv lock --check` 检查 [uv.lock](../../backend/uv.lock) 是否与项目声明一致。
- `--locked` 要求锁文件存在且与项目一致，需要更新时直接失败。本仓镜像构建已使用此选项，CI 也建议使用。
- `--frozen` 直接使用已有锁文件，跳过与项目声明的一致性检查。
- `uv run --no-sync` 复用当前环境，适合紧接着成功的同步命令执行。单独运行测试时应带齐所需选项。

在干净副本中可以按下列顺序验证。测试使用合成配置，无需复制本机的运行文件和凭据。

```bash
uv sync --locked --all-extras --group dev
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pyright
uv run --no-sync python -m pytest -m "not integration"
```

单独执行完整非集成测试的等价命令为
`uv run --locked --all-extras --group dev python -m pytest -m "not integration"`。
Ruff 检查和格式化包含测试用例，Pyright 排除 `test_*.py` 并保留测试基础设施。
具体范围和外部服务测试的前置条件见[测试与质量检查](../../backend/README.md#测试与质量检查)。

## 更新依赖与排查

有意调整依赖时，在对应的核心、可选组件或开发组中修改声明，用 `uv lock` 更新锁文件。
检查直接依赖和传递依赖的版本差异，按受影响的组合重新同步并测试。提交时一并检查声明和锁文件。

遇到导入错误时，先用 `uv run --no-sync python -c "import sys; print(sys.executable)"`
核对解释器，再检查同步时选择的可选组件和开发组。工程目录更名后应从锁文件重建环境。
排查期间保留已有环境和缓存，优先使用干净副本验证，避免影响其他项目。

参考 [uv 项目同步与锁定](https://docs.astral.sh/uv/concepts/projects/sync/)和
[uv 依赖管理](https://docs.astral.sh/uv/concepts/projects/dependencies/)。
