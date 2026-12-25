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

    def test_index_md_groups_functions_with_line_chunking(self) -> None:
        md_menu = self.md_menu
        groups = [
            md_menu.MenuGroup(
                label="插件甲",
                emoji="🎉",
                command="/help 1",
                links=tuple(
                    md_menu.MenuLink(f"功能{i}", f"/help 1 {i}") for i in range(1, 7)
                ),
            ),
            md_menu.MenuGroup(label="插件乙", emoji="", command="/help 2"),
        ]
        text = md_menu.build_index_md(
            title="标题行",
            command_prefix="/",
            groups=groups,
            page=1,
            total_pages=1,
            total=2,
        )
        lines = text.splitlines()
        self.assertEqual(lines[0], "标题行")
        self.assertIn(md_menu.BLUE_LINKS_HINT, text)
        self.assertIn("还可以：在聊天框中输入 / 来使用（输入斜杠）", text)
        self.assertIn("[🎉 插件甲](mqqapi://aio/inlinecmd?command=/help%201&", text)
        self.assertIn("[插件乙](mqqapi://aio/inlinecmd?command=/help%202&", text)
        func_lines = [
            line for line in lines if "功能" in line and "mqqapi" in line
        ]
        self.assertEqual(len(func_lines), 2)
        self.assertEqual(func_lines[0].count("]("), md_menu.MD_LINKS_PER_LINE)
        self.assertEqual(func_lines[1].count("]("), 2)
        self.assertIn(" | ", func_lines[0])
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
            gensokyo.HelpInfo(name="插件乙", pm_data=({"func": "功能二"},)),
        ]

    def test_router_reuses_command_derivation_with_prefix(self) -> None:
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig(command_prefix="!")
        message = gensokyo._render_md_menu(
            self._infos(), gensokyo.HelpRequest(), config
        )
        self.assertEqual(message[0].type, "markdown")
        content = _md_content(message)
        self.assertIn("[插件甲](mqqapi://aio/inlinecmd?command=%21help%201&", content)
        self.assertIn(
            "[功能一](mqqapi://aio/inlinecmd?command=%21help%201%201&", content
        )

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
        self.assertTrue(func_content.startswith("功能详情：功能一"))
        self.assertIn("发送「查分」看 b50", func_content)
        self.assertIn("发送：查分 / minfo", func_content)
        self.assertIn(
            "[返回插件](mqqapi://aio/inlinecmd?command=/help%201&", func_content
        )
        self.assertIn("[回到首页](mqqapi://aio/inlinecmd?command=/help&", func_content)

    def test_router_function_link_includes_emoji(self) -> None:
        # 审查 Major：功能链接 label 缺 emoji（emoji 只进了组头）。
        # 有 emoji 时 label 带「emoji 名称」，无 emoji 保持纯名；净化不吞 emoji。
        gensokyo = self.gensokyo
        config = self.config.MarkdownHelpConfig()
        infos = [
            gensokyo.HelpInfo(
                name="插件甲",
                pm_data=(
                    {"func": "功能一", "emoji": "🎉", "trigger_condition": "查分"},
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
        for content in (index_content, detail_content):
            self.assertIn(
                "[🎉 功能一](mqqapi://aio/inlinecmd?command=/help%201%201&", content
            )
            self.assertIn(
                "[功能二](mqqapi://aio/inlinecmd?command=/help%201%202&", content
            )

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
        markdown = (
            "[查分](mqqapi://aio/inlinecmd?command=/help%203%201&enter=&reply=)"
            " 与 [下一页](mqqapi://aio/inlinecmd?command=/help%20--page%202&"
            "enter=&reply=)"
        )
        text = self.compat.strip_markdown(markdown)
        self.assertIn("查分：/help 3 1", text)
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
