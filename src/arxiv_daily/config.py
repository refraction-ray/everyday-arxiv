from __future__ import annotations

from pathlib import Path
from typing import Any

try:
    import tomllib as TOMLLIB
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 fallback
    TOMLLIB = None  # type: ignore[assignment]


DEFAULT_CONFIG: dict[str, Any] = {
    "arxiv": {
        "base_url": "https://export.arxiv.org/api/query",
        "default_categories": ["quant-ph"],
        "request_timeout_seconds": 30,
    },
    "paths": {
        "raw_arxiv_dir": "data/raw/arxiv",
        "raw_journals_dir": "data/raw/journals",
        "reports_dir": "data/reports",
        "notes_dir": "data/notes",
        "library_path": "data/index/papers.jsonl",
    },
    "journals": {
        "prl": {
            "name": "Physical Review Letters",
            "abbrev": "Phys. Rev. Lett.",
            "issn": "0031-9007",
            "rss_url": "https://feeds.aps.org/rss/recent/prl.xml",
            "sections": [
                "Quantum Information, Science, and Technology",
                "Condensed Matter and Materials",
                "Statistical Physics; Classical, Nonlinear, and Complex Systems",
                "Atomic, Molecular, and Optical Physics",
            ],
        },
        "nature": {
            "name": "Nature",
            "abbrev": "Nature",
            "provider": "nature",
            "issn": "1476-4687",
            "rss_url": "https://www.nature.com/nature.rss",
        },
        "nphys": {
            "name": "Nature Physics",
            "abbrev": "Nat. Phys.",
            "provider": "nature",
            "issn": "1745-2481",
            "rss_url": "https://www.nature.com/nphys.rss",
        },
        "natmachintell": {
            "name": "Nature Machine Intelligence",
            "abbrev": "Nat. Mach. Intell.",
            "provider": "nature",
            "issn": "2522-5839",
            "rss_url": "https://www.nature.com/natmachintell.rss",
        },
    },
}


DEFAULT_CONFIG_PATH = Path("config/default.toml")
LOCAL_CONFIG_PATH = Path("config/local.toml")


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config = _deep_copy(DEFAULT_CONFIG)
    if path is None:
        path = DEFAULT_CONFIG_PATH if DEFAULT_CONFIG_PATH.exists() else None

    if path is None:
        return config

    if TOMLLIB is None:
        raise RuntimeError("Reading TOML config requires Python 3.11 or newer.")

    config_path = Path(path)
    _merge_toml_file(config, config_path)

    if config_path == DEFAULT_CONFIG_PATH and LOCAL_CONFIG_PATH.exists():
        _merge_toml_file(config, LOCAL_CONFIG_PATH)

    return config


def _merge_toml_file(config: dict[str, Any], config_path: Path) -> None:
    with config_path.open("rb") as file_handle:
        loaded = TOMLLIB.load(file_handle)
    _deep_merge(config, loaded)


def _deep_copy(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _deep_copy(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_deep_copy(item) for item in value]
    return value


def _deep_merge(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = value
