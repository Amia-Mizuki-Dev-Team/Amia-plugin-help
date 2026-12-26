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
        # 口径更新（2026-12-26 一级插件菜单轮，旧用例不删）：首页由「功能蓝字
        # 跨组连续满行（4/行）」改为「每插件组一条蓝字（3/行）」——7 个插件按钮
        # 排成 3+3+1 三行，无组头行、组间无空行、末行可不足（旧功能流排断言随
        # 首页功能区移除失效）。
        links = tuple(md_menu.MenuLink(f"插件{i}", f"/help {i}") for i in range(1, 8))
        text = md_menu.build_index_md(
            title="标题行",
            command_prefix="/",
            plugin_links=links,
            page=1,
            total_pages=1,
            total=7,
        )
        lines = text.splitlines()
        self.assertEqual(lines[0], "标题行")
        self.assertIn(md_menu.BLUE_LINKS_HINT, text)
        self.assertIn("想打字也行：聊天框里敲 / 开头就能使唤我", text)
        plugin_lines = [
            line for line in lines if "插件" in line and "mqqapi" in line
        ]
        self.assertEqual(len(plugin_lines), 3)
        self.assertEqual(plugin_lines[0].count("]("), md_menu.PLUGIN_LINKS_PER_LINE)
        self.assertEqual(plugin_lines[1].count("]("), md_menu.PLUGIN_LINKS_PER_LINE)
        self.assertEqual(plugin_lines[2].count("]("), 1)
        self.assertIn(" | ", plugin_lines[0])
        # 组间无空行：插件按钮行连续排布。
        self.assertEqual(
            lines.index(plugin_lines[1]), lines.index(plugin_lines[0]) + 1
        )
        self.assertEqual(lines[-1], plugin_lines[2])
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
            plugin_links=(),
            page=1,
            total_pages=1,
            total=0,
            feedback_quote="> 交流群：12345",
        )
        self.assertIn("> 交流群：12345", text)
        plain = self.md_menu.build_index_md(
            title="",
            command_prefix="/",
            plugin_links=(),
            page=1,
            total_pages=1,
            total=0,
        )
        self.assertNotIn(">", plain)

    def test_index_md_empty_hint_and_meta(self) -> None:
        text = self.md_menu.build_index_md(
            title="",
            command_prefix="/",
            plugin_links=(),
            page=1,
            total_pages=1,
            total=0,
            empty_hint="空态提示文案",
        )
        self.assertEqual(text.splitlines()[0], self.md_menu.BLUE_LINKS_HINT)
        self.assertIn("空态提示文案", text)

    def test_index_md_empty_hint_when_all_groups_empty(self) -> None:
        # fix-r3 审查遗留 + 2026-12-26 口径：空态门控只看 plugin_links——首页
        # 改一级插件菜单后 groups 概念删除（旧「窗口内全为空组」形态随首页功能
        # 区移除失效）；零插件链接时必须出空态提示，total 非零也不吞掉。
        text = self.md_menu.build_index_md(
            title="",
            command_prefix="/",
            plugin_links=(),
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
            plugin_links=(),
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
        # 2026-12-26 一级插件菜单轮新排版：每插件组一条链接、每行 3 个满行排、
        # 组间无空行，仅末行可不足（5 → 3+2），中途无孤行；旧「跨组连续功能
        # 蓝字」用例随首页功能区移除失效，满行/无孤行意图在新排版保留。
        md_menu = self.md_menu
        links = tuple(
            md_menu.MenuLink(f"插件{i}", f"/help {i}") for i in range(1, 6)
        )
        text = md_menu.build_index_md(
            title="",
            command_prefix="/",
            plugin_links=links,
            page=1,
            total_pages=1,
            total=5,
        )
        lines = text.splitlines()
        plugin_lines = [line for line in lines if "mqqapi" in line]
        self.assertEqual(len(plugin_lines), 2)
        self.assertEqual(plugin_lines[0].count("]("), md_menu.PLUGIN_LINKS_PER_LINE)
        self.assertEqual(plugin_lines[1].count("]("), 2)
        self.assertEqual(
            lines.index(plugin_lines[1]), lines.index(plugin_lines[0]) + 1
        )

    def test_index_md_plugin_links_three_per_line_suppress_empty_hint(self) -> None:
        # 旧「二级插件门 4/行」用例（2026-12-25 home 入选轮）随 2026-12-26 IA
        # 变更失效：门概念删除，插件链接即首页本身（3/行满行）；「零入选组仍
        # 可达」意图由一级插件菜单覆盖——每已加载插件组必有链接。反转断言：
        # plugin_links 非空时空态提示不再输出（旧「功能区为空时门照出」形态
        # 不复存在）。
        md_menu = self.md_menu
        gate = tuple(md_menu.MenuLink(f"插件{i}", f"/help {i}") for i in range(1, 6))
        text = md_menu.build_index_md(
            title="",
            command_prefix="/",
            plugin_links=gate,
            page=1,
            total_pages=1,
            total=5,
            empty_hint="空态提示文案",
        )
        lines = text.splitlines()
        self.assertNotIn("空态提示文案", text)
        gate_lines = [line for line in lines if "插件" in line and "mqqapi" in line]
        self.assertEqual(len(gate_lines), 2)
        self.assertEqual(gate_lines[0].count("]("), md_menu.PLUGIN_LINKS_PER_LINE)
        self.assertEqual(gate_lines[1].count("]("), 2)
        self.assertEqual(
            lines.index(gate_lines[1]), lines.index(gate_lines[0]) + 1
        )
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
        # 2026-12-26 一级插件菜单轮：首页不再承载功能蓝字，旧「home=true 入选
        # 申报制」夹具键随 home 机制废弃删除；功能链接断言移二级插件页
        # （直发/回退与 _md_direct_command 同源，意图不变）。
        gensokyo = self.gensokyo
        return [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "功能一",
                        "trigger_condition": "查分 / minfo",
                        "human": "发送「查分」看 b50",
                    },
                ),
            ),
            gensokyo.HelpInfo(
                name="插件乙",
                pm_data=({"func": "功能二"},),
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
        # 口径更新（2026-12-26 一级插件菜单轮，旧用例不删）：插件蓝字以一级
        # 菜单按钮（/help N，前缀同源、与键盘按钮 action.data 同源）回到首页；
        # 功能蓝字移二级页——无 command 条目回退 !help N M 详情链接，前缀配置
        # 作用于包括详情链接在内的全部 help 命令（旧首页功能直发断言移二级页）。
        self.assertEqual(_decoded_command(content, "插件甲"), "!help 1")
        detail = _md_content(
            gensokyo._render_md_menu(
                self._infos(), gensokyo.HelpRequest(plugin_index=1), config
            )
        )
        self.assertIn(
            "[功能一](mqqapi://aio/inlinecmd?command=%21help%201%201&", detail
        )
        self.assertEqual(_decoded_command(detail, "功能一"), "!help 1 1")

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
        # 无 emoji 保持纯名。2026-12-26 IA 变更：功能蓝字移二级插件页（旧首页
        # 功能断言随之迁移）；首页插件按钮 label=插件名+_info_emoji 口径
        # （首个带表情条目），链接命令与键盘按钮同源。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "功能一",
                        "emoji": "🎉",
                        "trigger_condition": "查分",
                    },
                    {"func": "功能二"},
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
        self.assertIn(
            "[🎉 插件甲](mqqapi://aio/inlinecmd?command=/help%201&", index_content
        )
        self.assertIn(
            "[🎉 功能一](mqqapi://aio/inlinecmd?command=/help%201%201&",
            detail_content,
        )
        self.assertIn(
            "[功能二](mqqapi://aio/inlinecmd?command=/help%201%202&", detail_content
        )

    def test_router_detail_parameterized_entry_links_to_detail(self) -> None:
        # 有意行为变更（契约 §7.6，CHANGELOG 已声明，防后续误判回归）：
        # v3 禁参数占位直发——command 含 < > 判非法（§3-3）回退 /help N M
        # 详情链接；不做参数剥离、不起第二套命令推导。2026-12-26 IA 变更：
        # 直发/回退消费点由首页移至二级插件页（旧用例名 test_router_index_*，
        # 断言方向不变，渲染入口改插件详情页）。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "转账",
                        "command": "转账 <金额>",
                        "trigger_condition": "转账 <金额> / 转账",
                    },
                ),
            ),
        ]
        content = _md_content(
            gensokyo._render_md_menu(
                infos, gensokyo.HelpRequest(plugin_index=1), config
            )
        )
        self.assertIn(
            "[转账](mqqapi://aio/inlinecmd?command=/help%201%201&", content
        )
        self.assertEqual(_decoded_command(content, "转账"), "/help 1 1")

    def test_router_detail_explicit_command_direct_sends(self) -> None:
        # v3 直发恢复（契约 §4.4；2026-12-26 IA 变更：消费点移二级插件页，
        # 旧用例名 test_router_index_*）：有合法 command 的条目直发 command
        # 字面量（不含 bot 前缀，前缀配置只作用于 help 命令本身）；无 command
        # 条目仍回退详情链接（严格制单开关）。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig(command_prefix="!")
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "上传",
                        "command": "上传成绩",
                        "trigger_condition": "上传成绩 / 导入成绩",
                    },
                    {
                        "func": "绑定",
                        "trigger_condition": "绑定水鱼 / 绑定落雪",
                    },
                ),
            ),
        ]
        content = _md_content(
            gensokyo._render_md_menu(
                infos, gensokyo.HelpRequest(plugin_index=1), config
            )
        )
        self.assertEqual(_decoded_command(content, "上传"), "上传成绩")
        self.assertEqual(_decoded_command(content, "绑定"), "!help 1 2")

    def test_router_detail_label_override_display_name(self) -> None:
        # v3 label：蓝字显示名=label（缺省 func），emoji 前缀口径不变；
        # func 仍是身份键（/help N M 定位与 label 无关）。2026-12-26 IA 变更：
        # 消费点移二级插件页（旧用例名 test_router_index_*）。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {
                        "func": "Manage 接口调用（管理员）",
                        "command": "ma调用",
                        "label": "ma调用",
                        "emoji": "🔧",
                    },
                ),
            ),
        ]
        content = _md_content(
            gensokyo._render_md_menu(
                infos, gensokyo.HelpRequest(plugin_index=1), config
            )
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
        # 反转更新（2026-12-26 一级插件菜单轮，旧用例不删）：首页不再按条目
        # 过滤——无条目插件不再触发空态，插件按钮照常出（其 /help N 详情页含
        # 插件说明回退行，仍可达）；空态只在零插件时出现。旧「窗口内插件全部
        # 无条目→空态」断言随首页功能区移除失效。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [gensokyo.HelpInfo(name="插件甲", pm_data=())]
        content = _md_content(
            gensokyo._render_md_menu(infos, gensokyo.HelpRequest(), config)
        )
        self.assertNotIn(gensokyo.EMPTY_ENTRIES_HINT, content)
        self.assertIn(
            "[插件甲](mqqapi://aio/inlinecmd?command=/help%201&", content
        )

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


class PluginIndexTests(unittest.TestCase):
    """一级插件菜单回归（2026-12-26 用户 IA 裁决，home 申报制废弃）：首页=
    每插件组一条蓝字——help_command 直发 / 兜底映射代报 / /help N 回退三态、
    3/行满行、help_command 非法容错、兜底空串无代报、自定义映射替换默认、
    兜底映射配置解析、分页窗口语义不变。旧 HomeCurationTests（申报组过滤/兜底名单/
    空串全显/非法 home/二级页不受 home 影响）随 home 机制删除，菜单语义由本类接替。
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.package_name = "amia_help_plugin_index_test"
        _load_package(cls.package_name)
        cls.gensokyo = sys.modules[f"{cls.package_name}.gensokyo"]
        cls.config = sys.modules[f"{cls.package_name}.config"]

    @classmethod
    def tearDownClass(cls) -> None:
        _purge_package(cls.package_name)

    def _plugin(self, plugin_id: str, menu_meta: dict) -> SimpleNamespace:
        from nonebot.plugin import PluginMetadata

        return SimpleNamespace(
            id_=plugin_id,
            name=plugin_id,
            module_name=plugin_id,
            metadata=PluginMetadata(
                name=plugin_id,
                description="说明",
                usage="首行说明",
                extra={
                    "menu_meta": {"family": "amia", "group": "测试", **menu_meta},
                    "menu_data": [{"func": "功能", "trigger_condition": "功能"}],
                },
            ),
        )

    def _index(self, infos: list) -> str:
        config = self.config.MarkdownHelpConfig()
        return _md_content(
            self.gensokyo._render_md_menu(infos, self.gensokyo.HelpRequest(), config)
        )

    def test_index_plugin_button_command_resolution(self) -> None:
        # 首页=插件按钮三态（9 组夹具，2026-12-26 一级插件菜单轮）：3 组申报
        # menu_meta.help_command（直发）/ 3 组命中默认兜底映射（代报）/ 3 组
        # 无申报无映射（回退 /help N 详情链接）。3/行满行（9 组=3 行）；无功能
        # 链接、组间无空行（首页本身就是门）。
        gensokyo = self.gensokyo
        plugins = [
            self._plugin("a-direct", {"help_command": "直发词甲"}),
            self._plugin("b-direct", {"help_command": "直发词乙"}),
            self._plugin("c-direct", {"help_command": "直发词丙"}),
            self._plugin("Amia-plugin-economy", {}),
            self._plugin("Amia-plugin-maimaidx", {}),
            self._plugin("Amia-plugin-qbind", {}),
            self._plugin("d-plain", {}),
            self._plugin("e-plain", {}),
            self._plugin("f-plain", {}),
        ]
        with patch.dict(os.environ, {}, clear=True):
            content = self._index(gensokyo.collect_help_infos(plugins))
        # 直发态：help_command 字面量（不含 bot 前缀）。
        self.assertEqual(_decoded_command(content, "a-direct"), "直发词甲")
        self.assertEqual(_decoded_command(content, "b-direct"), "直发词乙")
        self.assertEqual(_decoded_command(content, "c-direct"), "直发词丙")
        # 代报态：默认兜底映射（插件标识=plugin_id，casefold 匹配）。
        self.assertEqual(
            _decoded_command(content, "Amia-plugin-economy"), "经济帮助"
        )
        self.assertEqual(
            _decoded_command(content, "Amia-plugin-maimaidx"), "mai帮助"
        )
        self.assertEqual(
            _decoded_command(content, "Amia-plugin-qbind"), "qbind帮助"
        )
        # 回退态：/help N 详情链接（编号=collect 排序位，与键盘按钮同源）。
        self.assertEqual(_decoded_command(content, "d-plain"), "/help 7")
        self.assertEqual(_decoded_command(content, "e-plain"), "/help 8")
        self.assertEqual(_decoded_command(content, "f-plain"), "/help 9")
        # 3/行满行：9 组=3 行，组间无空行；无功能链接。
        lines = content.splitlines()
        plugin_lines = [line for line in lines if "mqqapi" in line]
        self.assertEqual(len(plugin_lines), 3)
        for line in plugin_lines:
            self.assertEqual(line.count("]("), 3)
        self.assertNotIn("[功能](", content)

    def test_help_command_invalid_falls_back(self) -> None:
        # help_command 非法容错（路由级；E6 形状级见快照测试）：形状校验与条目
        # 级 command 同源（_v3_command：非空单行、禁 <>）——非法→空串→兜底映射
        # 或 /help N 回退，不崩溃。
        gensokyo = self.gensokyo
        plugins = [
            self._plugin("x-placeholder", {"help_command": "帮助 <词>"}),
            self._plugin("x-number", {"help_command": 123}),
            self._plugin("x-empty", {"help_command": ""}),
            self._plugin("Amia-plugin-economy", {"help_command": "帮助 <词>"}),
        ]
        with patch.dict(os.environ, {}, clear=True):
            content = self._index(gensokyo.collect_help_infos(plugins))
        # 排序：Amia-plugin-economy(1) < x-empty(2) < x-number(3) < x-placeholder(4)。
        # 非法 help_command 的 economy 仍走兜底映射代报；其余回退 /help N。
        self.assertEqual(
            _decoded_command(content, "Amia-plugin-economy"), "经济帮助"
        )
        self.assertEqual(_decoded_command(content, "x-empty"), "/help 2")
        self.assertEqual(_decoded_command(content, "x-number"), "/help 3")
        self.assertEqual(_decoded_command(content, "x-placeholder"), "/help 4")

    def test_fallback_mapping_empty_string(self) -> None:
        # 兜底映射显式空串（含纯空白）=无代报：默认映射命中的插件也回退
        # /help N 详情链接（与旧 home 兜底「空串=全显」语义不同，IA 裁决）。
        gensokyo = self.gensokyo
        plugins = [self._plugin("Amia-plugin-economy", {})]
        for raw in ("", "   "):
            with patch.dict(
                os.environ, {"AMIA_HELP_PLUGIN_HELP_FALLBACK": raw}, clear=True
            ):
                content = self._index(gensokyo.collect_help_infos(plugins))
            self.assertEqual(
                _decoded_command(content, "Amia-plugin-economy"),
                "/help 1",
                msg=f"raw={raw!r}",
            )

    def test_fallback_mapping_custom_replaces_default(self) -> None:
        # 自定义映射端到端（夹具级，与三态/空串用例同口径）：显式设置
        # AMIA_HELP_PLUGIN_HELP_FALLBACK 非空时整体替换默认映射——命中插件代报
        # 自定义帮助词，命中默认映射但不在自定义映射的插件回退 /help N（不叠加）。
        gensokyo = self.gensokyo
        plugins = [
            self._plugin("Amia-plugin-economy", {}),
            self._plugin("Amia-plugin-maimaidx", {}),
            self._plugin("d-plain", {}),
        ]
        with patch.dict(
            os.environ,
            {"AMIA_HELP_PLUGIN_HELP_FALLBACK": "amia-plugin-economy:自定义经济词"},
            clear=True,
        ):
            content = self._index(gensokyo.collect_help_infos(plugins))
        # 命中：自定义词替换默认「经济帮助」（标识 casefold 匹配，economy 排序位 1）。
        self.assertEqual(
            _decoded_command(content, "Amia-plugin-economy"), "自定义经济词"
        )
        self.assertNotIn("经济帮助", content)
        # 不在自定义映射：maimaidx（默认映射命中者）回退 /help 2，d-plain /help 3。
        self.assertEqual(_decoded_command(content, "Amia-plugin-maimaidx"), "/help 2")
        self.assertEqual(_decoded_command(content, "d-plain"), "/help 3")

    def test_plugin_help_fallback_config_parsing(self) -> None:
        config = self.config
        with patch.dict(os.environ, {}, clear=True):
            default = config.plugin_help_fallbacks()
        # 钉完整默认映射；标识 casefold（与 _md_plugin_link 匹配口径一致），
        # 帮助词原样（直发词面）。
        self.assertEqual(
            default,
            {
                "amia-plugin-economy": "经济帮助",
                "amia-plugin-maimaidx": "mai帮助",
                "amia-plugin-qbind": "qbind帮助",
            },
        )
        # 缺标识/缺帮助词/无冒号条目跳过；空白折叠（帮助词按首个冒号切分）。
        with patch.dict(
            os.environ,
            {"AMIA_HELP_PLUGIN_HELP_FALLBACK": " 甲 : 甲词 ,, 乙:乙词, 无冒号 "},
            clear=True,
        ):
            self.assertEqual(
                config.plugin_help_fallbacks(), {"甲": "甲词", "乙": "乙词"}
            )

    def test_pagination_window_unchanged(self) -> None:
        # 分页机制保留（窗口语义不变）：13 组 → 12+1 两页，页码行与翻页蓝字
        # 同键盘口径；插件级窗口仍 _page_window（button_page_size 默认 12）。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [
            gensokyo.HelpInfo(name=f"插件{i:02d}", plugin_id=f"p{i:02d}")
            for i in range(1, 14)
        ]
        first = _md_content(
            gensokyo._render_md_menu(infos, gensokyo.HelpRequest(), config)
        )
        self.assertIn("第 1 / 2 页 · 共 13 项", first)
        self.assertEqual(_decoded_command(first, "下一页"), "/help --page 2")
        self.assertEqual(first.count("]("), 13)  # 12 插件按钮 + 下一页
        second = _md_content(
            gensokyo._render_md_menu(infos, gensokyo.HelpRequest(page=2), config)
        )
        self.assertIn("第 2 / 2 页 · 共 13 项", second)
        self.assertEqual(_decoded_command(second, "上一页"), "/help --page 1")
        self.assertEqual(second.count("]("), 2)  # 插件13 + 上一页
        self.assertIn(
            "[插件13](mqqapi://aio/inlinecmd?command=/help%2013&enter=&reply=)",
            second,
        )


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
