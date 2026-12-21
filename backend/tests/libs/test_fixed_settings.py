"""独立应用根，所有凭据为测试合成值。"""

import traceback
from pathlib import Path

import pytest
from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from libs.config_loader.fixed import ConfigurationError, FileSettings, load_settings


class Credentials(BaseModel, extra="forbid"):
    TOKEN: SecretStr


class Settings(FileSettings):
    port: int
    secrets: Credentials

    @model_validator(mode="after")
    def require_token(self) -> "Settings":
        if not self.secrets.TOKEN.get_secret_value():
            raise ValueError("private-marker")
        return self


def load(root: Path) -> Settings:
    return load_settings(
        app_root=root,
        settings_type=Settings,
        secrets_type=Credentials,
    )


def test_files_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "child"
    (root / "configs").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("TOKEN", "private-marker")
    monkeypatch.setenv("PORT", "44")
    (tmp_path / ".env").write_text("PORT=44")
    (root / "configs/app.test.toml").write_text("port=44")
    (root / "configs/app.toml").write_text("port=22")
    (root / ".secrets").write_text('# header\n\nTOKEN = "${TOKEN}=#"')
    settings = load(root)
    assert settings.port == 22
    assert settings.secrets.TOKEN.get_secret_value() == "${TOKEN}=#"
    assert "private-marker" not in repr(settings)


@pytest.mark.parametrize(
    ("source", "content"),
    [
        ("configs/app.toml", None),
        ("configs/app.toml", ""),
        ("configs/app.toml", "port = private-marker"),
        ("configs/app.toml", 'port = "private-marker"'),
        ("configs/app.toml", "port=1\nunknown=1"),
        ("configs/app.toml", "port=1\nAPP_ENV='old'"),
        ("configs/app.toml", "port=1\n_env_file='.env'"),
        ("configs/app.toml", "port=1\n[secrets]\nTOKEN='private-marker'"),
        (".secrets", None),
        (".secrets", ""),
        (".secrets", "TOKEN=private-marker\nTOKEN=two"),
        (".secrets", "TOKEN='private-marker"),
        (".secrets", "TOKEN=private-marker\nmalformed"),
        (".secrets", "TOKEN=private-marker\nport=3"),
        (".secrets", "TOKEN=private-marker\nAPP_ENV=test"),
    ],
)
def test_rejects_invalid_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    content: str | None,
) -> None:
    monkeypatch.setenv("TOKEN", "private-marker")
    monkeypatch.setenv("PORT", "44")
    (tmp_path / "configs").mkdir()
    for name, valid in {
        "configs/app.toml": "port=22",
        ".secrets": "TOKEN=private-marker",
    }.items():
        value = content if source == name else valid
        if value is not None:
            (tmp_path / name).write_text(value)
    with pytest.raises(ConfigurationError) as exc:
        load(tmp_path)
    assert source in str(exc.value)
    assert "private-marker" not in "".join(traceback.format_exception(exc.value))
    assert str(tmp_path) not in str(exc.value)
    assert exc.value.__context__ is None
    if content is None:
        assert not (tmp_path / source).exists()


def test_cross_validation_failure_is_redacted(tmp_path: Path) -> None:
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/app.toml").write_text("port=22")
    (tmp_path / ".secrets").write_text("TOKEN=")
    with pytest.raises(ConfigurationError, match="校验失败") as exc:
        load(tmp_path)
    assert exc.value.__context__ is None
    assert "private-marker" not in str(exc.value)


def test_no_extra_model_sources(tmp_path: Path) -> None:
    class WithDotenv(Settings):
        model_config = SettingsConfigDict(env_file=".env")

    with pytest.raises(ConfigurationError, match="其他文件"):
        load_settings(
            app_root=tmp_path, settings_type=WithDotenv, secrets_type=Credentials
        )


@pytest.mark.parametrize("source", ["configs/app.toml", ".secrets"])
def test_unreadable_file(tmp_path: Path, source: str) -> None:
    (tmp_path / "configs").mkdir()
    if source == ".secrets":
        (tmp_path / "configs/app.toml").write_text("port=22")
    (tmp_path / source).mkdir()
    with pytest.raises(ConfigurationError, match="不可读") as exc:
        load(tmp_path)
    assert source in str(exc.value)


def test_toml_cannot_override_credentials_via_alias(tmp_path: Path) -> None:
    class Aliased(FileSettings):
        model_config = SettingsConfigDict(populate_by_name=True, extra="forbid")
        secrets: Credentials = Field(validation_alias="credentials")

    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/app.toml").write_text('[credentials]\nTOKEN="private-marker"')
    (tmp_path / ".secrets").write_text("TOKEN=file")
    with pytest.raises(ConfigurationError, match="别名"):
        load_settings(
            app_root=tmp_path, settings_type=Aliased, secrets_type=Credentials
        )


def test_validation_runs_once(tmp_path: Path) -> None:
    calls: list[str] = []

    class Secrets(BaseModel, extra="forbid"):
        token: SecretStr = Field(validation_alias="TOKEN")

        @model_validator(mode="after")
        def validate_token(self) -> "Secrets":
            calls.append("token")
            return self

    class Application(FileSettings):
        secrets: Secrets

        @model_validator(mode="after")
        def validate_app(self) -> "Application":
            calls.append("app")
            return self

    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/app.toml").write_text("")
    (tmp_path / ".secrets").write_text("TOKEN=file")
    result = load_settings(
        app_root=tmp_path, settings_type=Application, secrets_type=Secrets
    )
    assert result.secrets.token.get_secret_value() == "file"
    assert calls == ["token", "app"]


def test_nested_model_cannot_ignore_unknown_options(tmp_path: Path) -> None:
    class Service(BaseModel):
        port: int

    class Application(FileSettings):
        services: list[Service]
        secrets: Credentials

    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/app.toml").write_text("[[services]]\nport=33\nunknown=1")
    (tmp_path / ".secrets").write_text("TOKEN=file")
    with pytest.raises(ConfigurationError, match="forbid"):
        load_settings(
            app_root=tmp_path, settings_type=Application, secrets_type=Credentials
        )


def test_alias_cannot_hide_an_environment_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Environment(BaseSettings, extra="forbid"):
        port: int

    type Group = Environment

    class Application(FileSettings):
        group: Group
        secrets: Credentials

    monkeypatch.setenv("PORT", "44")
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/app.toml").write_text("[group]")
    (tmp_path / ".secrets").write_text("TOKEN=file")
    with pytest.raises(ConfigurationError, match="嵌套模型"):
        load_settings(
            app_root=tmp_path, settings_type=Application, secrets_type=Credentials
        )
