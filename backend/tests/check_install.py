"""从干净的独立环境运行。检查指定安装组合的 SDK 边界，并实际调用选定的能力。"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import distributions
from pathlib import Path

PROFILES = {
    "core": ("", "database security"),
    "dev": ("httpx2 pytest", "database security"),
    "llm": ("httpx2 openai", "openai embedder"),
    "vector": ("pymilvus", "milvus"),
    "ai": ("httpx2 openai pymilvus", "openai embedder milvus"),
    "celery": ("celery apscheduler", "celery scheduler"),
    "identity": ("httpx2", "wechat"),
    "aliyun": ("oss2", "aliyun"),
    "s3": ("boto3", "s3"),
    "storage": ("oss2 boto3", "aliyun s3"),
    "chars": ("pypinyin", "chars"),
    "chars-rebuild": ("pypinyin wordfreq jieba opencc-python-reimplemented", "chars"),
    "grpc": ("grpcio-tools", "grpc_channel"),
}
ROOT = Path(__file__).resolve().parents[1]


def check_chars_rebuild() -> None:
    """在独立目录运行会原地写入的脚本，核对两份字典的内容及排序。"""
    source = ROOT / "libs/chars_matcher"
    script = Path("scripts/rebuild_chars_matcher_pinyin_mappings.py")
    dictionaries = (
        Path("chars/pinyin/pinyin_chars.json"),
        Path("chars/pinyin/surname_pinyin_chars.json"),
    )
    with tempfile.TemporaryDirectory(prefix="chars-rebuild-") as directory:
        root = Path(directory)
        (root / script).parent.mkdir(parents=True)
        shutil.copyfile(source / script, root / script)
        for path in dictionaries:
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            # 末尾空白不改变 JSON 内容，漏写任一字典时仍能检出差异。
            target.write_bytes((source / path).read_bytes() + b"\n")
        subprocess.run(
            [sys.executable, "-I", "-B", str(root / script)],
            cwd=root,
            env={"HOME": directory, "TMPDIR": directory, "PATH": os.defpath},
            check=True,
            timeout=120,
        )
        for path in dictionaries:
            if (root / path).read_bytes() != (source / path).read_bytes():
                raise AssertionError(f"重建结果与仓库字典不一致: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    profile = parser.parse_args().profile
    required, cases = PROFILES[profile]
    modules = {name for names, _ in PROFILES.values() for name in names.split()}
    # 两个 OpenCC 发行包共享同一导入名，混装后无法确认实际使用的字典。
    modules.update({"mcp", "agentscope", "opencc"})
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
            "import runpy; runpy.run_path('tests/libs/consumer.py',run_name='__main__')",
            case,
            "0",
        )
    if profile == "chars-rebuild":
        check_chars_rebuild()
    if profile == "grpc":
        check(
            "from grpc_tools.protoc import main; assert main(['protoc','--version']) == 0"
        )
    print(f"{profile} 安装验证通过")


if __name__ == "__main__":
    main()
