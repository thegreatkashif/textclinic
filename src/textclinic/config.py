"""Explicit, data-only configuration for the CLI (never auto-loaded)."""
from __future__ import annotations

from dataclasses import fields
import json
from pathlib import Path

from .core import CleanOptions
from .recipes import PRESET_NAMES

_MAX_CONFIG_BYTES = 64 * 1024
_SCAN_DEFAULTS = {"max_findings": 1000, "fail_on": "warning", "json": False, "advanced": False}
_CLEAN_KEYS = {field.name for field in fields(CleanOptions)}
_RECIPE_KEYS = {"preset", "repair_mojibake", "rules"}


class ConfigError(ValueError):
    """A safe diagnostic that does not reveal configuration contents."""


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError("duplicate configuration key")
        result[key] = value
    return result


def load_config(path: str) -> dict[str, dict[str, object]]:
    """Read up to 64 KiB of UTF-8 JSON, with strict known-key validation."""
    try:
        with Path(path).open("rb") as source:
            raw = source.read(_MAX_CONFIG_BYTES + 1)
    except OSError as exc:
        raise ConfigError("unable to read configuration file") from exc
    if len(raw) > _MAX_CONFIG_BYTES:
        raise ConfigError("configuration exceeds 64 KiB")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    except ConfigError:
        raise
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ConfigError("configuration must be valid UTF-8 JSON") from exc
    if not isinstance(data, dict) or set(data) - {"scan", "clean"}:
        raise ConfigError("configuration must contain only scan and clean objects")
    scan = data.get("scan", {})
    cleanup = data.get("clean", {})
    if not isinstance(scan, dict) or set(scan) - _SCAN_DEFAULTS.keys():
        raise ConfigError("unknown scan configuration key or invalid object")
    if not isinstance(cleanup, dict) or set(cleanup) - (_CLEAN_KEYS | _RECIPE_KEYS):
        raise ConfigError("unknown clean configuration key or invalid object")
    if "max_findings" in scan and (
        type(scan["max_findings"]) is not int or scan["max_findings"] < 0
    ):
        raise ConfigError("scan.max_findings must be a nonnegative integer")
    if "fail_on" in scan and scan["fail_on"] not in ("warning", "any", "never"):
        raise ConfigError("scan.fail_on must be warning, any, or never")
    if "json" in scan and type(scan["json"]) is not bool:
        raise ConfigError("scan.json must be a boolean")
    if "advanced" in scan and type(scan["advanced"]) is not bool:
        raise ConfigError("scan.advanced must be a boolean")
    if any(type(cleanup[key]) is not bool for key in _CLEAN_KEYS if key in cleanup):
        raise ConfigError("clean transformation configuration values must be booleans")
    if "preset" in cleanup and cleanup["preset"] not in PRESET_NAMES:
        raise ConfigError("clean.preset must name a known preset")
    if "repair_mojibake" in cleanup and type(cleanup["repair_mojibake"]) is not bool:
        raise ConfigError("clean.repair_mojibake must be a boolean")
    if "rules" in cleanup:
        rules = cleanup["rules"]
        if not isinstance(rules, list) or len(rules) > 32:
            raise ConfigError("clean.rules must be a list of at most 32 rules")
        for rule in rules:
            if (not isinstance(rule, dict) or set(rule) != {"old", "new"}
                    or not isinstance(rule["old"], str) or not isinstance(rule["new"], str)
                    or not rule["old"]):
                raise ConfigError("each clean rule requires nonempty old and string new")
            try:
                rule["old"].encode("utf-8", errors="strict")
                rule["new"].encode("utf-8", errors="strict")
            except UnicodeError as exc:
                raise ConfigError("clean rules must contain valid Unicode scalar values") from exc
    return {"scan": scan, "clean": cleanup}
