"""md 蓝字菜单构造器 / 路由 / 降级回归。

覆盖：行内链接逐字契约（mqqapi://aio/inlinecmd?command=…&enter=&reply=）与编码、
按插件分组与每行链接数、反馈引用块条件显隐（用户裁决③）、翻页/导航蓝字链接、
AMIA_HELP_MENU_STYLE 开关与 render_page_request 路由闸、text 降级 mqqapi 还原。
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs

from nonebot.adapters.onebot.v11 import Message, MessageSegment

PLUGIN_ROOT = Path(__file__).resolve().parents[1]


def _load_package(package_name: str) -> None:
    import nonebot

    nonebot.init()
    spec = importlib.util.spec_from_file_location(
        package_name,
        PLUGIN_ROOT / "__init__.py",
        submodule_search_locations=[str(PLUGIN_ROOT)],
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[package_name] = module
    spec.loader.exec_module(module)


def _purge_package(package_name: str) -> None:
    for name in list(sys.modules):
        if name == package_name or name.startswith(package_name + "."):
            sys.modules.pop(name, None)


def _md_content(message: object) -> str:
    return message[0].data["data"]["markdown"]["content"]  # type: ignore[index]


def _decoded_command(content: str, label: str) -> str:
    """取出 md 中指定 label 蓝字链接的 command 解码值（编码往返验证）。"""
    start = content.index(f"[{label}](mqqapi://")
    end = content.index(")", start)
    query = content[start:end].split("?", 1)[1]
    return parse_qs(query)["command"][0]


class MdMenuBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.package_name = "amia_help_md_menu_test"
        _load_package(cls.package_name)
        cls.md_menu = sys.modules[f"{cls.package_name}.md_menu"]
        cls.config = sys.modules[f"{cls.package_name}.config"]

    @classmethod
    def tearDownClass(cls) -> None:
        _purge_package(cls.package_name)

    def test_inline_cmd_link_matches_verbatim_contract(self) -> None:
        link = self.md_menu.inline_cmd_link("查分", "/help 3 1")
        self.assertEqual(
            link,
            "[查分](mqqapi://aio/inlinecmd?command=/help%203%201&enter=&reply=)",
        )
        self.assertEqual(
            self.md_menu.inline_cmd_link("首页", "/help"),
            "[首页](mqqapi://aio/inlinecmd?command=/help&enter=&reply=)",
        )

    def test_inline_cmd_link_sanitizes_label(self) -> None:
        link = self.md_menu.inline_cmd_link("甲]乙(丙", "/help 1")
        self.assertTrue(link.startswith("[甲 乙 丙](mqqapi://"))
        self.assertNotIn("]", link[: link.index("](")])

    def test_index_md_flows_without_group_headers(self) -> None:
        md_menu = self.md_menu
        groups = [
            md_menu.MenuGroup(
                links=tuple(
                    md_menu.MenuLink(f"功能{i}", f"/help 1 {i}") for i in range(1, 7)
                ),
            ),
            md_menu.MenuGroup(
                links=(md_menu.MenuLink("功能7", "/help 2 1"),),
            ),
            md_menu.MenuGroup(),
        ]
        text = md_menu.build_index_md(
            title="标题行",
            command_prefix="/",
            groups=groups,
            page=1,
            total_pages=1,
            total=3,
        )
        lines = text.splitlines()
        self.assertEqual(lines[0], "标题行")
        self.assertIn(md_menu.BLUE_LINKS_HINT, text)
        self.assertIn("想打字也行：聊天框里敲 / 开头就能使唤我", text)
        # 口径更新（2026-12-25 home 入选轮，旧用例不删）：首页由「插件组之间
        # 空一行」改为跨组连续满行——7 条功能蓝字段流排成 4+3 两行，组间无
        # 空行、无孤行（旧 3 行 4/2/1+组间空行断言随新排版失效）。
        self.assertNotIn("[插件甲](", text)
        self.assertNotIn("[插件乙](", text)
        func_lines = [line for line in lines if "功能" in line and "mqqapi" in line]
        self.assertEqual(len(func_lines), 2)
        self.assertEqual(func_lines[0].count("]("), md_menu.MD_LINKS_PER_LINE)
        self.assertEqual(func_lines[1].count("]("), 3)
        self.assertIn(" | ", func_lines[0])
        # 跨组连续：第二组的 功能7 与第一组同流排布，组间无空行。
        self.assertEqual(lines.index(func_lines[1]), lines.index(func_lines[0]) + 1)
        self.assertEqual(lines[-1], func_lines[1])
        self.assertNotIn("第 1 / 1 页", text)

    def test_feedback_quote_only_when_configured(self) -> None:
        config = self.config
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.render_feedback_quote(), "")
        with patch.dict(os.environ, {"AMIA_HELP_GROUP_ID": "12345"}, clear=True):
            self.assertEqual(
                config.render_feedback_quote(), "> 交流群：12345"
            )
        with patch.dict(
            os.environ, {"AMIA_HELP_GROUP_URL": "https://group.example.test/invite"},
            clear=True,
        ):
            self.assertEqual(
                config.render_feedback_quote(),
                "> 官方群：[加入官方群](https://group.example.test/invite)",
            )
        with patch.dict(
            os.environ,
            {
                "AMIA_HELP_GROUP_ID": "12345",
                "AMIA_HELP_GROUP_URL": "https://group.example.test/invite",
            },
            clear=True,
        ):
            quote = config.render_feedback_quote()
            self.assertIn("> 交流群：12345", quote)
            self.assertIn("> 官方群：[加入官方群]", quote)
        text = self.md_menu.build_index_md(
            title="",
            command_prefix="/",
            groups=(),
            page=1,
            total_pages=1,
            total=0,
            feedback_quote="> 交流群：12345",
        )
        self.assertIn("> 交流群：12345", text)
        plain = self.md_menu.build_index_md(
            title="",
            command_prefix="/",
            groups=(),
            page=1,
            total_pages=1,
            total=0,
        )
        self.assertNotIn(">", plain)

    def test_index_md_empty_hint_and_meta(self) -> None:
        text = self.md_menu.build_index_md(
            title="",
            command_prefix="/",
            groups=(),
            page=1,
            total_pages=1,
            total=0,
            empty_hint="空态提示文案",
        )
        self.assertEqual(text.splitlines()[0], self.md_menu.BLUE_LINKS_HINT)
        self.assertIn("空态提示文案", text)

    def test_index_md_empty_hint_when_all_groups_empty(self) -> None:
        # fix-r3 审查遗留：空态门控改 blocks——窗口内全为空组（有插件无条目）
        # 时也要出空态提示，不能因 groups 非空而吞掉 empty_hint。
        text = self.md_menu.build_index_md(
            title="",
            command_prefix="/",
            groups=(
                self.md_menu.MenuGroup(),
                self.md_menu.MenuGroup(),
            ),
            page=1,
            total_pages=1,
            total=2,
            empty_hint="空态提示文案",
        )
        self.assertIn("空态提示文案", text)
        self.assertNotIn("mqqapi", text)

    def test_index_md_meta_and_nav_links(self) -> None:
        md_menu = self.md_menu
        nav = [
            md_menu.MenuLink("上一页", "/help --page 1"),
            md_menu.MenuLink("下一页", "/help --page 3"),
        ]
        text = md_menu.build_index_md(
            title="t",
            command_prefix="/",
            groups=(),
            page=2,
            total_pages=3,
            total=25,
            nav_links=nav,
        )
        self.assertIn("第 2 / 3 页 · 共 25 项", text)
        self.assertIn(
            "[上一页](mqqapi://aio/inlinecmd?command=/help%20--page%201&enter=&reply=)",
            text,
        )
        self.assertIn(
            "[下一页](mqqapi://aio/inlinecmd?command=/help%20--page%203&enter=&reply=)",
            text,
        )

    def test_index_md_flows_cross_group_without_orphan_lines(self) -> None:
        # 2026-12-25 home 入选轮新排版：跨组连续满行、每行 4 个、组间无空行；
        # 仅末行可不足（5 条 → 4+1），中途无孤行。
        md_menu = self.md_menu
        groups = [
            md_menu.MenuGroup(
                links=tuple(
                    md_menu.MenuLink(f"甲{i}", f"/help 1 {i}") for i in range(1, 4)
                ),
            ),
            md_menu.MenuGroup(
                links=tuple(
                    md_menu.MenuLink(f"乙{i}", f"/help 2 {i}") for i in range(1, 3)
                ),
            ),
        ]
        text = md_menu.build_index_md(
            title="",
            command_prefix="/",
            groups=groups,
            page=1,
            total_pages=1,
            total=2,
        )
        lines = text.splitlines()
        func_lines = [line for line in lines if "mqqapi" in line]
        self.assertEqual(len(func_lines), 2)
        self.assertEqual(func_lines[0].count("]("), md_menu.MD_LINKS_PER_LINE)
        self.assertEqual(func_lines[1].count("]("), 1)
        self.assertEqual(lines.index(func_lines[1]), lines.index(func_lines[0]) + 1)

    def test_index_md_plugin_gate_links_four_per_line(self) -> None:
        # 二级插件门（2026-12-25 home 入选轮）：每插件组一条 /help N 蓝字，
        # 同样 4/行满行；功能区为空时门照出（零 home 组仍可达）。
        md_menu = self.md_menu
        gate = tuple(md_menu.MenuLink(f"插件{i}", f"/help {i}") for i in range(1, 6))
        text = md_menu.build_index_md(
            title="",
            command_prefix="/",
            groups=(),
            page=1,
            total_pages=1,
            total=5,
            empty_hint="空态提示文案",
            plugin_links=gate,
        )
        lines = text.splitlines()
        self.assertIn("空态提示文案", text)
        gate_lines = [line for line in lines if "插件" in line and "mqqapi" in line]
        self.assertEqual(len(gate_lines), 2)
        self.assertEqual(gate_lines[0].count("]("), md_menu.MD_LINKS_PER_LINE)
        self.assertEqual(gate_lines[1].count("]("), 1)
        self.assertEqual(lines.index(gate_lines[1]), lines.index(gate_lines[0]) + 1)
        self.assertIn(
            "[插件1](mqqapi://aio/inlinecmd?command=/help%201&enter=&reply=)",
            text,
        )

    def test_detail_and_function_md(self) -> None:
        md_menu = self.md_menu
        detail = md_menu.build_detail_md(
            title="插件详情：甲",
            links=[md_menu.MenuLink("功能一", "/help 1 1")],
            page=1,
            total_pages=1,
            total=1,
            nav_links=[md_menu.MenuLink("回到首页", "/help")],
        )
        self.assertEqual(detail.splitlines()[0], "插件详情：甲")
        self.assertIn(
            "[功能一](mqqapi://aio/inlinecmd?command=/help%201%201&enter=&reply=)",
            detail,
        )
        self.assertIn(
            "[回到首页](mqqapi://aio/inlinecmd?command=/help&enter=&reply=)", detail
        )
        func = md_menu.build_function_md(
            title="功能详情：查分",
            summary="发送「查分」看 b50",
            words_line="发送：查分 / minfo",
            nav_links=[
                md_menu.MenuLink("返回插件", "/help 1"),
                md_menu.MenuLink("回到首页", "/help"),
            ],
        )
        self.assertIn("发送「查分」看 b50", func)
        self.assertIn("发送：查分 / minfo", func)
        self.assertIn("[返回插件](mqqapi://", func)

    def test_menu_style_config(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.config.MarkdownHelpConfig().menu_style, "md")
            self.assertEqual(self.config.markdown_help_config().menu_style, "md")
        for raw, expected in (
            ("image", "image"),
            ("MD", "md"),
            ("bogus", "md"),
            ("", "md"),
        ):
            with patch.dict(os.environ, {"AMIA_HELP_MENU_STYLE": raw}, clear=True):
                self.assertEqual(
                    self.config.markdown_help_config().menu_style, expected
                )


class MdMenuRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.package_name = "amia_help_md_routing_test"
        _load_package(cls.package_name)
        cls.gensokyo = sys.modules[f"{cls.package_name}.gensokyo"]
        cls.config = sys.modules[f"{cls.package_name}.config"]
        cls.md_menu = sys.modules[f"{cls.package_name}.md_menu"]

    @classmethod
    def tearDownClass(cls) -> None:
        _purge_package(cls.package_name)

    def _infos(self) -> list:
        gensokyo = self.gensokyo
        # home 申报制口径（2026-12-25 入选轮）：首页功能区只收 home 入选条目
        # ——夹具条目显式 home=true，旧用例断言（直发/回退/emoji）在申报制下
        # 运行，意图不变。
        return [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "功能一",
                        "trigger_condition": "查分 / minfo",
                        "human": "发送「查分」看 b50",
                        "home": True,
                    },
                ),
            ),
            gensokyo.HelpInfo(
                name="插件乙",
                pm_data=({"func": "功能二", "home": True},),
            ),
        ]

    def test_router_reuses_command_derivation_with_prefix(self) -> None:
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig(command_prefix="!")
        message = gensokyo._render_md_menu(
            self._infos(), gensokyo.HelpRequest(), config
        )
        self.assertEqual(message[0].type, "markdown")
        content = _md_content(message)
        # 口径更新（2026-12-25 home 入选轮，旧用例不删）：插件蓝字以二级插件
        # 门链接（/help N，前缀同源）重新出现于首页底部——旧断言「首页无插件
        # 组头蓝字」随门失效；功能区仍无组头，功能条目无 command 回退
        # /help N M 详情链接（schema v3 严格制），前缀配置作用于包括详情链接
        # 在内的全部 help 命令。
        self.assertIn(
            "[功能一](mqqapi://aio/inlinecmd?command=%21help%201%201&", content
        )
        self.assertEqual(_decoded_command(content, "功能一"), "!help 1 1")
        self.assertEqual(_decoded_command(content, "插件甲"), "!help 1")

    def test_router_detail_and_function_pages(self) -> None:
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        detail = gensokyo._render_md_menu(
            self._infos(), gensokyo.HelpRequest(plugin_index=2), config
        )
        detail_content = _md_content(detail)
        self.assertTrue(detail_content.startswith("插件详情：插件乙"))
        self.assertIn(
            "[功能二](mqqapi://aio/inlinecmd?command=/help%202%201&enter=&reply=)",
            detail_content,
        )
        self.assertIn(
            "[回到首页](mqqapi://aio/inlinecmd?command=/help&", detail_content
        )
        func = gensokyo._render_md_menu(
            self._infos(),
            gensokyo.HelpRequest(plugin_index=1, function_index=1),
            config,
        )
        func_content = _md_content(func)
        # 详情标题：emoji 口径复用 _template_function（无 emoji 则纯名）；
        # 别名人话行：命令字面量 > 1 时只报主命令（删罗列枚举）。
        self.assertEqual(func_content.splitlines()[0], "功能一")
        self.assertIn("发送「查分」看 b50", func_content)
        self.assertIn("发 查分 就行，大小写随意，我都认。", func_content)
        self.assertNotIn("发送：", func_content)
        self.assertIn(
            "[返回插件](mqqapi://aio/inlinecmd?command=/help%201&", func_content
        )
        self.assertIn("[回到首页](mqqapi://aio/inlinecmd?command=/help&", func_content)

    def test_router_function_link_includes_emoji(self) -> None:
        # 审查 Major：功能链接 label 缺 emoji；有 emoji 时 label 带「emoji 名称」，
        # 无 emoji 保持纯名；净化不吞 emoji。首页功能条目无 command 回退
        # /help N M 详情链接（schema v3 严格制），索引与详情页链接命令同源。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    # home=true：首页入选申报制夹具口径（2026-12-25 入选轮），
                    # emoji 前缀断言意图不变。
                    {
                        "func": "功能一",
                        "emoji": "🎉",
                        "trigger_condition": "查分",
                        "home": True,
                    },
                    {"func": "功能二", "home": True},
                ),
            ),
        ]
        index_content = _md_content(
            gensokyo._render_md_menu(infos, gensokyo.HelpRequest(), config)
        )
        detail_content = _md_content(
            gensokyo._render_md_menu(
                infos, gensokyo.HelpRequest(plugin_index=1), config
            )
        )
        for content in (index_content, detail_content):
            self.assertIn(
                "[🎉 功能一](mqqapi://aio/inlinecmd?command=/help%201%201&",
                content,
            )
            self.assertIn(
                "[功能二](mqqapi://aio/inlinecmd?command=/help%201%202&", content
            )

    def test_router_index_parameterized_entry_links_to_detail(self) -> None:
        # 有意行为变更（契约 §7.6，CHANGELOG 已声明，防后续误判回归）：
        # v3 禁参数占位直发——command 含 < > 判非法（§3-3）回退 /help N M
        # 详情链接；不做参数剥离、不起第二套命令推导。断言方向与上一轮
        # （暂回退详情）一致，但理由从「推不出主命令」变为「占位 command
        # 被形状校验拒绝」——条目现带显式 command 键。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        # home=true：入选申报制夹具口径（2026-12-25 入选轮），占位 command
        # 拒绝断言意图不变。
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "转账",
                        "command": "转账 <金额>",
                        "trigger_condition": "转账 <金额> / 转账",
                        "home": True,
                    },
                ),
            ),
        ]
        content = _md_content(
            gensokyo._render_md_menu(infos, gensokyo.HelpRequest(), config)
        )
        self.assertIn(
            "[转账](mqqapi://aio/inlinecmd?command=/help%201%201&", content
        )
        self.assertEqual(_decoded_command(content, "转账"), "/help 1 1")

    def test_router_index_explicit_command_direct_sends(self) -> None:
        # v3 直发恢复（契约 §4.4）：有合法 command 的条目直发 command 字面量
        # （不含 bot 前缀，前缀配置只作用于 help 命令本身）；无 command 条目
        # 仍回退详情链接（严格制单开关）。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig(command_prefix="!")
        # home=true：入选申报制夹具口径（2026-12-25 入选轮），直发/详情回退
        # 两形态断言意图不变。
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "上传",
                        "command": "上传成绩",
                        "trigger_condition": "上传成绩 / 导入成绩",
                        "home": True,
                    },
                    {
                        "func": "绑定",
                        "trigger_condition": "绑定水鱼 / 绑定落雪",
                        "home": True,
                    },
                ),
            ),
        ]
        content = _md_content(
            gensokyo._render_md_menu(infos, gensokyo.HelpRequest(), config)
        )
        self.assertEqual(_decoded_command(content, "上传"), "上传成绩")
        self.assertEqual(_decoded_command(content, "绑定"), "!help 1 2")

    def test_router_index_label_override_display_name(self) -> None:
        # v3 label：蓝字显示名=label（缺省 func），emoji 前缀口径不变；
        # func 仍是身份键（/help N M 定位与 label 无关）。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        # home=true：入选申报制夹具口径（2026-12-25 入选轮），label 覆盖断言
        # 意图不变。
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "Manage 接口调用（管理员）",
                        "command": "ma调用",
                        "label": "ma调用",
                        "emoji": "🔧",
                        "home": True,
                    },
                ),
            ),
        ]
        content = _md_content(
            gensokyo._render_md_menu(infos, gensokyo.HelpRequest(), config)
        )
        self.assertIn("[🔧 ma调用](mqqapi://", content)
        self.assertEqual(_decoded_command(content, "🔧 ma调用"), "ma调用")

    def test_router_function_detail_title_emoji_and_words_line(self) -> None:
        # 详情标题 emoji 口径 + 别名人话行形态：多命令报主命令、单命令省略、
        # 无命令字面量纯名无行。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "功能一",
                        "emoji": "🎉",
                        "trigger_condition": "查分 / minfo",
                    },
                    {"func": "功能二", "trigger_condition": "单命令"},
                    {"func": "功能三"},
                ),
            ),
        ]

        def render(function_index: int) -> str:
            return _md_content(
                gensokyo._render_md_menu(
                    infos,
                    gensokyo.HelpRequest(
                        plugin_index=1, function_index=function_index
                    ),
                    config,
                )
            )

        multi = render(1)
        self.assertEqual(multi.splitlines()[0], "🎉 功能一")
        self.assertIn("发 查分 就行，大小写随意，我都认。", multi)
        single = render(2)
        self.assertEqual(single.splitlines()[0], "功能二")
        self.assertNotIn("就行", single)
        info_only = render(3)
        self.assertEqual(info_only.splitlines()[0], "功能三")
        self.assertNotIn("就行", info_only)

    def test_router_not_found_and_invalid_page(self) -> None:
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        missing = gensokyo._render_md_menu(
            self._infos(), gensokyo.HelpRequest(plugin_index=9), config
        )
        self.assertIn("没有找到对应的插件帮助页面", missing[0].data["text"])
        missing_func = gensokyo._render_md_menu(
            self._infos(),
            gensokyo.HelpRequest(plugin_index=1, function_index=9),
            config,
        )
        self.assertIn("没有找到对应的功能帮助页面", missing_func[0].data["text"])
        bad_page = gensokyo._render_md_menu(
            self._infos(), gensokyo.HelpRequest(page=5), config
        )
        self.assertIn("页码超出范围", bad_page[0].data["text"])
        self.assertIn("/help --page 1", bad_page[0].data["text"])

    def test_router_empty_menu_shows_shared_hint(self) -> None:
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        message = gensokyo._render_md_menu([], gensokyo.HelpRequest(), config)
        self.assertIn(gensokyo.EMPTY_ENTRIES_HINT, _md_content(message))

    def test_router_index_all_empty_plugins_shows_hint(self) -> None:
        # 路由级空态：窗口内插件全部无条目（pm_data 空）→ 空态提示仍出现
        # （empty_hint 门控用 blocks，fix-r3 审查遗留）。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [gensokyo.HelpInfo(name="插件甲", pm_data=())]
        content = _md_content(
            gensokyo._render_md_menu(infos, gensokyo.HelpRequest(), config)
        )
        self.assertIn(gensokyo.EMPTY_ENTRIES_HINT, content)

    def test_render_page_request_routes_md_when_probe_passes(self) -> None:
        gensokyo = self.gensokyo

        async def fake_probe(_bot: object) -> bool:
            return True

        with (
            patch.dict(os.environ, {"AMIA_HELP_MENU_STYLE": "md"}, clear=False),
            patch.object(gensokyo, "collect_help_infos", return_value=[]),
            patch.object(gensokyo, "is_gensokyo_bot", fake_probe),
        ):
            message = asyncio.run(
                gensokyo.render_page_request(
                    SimpleNamespace(), SimpleNamespace(), gensokyo.HelpRequest()
                )
            )
        self.assertEqual(message[0].type, "markdown")
        content = _md_content(message)
        self.assertIn(gensokyo.EMPTY_ENTRIES_HINT, content)
        self.assertIn(self.md_menu.BLUE_LINKS_HINT, content)

    def test_render_page_request_keeps_image_path_when_style_image(self) -> None:
        gensokyo = self.gensokyo
        seen: dict[str, object] = {}

        async def fake_probe(_bot: object) -> bool:
            return True

        async def fake_render_template(**_templates: object) -> bytes:
            return b"rendered"

        async def fake_render_card(_bot: object, _raw: bytes, **kwargs: object) -> str:
            seen.update(kwargs)
            return "image-path"

        with (
            patch.dict(os.environ, {"AMIA_HELP_MENU_STYLE": "image"}, clear=False),
            patch.object(gensokyo, "collect_help_infos", return_value=[]),
            patch.object(gensokyo, "is_gensokyo_bot", fake_probe),
            patch.object(gensokyo, "_render_template", fake_render_template),
            patch.object(gensokyo, "_render_card", fake_render_card),
        ):
            message = asyncio.run(
                gensokyo.render_page_request(
                    SimpleNamespace(), SimpleNamespace(), gensokyo.HelpRequest()
                )
            )
        self.assertEqual(message, "image-path")
        self.assertEqual(seen["title"], "帮助菜单")


class HomeCurationTests(unittest.TestCase):
    """首页入选回归（2026-12-25 schema v3 home 键，lead 裁决申报制）：申报组
    过滤 / 零键组兜底名单 / 兜底空串全显 / 非法 home 容错 / 二级页不受 home
    影响 / 兜底配置解析。
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.package_name = "amia_help_home_curation_test"
        _load_package(cls.package_name)
        cls.gensokyo = sys.modules[f"{cls.package_name}.gensokyo"]
        cls.config = sys.modules[f"{cls.package_name}.config"]

    @classmethod
    def tearDownClass(cls) -> None:
        _purge_package(cls.package_name)

    def _index(self, infos: list) -> str:
        config = self.config.MarkdownHelpConfig()
        return _md_content(
            self.gensokyo._render_md_menu(infos, self.gensokyo.HelpRequest(), config)
        )

    def test_declaration_group_filters_by_home(self) -> None:
        # 组内任一条目带显式 home 键 → 申报制：仅 home=true 上首页；false/
        # 缺省都不上（即使 func 在兜底名单内——名单只对零键组生效）。
        gensokyo = self.gensokyo
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {"func": "功能甲", "home": True},
                    {"func": "功能乙", "home": False},
                    {"func": "账户"},
                ),
            ),
        ]
        with patch.dict(os.environ, {}, clear=True):
            content = self._index(infos)
        self.assertIn("[功能甲](mqqapi://", content)
        self.assertNotIn("[功能乙](mqqapi://", content)
        self.assertNotIn("[账户](mqqapi://", content)
        # 二级门不受入选影响：插件组仍列出（/help N 与键盘按钮同源）。
        self.assertEqual(_decoded_command(content, "插件甲"), "/help 1")

    def test_zero_key_group_uses_fallback_list(self) -> None:
        # 整组零 home 键 → 兜底名单按 func 匹配（默认 9 条名单 casefold）；
        # 名单外 func 不上首页。自定义名单同理。
        gensokyo = self.gensokyo
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=({"func": "账户"}, {"func": "冷门功能"}),
            ),
        ]
        with patch.dict(os.environ, {}, clear=True):
            content = self._index(infos)
        self.assertIn("[账户](mqqapi://", content)
        self.assertNotIn("[冷门功能](mqqapi://", content)
        with patch.dict(
            os.environ, {"AMIA_HELP_HOME_FALLBACK": "冷门功能"}, clear=True
        ):
            content = self._index(infos)
        self.assertNotIn("[账户](mqqapi://", content)
        self.assertIn("[冷门功能](mqqapi://", content)

    def test_empty_fallback_shows_all(self) -> None:
        # 兜底配置空串（含纯空白）=全组展示（兼容口径）；与未设置（用默认
        # 名单）区分——未设置时「冷门功能」不上首页（见上一用例）。
        gensokyo = self.gensokyo
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=({"func": "账户"}, {"func": "冷门功能"}),
            ),
        ]
        for raw in ("", "   "):
            with patch.dict(
                os.environ, {"AMIA_HELP_HOME_FALLBACK": raw}, clear=True
            ):
                content = self._index(infos)
            self.assertIn("[账户](mqqapi://", content, msg=f"raw={raw!r}")
            self.assertIn("[冷门功能](mqqapi://", content, msg=f"raw={raw!r}")

    def test_invalid_home_treated_as_missing(self) -> None:
        # 非法 home（非 bool）忽略=缺省：全组非法 → 按零键组走兜底名单；
        # 与合法键混排 → 申报制，非法条目按缺省不上首页。
        gensokyo = self.gensokyo
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {"func": "账户", "home": "yes"},
                    {"func": "冷门功能", "home": 1},
                ),
            ),
        ]
        with patch.dict(os.environ, {}, clear=True):
            content = self._index(infos)
        self.assertIn("[账户](mqqapi://", content)
        self.assertNotIn("[冷门功能](mqqapi://", content)
        mixed = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {"func": "功能甲", "home": True},
                    {"func": "功能乙", "home": "yes"},
                ),
            ),
        ]
        with patch.dict(os.environ, {}, clear=True):
            content = self._index(mixed)
        self.assertIn("[功能甲](mqqapi://", content)
        self.assertNotIn("[功能乙](mqqapi://", content)

    def test_detail_pages_unaffected_by_home(self) -> None:
        # 二级插件页/三级功能页全量不变：home=false 条目仍全量展示（home 只
        # 影响首页），/help N M 编号与首页入选无关。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {"func": "功能甲", "home": True},
                    {"func": "功能乙", "home": False},
                ),
            ),
        ]
        with patch.dict(os.environ, {}, clear=True):
            index = self._index(infos)
            detail = _md_content(
                gensokyo._render_md_menu(
                    infos, gensokyo.HelpRequest(plugin_index=1), config
                )
            )
            function = _md_content(
                gensokyo._render_md_menu(
                    infos,
                    gensokyo.HelpRequest(plugin_index=1, function_index=2),
                    config,
                )
            )
        self.assertNotIn("[功能乙](mqqapi://", index)
        self.assertIn(
            "[功能乙](mqqapi://aio/inlinecmd?command=/help%201%202&", detail
        )
        self.assertIn("功能乙", function)

    def test_home_fallback_config_parsing(self) -> None:
        config = self.config
        with patch.dict(os.environ, {}, clear=True):
            default = config.home_fallback_funcs()
        # 钉完整名单；口径为 casefold 返回值（B50 与 AP50 出图 → b50 与 ap50 出图）。
        self.assertEqual(
            default,
            frozenset(
                {
                    "账户",
                    "交易",
                    "转账与对战",
                    "b50 与 ap50 出图",
                    "谱面与分数线查询",
                    "曲目检索",
                    "个人身份绑定",
                    "群成员通知开关",
                    "登录设备管理",
                }
            ),
        )
        with patch.dict(
            os.environ, {"AMIA_HELP_HOME_FALLBACK": "甲, 乙,,甲"}, clear=True
        ):
            self.assertEqual(config.home_fallback_funcs(), frozenset({"甲", "乙"}))


class EntryArgumentSanitizeTests(unittest.TestCase):
    """入口参数净化回归（2026-12-25 实机 bug：点击蓝字回「没有找到帮助页面」）。

    三形态：文本 marker「[reply:msg_idx=…]」+ 被引全文（L1/L2/L4，含全角
    括号冒号变体 L5）走 sanitize_help_argument marker 截断；reply 段
    +被引正文独立 text 段（L3/L3b，extract_plain_text 丢 reply 段留被引
    文本段）走 sanitize_help_message 段边界截断。/help、/help N、/help N M
    与带参数命令的解析必须全正确。
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.package_name = "amia_help_sanitize_test"
        _load_package(cls.package_name)
        cls.gensokyo = sys.modules[f"{cls.package_name}.gensokyo"]

    @classmethod
    def tearDownClass(cls) -> None:
        _purge_package(cls.package_name)

    def _arg_after_command(self, segments: list, command: str = "/help") -> str:
        """模拟 TrieRule 消费命令 token 后的参数段（venv nonebot 探针实测口径）。"""
        plain = Message(segments).extract_plain_text()
        self.assertTrue(plain.lstrip().startswith(command))
        return plain.lstrip()[len(command) :]

    def _parse(self, argument: str):
        return self.gensokyo.parse_help_request(
            self.gensokyo.sanitize_help_argument(argument)
        )

    def test_text_marker_reply_form_parses(self) -> None:
        # 实机日志形态：'/help 4 8[reply:msg_idx=REFIDX_…]' + 被引菜单全文。
        arg = self._arg_after_command(
            [
                MessageSegment(
                    "text",
                    {"text": "/help 4 8[reply:msg_idx=REFIDX_abc]被引菜单全文"},
                )
            ]
        )
        self.assertIn("[reply:", arg)
        request = self._parse(arg)
        self.assertIsNotNone(request)
        self.assertEqual(request.plugin_index, 4)
        self.assertEqual(request.function_index, 8)

    def test_real_reply_segment_form_stays_clean(self) -> None:
        # 真 Reply 段被 extract_plain_text 丢弃，参数不混入 marker，解析不变。
        arg = self._arg_after_command(
            [
                MessageSegment("text", {"text": "/help 4 2"}),
                MessageSegment("reply", {"id": "REFIDX_abc"}),
            ]
        )
        self.assertNotIn("[reply:", arg)
        request = self._parse(arg)
        self.assertEqual(request.plugin_index, 4)
        self.assertEqual(request.function_index, 2)

    def test_reply_segment_and_quoted_text_form_parses(self) -> None:
        # 取证真形 L3：网关把引用转成 reply 段 + 被引正文独立 text 段，
        # extract_plain_text 丢 reply 段留被引文本段 → 参数混入被引全文。
        # 段边界截断遇首个非 text 段即止，得干净「5」。
        arg = Message(
            [
                MessageSegment("text", {"text": "5"}),
                MessageSegment(
                    "reply", {"msg_idx": "REFIDX_abc", "content": "被引菜单"}
                ),
                MessageSegment("text", {"text": "被引菜单markdown全文"}),
            ]
        )
        self.assertEqual(self.gensokyo.sanitize_help_message(arg), "5")
        request = self.gensokyo.parse_help_request(
            self.gensokyo.sanitize_help_message(arg)
        )
        self.assertEqual(request, self.gensokyo.HelpRequest(plugin_index=5))

    def test_quoted_text_starting_with_digit_form_parses(self) -> None:
        # L3b 数字粘连边界：被引正文以数字开头，extract_plain_text 后参数
        # 成「52026菜单全文」；段边界截断不受数字粘连影响。
        arg = Message(
            [
                MessageSegment("text", {"text": "5"}),
                MessageSegment("reply", {"msg_idx": "REFIDX_x", "content": "2026"}),
                MessageSegment("text", {"text": "2026菜单全文"}),
            ]
        )
        request = self.gensokyo.parse_help_request(
            self.gensokyo.sanitize_help_message(arg)
        )
        self.assertEqual(request, self.gensokyo.HelpRequest(plugin_index=5))

    def test_fullwidth_marker_form_parses(self) -> None:
        # L5 全角括号冒号 marker 变体：单文本段含全角 marker 与被引全文，
        # 无 reply 段；marker 截断覆盖全角形态，纯字符串入口同口径。
        arg_text = "5［reply：msg_idx=REFIDX_x］被引菜单全文"  # noqa: RUF001
        arg = Message([MessageSegment("text", {"text": arg_text})])
        request = self.gensokyo.parse_help_request(
            self.gensokyo.sanitize_help_message(arg)
        )
        self.assertEqual(request, self.gensokyo.HelpRequest(plugin_index=5))
        contaminated = "4 8［reply：x］引文"  # noqa: RUF001
        self.assertEqual(
            self.gensokyo.sanitize_help_argument(contaminated), "4 8"
        )

    def test_index_and_pagination_with_marker(self) -> None:
        # /help（空参）与翻页命令带 marker 同样可解析；纯 marker 参数回首页。
        index_request = self._parse("  [reply:msg_idx=REFIDX_x]被引菜单全文")
        self.assertEqual(index_request, self.gensokyo.HelpRequest())
        page_arg = self.gensokyo.sanitize_help_argument("--page 2[reply:x]引文")
        self.assertEqual(page_arg, "--page 2")
        self.assertEqual(
            self.gensokyo.parse_help_request(page_arg),
            self.gensokyo.HelpRequest(page=2),
        )

    def test_parameterized_command_not_affected(self) -> None:
        # 带参数功能命令不受净化影响（词面原样可解析为目标）。
        request = self._parse("7 8")
        self.assertEqual(request.plugin_index, 7)
        self.assertEqual(request.function_index, 8)


class MdMenuDegradationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.package_name = "amia_help_md_degrade_test"
        _load_package(cls.package_name)
        cls.compat = sys.modules[f"{cls.package_name}.compat"]

    @classmethod
    def tearDownClass(cls) -> None:
        _purge_package(cls.package_name)

    def test_strip_markdown_restores_inline_cmd_links(self) -> None:
        # 功能链接命令可为任意命令文本（首页暂回退 /help N M 详情链接）；
        # text 降级还原「名称：命令」，翻页/导航链接同口径。
        markdown = (
            "[生成B50](mqqapi://aio/inlinecmd?command=b50&enter=&reply=)"
            " 与 [下一页](mqqapi://aio/inlinecmd?command=/help%20--page%202&"
            "enter=&reply=)"
        )
        text = self.compat.strip_markdown(markdown)
        self.assertIn("生成B50：b50", text)
        self.assertIn("下一页：/help --page 2", text)
        self.assertNotIn("mqqapi", text)
        self.assertNotIn("]", text)

    def test_text_outbound_has_no_raw_link(self) -> None:
        result = self.compat.build_help_outbound(
            "# 帮助\n[查分](mqqapi://aio/inlinecmd?command=/help%201%201&enter=&reply=)",
            supports_markdown=False,
            supports_keyboard=False,
        )
        self.assertEqual(result["mode"], "text")
        self.assertTrue(result["degraded"])
        self.assertNotIn("mqqapi", result["message"])
        self.assertIn("查分：/help 1 1", result["message"])

    def test_markdown_without_keyboard_path_unchanged(self) -> None:
        buttons = [
            [
                {
                    "render_data": {"label": "下一页"},
                    "action": {"data": "/help --page 2"},
                }
            ]
        ]
        markdown = (
            "[查分](mqqapi://aio/inlinecmd?command=/help%201%201&enter=&reply=)"
        )
        result = self.compat.build_help_outbound(
            markdown,
            buttons,
            supports_markdown=True,
            supports_keyboard=False,
        )
        self.assertTrue(result["degraded"])
        content = result["message"]["markdown"]["content"]
        self.assertIn("下一页：/help --page 2", content)
        self.assertIn("mqqapi://", content)


if __name__ == "__main__":
    unittest.main()
