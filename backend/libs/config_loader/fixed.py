"""只从调用方指定的应用根读取两份固定文件。"""

import re
from inspect import getattr_static
from pathlib import Path
from typing import TypeAliasType, get_args, get_origin

from pydantic import BaseModel, ValidationError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from libs.config_loader import ConfigLoader


class ConfigurationError(RuntimeError):
    """可安全展示的相对路径和失败类别，不携带原始异常。"""


class FileSettings(BaseSettings):
    """应用模型继承此类，并声明 secrets 字段与业务校验器。"""

    model_config = SettingsConfigDict(extra="forbid", hide_input_in_errors=True)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings,)


def _parse_secrets(content: str) -> dict[str, str]:
    """每行一个 KEY=VALUE，允许整行注释及成对引号，不展开变量或转义。"""
    values: dict[str, str] = {}
    for number, raw in enumerate(content.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if not sep or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", key):
            raise ConfigurationError(f".secrets 第 {number} 行格式错误")
        if key in values:
            raise ConfigurationError(f".secrets 第 {number} 行键重复")
        if key == "APP_ENV":
            raise ConfigurationError(f".secrets 第 {number} 行含环境选择字段")
        if value.startswith(('"', "'")):
            if len(value) < 2 or value[-1] != value[0] or value[0] in value[1:-1]:
                raise ConfigurationError(f".secrets 第 {number} 行引号错误")
            value = value[1:-1]
        elif "'" in value or '"' in value:
            raise ConfigurationError(f".secrets 第 {number} 行引号错误")
        values[key] = value
    return values


def _check_models(
    settings_type: type[FileSettings],
    secrets_type: type[BaseModel],
) -> None:
    """拒绝可绕开来源限制或静默丢弃配置的模型。"""
    if not issubclass(settings_type, FileSettings):
        raise ConfigurationError("应用模型需要继承 FileSettings")
    if any(
        settings_type.model_config.get(key) is not None
        for key in ("env_file", "secrets_dir", "cli_settings_source", "cli_parse_args")
    ):
        raise ConfigurationError("应用模型不能声明其他文件或命令行来源")
    if issubclass(secrets_type, BaseSettings):
        raise ConfigurationError(".secrets 需要无环境来源的 BaseModel")
    field = settings_type.model_fields.get("secrets")
    if field is None or field.annotation is not secrets_type:
        raise ConfigurationError("应用模型的 secrets 字段与凭据类型不匹配")
    if any(f.validation_alias is not None for f in settings_type.model_fields.values()):
        raise ConfigurationError("应用顶层字段不能使用输入别名")
    if getattr_static(
        settings_type, "settings_customise_sources"
    ) is not getattr_static(FileSettings, "settings_customise_sources"):
        raise ConfigurationError("应用模型不能覆盖固定文件来源")

    # BaseSettings 构造时会重新验证，外层 model_validate 的 extra 不会传到嵌套模型。
    pending: list[object] = [settings_type]
    checked: set[type[BaseModel]] = set()
    aliases: set[TypeAliasType] = set()
    while pending:
        item = pending.pop()
        if not isinstance(item, type) or not issubclass(item, BaseModel):
            pending.extend(get_args(item))
            alias = get_origin(item) or item
            if isinstance(alias, TypeAliasType) and alias not in aliases:
                aliases.add(alias)
                pending.append(alias.__value__)
            continue
        if item in checked:
            continue
        checked.add(item)
        if item is not settings_type and issubclass(item, BaseSettings):
            raise ConfigurationError("嵌套模型不得读取外部配置")
        if item.model_config.get("extra") != "forbid":
            raise ConfigurationError("所有配置模型均须设置 extra='forbid'")
        pending.extend(f.annotation for f in item.model_fields.values())


def load_settings[T: FileSettings](
    *,
    app_root: Path,
    settings_type: type[T],
    secrets_type: type[BaseModel],
) -> T:
    """将原始凭据仅注入指定字段，在一次构造中完成嵌套与跨组校验。模型不得自行引入外部来源。"""
    if not app_root.is_absolute():
        raise ConfigurationError("需要绝对应用根路径")
    _check_models(settings_type, secrets_type)
    source = "configs/app.toml"
    try:
        config = ConfigLoader.load_toml(app_root / source)
        # BaseSettings 的下划线参数能指定其他来源，不能从数据文件传入。
        if (
            "secrets" in config
            or "APP_ENV" in config
            or any(key.startswith("_") for key in config)
        ):
            raise ConfigurationError("configs/app.toml 含保留字段")
        source = ".secrets"
        values = _parse_secrets((app_root / source).read_text(encoding="utf-8"))
    except FileNotFoundError:
        reason = "文件缺失"
    except OSError:
        reason = "文件不可读"
    except ValueError, RecursionError:
        reason = "解析失败"
    else:
        config["secrets"] = values
        source = "configs/app.toml"
        try:
            return settings_type(**config)
        except ValidationError as exc:
            errors = exc.errors(include_input=False, include_context=False)
            if any(error["loc"][:1] == ("secrets",) for error in errors):
                source = ".secrets"
            reason = "校验失败"
        except Exception:
            # 不传播用户模型或解密器的异常。在 except 外抛出以断开异常上下文。
            reason = "校验失败"
    raise ConfigurationError(f"{source} {reason}")
