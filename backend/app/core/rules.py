from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_TAG_RULES_PATH = Path(__file__).with_name("tag_rules.json")


def load_default_tag_rules() -> list[dict[str, Any]]:
    try:
        raw = json.loads(DEFAULT_TAG_RULES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raw = []
    rules = clean_tag_rules(raw)
    return rules or [{"tag": "其他", "keywords": []}]


def clean_tag_rules(value: Any) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    if not isinstance(value, list):
        return rules
    for item in value:
        if not isinstance(item, dict):
            continue
        tag = safe_text(item.get("tag")).strip()
        keywords = _clean_keywords(item.get("keywords"))
        if tag:
            rules.append({"tag": tag, "keywords": keywords})
    return rules


def clean_project_rules(value: Any) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    if not isinstance(value, list):
        return rules
    for item in value:
        if not isinstance(item, dict):
            continue
        project = safe_text(item.get("project")).strip()
        keywords = _clean_keywords(item.get("keywords"))
        if project:
            rules.append({"project": project, "keywords": keywords})
    return rules


def apply_tag_rules(text: str, rules: list[dict[str, Any]] | None = None) -> list[str]:
    folded = safe_text(text).casefold()
    tags: list[str] = []
    for rule in rules or load_default_tag_rules():
        keywords = rule.get("keywords", [])
        if any(safe_text(keyword).casefold() in folded for keyword in keywords):
            tag = safe_text(rule.get("tag")).strip()
            if tag:
                tags.append(tag)
    return sorted(set(tags)) or ["其他"]


def apply_project_rules(text: str, rules: list[dict[str, Any]] | None = None) -> str:
    folded = safe_text(text).casefold()
    for rule in rules or []:
        keywords = rule.get("keywords", [])
        if any(safe_text(keyword).casefold() in folded for keyword in keywords):
            return safe_text(rule.get("project")).strip()
    return ""


def _clean_keywords(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    seen: set[str] = set()
    keywords: list[str] = []
    for item in value:
        keyword = safe_text(item).strip()
        folded = keyword.casefold()
        if keyword and folded not in seen:
            seen.add(folded)
            keywords.append(keyword)
    return keywords


def safe_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)
