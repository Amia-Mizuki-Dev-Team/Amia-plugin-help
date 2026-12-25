"""md 蓝字菜单纯函数构造器。

输入为现有菜单扫描/过滤/分页后的数据，输出 markdown 字符串；不做渲染、
网络或消息封装，便于单测。蓝字行内链接契约（逐字；command 为命令文本经
urllib.parse.quote 编码）：

    [显示文字](mqqapi://aio/inlinecmd?command=<command>&enter=&reply=)

命令文本由 gensokyo._command 推导（含 AMIA_HELP_BUTTON_COMMAND_PREFIX 前缀），
本模块只接收并编码；text 降级还原见 compat._restore_inline_cmd。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import quote

if TYPE_CHECKING:
    from collections.abc import Sequence

BLUE_LINKS_HINT = "✨ 蓝字点一下，功能就出发咯~"
MD_LINKS_PER_LINE = 4
LINK_SEPARATOR = " | "
_LABEL_BREAKERS = re.compile(r"[\[\]()]")


@dataclass(frozen=True, slots=True)
class MenuLink:
    """一条蓝字链接：显示名 + 可执行命令（与键盘按钮 action.data 同源）。"""

    label: str
    command: str


@dataclass(frozen=True, slots=True)
class MenuGroup:
    """索引页插件分组：一组 home 入选的功能蓝字链接（首页跨组连续满行渲染，
    无组头行）。"""

    links: Sequence[MenuLink] = ()


def inline_cmd_link(label: str, command: str) -> str:
    """构造一条蓝字行内链接；label 内方括号/圆括号换空格，防菜单数据破坏链接语法。"""

    safe_label = " ".join(_LABEL_BREAKERS.sub(" ", str(label)).split())
    return f"[{safe_label}](mqqapi://aio/inlinecmd?command={quote(command)}&enter=&reply=)"


def _join_links(links: Sequence[MenuLink]) -> str:
    return LINK_SEPARATOR.join(
        inline_cmd_link(link.label, link.command) for link in links
    )


def _link_lines(links: Sequence[MenuLink]) -> list[str]:
    """功能链接行：每行 MD_LINKS_PER_LINE 个、「 | 」分隔，客户端自动换行。"""

    return [
        _join_links(links[index : index + MD_LINKS_PER_LINE])
        for index in range(0, len(links), MD_LINKS_PER_LINE)
    ]


def _typing_hint(command_prefix: str) -> str:
    """输入提示行；文案内前缀随命令前缀配置自适应（前缀为 / 时即逐字文案）。"""

    prefix = command_prefix or "/"
    return f"想打字也行：聊天框里敲 {prefix} 开头就能使唤我"


def build_index_md(  # noqa: PLR0913
    *,
    title: str,
    command_prefix: str,
    groups: Sequence[MenuGroup],
    page: int,
    total_pages: int,
    total: int,
    feedback_quote: str = "",
    empty_hint: str = "",
    nav_links: Sequence[MenuLink] = (),
    plugin_links: Sequence[MenuLink] = (),
) -> str:
    """首页 md：标题 + 条件引用块 + 蓝字提示 + 跨组连续满行功能链接行（每行
    4 个，组间无空行，末行可不足）+ 二级插件门链接行（同 4/行）+ 页码与翻页
    链接。

    plugin_links 为二级插件门：每插件组一条 /help N 链接（调用方已筛好，与
    home 入选无关），保证零 home 组仍可达；功能区为空（empty_hint）时门照出。
    """

    lines: list[str] = []
    if title:
        lines.append(title)
    if feedback_quote:
        lines.append(feedback_quote)
    lines.append(BLUE_LINKS_HINT)
    lines.append(_typing_hint(command_prefix))
    # 空态门控看全部入选链接（fix-r3 审查遗留）：窗口内全为空组时也要出空态
    # 提示，不能因 groups 非空而吞掉 empty_hint。home 入选发生在上游 gensokyo，
    # 构造器只渲染筛后结果。
    all_links = [link for group in groups for link in group.links]
    if all_links:
        lines.extend(_link_lines(all_links))
    elif empty_hint:
        lines.append(empty_hint)
    if plugin_links:
        lines.extend(_link_lines(plugin_links))
    if total_pages > 1:
        lines.append(f"第 {page} / {total_pages} 页 · 共 {total} 项")
    if nav_links:
        lines.append(_join_links(nav_links))
    return "\n".join(lines)


def build_detail_md(  # noqa: PLR0913
    *,
    title: str,
    links: Sequence[MenuLink],
    page: int,
    total_pages: int,
    total: int,
    nav_links: Sequence[MenuLink] = (),
) -> str:
    """插件详情页 md：标题 + 功能链接行 + 页码与导航链接。"""

    lines: list[str] = [title]
    lines.extend(_link_lines(links))
    if total_pages > 1:
        lines.append(f"第 {page} / {total_pages} 页 · 共 {total} 项")
    if nav_links:
        lines.append(_join_links(nav_links))
    return "\n".join(lines)


def build_function_md(
    *,
    title: str,
    summary: str = "",
    words_line: str = "",
    nav_links: Sequence[MenuLink] = (),
) -> str:
    """功能详情页 md：标题 + 人话/说明 + 触发词行 + 返回导航链接。"""

    lines: list[str] = [title]
    if summary:
        lines.append(summary)
    if words_line:
        lines.append(words_line)
    if nav_links:
        lines.append(_join_links(nav_links))
    return "\n".join(lines)
