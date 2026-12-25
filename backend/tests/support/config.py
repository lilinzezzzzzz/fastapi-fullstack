"""为核心应用测试准备独立配置和合成凭据。"""

from pathlib import Path


def write_template(root: Path, source: Path) -> None:
    (root / "configs").mkdir(parents=True)
    (root / "configs/app.toml").write_bytes(
        (source / "configs/app.example.toml").read_bytes()
    )
    template = (source / ".secrets.example").read_text()
    (root / ".secrets").write_text(
        "\n".join(
            line + "test-only" if line.endswith("=") else line
            for line in template.splitlines()
        )
    )
