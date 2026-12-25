from __future__ import annotations

import asyncio
import base64
import inspect
import os
import re
import tempfile
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from nonebot import logger
from nonebot.adapters.onebot.v11 import Message, MessageSegment
from nonebot.plugin import get_loaded_plugins

from .compat import build_button_fallback_text, build_markdown_keyboard_payload
from .config import (
    MarkdownHelpConfig,
    allowed_families,
    home_fallback_funcs,
    markdown_help_config,
    prefix_enabled,
    render_active_messaging_link,
    render_feedback_link,
    render_feedback_quote,
    render_footer_text,
    render_group_link,
    render_persona_text,
    render_prefix_text,
)
from .md_menu import (
    MenuGroup,
    MenuLink,
    build_detail_md,
    build_function_md,
    build_index_md,
)

MAX_IMAGE_BYTES = 10 * 1024 * 1024
OFFICIAL_HELP_URL = "https://help.mizuki.top"
BUTTON_COLUMNS = 3
MALFORMED_PAGE_PARTS = 3
HTTP_SUCCESS_MIN = 200
HTTP_SUCCESS_MAX = 300
TEMPLATE_PATH = str(Path(__file__).parent / "templates")
EMPTY_ENTRIES_HINT = (
    "当前没有可展示的条目：插件尚未登记菜单条目；请等待插件更新后重新发送 /help"
)
_PAGE_ARGUMENT = re.compile(r"^(?:(?P<plugin>\d+)\s+)?--page\s+(?P<page>-?\d+)$")
_PAGE_ARGUMENT_PREFIX = re.compile(r"^(?:(?P<plugin>\d+)\s+)?--page(?:\s+\S+)?$")
_TARGET_ARGUMENT = re.compile(r"^(?P<plugin>\d+)(?:\s+(?P<function>\d+))?$")


@dataclass(frozen=True, slots=True)
class HelpInfo:
    """Small local plugin-info model used by the merged image menu."""

    name: str
    description: str = ""
    usage: str = ""
    pm_data: tuple[dict[str, Any], ...] = ()
    plugin_id: str = ""


@dataclass(frozen=True, slots=True)
class PageRequest:
    plugin_index: str | None
    page: int


@dataclass(frozen=True, slots=True)
class HelpRequest:
    plugin_index: int | None = None
    function_index: int | None = None
    page: int = 1


@dataclass(frozen=True, slots=True)
class PageWindow:
    page: int
    total_pages: int
    start: int
    end: int
    valid: bool


@dataclass(frozen=True, slots=True)
class UploadedImage:
    url: str
    width: int
    height: int


PAGE_REQUEST: ContextVar[PageRequest | None] = ContextVar(
    "amia_help_page_request", default=None
)
_UPLOAD_CACHE: OrderedDict[str, tuple[float, UploadedImage]] = OrderedDict()
_RENDER_LOCK = asyncio.Lock()
_UPLOAD_LOCK_STATE: list[asyncio.Lock | None] = [None]
_VERSION_CACHE: dict[str, tuple[float, bool]] = {}
_VERSION_CACHE_TTL = 300.0
_LOCAL_MARKDOWN_IMAGE_ROOT = Path(tempfile.gettempdir()) / "amia-help-markdown"


def parse_page_request(argument: str) -> PageRequest | None:
    """Parse the explicit pagination extension used by help buttons."""

    text = argument.strip()
    if not _PAGE_ARGUMENT_PREFIX.fullmatch(text):
        return None
    match = _PAGE_ARGUMENT.fullmatch(text)
    if not match:
        parts = text.split()
        plugin = (
            parts[0]
            if len(parts) == MALFORMED_PAGE_PARTS and parts[0].isdigit()
            else None
        )
        return PageRequest(plugin, 0)
    return PageRequest(match.group("plugin"), int(match.group("page")))


def parse_help_request(argument: str) -> HelpRequest | None:
    """Parse index, function and pagination targets from a button command."""

    text = argument.strip()
    if not text:
        return HelpRequest()
    page = parse_page_request(text)
    if page is not None:
        return HelpRequest(
            plugin_index=int(page.plugin_index) if page.plugin_index else None,
            page=page.page,
        )
    match = _TARGET_ARGUMENT.fullmatch(text)
    if not match:
        return None
    return HelpRequest(
        plugin_index=int(match.group("plugin")),
        function_index=(
            int(match.group("function")) if match.group("function") else None
        ),
    )


_REPLY_TEXT_MARKERS = ("[reply:", "［reply：")  # noqa: RUF001


def sanitize_help_argument(argument: str) -> str:
    """入口参数净化（2026-12-25 实机 bug：点击蓝字回「没有找到对应的帮助页面」）。

    Gensokyo 客户端替发命令时把引用以文本形态「[reply:msg_idx=…]」（含全角
    括号冒号变体，取证 L5）+ 被引全文拼进消息文本，extract_plain_text
    后混入参数尾部，parse_help_request 因此返回 None；截断自最早 marker 起
    的全部尾部。纯字符串入口；段形态走 sanitize_help_message。
    """

    text = (argument or "").strip()
    positions = [
        at for marker in _REPLY_TEXT_MARKERS if (at := text.find(marker)) != -1
    ]
    if positions:
        text = text[: min(positions)].strip()
    return text


def sanitize_help_message(message: Message) -> str:
    """段边界截断（取证真形 L3/L3b）：网关把引用转成 reply 段 + 被引正文
    独立 text 段，extract_plain_text 丢 reply 段却保留被引文本段，参数混入
    被引全文且全程无 marker。对 CommandArg 消息段迭代，遇首个非 text 段
    即止，只拼接其前的文本段；marker 截断复用 sanitize_help_argument
    单一入口，不设第二套副本。
    """

    parts: list[str] = []
    for segment in message:
        if segment.type != "text":
            break
        parts.append(str(segment.data.get("text", "")))
    return sanitize_help_argument("".join(parts))


@contextmanager
def page_request_context(request: PageRequest | None) -> Iterator[None]:
    token = PAGE_REQUEST.set(request)
    try:
        yield
    finally:
        PAGE_REQUEST.reset(token)


def _page_window(count: int, requested_page: int, page_size: int) -> PageWindow:
    page_size = max(1, page_size)
    total_pages = max(1, (count + page_size - 1) // page_size)
    valid = 1 <= requested_page <= total_pages
    page = requested_page if valid else max(1, min(requested_page, total_pages))
    start = (page - 1) * page_size
    return PageWindow(
        page=page,
        total_pages=total_pages,
        start=start,
        end=min(start + page_size, count),
        valid=valid,
    )


def _short_label(value: Any, limit: int = 10) -> str:
    text = str(value or "帮助").replace("\r", " ").replace("\n", " ").strip()
    for prefix in ("Amia ", "Mizuki "):
        if text.casefold().startswith(prefix.casefold()) and len(text) > len(prefix):
            text = text[len(prefix) :].strip()
            break
    if len(text) <= limit:
        return text
    words = text.split()
    if len(words) > 1:
        suffix = words[-1]
        if len(suffix) <= limit:
            return suffix
        initials = "".join(word[0] for word in words if word)
        if 1 < len(initials) <= limit:
            return initials
    return f"{text[: max(1, limit - 1)]}…"


def _command(config: MarkdownHelpConfig, *parts: object) -> str:
    suffix = " ".join(str(part) for part in parts if str(part))
    return f"{config.command_prefix}help" + (f" {suffix}" if suffix else "")


def _button(
    button_id: str,
    label: str,
    data: str,
    *,
    enter: bool = True,
    action_verb: str = "",
) -> dict[str, Any]:
    short_label = _short_label(label)
    label_text = f"{action_verb}{short_label}" if action_verb else short_label
    return {
        "id": button_id,
        "render_data": {
            # 内容按钮 label 动词开头；点击后 visited_label 显示进行态。
            "label": label_text,
            "visited_label": "处理中…" if action_verb else label_text,
            "style": 0,
        },
        "action": {
            "type": 2,
            "permission": {"type": 2},
            "data": data,
            "enter": enter,
            "reply": False,
            "unsupport_tips": f"请手动发送：{data}",
        },
    }


def _rows(buttons: Sequence[Mapping[str, Any]]) -> list[list[dict[str, Any]]]:
    return [
        [dict(button) for button in buttons[index : index + BUTTON_COLUMNS]]
        for index in range(0, len(buttons), BUTTON_COLUMNS)
    ]


def _navigation_buttons(
    window: PageWindow,
    command_for_page: Callable[[int], str],
    *,
    home_command: str | None = None,
) -> list[dict[str, Any]]:
    if window.total_pages <= 1 and home_command is None:
        return []
    buttons: list[dict[str, Any]] = []
    if window.page > 1:
        buttons.append(
            _button(
                f"nav-prev-{window.page}",
                "上一页",
                command_for_page(window.page - 1),
            )
        )
        buttons.append(
            _button(
                f"nav-first-{window.page}",
                "第一页",
                command_for_page(1),
            )
        )
    if home_command is not None:
        buttons.append(_button(f"nav-home-{window.page}", "回到首页", home_command))
    if window.page < window.total_pages:
        buttons.append(
            _button(
                f"nav-next-{window.page}",
                "下一页",
                command_for_page(window.page + 1),
            )
        )
    return buttons


def _name(value: Any, *attributes: str, default: str = "帮助") -> str:
    for attribute in attributes:
        candidate = getattr(value, attribute, None)
        if candidate:
            return str(candidate)
        if isinstance(value, Mapping) and value.get(attribute):
            return str(value[attribute])
    return default


def build_index_keyboard(
    infos: Sequence[Any],
    requested_page: int,
    config: MarkdownHelpConfig | None = None,
) -> tuple[list[list[dict[str, Any]]], PageWindow]:
    config = config or markdown_help_config()
    window = _page_window(len(infos), requested_page, config.button_page_size)
    buttons = [
        _button(
            f"plugin-{index + 1}",
            _name(info, "name", "plugin_name"),
            _command(config, index + 1),
            action_verb="查看",
        )
        for index, info in enumerate(infos[window.start : window.end], window.start)
    ]
    buttons.extend(
        _navigation_buttons(
            window,
            lambda page: _command(config, "--page", page),
        )
    )
    return _rows(buttons), window


def build_detail_keyboard(
    info: Any,
    info_index: int,
    requested_page: int,
    config: MarkdownHelpConfig | None = None,
) -> tuple[list[list[dict[str, Any]]], PageWindow]:
    config = config or markdown_help_config()
    functions = list(getattr(info, "pm_data", None) or [])
    if isinstance(info, Mapping):
        functions = list(info.get("pm_data") or [])
    window = _page_window(len(functions), requested_page, config.button_page_size)
    plugin_index = info_index + 1
    buttons = [
        _button(
            f"function-{plugin_index}-{index + 1}",
            _name(item, "func", "name"),
            _command(config, plugin_index, index + 1),
            action_verb="查看",
        )
        for index, item in enumerate(functions[window.start : window.end], window.start)
    ]
    buttons.extend(
        _navigation_buttons(
            window,
            lambda page: _command(config, plugin_index, "--page", page),
            home_command=_command(config),
        )
    )
    return _rows(buttons), window


def build_function_detail_keyboard(
    info_index: int,
    config: MarkdownHelpConfig | None = None,
) -> list[list[dict[str, Any]]]:
    config = config or markdown_help_config()
    return _rows(
        [
            _button(
                "nav-plugin",
                "返回插件",
                _command(config, info_index + 1),
            ),
            _button("nav-home", "回到首页", _command(config)),
        ]
    )


def _value(value: Any, *attributes: str, default: Any = "") -> Any:
    for attribute in attributes:
        if isinstance(value, Mapping) and value.get(attribute) is not None:
            return value.get(attribute)
        candidate = getattr(value, attribute, None)
        if candidate is not None:
            return candidate
    return default


def _text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    # md 摘要行防伪造（审查 Minor-2）：内部换行/连续空白全串折叠为单行，
    # 第三方 menu_data 不能借 "\n- " 造列表行或标题。
    return " ".join(str(value).split())


def _usage_summary(usage: Any, description: Any = "") -> str:
    raw = _text(usage) or _text(description)
    for raw_line in raw.splitlines():
        line = raw_line.strip().lstrip("-•· ")
        if line:
            return line[:140]
    return ""


_WORDS_SPLIT = re.compile(r"\s*/\s*")


def _entry_words(item: Any, condition: str) -> tuple[str, ...]:
    """schema v2 逐字键 `words`（数组）优先；旧条目按快照同口径切分斜杠词面。"""

    raw = _value(item, "words", default=None)
    if isinstance(raw, (str, bytes, bytearray)):
        raw = [raw]
    if isinstance(raw, Sequence):
        words = tuple(_text(word) for word in raw if _text(word))
        if words:
            return words
    return tuple(_text(part) for part in _WORDS_SPLIT.split(condition) if _text(part))


def _v3_command(value: Any) -> str:
    """schema v3 显式直发 command 形状校验（契约 §3）：非法返回空串（→ 回退详情）。

    非 str（含 bytes）/ 折叠后为空 / 含 ``<`` 或 ``>``（参数占位）→ 空串；
    多行经 _text 折叠为单行后仍合法则用（防御性，不额外拒）。
    """
    if not isinstance(value, str):
        return ""
    text = _text(value)
    if not text or "<" in text or ">" in text:
        return ""
    return text


def _v3_label(value: Any) -> str:
    """schema v3 显示名：非 str / 折叠后为空 → 空串（消费方回退 func 缺省）。"""
    if not isinstance(value, str):
        return ""
    return _text(value)


def _v3_order(value: Any) -> int | None:
    """schema v3 组内排序值：非 int（含 bool——Python 中 bool ⊂ int，须显式排除）
    → None（→ 声明序）。
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _v3_home(value: Any) -> bool | None:
    """schema v3 首页申报键：仅 bool 合法；其余（含缺省）→ None（=缺省——
    非法 home 按契约忽略视为缺省，不触发申报制）。
    """
    if isinstance(value, bool):
        return value
    return None


def _normalise_function(item: Any, fallback: str = "插件说明") -> dict[str, Any] | None:
    name = _text(_value(item, "func", "name", "title"), fallback)
    if not name:
        return None
    hidden = _value(item, "pmn_hidden", "hidden", default=False)
    if bool(hidden):
        return None
    condition = _text(
        _value(item, "trigger_condition", "condition", "command"),
    )
    brief = _text(
        _value(item, "brief_des", "desc", "description", "brief", "detail_des"),
    )
    detail = _text(_value(item, "detail_des", "description", "brief_des"))
    return {
        "func": name,
        "name": name,
        "trigger_method": _text(_value(item, "trigger_method", "method")),
        "trigger_condition": condition,
        "words": _entry_words(item, condition),
        "human": _text(_value(item, "human")),
        "emoji": _text(_value(item, "emoji")),
        "brief_des": brief,
        "detail_des": detail or brief,
        # schema v3 三键独立读取（契约 §2）：不经 trigger_condition/condition/command
        # 旧别名链（防旧别名碰撞）；旧链一字不变——旧形态条目（只有 command 无
        # trigger_condition）condition 仍等于 command，同词再进直发，无害。
        "command": _v3_command(_value(item, "command", default=None)),
        "label": _v3_label(_value(item, "label", default=None)),
        "order": _v3_order(_value(item, "order", default=None)),
        "home": _v3_home(_value(item, "home", default=None)),
    }


def _metadata_for_plugin(plugin: Any) -> Any | None:
    metadata = getattr(plugin, "metadata", None)
    if metadata is not None:
        return metadata
    return getattr(getattr(plugin, "module", None), "__plugin_meta__", None)


def _plugin_to_info(plugin: Any) -> HelpInfo | None:  # noqa: C901
    metadata = _metadata_for_plugin(plugin)
    plugin_id = _text(getattr(plugin, "id_", None) or getattr(plugin, "name", None))
    module_name = _text(getattr(plugin, "module_name", None))
    extra = getattr(metadata, "extra", None) if metadata is not None else None
    if not isinstance(extra, Mapping):
        extra = {}
    # family 闸：只聚合 extra.menu_meta.family 在允许集内的插件；未标记插件
    # （含说明行 fallback）一律不展示，第三方与脚本假插件由此自然出局。
    menu_meta = extra.get("menu_meta")
    if not isinstance(menu_meta, Mapping):
        return None
    if _text(menu_meta.get("family")).casefold() not in allowed_families():
        return None
    # SPEC-9.2 逐字键是 hide_from_menu；menu_ignore 保留读取以兼容第三方现行写法。
    if extra.get("hide_from_menu") or extra.get("menu_ignore"):
        return None
    if module_name in {
        "nonebot_plugin_htmlrender",
        "nonebot_plugin_localstore",
        "nonebot_plugin_alconna",
    }:
        return None
    pmn = extra.get("pmn")
    if (
        metadata is not None
        and _text(getattr(metadata, "type", "application")) == "library"
        and not (isinstance(pmn, Mapping) and pmn.get("hidden") is False)
    ):
        return None
    name = _text(
        getattr(metadata, "name", None) if metadata is not None else None,
        plugin_id or "帮助",
    )
    description = _text(
        getattr(metadata, "description", None) if metadata is not None else None
    )
    usage = _text(getattr(metadata, "usage", None) if metadata is not None else None)
    raw_functions = extra.get("menu_data")
    if isinstance(raw_functions, Mapping):
        raw_functions = [raw_functions]
    if not isinstance(raw_functions, Sequence) or isinstance(
        raw_functions, (str, bytes, bytearray)
    ):
        raw_functions = []
    declared: list[tuple[int, dict[str, Any]]] = [
        (index, normalised)
        for index, item in enumerate(raw_functions)
        if (normalised := _normalise_function(item)) is not None
    ]
    # schema v3 组内稳定排序：键=(order, 声明下标)；order 缺失/非法 →
    # 按声明序（缺省值=该条目 list 下标，契约 §2）。单点生效于全部
    # 路径（md/图片/键盘/文本摘要）；order 改变 pm_data 顺序 →
    # /help N M 编号随之变（展示与导航同源）。
    functions = [
        normalised
        for _, normalised in sorted(
            declared,
            key=lambda pair: (
                pair[1]["order"] if pair[1]["order"] is not None else pair[0],
                pair[0],
            ),
        )
    ]
    if not functions:
        summary = _usage_summary(usage, description)
        if summary:
            functions = [
                {
                    "func": "插件说明",
                    "name": "插件说明",
                    "trigger_method": "说明",
                    "trigger_condition": "",
                    "words": (),
                    "human": "",
                    "emoji": "",
                    "brief_des": summary,
                    "detail_des": usage or description or summary,
                    "command": "",
                    "label": "",
                    "order": None,
                    "home": None,
                }
            ]
    return HelpInfo(
        name=name,
        description=_usage_summary(description, usage),
        usage=usage,
        pm_data=tuple(functions),
        plugin_id=plugin_id,
    )


def collect_help_infos(plugins: Sequence[Any] | None = None) -> list[HelpInfo]:
    """Collect the current loaded plugin metadata for the local help image."""

    if plugins is None:
        plugins = tuple(get_loaded_plugins())
    infos = [
        info
        for plugin in sorted(
            plugins,
            key=lambda item: _text(
                getattr(item, "id_", None) or getattr(item, "name", None)
            ).casefold(),
        )
        if (info := _plugin_to_info(plugin)) is not None
    ]

    infos.sort(key=lambda info: (info.name.casefold(), info.plugin_id.casefold()))
    return infos


def _rendered_image_bytes(rendered: Any) -> bytes:
    """Accept htmlrender's ``RenderedImage`` and the byte result used by fakes."""

    return bytes(getattr(rendered, "data", rendered))


async def _reset_renderer(htmlrender: Any) -> None:
    """Close and clear shared htmlrender state without masking render failures."""

    if getattr(htmlrender, "get_default_application", None) is None:
        return
    try:
        await htmlrender.get_default_application().aclose()
    except Exception as reset_exc:  # noqa: BLE001 - cleanup must not mask rendering
        logger.warning(
            "Amia help htmlrender close failed during reset ({})",
            type(reset_exc).__name__,
        )
    try:
        htmlrender.set_default_application(None)
    except Exception as reset_exc:  # noqa: BLE001 - cleanup must not mask rendering
        logger.warning(
            "Amia help htmlrender clear failed during reset ({})",
            type(reset_exc).__name__,
        )


_RETRY_RENDER_DEFAULTS = {"device_pixel_ratio": 1.0, "timeout_seconds": 60.0}
# 与 _UPLOAD_LOCK_STATE 同型的模块级状态槽：探测一次、结果缓存。
_RETRY_RENDER_KWARGS_STATE: list[dict[str, float] | None] = [None]


def _retry_render_kwargs(htmlrender: Any) -> dict[str, float]:
    """探测 render_template 是否接受 0.8 专属截图参数，缓存到模块级状态槽。"""

    if _RETRY_RENDER_KWARGS_STATE[0] is None:
        try:
            parameters = inspect.signature(htmlrender.render_template).parameters
        except (TypeError, ValueError):
            parameters = {}
        _RETRY_RENDER_KWARGS_STATE[0] = {
            name: value
            for name, value in _RETRY_RENDER_DEFAULTS.items()
            if name in parameters
        }
    return _RETRY_RENDER_KWARGS_STATE[0]


async def _render_template(**templates: Any) -> bytes:
    """Render the local image template through whichever htmlrender entry exists.

    入口选择按能力探测而非版本字面量（SPEC-10.5）：优先 ``render_template``
    （新版 API，重试用探测到的可选参数）；仅装旧版时走 ``template_to_pic``；
    两者都没有则抛出，由调用方降级为文本回退。
    """

    from nonebot import require

    htmlrender = require("nonebot_plugin_htmlrender")
    render_template = getattr(htmlrender, "render_template", None)
    if render_template is not None:
        async with _RENDER_LOCK:
            try:
                rendered = await render_template(
                    TEMPLATE_PATH,
                    template_name="help.html",
                    variables=templates,
                )
                return _rendered_image_bytes(rendered)
            except Exception as exc:  # noqa: BLE001 - renderer is an optional boundary
                # Recreate the shared renderer before retrying a stale browser session
                # or an oversized full-page screenshot at a lower-cost raster setting.
                logger.warning(
                    "Amia help screenshot failed ({}); restarting renderer",
                    type(exc).__name__,
                )
                await _reset_renderer(htmlrender)
                try:
                    rendered = await render_template(
                        TEMPLATE_PATH,
                        template_name="help.html",
                        variables=templates,
                        **_retry_render_kwargs(htmlrender),
                    )
                except Exception:
                    await _reset_renderer(htmlrender)
                    raise
                return _rendered_image_bytes(rendered)
    template_to_pic = getattr(htmlrender, "template_to_pic", None)
    if template_to_pic is not None:
        return await _render_via_template_to_pic(htmlrender, template_to_pic, templates)
    raise RuntimeError("htmlrender exposes no template rendering entry")  # noqa: TRY003


async def _render_via_template_to_pic(
    htmlrender: Any,
    template_to_pic: Any,
    templates: Mapping[str, Any],
) -> bytes:
    """0.6.x 出图入口：失败时重启浏览器重试一次，仍失败由调用方回退文本。"""

    payload = dict(templates)
    async with _RENDER_LOCK:
        try:
            rendered = await template_to_pic(TEMPLATE_PATH, "help.html", payload)
            return _rendered_image_bytes(rendered)
        except Exception as exc:  # noqa: BLE001 - renderer is an optional boundary
            logger.warning(
                "Amia help legacy screenshot failed ({}); restarting browser",
                type(exc).__name__,
            )
            shutdown = getattr(htmlrender, "shutdown_browser", None)
            if shutdown is not None:
                try:
                    await shutdown()
                except Exception as reset_exc:  # noqa: BLE001 - cleanup must not mask
                    logger.warning(
                        "Amia help htmlrender browser close failed ({})",
                        type(reset_exc).__name__,
                    )
            rendered = await template_to_pic(TEMPLATE_PATH, "help.html", payload)
            return _rendered_image_bytes(rendered)


def _words_line(words: Sequence[str]) -> str:
    """人话触发提示行：删罗列枚举，多命令只报主命令；单命令/无命令省略该行。"""

    if len(words) > 1:
        return f"发 {words[0]} 就行，大小写随意，我都认。"
    return ""


def _template_function(item: Any) -> dict[str, Any]:
    words = _entry_words(item, _text(_value(item, "trigger_condition", "condition")))
    name = _text(_value(item, "func", "name"), "插件说明")
    return {
        "name": name,
        "emoji": _text(_value(item, "emoji")),
        "human": _text(_value(item, "human")),
        "desc": _text(_value(item, "desc", "brief_des", "description", "detail_des")),
        "words_line": _words_line(words),
        "trigger_condition": _text(_value(item, "trigger_condition", "condition")),
        "description": _text(_value(item, "detail_des", "brief_des", "description")),
        # schema v3：显式直发 command（形状校验不过为空串 → md 首页回退详情
        # 链接）与显示名 label（缺省 func；func 仍是身份键，/help N M 定位不变）。
        "command": _v3_command(_value(item, "command", default=None)),
        "label": _v3_label(_value(item, "label", default=None)) or name,
    }


def _md_link_label(item: Any) -> str:
    """md 功能链接 label：带 emoji 时前缀 emoji，无则纯名；显示名取 schema v3
    label（缺省 func）。"""

    entry = _template_function(item)
    emoji = entry["emoji"]
    return f"{emoji} {entry['label']}".strip() if emoji else entry["label"]


def _md_direct_command(
    config: MarkdownHelpConfig, index: int, func_index: int, item: Any
) -> str:
    """首页功能蓝字直发（schema v3 严格制）：有合法 command 直发 command 字面量
    （不含 bot 前缀，按词面原样，quote 编码由 md_menu.inline_cmd_link 负责）；
    否则回退 /help N M 详情链接——不做词面推导、不起第二套命令推导。
    index/func_index 为调用方传入的 1-based 序号（与旧签名一致）。
    """

    command = _v3_command(_value(item, "command", default=None))
    if command:
        return command
    return _command(config, index, func_index)


def _home_selected_indexes(info: Any) -> list[int]:
    """首页入选（schema v3 home 申报制）：返回组内上首页条目的 list 下标。

    组内任一条目带显式 home 键（合法 bool）→ 申报制：仅 home=true 上首页
    （false/缺省不上）；整组零 home 键 → 按 func 名匹配兜底名单
    （AMIA_HELP_HOME_FALLBACK，casefold）；兜底配置为空 → 全组展示（兼容）。
    home 在读取点经 _v3_home 复验形状（与 _md_direct_command 同口径）：
    非法（非 bool）忽略视为缺省，不触发申报制；原始字典与归一化字典皆可。
    返回原始下标（非入选序下标）：/help N M 回退链接编号须与详情页 pm_data
    位置一致。
    """

    items = list(_value(info, "pm_data", default=()) or ())
    homes = [_v3_home(_value(item, "home", default=None)) for item in items]
    if any(home is not None for home in homes):
        return [index for index, home in enumerate(homes) if home is True]
    fallback = home_fallback_funcs()
    if not fallback:
        return list(range(len(items)))
    return [
        index
        for index, item in enumerate(items)
        if _text(_value(item, "func", "name", "title")).casefold() in fallback
    ]


def _info_emoji(info: Any) -> str:
    """分组行 emoji：取该插件首个带 emoji 的 menu_data 条目（无则不显示）。"""

    for item in _value(info, "pm_data", default=()) or ():
        emoji = _text(_value(item, "emoji"))
        if emoji:
            return emoji
    return ""


def _md_plugin_gate_link(
    config: MarkdownHelpConfig, index: int, info: Any
) -> MenuLink:
    """二级插件门蓝字链接：label=插件名+既有 emoji 口径（首个带表情条目，
    _info_emoji），command=/help N（与键盘按钮 action.data 同源）。每插件组
    一条，与 home 入选无关——保证零 home 组仍可达。
    """

    name = _text(_value(info, "name", "plugin_name"), "帮助")
    emoji = _info_emoji(info)
    return MenuLink(
        label=f"{emoji} {name}".strip() if emoji else name,
        command=_command(config, index + 1),
    )


def _meta_line(window: PageWindow, total: int) -> str:
    """页脚页码/按钮信息行，口径与 _page_text 一致。"""

    if not total:
        return ""
    return (
        f"第 {window.page} / {window.total_pages} 页 · "
        f"本页 {window.start + 1}-{window.end} / 共 {total} 项"
    )


async def render_index_image(
    infos: Sequence[HelpInfo],
    window: PageWindow,
    config: MarkdownHelpConfig | None = None,
) -> bytes:
    config = config or markdown_help_config()
    entries = [
        {
            "index": index + 1,
            "name": _text(_value(info, "name", "plugin_name"), "帮助"),
            "description": _usage_summary(
                _value(info, "description"),
                _value(info, "usage"),
            ),
            "emoji": _info_emoji(info),
        }
        for index, info in enumerate(infos[window.start : window.end], window.start)
    ]
    return await _render_template(
        mode="index",
        title="帮助菜单",
        persona_line=render_persona_text(),
        meta_line=_meta_line(window, len(infos)),
        command_hint=f"{config.command_prefix}help 插件序号",
        entries=entries,
        functions=[],
        footer_text=render_footer_text(),
    )


async def render_detail_image(
    info: HelpInfo,
    requested_page: int,
    config: MarkdownHelpConfig | None = None,
) -> tuple[bytes, PageWindow]:
    config = config or markdown_help_config()
    functions = list(info.pm_data)
    window = _page_window(len(functions), requested_page, config.button_page_size)
    entries = [
        _template_function(item) for item in functions[window.start : window.end]
    ]
    return (
        await _render_template(
            mode="detail",
            title=f"插件详情：{info.name}",
            persona_line=render_persona_text(),
            meta_line=_meta_line(window, len(functions)),
            command_hint="",
            entries=[],
            functions=entries,
            footer_text=render_footer_text(),
        ),
        window,
    )


async def render_function_detail_image(
    function: Any,
    config: MarkdownHelpConfig | None = None,
) -> bytes:
    del config
    return await _render_template(
        mode="function",
        title=f"功能详情：{_name(function, 'func', 'name')}",
        persona_line=render_persona_text(),
        meta_line="",
        command_hint="",
        entries=[],
        functions=[_template_function(function)],
        footer_text=render_footer_text(),
    )


def _image_dimensions(raw: bytes) -> tuple[int, int] | None:
    try:
        from PIL import Image as PillowImage

        with PillowImage.open(BytesIO(raw)) as image:
            return int(image.width), int(image.height)
    except Exception:  # noqa: BLE001 - malformed renderer output is a fallback
        return None


def _valid_public_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return value.strip()


def _get_upload_lock() -> asyncio.Lock:
    if _UPLOAD_LOCK_STATE[0] is None:
        _UPLOAD_LOCK_STATE[0] = asyncio.Lock()
    return _UPLOAD_LOCK_STATE[0]


class _InvalidUploadPayloadError(ValueError):
    """Raised when uploadpicv2 returns a payload without a usable image URL."""


def _parse_uploaded_image(payload: Any) -> UploadedImage:
    if not isinstance(payload, Mapping):
        raise _InvalidUploadPayloadError(  # noqa: TRY003
            "upload response is not an object"
        )
    url = _valid_public_url(payload.get("url"))
    width = payload.get("width")
    height = payload.get("height")
    if (
        url is None
        or not isinstance(width, int)
        or isinstance(width, bool)
        or width <= 0
    ):
        raise _InvalidUploadPayloadError("invalid upload URL or width")  # noqa: TRY003
    if not isinstance(height, int) or isinstance(height, bool) or height <= 0:
        raise _InvalidUploadPayloadError("invalid upload height")  # noqa: TRY003
    return UploadedImage(url=url, width=width, height=height)


async def upload_image(
    raw: bytes,
    config: MarkdownHelpConfig | None = None,
) -> UploadedImage | None:
    config = config or markdown_help_config()
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        logger.warning("Amia help Markdown image rejected: empty or larger than 10 MiB")
        return None
    dimensions = _image_dimensions(raw)
    if dimensions is None:
        logger.warning("Amia help Markdown image rejected: dimensions unavailable")
        return None
    cache_key = f"{config.upload_url}|{sha256(raw).hexdigest()}"
    now = time.monotonic()
    async with _get_upload_lock():
        cached = _UPLOAD_CACHE.get(cache_key)
        if cached and now - cached[0] < config.image_cache_ttl_seconds:
            _UPLOAD_CACHE.move_to_end(cache_key)
            return cached[1]
        _UPLOAD_CACHE.pop(cache_key, None)
        headers = {"User-Agent": "Amia-plugin-help/merged-menu"}
        if config.access_token:
            headers["Authorization"] = f"Bearer {config.access_token}"
        try:
            async with httpx.AsyncClient(
                timeout=config.upload_timeout_seconds,
                follow_redirects=True,
            ) as client:
                response = await client.post(
                    config.upload_url,
                    data={"base64Image": base64.b64encode(raw).decode("ascii")},
                    headers=headers,
                )
            if (
                response.status_code < HTTP_SUCCESS_MIN
                or response.status_code >= HTTP_SUCCESS_MAX
            ):
                logger.warning(
                    "Amia help Markdown image upload failed: HTTP {}",
                    response.status_code,
                )
                return None
            uploaded = _parse_uploaded_image(response.json())
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            logger.warning(
                "Amia help Markdown image upload failed: {}",
                type(exc).__name__,
            )
            return None
        _UPLOAD_CACHE[cache_key] = (time.monotonic(), uploaded)
        _UPLOAD_CACHE.move_to_end(cache_key)
        while len(_UPLOAD_CACHE) > config.image_cache_max_entries:
            _UPLOAD_CACHE.popitem(last=False)
        return uploaded


def _persist_local_markdown_image(
    raw: bytes,
    config: MarkdownHelpConfig | None = None,
) -> tuple[str, int, int] | None:
    """Keep a local image available for Gensokyo's Markdown auto-upload.

    The Gensokyo Markdown extension accepts ``file:///`` image references and
    uploads them while handling the message.  This is the reliable fallback
    when the optional ``uploadpicv2`` helper is unavailable: the image,
    Markdown body, and keyboard can still travel in one message segment.
    """

    dimensions = _image_dimensions(raw)
    if not raw or dimensions is None:
        return None
    config = config or markdown_help_config()
    digest = sha256(raw).hexdigest()
    path = _LOCAL_MARKDOWN_IMAGE_ROOT / f"{digest}.png"
    temporary: Path | None = None
    try:
        _LOCAL_MARKDOWN_IMAGE_ROOT.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.stat().st_size != len(raw):
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=_LOCAL_MARKDOWN_IMAGE_ROOT,
                prefix=f".{digest}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary = Path(handle.name)
                handle.write(raw)
            os.replace(temporary, path)
            temporary = None

        # Keep the local fallback bounded without deleting a file that is
        # still within the configured image cache lifetime.
        cutoff = time.time() - max(60.0, float(config.image_cache_ttl_seconds))
        for candidate in _LOCAL_MARKDOWN_IMAGE_ROOT.glob("*.png"):
            try:
                if candidate != path and candidate.stat().st_mtime < cutoff:
                    candidate.unlink()
            except OSError:
                continue
        return path.as_uri(), dimensions[0], dimensions[1]
    except OSError as exc:
        logger.warning(
            "Amia help local Markdown image fallback failed: {}",
            type(exc).__name__,
        )
        return None
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _is_onebot(bot: Any) -> bool:
    return type(getattr(bot, "adapter", None)).__module__.startswith(
        "nonebot.adapters.onebot"
    )


def _version_identifies_gensokyo(version: Any) -> bool:
    """Accept both raw OneBot data and a full response envelope.

    NoneBot's built-in OneBot adapter normally returns the response ``data``
    object from ``call_api``.  A bridge or test adapter may instead expose the
    complete ``{"data": {...}}`` envelope.  The old detector only inspected
    the first shape, so a valid Gensokyo connection could incorrectly fall
    back to the image-plus-command-hints message.
    """

    candidates: list[Any] = [version]
    if isinstance(version, Mapping):
        nested = version.get("data")
        if isinstance(nested, Mapping):
            candidates.append(nested)

    version_text: list[str] = []
    keys = (
        "app_name",
        "app",
        "app_full_name",
        "impl",
        "version",
        "app_version",
        "protocol",
        "protocol_version",
    )
    for candidate in candidates:
        if isinstance(candidate, Mapping):
            version_text.extend(str(candidate.get(key, "")) for key in keys)
        elif candidate is not None:
            version_text.append(str(candidate))
    return "gensokyo" in " ".join(version_text).lower()


async def is_gensokyo_bot(bot: Any) -> bool:
    config = markdown_help_config()
    if config.mode == "off":
        return False
    if config.mode == "on":
        # Explicit configuration is authoritative.  Some Gensokyo bridges
        # expose a compatible Bot through a wrapper adapter whose Python
        # module does not start with nonebot.adapters.onebot; that must not
        # silently disable the requested Markdown/Keyboard path.
        return True
    if not _is_onebot(bot):
        return False
    bot_id = str(getattr(bot, "self_id", "unknown"))
    now = time.monotonic()
    cached = _VERSION_CACHE.get(bot_id)
    if cached and cached[1] and now - cached[0] < _VERSION_CACHE_TTL:
        return True
    supported = False
    try:
        version = await asyncio.wait_for(
            bot.call_api("get_version_info"), timeout=2.0
        )
        supported = _version_identifies_gensokyo(version)
    except Exception:  # noqa: BLE001 - unsupported adapters use image fallback
        supported = False
    if supported:
        _VERSION_CACHE[bot_id] = (now, True)
    else:
        # A startup/API hiccup must not pin the help menu to fallback mode for
        # the entire cache TTL.  The next /help can probe again.
        _VERSION_CACHE.pop(bot_id, None)
    return supported


def should_show_binding_hint(bot: Any, event: Any) -> bool:
    """T6/OW-4：已绑定用户不再看到绑定提示；qbind 缺席或查询异常时保守显示。"""

    try:
        from nonebot import require

        qbind = require("Amia-plugin-qbind")
        user_id = getattr(event, "user_id", None)
        self_id = getattr(bot, "self_id", None)
        if user_id is None or self_id is None:
            return True
        return not bool(qbind.is_bound(str(user_id), str(self_id)))
    except Exception:  # noqa: BLE001 - qbind is an optional display-side dependency
        return True


def _page_text(title: str, window: PageWindow, total: int) -> str:
    if total:
        start = window.start + 1
        end = window.end
        range_text = f"按钮 {start}-{end} / 共 {total} 项"
    else:
        # 空态口径：说明原因 + 给出下一步（md 蓝字菜单共用 EMPTY_ENTRIES_HINT）。
        range_text = EMPTY_ENTRIES_HINT
    group_link = render_group_link()
    group_line = f"{group_link}\n" if group_link else ""
    return (
        f"# {title}\n"
        f"官方网站：[help.mizuki.top]({OFFICIAL_HELP_URL})\n"
        f"{group_line}"
        f"{render_active_messaging_link()}\n"
        f"{render_feedback_link()}\n"
        f"第 {window.page} / {window.total_pages} 页 · {range_text}\n"
        "点击下方按钮进入插件、功能或切换页面。"
    )


def _image_message(
    raw: bytes,
    *,
    include_prefix: bool = False,
    include_binding_hint: bool = True,
    button_fallback: str = "",
) -> Message:
    segments: list[MessageSegment] = []
    if include_prefix and prefix_enabled():
        segments.append(
            MessageSegment.text(
                f"{render_prefix_text(include_binding_hint=include_binding_hint)}\n"
            )
        )
    segments.append(MessageSegment.image(raw))
    if button_fallback:
        segments.append(MessageSegment.text(f"\n\n{button_fallback}"))
    return Message(segments)


def _digest_line(emoji: str, name: str, main: str = "") -> str:
    head = f"{emoji} {name}".strip() if emoji else name
    return f"- {head}｜{main}" if main else f"- {head}"  # noqa: RUF001


def _group_digest_lines(items: Sequence[Any]) -> list[str]:
    """索引页 md 组行：emoji+插件名（emoji 取该组首个带表情的条目）。"""

    return [
        _digest_line(_info_emoji(item), _text(_value(item, "name"), "帮助"))
        for item in items
    ]


def _entry_digest_lines(items: Sequence[Any]) -> list[str]:
    """详情页 md 条目行：emoji+功能名，正文 human 为主（缺失回退 desc）。"""

    lines: list[str] = []
    for item in items:
        entry = _template_function(item)
        lines.append(
            _digest_line(
                entry["emoji"],
                entry["name"],
                entry["human"] or entry["desc"],
            )
        )
    return lines


def _build_markdown_card_message(  # noqa: PLR0913
    image: UploadedImage,
    *,
    title: str,
    window: PageWindow,
    total: int,
    rows: list[list[dict[str, Any]]],
    digest: Sequence[str] = (),
    include_binding_hint: bool = True,
) -> Message:
    """Build one Markdown segment containing the image, copy, and keyboard."""

    prefix_text = render_prefix_text(
        include_group=False,
        include_binding_hint=include_binding_hint,
    )
    prefix = f"{prefix_text}\n\n" if prefix_enabled() and prefix_text else ""
    page_lines = _page_text(title, window, total).splitlines()
    heading, metadata = page_lines[0], page_lines[1:]
    digest_block = "\n".join(digest)
    if digest_block:
        digest_block = f"\n{digest_block}"
    markdown = (
        f"{prefix}{heading}\n"
        f"![帮助菜单 #{image.width}px #{image.height}px]({image.url})\n"
        f"{chr(10).join(metadata)}"
        f"{digest_block}"
    )
    payload = build_markdown_keyboard_payload(markdown, rows)
    return Message([MessageSegment("markdown", {"data": payload})])


async def _render_card(  # noqa: PLR0913
    bot: Any,
    raw: bytes,
    *,
    title: str,
    window: PageWindow,
    total: int,
    rows: list[list[dict[str, Any]]],
    digest: Sequence[str] = (),
    include_prefix: bool = False,
    include_binding_hint: bool = True,
) -> Message:
    config = markdown_help_config()
    button_fallback = build_button_fallback_text(rows)
    if not await is_gensokyo_bot(bot):
        return _image_message(
            raw,
            include_prefix=include_prefix,
            include_binding_hint=include_binding_hint,
            button_fallback=button_fallback,
        )
    uploaded = await upload_image(raw, config)
    if uploaded is None:
        local_image = _persist_local_markdown_image(raw, config)
        if local_image is not None:
            uploaded = UploadedImage(
                url=local_image[0],
                width=local_image[1],
                height=local_image[2],
            )
        else:
            return _image_message(
                raw,
                include_prefix=include_prefix,
                include_binding_hint=include_binding_hint,
                button_fallback=button_fallback,
            )
    logger.info(
        "Amia help Markdown card: title={} page={}/{} total={} buttons={}",
        title,
        window.page,
        window.total_pages,
        total,
        sum(len(row) for row in rows),
    )
    return _build_markdown_card_message(
        uploaded,
        title=title,
        window=window,
        total=total,
        rows=rows,
        digest=digest,
        include_binding_hint=include_binding_hint,
    )


def _md_message(markdown: str) -> Message:
    """md 蓝字菜单消息：复用 build_markdown_keyboard_payload 的无按钮形态。"""

    payload = build_markdown_keyboard_payload(markdown)
    return Message([MessageSegment("markdown", {"data": payload})])


def _md_paging_links(
    config: MarkdownHelpConfig,
    window: PageWindow,
    *command_parts: object,
) -> list[MenuLink]:
    """翻页蓝字链接：命令推导与 _navigation_buttons 同源（_command，含前缀配置）。"""

    links: list[MenuLink] = []
    if window.page > 1:
        links.append(
            MenuLink(
                "上一页", _command(config, *command_parts, "--page", window.page - 1)
            )
        )
    if window.page < window.total_pages:
        links.append(
            MenuLink(
                "下一页", _command(config, *command_parts, "--page", window.page + 1)
            )
        )
    return links


def _md_index_message(
    infos: Sequence[HelpInfo],
    request: HelpRequest,
    config: MarkdownHelpConfig,
) -> Message:
    """首页 md 路由：插件级窗口复用 _page_window；首页入选（home 申报制/兜底
    名单）+跨组连续满行+底部二级插件门。

    功能区只收 home 入选条目（_home_selected_indexes），跨组连续每行 4 个、
    组间无空行；功能蓝字直发（schema v3）不变：有合法 command 的条目直发
    command 字面量，无 command（或形状非法）回退 /help N M 详情链接（严格制，
    编号取原始 pm_data 位置，与详情页一致）。首页底部二级插件门：每插件组
    一条 /help N 蓝字（每行 4 个），保证零 home 组（如 Manage-T）仍可达。
    二级/三级页、键盘、图片路径全量不变（契约 §4.7）。
    """

    window = _page_window(len(infos), request.page, config.button_page_size)
    if not window.valid:
        return _invalid_page_message(request, window)
    groups: list[MenuGroup] = []
    plugin_links: list[MenuLink] = []
    for index, info in enumerate(infos[window.start : window.end], window.start):
        items = list(info.pm_data)
        groups.append(
            MenuGroup(
                links=[
                    MenuLink(
                        label=_md_link_label(items[selected]),
                        command=_md_direct_command(
                            config, index + 1, selected + 1, items[selected]
                        ),
                    )
                    for selected in _home_selected_indexes(info)
                ],
            )
        )
        plugin_links.append(_md_plugin_gate_link(config, index, info))
    return _md_message(
        build_index_md(
            title=render_persona_text(),
            command_prefix=config.command_prefix,
            groups=groups,
            page=window.page,
            total_pages=window.total_pages,
            total=len(infos),
            feedback_quote=render_feedback_quote(),
            empty_hint=EMPTY_ENTRIES_HINT,
            nav_links=_md_paging_links(config, window),
            plugin_links=plugin_links,
        )
    )


def _md_detail_message(
    info: HelpInfo,
    info_index: int,
    request: HelpRequest,
    config: MarkdownHelpConfig,
) -> Message:
    """插件详情页 md 路由：功能级窗口与导航链接同现有键盘口径。"""

    functions = list(info.pm_data)
    window = _page_window(len(functions), request.page, config.button_page_size)
    if not window.valid:
        return _invalid_page_message(request, window)
    links = [
        MenuLink(
            label=_md_link_label(item),
            command=_command(config, info_index + 1, index + 1),
        )
        for index, item in enumerate(
            functions[window.start : window.end], window.start
        )
    ]
    nav_links = _md_paging_links(config, window, info_index + 1)
    nav_links.append(MenuLink("回到首页", _command(config)))
    return _md_message(
        build_detail_md(
            title=f"插件详情：{_text(_value(info, 'name'), '帮助')}",
            links=links,
            page=window.page,
            total_pages=window.total_pages,
            total=len(functions),
            nav_links=nav_links,
        )
    )


def _md_function_message(
    info: HelpInfo,
    info_index: int,
    function_index: int,
    config: MarkdownHelpConfig,
) -> Message:
    """功能详情页 md 路由：内容复用 _template_function 归一；返回导航同源。"""

    functions = list(info.pm_data)
    if function_index < 0 or function_index >= len(functions):
        return Message("没有找到对应的功能帮助页面。")
    entry = _template_function(functions[function_index])
    emoji = entry["emoji"]
    return _md_message(
        build_function_md(
            title=f"{emoji} {entry['name']}" if emoji else entry["name"],
            summary=entry["human"] or entry["desc"],
            words_line=entry["words_line"],
            nav_links=[
                MenuLink("返回插件", _command(config, info_index + 1)),
                MenuLink("回到首页", _command(config)),
            ],
        )
    )


def _render_md_menu(
    infos: Sequence[HelpInfo],
    request: HelpRequest,
    config: MarkdownHelpConfig,
) -> Message:
    """md 蓝字菜单路由入口：三级页面分发；构造全在 md_menu，此处仅窗口与命令推导。"""

    logger.info(
        "Amia help md menu: plugin={} function={} page={}",
        request.plugin_index,
        request.function_index,
        request.page,
    )
    if request.plugin_index is None:
        return _md_index_message(infos, request, config)
    info_index = request.plugin_index - 1
    if info_index < 0 or info_index >= len(infos):
        return Message("没有找到对应的插件帮助页面。")
    if request.function_index is None:
        return _md_detail_message(infos[info_index], info_index, request, config)
    return _md_function_message(
        infos[info_index], info_index, request.function_index - 1, config
    )


def _invalid_page_message(request: HelpRequest, window: PageWindow) -> Message:
    parts: list[object]
    if request.plugin_index is None:
        parts = ["--page", 1]
    else:
        parts = [request.plugin_index]
        if request.function_index is not None:
            parts.append(request.function_index)
        parts.extend(["--page", 1])
    return Message(
        f"页码超出范围，请输入 1 到 {window.total_pages}："
        f"{_command(markdown_help_config(), *parts)}"
    )


async def render_page_request(  # noqa: PLR0911
    bot: Any,
    event: Any,
    request: PageRequest | HelpRequest,
) -> Message | None:
    """Render the requested index/detail page and its matching button rows."""

    include_binding_hint = should_show_binding_hint(bot, event)
    if isinstance(request, PageRequest):
        request = HelpRequest(
            plugin_index=int(request.plugin_index) if request.plugin_index else None,
            page=request.page,
        )
    infos = collect_help_infos()
    config = markdown_help_config()

    # md 蓝字菜单路由：仅 Gensokyo markdown 探测通过时生效；
    # 探测不过或非 Gensokyo 通道落入下方既有图片路径（行为一行不改）。
    if config.menu_style == "md" and await is_gensokyo_bot(bot):
        return _render_md_menu(infos, request, config)

    if request.plugin_index is None:
        rows, window = build_index_keyboard(infos, request.page, config)
        if not window.valid:
            return _invalid_page_message(request, window)
        raw = await render_index_image(infos, window, config)
        return await _render_card(
            bot,
            raw,
            title="帮助菜单",
            window=window,
            total=len(infos),
            rows=rows,
            digest=_group_digest_lines(infos[window.start : window.end]),
            include_prefix=True,
            include_binding_hint=include_binding_hint,
        )

    info_index = request.plugin_index - 1
    if info_index < 0 or info_index >= len(infos):
        return Message("没有找到对应的插件帮助页面。")
    info = infos[info_index]
    functions = list(info.pm_data)
    if request.function_index is None:
        rows, window = build_detail_keyboard(info, info_index, request.page, config)
        if not window.valid:
            return _invalid_page_message(request, window)
        raw, rendered_window = await render_detail_image(info, request.page, config)
        digest = _entry_digest_lines(
            functions[rendered_window.start : rendered_window.end]
        )
        return await _render_card(
            bot,
            raw,
            title=f"插件详情：{info.name}",
            window=rendered_window,
            total=len(functions),
            rows=rows,
            digest=digest,
            include_binding_hint=include_binding_hint,
        )

    function_index = request.function_index - 1
    if function_index < 0 or function_index >= len(functions):
        return Message("没有找到对应的功能帮助页面。")
    rows = build_function_detail_keyboard(info_index, config)
    raw = await render_function_detail_image(functions[function_index], config)
    window = PageWindow(page=1, total_pages=1, start=0, end=1, valid=True)
    return await _render_card(
        bot,
        raw,
        title=f"功能详情：{_name(functions[function_index], 'func', 'name')}",
        window=window,
        total=1,
        rows=rows,
        include_binding_hint=include_binding_hint,
    )
