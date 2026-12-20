import re
import shutil
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def postgres_project(postgres_endpoint: tuple[int, str], tmp_path: Path) -> Path:
    port, password = postgres_endpoint
    (tmp_path / "configs").mkdir()
    template = (PROJECT_ROOT / "configs/app.example.toml").read_text(encoding="utf-8")
    database_config = (
        '[db]\ntype = "postgresql"\nhost = "127.0.0.1"\n'
        f'port = {port}\nusername = "alembic_test"\n'
        'database = "alembic_test"\necho = false\n\n'
    )
    config_text, count = re.subn(
        r"(?ms)^\[db\]\n.*?(?=^\[|\Z)",
        database_config,
        template,
    )
    assert count == 1
    (tmp_path / "configs/app.toml").write_text(config_text, encoding="utf-8")
    (tmp_path / ".secrets").write_text(
        f"AES_SECRET=\nJWT_SECRET=migration-test\nDB_PASSWORD={password}\nREDIS_PASSWORD=\n",
        encoding="utf-8",
    )
    shutil.copytree(PROJECT_ROOT / "migrations", tmp_path / "migrations")
    shutil.copyfile(PROJECT_ROOT / "alembic.ini", tmp_path / "alembic.ini")
    return tmp_path
