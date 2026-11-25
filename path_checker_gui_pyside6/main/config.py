from __future__ import annotations

import ast
import configparser
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


MAIN_DIR = Path(__file__).resolve().parent
PACKAGE_DIR = MAIN_DIR.parent
REPO_ROOT = PACKAGE_DIR.parent
DEFAULT_INIT_INI = PACKAGE_DIR / "init.ini"


@dataclass(frozen=True)
class UiSettings:
    drv_level2_rows_per_page: int = 2000
    level3_rows_per_page: int = 1000


@dataclass(frozen=True)
class AppConfig:
    db_path: Path
    ui: UiSettings


def parse_ini_value(raw_value: str) -> Any:
    text = raw_value.strip()
    if not text:
        return ""

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        pass

    if (text.startswith('"') and text.endswith('"')) or (
        text.startswith("'") and text.endswith("'")
    ):
        return text[1:-1].strip()
    return text


def first_string(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        for item in value:
            item_text = str(item).strip()
            if item_text:
                return item_text
    return ""


def resolve_db_path(
    db_path: Optional[str] = None,
    init_ini_path: Optional[str] = None,
) -> Path:
    return load_app_config(db_path=db_path, init_ini_path=init_ini_path).db_path


def load_app_config(
    db_path: Optional[str] = None,
    init_ini_path: Optional[str] = None,
) -> AppConfig:
    init_path = Path(init_ini_path).expanduser().resolve() if init_ini_path else DEFAULT_INIT_INI
    config = read_init_ini(init_path)
    ui_settings = load_ui_settings(config)

    if db_path:
        return AppConfig(Path(db_path).expanduser().resolve(), ui_settings)

    return AppConfig(resolve_config_db_path(config, init_path), ui_settings)


def read_init_ini(init_path: Path) -> configparser.ConfigParser:
    config = configparser.ConfigParser()
    loaded_files = config.read(init_path, encoding="utf-8")
    if not loaded_files:
        raise FileNotFoundError(f"Cannot read init.ini: {init_path}")
    return config


def resolve_config_db_path(config: configparser.ConfigParser, init_path: Path) -> Path:
    if not config.has_section("basic_info"):
        raise ValueError(f"Missing [basic_info] section in init.ini: {init_path}")

    raw_db_path = config.get("basic_info", "db_output_path", fallback="")
    path_text = first_string(parse_ini_value(raw_db_path))
    if not path_text:
        raise ValueError("Missing db_output_path in [basic_info]")

    candidate = Path(path_text).expanduser()
    if not candidate.is_absolute():
        candidate = init_path.parent / candidate
    return candidate.resolve()


def load_ui_settings(config: configparser.ConfigParser) -> UiSettings:
    return UiSettings(
        drv_level2_rows_per_page=get_config_int(
            config,
            "ui",
            "drv_level2_rows_per_page",
            UiSettings.drv_level2_rows_per_page,
        ),
        level3_rows_per_page=get_config_int(
            config,
            "ui",
            "level3_rows_per_page",
            UiSettings.level3_rows_per_page,
        ),
    )


def get_config_int(
    config: configparser.ConfigParser,
    section: str,
    key: str,
    default: int,
) -> int:
    raw_value = config.get(section, key, fallback=str(default))
    try:
        value = int(parse_ini_value(raw_value))
    except (TypeError, ValueError):
        value = int(default)
    return max(1, value)
