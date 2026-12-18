import asyncio
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from config import (
    DEFAULT_FOOTER_TEXT,
    prefix_enabled,
    render_footer_text,
    render_group_link,
    render_prefix_text,
)


class HelpTests(unittest.TestCase):
    def test_footer_text_defaults_to_requested_branding_and_is_configurable(
        self,
    ) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(render_footer_text(), DEFAULT_FOOTER_TEXT)
        with patch.dict(
            os.environ,
            {"AMIA_HELP_FOOTER_TEXT": "Custom footer"},
            clear=False,
        ):
            self.assertEqual(render_footer_text(), "Custom footer")

    def test_prefix_text_is_configurable(self) -> None:
        with patch.dict(
            os.environ,
            {
                "AMIA_HELP_PREFIX_TEXT": "Amia help",
                "AMIA_HELP_DOCS_URL": "https://help.example.test",
                "AMIA_HELP_GROUP_URL": "https://group.example.test/invite",
                "AMIA_HELP_QBIND_TEXT": "",
                "AMIA_HELP_GROUP_ID": "12345",
            },
            clear=False,
        ):
            self.assertTrue(prefix_enabled())
            self.assertEqual(
                render_prefix_text(),
                "Amia help\n"
                "帮助文档：https://help.example.test\n"
                "官方群：[加入官方群](https://group.example.test/invite)\n"
                "[如何允许Bot主动发消息](https://help.mizuki.top/active-messaging)\n"
                "[反馈提交](https://wrdzgzs2024.feishu.cn/share/base/form/shrcnAK9hJGLF40ga1frnQo7XLg)\n"
                "交流群：12345",
            )
            self.assertEqual(
                render_group_link(),
                "官方群：[加入官方群](https://group.example.test/invite)",
            )
            self.assertNotIn(
                "官方群",
                render_prefix_text(include_group=False),
            )

    def test_plugin_loads_without_picmenu_dependency(self) -> None:
        import nonebot

        nonebot.init()
        package_name = "amia_help_text_only"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            self.assertEqual(module.image_help_menu.priority, 0)
            self.assertTrue(module.image_help_menu.block)
            self.assertNotIn("nonebot_plugin_picmenu_next", sys.modules)
            self.assertNotIn("PICMENU", module.__dict__)
        finally:
            sys.modules.pop(package_name, None)
            sys.modules.pop(f"{package_name}.config", None)

    def test_renderer_restarts_and_retries_after_screenshot_failure(self) -> None:
        import nonebot

        nonebot.init()
        package_name = "amia_help_renderer_retry_test"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            gensokyo = sys.modules[f"{package_name}.gensokyo"]

            class FakeApplication:
                def __init__(self, owner: "FakeHtmlRender") -> None:
                    self.owner = owner

                async def aclose(self) -> None:
                    self.owner.close_calls += 1

            class FakeHtmlRender:
                def __init__(self) -> None:
                    self.calls: list[dict[str, object]] = []
                    self.close_calls = 0
                    self.set_default_application_calls: list[object] = []
                    self.application = FakeApplication(self)

                async def render_template(
                    self,
                    template_path: str,
                    *,
                    template_name: str,
                    variables: object,
                    device_pixel_ratio: float | None = None,
                    timeout_seconds: float | None = None,
                    **kwargs: object,
                ) -> bytes:
                    self.calls.append(
                        {
                            "template_path": template_path,
                            "template_name": template_name,
                            "variables": variables,
                            "device_pixel_ratio": device_pixel_ratio,
                            "timeout_seconds": timeout_seconds,
                            **kwargs,
                        }
                    )
                    if len(self.calls) == 1:
                        raise RuntimeError
                    return b"rendered-after-retry"

                def get_default_application(self) -> FakeApplication:
                    return self.application

                def set_default_application(self, application: object) -> None:
                    self.set_default_application_calls.append(application)

            fake = FakeHtmlRender()
            with patch("nonebot.require", return_value=fake):
                rendered = asyncio.run(
                    gensokyo._render_template(mode="index", entries=[])
                )

            self.assertEqual(rendered, b"rendered-after-retry")
            self.assertEqual(fake.close_calls, 1)
            self.assertEqual(fake.set_default_application_calls, [None])
            self.assertEqual(fake.calls[0]["template_path"], gensokyo.TEMPLATE_PATH)
            self.assertEqual(fake.calls[0]["template_name"], "help.html")
            self.assertEqual(fake.calls[0]["variables"], {"mode": "index", "entries": []})
            self.assertNotIn("pages", fake.calls[0])
            self.assertEqual(fake.calls[1]["device_pixel_ratio"], 1.0)
            self.assertEqual(fake.calls[1]["timeout_seconds"], 60.0)
        finally:
            for name in list(sys.modules):
                if name == package_name or name.startswith(f"{package_name}."):
                    sys.modules.pop(name, None)

    def test_renderer_reraises_and_cleans_up_after_retry_failure(self) -> None:
        import nonebot

        nonebot.init()
        package_name = "amia_help_renderer_retry_failure_test"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            gensokyo = sys.modules[f"{package_name}.gensokyo"]
            first_error = RuntimeError("initial render failed")
            retry_error = RuntimeError("retry render failed")

            class FakeApplication:
                def __init__(self, owner: "FakeHtmlRender") -> None:
                    self.owner = owner

                async def aclose(self) -> None:
                    self.owner.close_calls += 1

            class FakeHtmlRender:
                def __init__(self) -> None:
                    self.calls: list[dict[str, object]] = []
                    self.close_calls = 0
                    self.set_default_application_calls: list[object] = []
                    self.application = FakeApplication(self)

                async def render_template(
                    self,
                    template_path: str,
                    *,
                    template_name: str,
                    variables: object,
                    device_pixel_ratio: float | None = None,
                    timeout_seconds: float | None = None,
                    **kwargs: object,
                ) -> bytes:
                    self.calls.append(
                        {
                            "template_path": template_path,
                            "template_name": template_name,
                            "variables": variables,
                            "device_pixel_ratio": device_pixel_ratio,
                            "timeout_seconds": timeout_seconds,
                            **kwargs,
                        }
                    )
                    if len(self.calls) == 1:
                        raise first_error
                    raise retry_error

                def get_default_application(self) -> FakeApplication:
                    return self.application

                def set_default_application(self, application: object) -> None:
                    self.set_default_application_calls.append(application)

            fake = FakeHtmlRender()
            with patch("nonebot.require", return_value=fake):
                with self.assertRaises(RuntimeError) as raised:
                    asyncio.run(gensokyo._render_template(mode="index", entries=[]))

            self.assertIs(raised.exception, retry_error)
            self.assertEqual(fake.close_calls, 2)
            self.assertEqual(len(fake.set_default_application_calls), 2)
            self.assertEqual(fake.set_default_application_calls, [None, None])
        finally:
            for name in list(sys.modules):
                if name == package_name or name.startswith(f"{package_name}."):
                    sys.modules.pop(name, None)

    def test_renderer_uses_template_to_pic_when_render_template_absent(self) -> None:
        import nonebot

        nonebot.init()
        package_name = "amia_help_legacy_render_test"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            gensokyo = sys.modules[f"{package_name}.gensokyo"]

            class LegacyHtmlRender:
                def __init__(self) -> None:
                    self.calls: list[tuple[str, str, dict[str, object]]] = []

                async def template_to_pic(
                    self,
                    template_path: str,
                    template_name: str,
                    templates: dict[str, object],
                ) -> bytes:
                    self.calls.append((template_path, template_name, templates))
                    if len(self.calls) == 1:
                        raise RuntimeError
                    return b"legacy-rendered"

                async def shutdown_browser(self) -> None:
                    return None

            fake = LegacyHtmlRender()
            with patch("nonebot.require", return_value=fake):
                rendered = asyncio.run(
                    gensokyo._render_template(mode="index", entries=[])
                )
            self.assertEqual(rendered, b"legacy-rendered")
            self.assertEqual(len(fake.calls), 2)
            self.assertEqual(fake.calls[1][0], gensokyo.TEMPLATE_PATH)
            self.assertEqual(fake.calls[1][1], "help.html")
            self.assertEqual(
                fake.calls[1][2], {"mode": "index", "entries": []}
            )
        finally:
            for name in list(sys.modules):
                if name == package_name or name.startswith(f"{package_name}."):
                    sys.modules.pop(name, None)

    def test_renderer_raises_when_no_htmlrender_entry_exists(self) -> None:
        import nonebot

        nonebot.init()
        package_name = "amia_help_no_render_entry_test"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            gensokyo = sys.modules[f"{package_name}.gensokyo"]
            with (
                patch("nonebot.require", return_value=SimpleNamespace()),
                self.assertRaises(RuntimeError),
            ):
                asyncio.run(gensokyo._render_template(mode="index", entries=[]))
        finally:
            for name in list(sys.modules):
                if name == package_name or name.startswith(f"{package_name}."):
                    sys.modules.pop(name, None)

    def test_gensokyo_probe_accepts_both_response_shapes_and_retries(self) -> None:
        import nonebot

        nonebot.init()
        package_name = "amia_help_gensokyo_probe_test"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            gensokyo = sys.modules[f"{package_name}.gensokyo"]

            class FakeAdapter:
                __module__ = "nonebot.adapters.onebot.v11.test"

            class FakeBot:
                adapter = FakeAdapter()
                self_id = "probe-bot"

                def __init__(self) -> None:
                    self.calls = 0
                    self.response: object = None

                async def call_api(self, _api: str) -> object:
                    self.calls += 1
                    if self.response is RuntimeError:
                        raise RuntimeError
                    return self.response

            bot = FakeBot()
            gensokyo._VERSION_CACHE.clear()
            with patch.dict(
                os.environ,
                {"AMIA_HELP_MARKDOWN_MODE": "auto"},
                clear=False,
            ):
                bot.response = RuntimeError
                self.assertFalse(asyncio.run(gensokyo.is_gensokyo_bot(bot)))
                bot.response = {"data": {"app_name": "gensokyo"}}
                self.assertTrue(asyncio.run(gensokyo.is_gensokyo_bot(bot)))
                self.assertEqual(bot.calls, 2)

                bot.self_id = "raw-data-bot"
                bot.response = {"app_name": "gensokyo"}
                self.assertTrue(asyncio.run(gensokyo.is_gensokyo_bot(bot)))

                class WrappedAdapter:
                    __module__ = "custom.gensokyo_wrapper"

                forced_bot = FakeBot()
                forced_bot.adapter = WrappedAdapter()
                forced_bot.self_id = "forced-markdown-bot"
                with patch.dict(
                    os.environ,
                    {"AMIA_HELP_MARKDOWN_MODE": "on"},
                    clear=False,
                ):
                    gensokyo._VERSION_CACHE.clear()
                    self.assertTrue(
                        asyncio.run(gensokyo.is_gensokyo_bot(forced_bot))
                    )
                    self.assertEqual(forced_bot.calls, 0)
        finally:
            for name in list(sys.modules):
                if name == package_name or name.startswith(f"{package_name}."):
                    sys.modules.pop(name, None)

    def test_upload_failure_keeps_help_image_text_and_keyboard_in_one_markdown(self) -> None:
        import nonebot

        nonebot.init()
        package_name = "amia_help_local_markdown_fallback_test"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            gensokyo = sys.modules[f"{package_name}.gensokyo"]

            async def fake_is_gensokyo_bot(_bot: object) -> bool:
                return True

            async def fake_upload_image(
                _raw: bytes,
                _config: object,
            ) -> object:
                return None

            rows = [
                [
                    {
                        "render_data": {"label": "经济"},
                        "action": {"data": "/help 1"},
                    }
                ]
            ]
            with (
                patch.object(gensokyo, "is_gensokyo_bot", fake_is_gensokyo_bot),
                patch.object(gensokyo, "upload_image", fake_upload_image),
                patch.object(
                    gensokyo,
                    "_persist_local_markdown_image",
                    return_value=("file:///C:/temp/amia-help.png", 810, 540),
                ),
            ):
                message = asyncio.run(
                    gensokyo._render_card(
                        SimpleNamespace(),
                        b"rendered-image",
                        title="帮助菜单",
                        window=gensokyo.PageWindow(
                            page=1,
                            total_pages=1,
                            start=0,
                            end=1,
                            valid=True,
                        ),
                        total=1,
                        rows=rows,
                        include_prefix=True,
                    )
                )

            self.assertEqual([segment.type for segment in message], ["markdown"])
            card = message[0].data["data"]
            content = card["markdown"]["content"]
            self.assertIn("file:///C:/temp/amia-help.png", content)
            self.assertIn("#810px #540px", content)
            self.assertEqual(
                card["keyboard"]["content"]["rows"][0]["buttons"][0]["action"][
                    "data"
                ],
                "/help 1",
            )
        finally:
            for name in list(sys.modules):
                if name == package_name or name.startswith(f"{package_name}."):
                    sys.modules.pop(name, None)

    def test_index_and_detail_buttons_are_paged(self) -> None:  # noqa: PLR0915
        import nonebot

        nonebot.init()
        package_name = "amia_help_paging_test"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            gensokyo = sys.modules[f"{package_name}.gensokyo"]
            infos = [SimpleNamespace(name=f"插件 {index}") for index in range(1, 42)]
            rows, window = gensokyo.build_index_keyboard(infos, 1)
            buttons = [button for row in rows for button in row]
            self.assertEqual(window.total_pages, 4)
            self.assertEqual(buttons[0]["action"]["data"], "/help 1")
            self.assertEqual(buttons[-1]["action"]["data"], "/help --page 2")
            self.assertEqual(
                gensokyo.parse_page_request("3 --page 2"),
                gensokyo.PageRequest("3", 2),
            )
            self.assertEqual(
                gensokyo.parse_help_request("3 2"),
                gensokyo.HelpRequest(plugin_index=3, function_index=2),
            )
            info = SimpleNamespace(
                pm_data=[
                    SimpleNamespace(func=f"功能 {index}") for index in range(1, 22)
                ]
            )
            detail_rows, detail_window = gensokyo.build_detail_keyboard(info, 2, 1)
            detail_buttons = [button for row in detail_rows for button in row]
            self.assertEqual(detail_window.total_pages, 2)
            self.assertEqual(detail_buttons[0]["action"]["data"], "/help 3 1")
            self.assertIn(
                "/help 3 --page 2",
                [button["action"]["data"] for button in detail_buttons],
            )

            for count, expected_pages in ((0, 1), (1, 1), (12, 1), (13, 2), (25, 3)):
                current_infos = [
                    SimpleNamespace(name=f"动态插件 {index}")
                    for index in range(1, count + 1)
                ]
                current_rows, current_window = gensokyo.build_index_keyboard(
                    current_infos,
                    1,
                )
                current_buttons = [
                    button for row in current_rows for button in row
                ]
                self.assertEqual(current_window.total_pages, expected_pages)
                self.assertEqual(
                    len(
                        [
                            button
                            for button in current_buttons
                            if button["id"].startswith("plugin-")
                        ]
                    ),
                    min(count, 12),
                )
                self.assertEqual(
                    len({button["id"] for button in current_buttons}),
                    len(current_buttons),
                )
                if expected_pages > 1:
                    self.assertIn(
                        "/help --page 2",
                        [button["action"]["data"] for button in current_buttons],
                    )
                    last_rows, last_window = gensokyo.build_index_keyboard(
                        current_infos,
                        expected_pages,
                    )
                    last_buttons = [
                        button for row in last_rows for button in row
                    ]
                    self.assertEqual(last_window.page, expected_pages)
                    self.assertIn(
                        "/help --page 1",
                        [button["action"]["data"] for button in last_buttons],
                    )

            async def fake_is_gensokyo_bot(_bot: object) -> bool:
                return True

            async def fake_upload_image(
                _raw: bytes,
                _config: object,
            ) -> object:
                return gensokyo.UploadedImage(
                    url="https://cdn.example.test/help.png",
                    width=810,
                    height=540,
                )

            with (
                patch.dict(
                    os.environ,
                    {"AMIA_HELP_GROUP_URL": "https://group.example.test/invite"},
                    clear=False,
                ),
                patch.object(gensokyo, "is_gensokyo_bot", fake_is_gensokyo_bot),
                patch.object(gensokyo, "upload_image", fake_upload_image),
            ):
                message = asyncio.run(
                    gensokyo._render_card(
                        SimpleNamespace(),
                        b"rendered-image",
                        title="帮助菜单",
                        window=window,
                        total=len(infos),
                        rows=rows,
                        include_prefix=True,
                    )
                )
            self.assertEqual(message[0].type, "markdown")
            card = message[0].data["data"]
            card_content = card["markdown"]["content"]
            self.assertIn(
                "https://cdn.example.test/help.png", card_content
            )
            self.assertLess(
                card_content.index("官方网站"), card_content.index("官方群")
            )
            self.assertLess(card_content.index("官方群"), card_content.index("第 "))
            self.assertLess(
                card_content.index("官方群"),
                card_content.index("如何允许Bot主动发消息"),
            )
            self.assertLess(
                card_content.index("如何允许Bot主动发消息"),
                card_content.index("第 "),
            )
            self.assertLess(
                card_content.index("如何允许Bot主动发消息"),
                card_content.index("反馈提交"),
            )
            self.assertLess(
                card_content.index("反馈提交"),
                card_content.index("第 "),
            )
            self.assertEqual(card_content.count("加入官方群"), 1)
            self.assertNotIn(
                "按钮命令（键盘不可用时发送）", card_content
            )
            self.assertNotIn("插件 1：/help 1", card_content)
            self.assertEqual(len(card["keyboard"]["content"]["rows"]), len(rows))
            self.assertEqual(
                card["keyboard"]["content"]["rows"][0]["buttons"][0]["action"][
                    "unsupport_tips"
                ],
                "请手动发送：/help 1",
            )

            captured: dict[str, object] = {}

            async def fake_render_template(**templates: object) -> bytes:
                captured.update(templates)
                return b"rendered"

            with patch.object(gensokyo, "_render_template", fake_render_template):
                rendered = asyncio.run(
                    gensokyo.render_index_image(
                        infos,
                        window,
                        gensokyo.MarkdownHelpConfig(),
                    )
                )
            self.assertEqual(rendered, b"rendered")
            self.assertEqual(captured["footer_text"], DEFAULT_FOOTER_TEXT)
        finally:
            for name in list(sys.modules):
                if name == package_name or name.startswith(f"{package_name}."):
                    sys.modules.pop(name, None)

    def test_plugin_metadata_entries_are_collected(self) -> None:
        import nonebot
        from nonebot.plugin import PluginMetadata

        nonebot.init()
        package_name = "amia_help_collect_test"
        spec = importlib.util.spec_from_file_location(
            package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[package_name] = module
        try:
            spec.loader.exec_module(module)
            gensokyo = sys.modules[f"{package_name}.gensokyo"]
            plugin = SimpleNamespace(
                name="economy",
                module_name="economy",
                metadata=PluginMetadata(
                    name="Amia Economy",
                    description="经济功能",
                    usage="签到\n商城",
                    extra={
                        "menu_meta": {"family": "amia", "group": "经济"},
                        "menu_data": [
                            {
                                "func": "签到",
                                "trigger_condition": "签到",
                                "brief_des": "每日签到",
                            }
                        ]
                    },
                ),
            )
            infos = gensokyo.collect_help_infos([plugin])
            self.assertEqual(len(infos), 1)
            self.assertEqual(infos[0].name, "Amia Economy")
            self.assertEqual(infos[0].pm_data[0]["func"], "签到")
            self.assertNotIn("nonebot_plugin_picmenu_next", sys.modules)

            hidden_plugin = SimpleNamespace(
                name="selective",
                module_name="selective",
                metadata=PluginMetadata(
                    name="Selective Plugin",
                    description="条目级隐藏",
                    usage="说明",
                    extra={
                        "menu_meta": {"family": "amia", "group": "测试"},
                        "menu_data": [
                            {
                                "func": "隐藏条目",
                                "trigger_condition": "隐藏",
                                "pmn_hidden": True,
                            },
                            {
                                "func": "保留功能",
                                "trigger_condition": "保留功能",
                            },
                        ]
                    },
                ),
            )
            hidden_infos = gensokyo.collect_help_infos([hidden_plugin])
            self.assertEqual(
                [item["func"] for item in hidden_infos[0].pm_data],
                ["保留功能"],
            )

            # 插件级排除键双读：SPEC-9.2 逐字键 hide_from_menu 与旧键 menu_ignore。
            for hidden_key in ("hide_from_menu", "menu_ignore"):
                extra = {
                    "menu_meta": {"family": "amia", "group": "测试"},
                    "menu_data": [{"func": "可见条目"}],
                }
                extra[hidden_key] = True
                excluded = SimpleNamespace(
                    name="excluded",
                    module_name="excluded",
                    metadata=PluginMetadata(
                        name="Excluded Plugin",
                        description="排除",
                        usage="说明",
                        extra=extra,
                    ),
                )
                self.assertEqual(
                    gensokyo.collect_help_infos([excluded]),
                    [],
                    msg=f"排除键 {hidden_key} 未生效",
                )

            # 闸已上线（T3）：未带 menu_meta 的插件整员出局，含说明行 fallback；
            # 带生态标但未注册 menu_data 的自家插件仍保留一行说明 fallback。
            unmarked = SimpleNamespace(
                name="unmarked",
                module_name="unmarked",
                metadata=PluginMetadata(
                    name="无标记者",
                    description="仅 description",
                    usage="",
                    extra={},
                ),
            )
            self.assertEqual(gensokyo.collect_help_infos([unmarked]), [])
            marked_bare = SimpleNamespace(
                name="amia-bare",
                module_name="amia_bare",
                metadata=PluginMetadata(
                    name="有标无条目",
                    description="有生态标记、未注册条目",
                    usage="首行说明",
                    extra={"menu_meta": {"family": "amia", "group": "测试"}},
                ),
            )
            bare_infos = gensokyo.collect_help_infos([marked_bare])
            self.assertEqual(len(bare_infos), 1)
            self.assertEqual(bare_infos[0].pm_data[0]["func"], "插件说明")
        finally:
            for name in list(sys.modules):
                if name == package_name or name.startswith(f"{package_name}."):
                    sys.modules.pop(name, None)


if __name__ == "__main__":
    unittest.main()
