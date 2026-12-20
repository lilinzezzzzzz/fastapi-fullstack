"""从干净的独立环境运行。检查指定安装组合的 SDK 边界，并实际调用选定的能力。"""

import argparse
import os
import subprocess
import sys
from importlib.metadata import distributions
from pathlib import Path

PROFILES = {
    "core": ("", "database security"),
    "dev": ("httpx2 pytest", "database security"),
    "llm": ("httpx2 openai", "openai embedder"),
    "vector": ("pymilvus", "milvus"),
    "ai": ("httpx2 openai pymilvus", "openai embedder milvus agents"),
    "celery": ("celery apscheduler", "celery scheduler"),
    "identity": ("httpx2", "wechat"),
    "aliyun": ("oss2", "aliyun"),
    "s3": ("boto3", "s3"),
    "storage": ("oss2 boto3", "aliyun s3"),
    "chars": ("pypinyin", "chars"),
    "grpc": ("grpcio-tools", "grpc_channel"),
}
ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    profile = parser.parse_args().profile
    required, cases = PROFILES[profile]
    modules = {name for names, _ in PROFILES.values() for name in names.split()}
    modules.update({"mcp", "agentscope"})
    found = modules & {d.name.lower().replace("_", "-") for d in distributions()}
    if mismatch := found.symmetric_difference(required.split()):
        raise RuntimeError(f"安装组合不匹配: {sorted(mismatch)}")
    env = {key: os.environ[key] for key in ("PATH", "TMPDIR") if key in os.environ}

    def check(script: str, *args: str) -> None:
        subprocess.run(
            [sys.executable, "-B", "-E", "-s", "-c", script, *args],
            cwd=ROOT,
            env=env,
            check=True,
            timeout=60,
        )

    check("import app.main, app.routers.api.auth, app.migration")
    for case in cases.split():
        check(
            "import runpy; runpy.run_path('tests/pkg/consumer.py',run_name='__main__')",
            case,
            "0",
        )
    if profile == "grpc":
        check(
            "from grpc_tools.protoc import main; assert main(['protoc','--version']) == 0"
        )
    print(f"{profile} 安装验证通过")


if __name__ == "__main__":
    main()
