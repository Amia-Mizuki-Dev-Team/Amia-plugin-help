from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_PREFIX_TEXT = "欢迎使用 Amia_晓山瑞希。"
DEFAULT_FOOTER_TEXT = "Amia_晓山瑞希 Powered By HX-Wrdzgzs"
DEFAULT_PERSONA_TEXT = "Amia_晓山瑞希 帮你找功能 (๑>ᴗ<๑)"
DEFAULT_BUTTON_PAGE_SIZE = 12
MAX_BUTTON_PAGE_SIZE = 12
ACTIVE_MESSAGING_URL = "https://help.mizuki.top/active-messaging"
FEEDBACK_SUBMISSION_URL = (
    "https://wrdzgzs2024.feishu.cn/share/base/form/shrcnAK9hJGLF40ga1frnQo7XLg"
)


def _setting(name: str) -> str | None:
    """Read a setting from the process environment or NoneBot's dotenv config."""

    value = os.getenv(name)
    if value is not None:
        return value
    try:
        from nonebot import get_driver

        value = getattr(get_driver().config, name.lower(), None)
    except Exception:  # noqa: BLE001 - config helpers also run in unit tests
        return None
    return None if value is None else str(value)


def _env_bool(name: str, *, default: bool = True) -> bool:
    value = _setting(name)
    if value is None:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def prefix_enabled() -> bool:
    return _env_bool("AMIA_HELP_PREFIX_ENABLED", default=True)


def render_group_link() -> str:
    """Return the configured Markdown link for the official group."""

    group_url = (_setting("AMIA_HELP_GROUP_URL") or "").strip()
    if not group_url:
        return ""
    return f"官方群：[加入官方群]({group_url})"


def render_feedback_quote() -> str:
    """顶部反馈引用块：群号/群链接配置有值才输出对应行（用户裁决③，不硬编码群号）。"""

    lines: list[str] = []
    group_id = (_setting("AMIA_HELP_GROUP_ID") or "").strip()
    if group_id:
        lines.append(f"> 交流群：{group_id}")
    if (group_link := render_group_link()):
        lines.append(f"> {group_link}")
    return "\n".join(lines)


def render_active_messaging_link() -> str:
    """Return the help link for allowing the bot to send proactive messages."""

    return f"[如何允许Bot主动发消息]({ACTIVE_MESSAGING_URL})"


def render_feedback_link() -> str:
    """Return the Markdown link for submitting feedback."""

    return f"[反馈提交]({FEEDBACK_SUBMISSION_URL})"


def render_prefix_text(
    *,
    include_group: bool = True,
    include_binding_hint: bool = True,
) -> str:
    """Render configurable prefix text; group links and the binding hint are opt-out."""

    prefix_text = _setting("AMIA_HELP_PREFIX_TEXT")
    lines = [prefix_text if prefix_text is not None else DEFAULT_PREFIX_TEXT]
    docs_url = (_setting("AMIA_HELP_DOCS_URL") or "").strip()
    if docs_url:
        lines.append(f"帮助文档：{docs_url}")
    if include_group and (group_link := render_group_link()):
        lines.append(group_link)
        lines.append(render_active_messaging_link())
        lines.append(render_feedback_link())
    if include_binding_hint:
        qbind_value = _setting("AMIA_HELP_QBIND_TEXT")
        qbind_text = (
            qbind_value
            if qbind_value is not None
            else "未绑定用户请先发送 qbind 绑定"
        ).strip()
        if qbind_text:
            lines.append(qbind_text)
    group_id = (_setting("AMIA_HELP_GROUP_ID") or "").strip()
    if group_id:
        lines.append(f"交流群：{group_id}")
    return "\n".join(lines)


def allowed_families() -> frozenset[str]:
    """允许进入统一菜单的生态族标记（SPEC-3.11 单一声明点，逗号分隔）。"""

    raw = _setting("AMIA_HELP_FAMILIES") or "amia"
    return frozenset(
        item for entry in raw.split(",") if (item := entry.strip().casefold())
    )


DEFAULT_PLUGIN_HELP_FALLBACK = (
    "Amia-plugin-economy:经济帮助,"
    "Amia-plugin-maimaidx:mai帮助,"
    "Amia-plugin-qbind:qbind帮助"
)


def plugin_help_fallbacks() -> dict[str, str]:
    """一级插件菜单代报映射（2026-12-26 IA 变更，接替已废弃的 home 兜底名单）。

    逗号分隔「插件标识:帮助词」；插件标识口径=plugin_id（与 HelpInfo.plugin_id
    同源，即插件 id_ 缺省回退 name；与快照测试 REPOS 扫描键一致），casefold
    匹配；帮助词为直发词面（不含 bot 前缀）。未设置用默认映射；显式空串
    （含纯空白）=无代报（全部插件回退 /help N 详情链接）；缺标识或缺帮助词
    的条目跳过；重复插件标识取后者。
    """

    raw = _setting("AMIA_HELP_PLUGIN_HELP_FALLBACK")
    if raw is None:
        raw = DEFAULT_PLUGIN_HELP_FALLBACK
    mapping: dict[str, str] = {}
    for entry in raw.split(","):
        ident, sep, word = entry.partition(":")
        ident = ident.strip().casefold()
        word = word.strip()
        if sep and ident and word:
            mapping[ident] = word
    return mapping


def render_footer_text() -> str:
    """Return the footer rendered into every generated help image."""

    value = (_setting("AMIA_HELP_FOOTER_TEXT") or DEFAULT_FOOTER_TEXT).strip()
    return value or DEFAULT_FOOTER_TEXT


PERSONA_TEXT_MAX = 120


def render_persona_text() -> str:
    """菜单头部人设行（帮助菜单图与 md 蓝字菜单标题行使用；回执与错误文案保持平实）。

    语义（审查 Minor-3）：未设置 = 默认人设；空串/纯空白 = 显式关闭人设行
    （模板 `{% if persona_line %}` 随之下线）；超长截断至 120 字并 WARNING。
    """

    value = _setting("AMIA_HELP_PERSONA_TEXT")
    text = DEFAULT_PERSONA_TEXT if value is None else " ".join(value.split())
    if len(text) > PERSONA_TEXT_MAX:
        # 仅超长分支需要 logger，函数内导入保持 config 在无 nonebot 环境可用。
        from nonebot import logger

        logger.warning(
            "AMIA_HELP_PERSONA_TEXT 超出 {} 字上限，已截断", PERSONA_TEXT_MAX
        )
        text = text[:PERSONA_TEXT_MAX]
    return text


@dataclass(frozen=True, slots=True)
class MarkdownHelpConfig:
    """Runtime settings for the optional Gensokyo Markdown adapter."""

    mode: str = "auto"
    menu_style: str = "md"
    upload_url: str = "http://127.0.0.1:15630/uploadpicv2"
    access_token: str = ""
    upload_timeout_seconds: float = 15.0
    image_cache_ttl_seconds: float = 3600.0
    image_cache_max_entries: int = 64
    button_page_size: int = DEFAULT_BUTTON_PAGE_SIZE
    command_prefix: str = "/"


def _env_float(name: str, default: float, minimum: float) -> float:
    value = _setting(name)
    if value is None:
        return default
    try:
        return max(float(value.strip()), minimum)
    except ValueError:
        return default


def _env_int(
    name: str,
    default: int,
    minimum: int,
    maximum: int | None = None,
) -> int:
    value = _setting(name)
    if value is None:
        return default
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    parsed = max(parsed, minimum)
    return min(parsed, maximum) if maximum is not None else parsed


def markdown_help_config() -> MarkdownHelpConfig:
    mode = (_setting("AMIA_HELP_MARKDOWN_MODE") or "auto").strip().lower()
    if mode not in {"auto", "on", "off"}:
        mode = "auto"
    menu_style = (_setting("AMIA_HELP_MENU_STYLE") or "md").strip().lower()
    if menu_style not in {"md", "image"}:
        menu_style = "md"
    upload_url = (
        _setting("AMIA_HELP_GENSOKYO_UPLOAD_URL")
        or "http://127.0.0.1:15630/uploadpicv2"
    ).strip()
    prefix = (_setting("AMIA_HELP_BUTTON_COMMAND_PREFIX") or "/").strip()
    return MarkdownHelpConfig(
        mode=mode,
        menu_style=menu_style,
        upload_url=upload_url,
        access_token=(_setting("AMIA_HELP_GENSOKYO_ACCESS_TOKEN") or "").strip(),
        upload_timeout_seconds=_env_float(
            "AMIA_HELP_UPLOAD_TIMEOUT_SECONDS", 15.0, 1.0
        ),
        image_cache_ttl_seconds=_env_float(
            "AMIA_HELP_IMAGE_CACHE_TTL_SECONDS", 3600.0, 1.0
        ),
        image_cache_max_entries=_env_int(
            "AMIA_HELP_IMAGE_CACHE_MAX_ENTRIES", 64, 1, 64
        ),
        button_page_size=_env_int(
            "AMIA_HELP_BUTTON_PAGE_SIZE",
            DEFAULT_BUTTON_PAGE_SIZE,
            1,
            MAX_BUTTON_PAGE_SIZE,
        ),
        command_prefix=prefix or "/",
    )
