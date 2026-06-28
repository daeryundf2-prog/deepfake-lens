from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path
from typing import Final

from .webapp_i18n import MESSAGES, RISK_FILTER_OPTIONS, RISK_FILTER_VALUES, STATUS_LABELS

_APP_PLACEHOLDER: Final = "__DEEPFAKE_LENS_APP__"
_STYLE_PLACEHOLDER: Final = "__DEEPFAKE_LENS_STYLE__"
_TOKEN_PLACEHOLDER: Final = "__DEEPFAKE_LENS_TOKEN__"
_SUPPORTED_LANGUAGES: Final = {"en", "ko"}
_I18N_GLOBALS: Final = (
    "globalThis.DEEPFAKE_LENS_I18N_MESSAGES = {messages};\n"
    "globalThis.DEEPFAKE_LENS_I18N_STATUS_LABELS = {status_labels};\n"
    "globalThis.DEEPFAKE_LENS_I18N_RISK_FILTER_OPTIONS = {risk_options};\n"
    "globalThis.DEEPFAKE_LENS_I18N_RISK_FILTER_VALUES = {risk_values};"
)


def index_html(session_token: str, *, language: str = "en") -> str:
    root = Path(__file__).parent
    template = (root / "webapp_index.html").read_text(encoding="utf-8")
    style_base = (root / "webapp_index_style.css").read_text(encoding="utf-8")
    style_extra = (root / "webapp_index_style_extra.css").read_text(encoding="utf-8")
    style_remediation = (root / "webapp_index_style_remediation.css").read_text(encoding="utf-8")
    style = style_base + "\n" + style_extra + "\n" + style_remediation
    app_i18n = (root / "webapp_index_app_i18n.js").read_text(encoding="utf-8")
    app_status = (root / "webapp_index_app_status.js").read_text(encoding="utf-8")
    app_main = (root / "webapp_index_app.js").read_text(encoding="utf-8")
    app = _runtime_i18n_globals() + "\n" + app_i18n + "\n" + app_status + "\n" + app_main
    template = _initial_language_html(template, language)
    return template.replace(_TOKEN_PLACEHOLDER, session_token).replace(_STYLE_PLACEHOLDER, style).replace(_APP_PLACEHOLDER, app)


def _initial_language_html(template: str, language: str) -> str:
    active_language = language if language in _SUPPORTED_LANGUAGES else "en"
    rendered = template.replace('lang="en" data-default-language="en"', f'lang="{active_language}" data-default-language="en" data-active-language="{active_language}"')
    rendered = _replace_risk_filter_options(rendered, active_language)
    if active_language != "ko":
        return rendered
    for key, text in MESSAGES["ko"].items():
        rendered = _replace_data_text(rendered, "data-i18n", key, text)
        rendered = _replace_data_attribute(rendered, "data-i18n-aria-label", key, "aria-label", text)
    for token, label in STATUS_LABELS["ko"].items():
        rendered = _replace_data_text(rendered, "data-status-token", token, f"{token} / {label}")
    rendered = rendered.replace('data-lang-option="en" aria-pressed="true"', 'data-lang-option="en" aria-pressed="false"')
    rendered = rendered.replace('data-lang-option="ko" aria-pressed="false"', 'data-lang-option="ko" aria-pressed="true"')
    return rendered


def _runtime_i18n_globals() -> str:
    return _I18N_GLOBALS.format(
        messages=json.dumps(MESSAGES, ensure_ascii=False),
        status_labels=json.dumps(STATUS_LABELS, ensure_ascii=False),
        risk_options=json.dumps(RISK_FILTER_OPTIONS, ensure_ascii=False),
        risk_values=json.dumps(RISK_FILTER_VALUES, ensure_ascii=False),
    )


def _replace_risk_filter_options(html: str, language: str) -> str:
    options = []
    for key, label in RISK_FILTER_OPTIONS[language].items():
        value = RISK_FILTER_VALUES[key]
        data_i18n = ' data-i18n="risk.all"' if key == "all" else ""
        options.append(f'<option value="{escape(value, quote=True)}" data-risk-option="{key}"{data_i18n}>{escape(label)}</option>')
    return _replace_select_options(html, "risk-filter", "".join(options))


def _replace_select_options(html: str, select_id: str, options_html: str) -> str:
    pattern = re.compile(
        rf'(<select\b[^>]*id="{re.escape(select_id)}"[^>]*>)(.*?)(</select>)',
        re.IGNORECASE | re.DOTALL,
    )
    return pattern.sub(lambda match: f"{match.group(1)}{options_html}{match.group(3)}", html, count=1)


def _replace_data_text(html: str, attribute: str, value: str, text: str) -> str:
    pattern = re.compile(
        rf'(<(?P<tag>[a-z0-9]+)\b[^>]*{re.escape(attribute)}="{re.escape(value)}"[^>]*>)(?P<body>.*?)(</(?P=tag)>)',
        re.IGNORECASE | re.DOTALL,
    )
    return pattern.sub(lambda match: f"{match.group(1)}{text}{match.group(4)}", html)


def _replace_data_attribute(html: str, marker_attribute: str, marker_value: str, target_attribute: str, target_value: str) -> str:
    tag_pattern = re.compile(rf'(<[a-z0-9]+\b[^>]*{re.escape(marker_attribute)}="{re.escape(marker_value)}"[^>]*>)', re.IGNORECASE)
    attribute_pattern = re.compile(rf'({re.escape(target_attribute)}=")([^"]*)(")', re.IGNORECASE)
    safe_value = escape(target_value, quote=True)
    return tag_pattern.sub(lambda match: attribute_pattern.sub(lambda attr: f"{attr.group(1)}{safe_value}{attr.group(3)}", match.group(1), count=1), html)
