"""menu_data schema v2 + 视觉重做回归（人话行/表情行/发送行 + md 卡片摘要）。

覆盖 brief 第 3 项的两条硬口径：
- human 缺失回退 desc（旧条目不炸）：normalise/template/md 摘要三处断言；
- 新模板关键结构：1280 容器、oklch(17%) 底、hue260、≤2 字体族、
  prefers-reduced-motion、persona/meta/footer 行、human→desc 回退分支。

schema v3（2026-12-25 消费端）：command/label/order 独立读取与形状容错、
显式 command 直发词、order 组内稳定排序（用例见 SchemaV2Tests）。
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


def _entry(**overrides: object) -> dict:
    base = {
        "func": "群成员通知开关",
        "trigger_method": "指令",
        "trigger_condition": (
            "开启入群通知 / 关闭入群通知 / 开启退群通知 / 关闭退群通知"
        ),
        "brief_des": "开关本群的入群欢迎与退群提醒",
        "detail_des": "四条文本命令按群独立开关",
    }
    base.update(overrides)
    return base


class SchemaV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import nonebot

        nonebot.init()
        cls.package_name = "amia_help_schema_v2_test"
        spec = importlib.util.spec_from_file_location(
            cls.package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[cls.package_name] = module
        spec.loader.exec_module(module)
        cls.gensokyo = sys.modules[f"{cls.package_name}.gensokyo"]

    @classmethod
    def tearDownClass(cls) -> None:
        for name in list(sys.modules):
            if name == cls.package_name or name.startswith(cls.package_name + "."):
                sys.modules.pop(name, None)

    def test_new_keys_pass_through(self) -> None:
        normalised = self.gensokyo._normalise_function(
            _entry(human="发「开启入群通知」即可开关欢迎", emoji="🎉")
        )
        self.assertEqual(normalised["human"], "发「开启入群通知」即可开关欢迎")
        self.assertEqual(normalised["emoji"], "🎉")
        self.assertEqual(len(normalised["words"]), 4)

    def test_v2_literal_spelling_accepted(self) -> None:
        # 逐字契约形：{name, words[], desc, human?, emoji?}
        normalised = self.gensokyo._normalise_function(
            {
                "name": "点歌",
                "words": ["点歌 周杰伦", "我要听歌"],
                "desc": "按歌名点舞萌曲目",
                "human": "发送「点歌 歌名」点一首歌",
                "emoji": "🎵",
            }
        )
        self.assertEqual(normalised["func"], "点歌")
        self.assertEqual(normalised["words"], ("点歌 周杰伦", "我要听歌"))
        self.assertEqual(normalised["brief_des"], "按歌名点舞萌曲目")
        self.assertEqual(normalised["human"], "发送「点歌 歌名」点一首歌")
        self.assertEqual(normalised["emoji"], "🎵")

    def test_legacy_entry_does_not_break(self) -> None:
        # human/emoji 缺失：回退 desc、无表情，旧条目照常成行。
        normalised = self.gensokyo._normalise_function(_entry())
        self.assertEqual(normalised["human"], "")
        self.assertEqual(normalised["emoji"], "")
        entry = self.gensokyo._template_function(normalised)
        self.assertEqual(entry["human"], "")
        self.assertEqual(
            entry["desc"],
            "开关本群的入群欢迎与退群提醒",
        )

    def test_words_line_forms(self) -> None:
        entry = self.gensokyo._template_function(_entry())
        # 人话行：删罗列枚举，多命令只报主命令（词面首词）。
        self.assertEqual(
            entry["words_line"],
            "发 开启入群通知 就行，大小写随意，我都认。",
        )
        short = self.gensokyo._template_function(
            _entry(trigger_condition="查分 / 跑分")
        )
        self.assertEqual(short["words_line"], "发 查分 就行，大小写随意，我都认。")
        single = self.gensokyo._template_function(_entry(trigger_condition="查分"))
        self.assertEqual(single["words_line"], "")
        none = self.gensokyo._template_function(_entry(trigger_condition=""))
        self.assertEqual(none["words_line"], "")

    def test_text_folds_forgeable_lines(self) -> None:
        # 审查 Minor-2：md 摘要/_text 路径全串折叠，伪造列表行/标题出局。
        gensokyo = self.gensokyo
        self.assertEqual(gensokyo._text("a\n b  c\r\nd"), "a b c d")
        self.assertEqual(gensokyo._text(None, "fallback"), "fallback")
        lines = gensokyo._entry_digest_lines(
            [
                _entry(
                    func="伪\n- # 造行",
                    human="h`tick`\n- [x](javascript:1)",
                    emoji="🎯",
                )
            ]
        )
        self.assertEqual(len(lines), 1)
        self.assertNotIn("\n", lines[0])
        self.assertEqual(gensokyo._entry_words({"words": ["甲\n乙"]}, ""), ("甲 乙",))

    def test_fallback_entry_shape_symmetry(self) -> None:
        # 审查 Nit：说明行回退条目与 _normalise_function 输出 shape 对称。
        from nonebot.plugin import PluginMetadata

        plugin = SimpleNamespace(
            name="bare",
            module_name="bare",
            metadata=PluginMetadata(
                name="裸插件",
                description="说明",
                usage="首行",
                extra={"menu_meta": {"family": "amia", "group": "测试"}},
            ),
        )
        infos = self.gensokyo.collect_help_infos([plugin])
        entry = infos[0].pm_data[0]
        for key in ("words", "human", "emoji", "command", "label", "order"):
            self.assertIn(key, entry)
        self.assertEqual(entry["words"], ())
        self.assertEqual(entry["human"], "")
        self.assertEqual(entry["emoji"], "")
        self.assertEqual(entry["command"], "")
        self.assertEqual(entry["label"], "")
        self.assertIsNone(entry["order"])

    def test_v3_keys_read_independently_of_alias_chain(self) -> None:
        """schema v3：command/label/order 独立键读取（契约 §2），旧别名链一字不变。"""
        gensokyo = self.gensokyo
        normalised = gensokyo._normalise_function(
            _entry(command="上传成绩", label="自定义名", order=2)
        )
        self.assertEqual(normalised["command"], "上传成绩")
        self.assertEqual(normalised["label"], "自定义名")
        self.assertEqual(normalised["order"], 2)
        # 旧形态条目（只有 command 无 trigger_condition）：condition=command
        # 旧行为保持，同词再进直发（契约 §2：同词无害）。
        legacy = gensokyo._normalise_function({"func": "旧形", "command": "旧词"})
        self.assertEqual(legacy["trigger_condition"], "旧词")
        self.assertEqual(legacy["command"], "旧词")
        # trigger_condition 优先于 command 别名：v3 显式 command 不挤占词面。
        both = gensokyo._normalise_function(
            {"func": "双键", "trigger_condition": "绑定 / 解绑", "command": "绑定"}
        )
        self.assertEqual(both["trigger_condition"], "绑定 / 解绑")
        self.assertEqual(both["command"], "绑定")

    def test_v3_template_command_and_label_defaults(self) -> None:
        # v3 口径（接替旧 main_command=words[0] 断言，旧断言已随 945b869 死代码
        # 清理移除）：command 显式直发词（校验不过为空串 → md 回退详情链接）；
        # label 缺省 func；words_line 人话行保持词面口径不变。
        gensokyo = self.gensokyo
        with_command = gensokyo._template_function(
            gensokyo._normalise_function(_entry(command="上传成绩"))
        )
        self.assertEqual(with_command["command"], "上传成绩")
        without = gensokyo._template_function(gensokyo._normalise_function(_entry()))
        self.assertEqual(without["command"], "")
        self.assertEqual(without["label"], "群成员通知开关")
        labeled = gensokyo._template_function(
            gensokyo._normalise_function(_entry(label="展示名"))
        )
        self.assertEqual(labeled["label"], "展示名")

    def test_v3_order_sorts_pm_data_stably(self) -> None:
        """组内稳定排序键=(order, 声明下标)；order 缺失/非法 → 声明序
        （缺省值=该条目 list 下标，契约 §2）。"""
        from nonebot.plugin import PluginMetadata

        plugin = SimpleNamespace(
            name="sorter",
            module_name="sorter",
            metadata=PluginMetadata(
                name="排序插件",
                description="",
                usage="",
                extra={
                    "menu_meta": {"family": "amia", "group": "测试"},
                    "menu_data": [
                        {"func": "甲", "order": 5},
                        {"func": "乙"},
                        {"func": "丙", "order": 1},
                        {"func": "丁", "order": "bad"},
                    ],
                },
            ),
        )
        infos = self.gensokyo.collect_help_infos([plugin])
        funcs = [entry["func"] for entry in infos[0].pm_data]
        # 键：乙(1,1) 丙(1,2) 丁(3,3) 甲(5,0) → 乙 丙 丁 甲
        self.assertEqual(funcs, ["乙", "丙", "丁", "甲"])


class RenderPayloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import nonebot

        nonebot.init()
        cls.package_name = "amia_help_v2_payload_test"
        spec = importlib.util.spec_from_file_location(
            cls.package_name,
            PLUGIN_ROOT / "__init__.py",
            submodule_search_locations=[str(PLUGIN_ROOT)],
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[cls.package_name] = module
        spec.loader.exec_module(module)
        cls.gensokyo = sys.modules[f"{cls.package_name}.gensokyo"]

    @classmethod
    def tearDownClass(cls) -> None:
        for name in list(sys.modules):
            if name == cls.package_name or name.startswith(cls.package_name + "."):
                sys.modules.pop(name, None)

    def _capture(self, coroutine: object) -> dict:
        captured: dict[str, object] = {}

        async def fake_render_template(**templates: object) -> bytes:
            captured.update(templates)
            return b"rendered"

        with patch.object(self.gensokyo, "_render_template", fake_render_template):
            asyncio.run(coroutine)  # type: ignore[arg-type]
        return captured

    def test_index_payload_has_emoji_persona_meta(self) -> None:
        gensokyo = self.gensokyo
        infos = [
            SimpleNamespace(
                name="群成员进出通知",
                description="入群欢迎与退群提醒",
                usage="",
                pm_data=(_entry(emoji="🎉"), _entry(func="第二组")),
            ),
            SimpleNamespace(
                name="无表情插件",
                description="说明",
                usage="",
                pm_data=(_entry(func="裸条目"),),
            ),
        ]
        window = gensokyo.PageWindow(page=1, total_pages=2, start=0, end=2, valid=True)
        captured = self._capture(
            gensokyo.render_index_image(infos, window, gensokyo.MarkdownHelpConfig())
        )
        entries = captured["entries"]
        self.assertEqual(entries[0]["emoji"], "🎉")
        self.assertEqual(entries[1]["emoji"], "")
        self.assertTrue(str(captured["persona_line"]).strip())
        self.assertEqual(
            captured["meta_line"], "第 1 / 2 页 · 本页 1-2 / 共 2 项"
        )

    def test_persona_config_override(self) -> None:
        gensokyo = self.gensokyo
        infos = [SimpleNamespace(name="甲", description="", usage="", pm_data=())]
        window = gensokyo.PageWindow(page=1, total_pages=1, start=0, end=1, valid=True)
        with patch.dict(
            os.environ, {"AMIA_HELP_PERSONA_TEXT": "测试人设 (◕ᴗ◕)"}, clear=False
        ):
            captured = self._capture(
                gensokyo.render_index_image(
                    infos, window, gensokyo.MarkdownHelpConfig()
                )
            )
        self.assertEqual(captured["persona_line"], "测试人设 (◕ᴗ◕)")

    def test_persona_empty_off_and_long_truncated(self) -> None:
        # 审查 Minor-3：空串=关闭人设行（不再是 or DEFAULT 双回退）；超长截断。
        config = sys.modules[f"{self.package_name}.config"]
        with patch.dict(os.environ, {"AMIA_HELP_PERSONA_TEXT": "   "}, clear=False):
            self.assertEqual(config.render_persona_text(), "")
        with patch.dict(
            os.environ, {"AMIA_HELP_PERSONA_TEXT": "字" * 150}, clear=False
        ):
            self.assertEqual(
                config.render_persona_text(), "字" * config.PERSONA_TEXT_MAX
            )
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                config.render_persona_text(), config.DEFAULT_PERSONA_TEXT
            )

    def test_detail_payload_human_main_with_desc_fallback(self) -> None:
        gensokyo = self.gensokyo
        info = SimpleNamespace(
            name="插件甲",
            pm_data=(
                _entry(func="带人话", human="发「查分」看最近成绩", emoji="🎯"),
                _entry(func="旧条目"),
            ),
        )
        captured = self._capture(
            gensokyo.render_detail_image(
                info, 1, gensokyo.MarkdownHelpConfig(button_page_size=12)
            )
        )
        functions = captured["functions"]
        self.assertEqual(functions[0]["human"], "发「查分」看最近成绩")
        self.assertEqual(functions[0]["emoji"], "🎯")
        self.assertEqual(functions[1]["human"], "")
        self.assertTrue(functions[1]["desc"])

    def test_markdown_digest_lines_and_button_labels_unchanged(self) -> None:
        gensokyo = self.gensokyo
        groups = gensokyo._group_digest_lines(
            [
                SimpleNamespace(
                    name="群成员进出通知", pm_data=(_entry(emoji="🎉"),)
                ),
                SimpleNamespace(name="无表情插件", pm_data=()),
            ]
        )
        self.assertEqual(groups[0], "- 🎉 群成员进出通知")
        self.assertEqual(groups[1], "- 无表情插件")
        entries = gensokyo._entry_digest_lines(
            [
                _entry(func="带人话", human="发「查分」看最近成绩", emoji="🎯"),
                _entry(func="旧条目"),
            ]
        )
        self.assertEqual(
            entries[0],
            "- 🎯 带人话｜发「查分」看最近成绩",  # noqa: RUF001
        )
        self.assertEqual(
            entries[1],
            "- 旧条目｜开关本群的入群欢迎与退群提醒",  # noqa: RUF001
        )
        rows, _ = gensokyo.build_detail_keyboard(
            SimpleNamespace(pm_data=[_entry(emoji="🎯")]), 0, 1
        )
        label = rows[0][0]["render_data"]["label"]
        self.assertTrue(label.startswith("查看"), msg=f"label={label!r}")
        self.assertNotIn("🎯", label)

    def test_card_message_appends_digest_after_footer_copy(self) -> None:
        gensokyo = self.gensokyo
        card = gensokyo._build_markdown_card_message(
            gensokyo.UploadedImage(
                url="https://cdn.example.test/a.png", width=1, height=1
            ),
            title="插件详情：甲",
            window=gensokyo.PageWindow(
                page=1, total_pages=1, start=0, end=1, valid=True
            ),
            total=1,
            rows=[
                [
                    {
                        "render_data": {"label": "查看甲"},
                        "action": {"data": "/help 1 1"},
                    }
                ]
            ],
            digest=["- 🎉 群成员进出通知"],
        )
        content = card[0].data["data"]["markdown"]["content"]
        self.assertIn("- 🎉 群成员进出通知", content)
        self.assertLess(content.index("点击下方按钮"), content.index("- 🎉"))
        self.assertEqual(content.count("- 🎉 群成员进出通知"), 1)


class TemplateStructureTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.template = (PLUGIN_ROOT / "templates" / "help.html").read_text(
            encoding="utf-8"
        )

    def test_visual_tokens(self) -> None:
        tpl = self.template
        self.assertIn("width: 1280px", tpl)
        self.assertIn("oklch(17% 0.03 260)", tpl)
        self.assertIn("gap: 8px", tpl)
        self.assertIn('"Segoe UI Variable"', tpl)
        self.assertIn('"Cascadia Mono"', tpl)
        self.assertNotIn("Consolas", tpl)
        # ≤2 字体族红线：具名字体只允许 Segoe UI Variable + Cascadia Mono。
        self.assertNotIn("Microsoft YaHei", tpl)
        self.assertIn("prefers-reduced-motion", tpl)

    def test_structural_rows(self) -> None:
        tpl = self.template
        for marker in ("persona_line", "meta_line", "footer_text", "words_line"):
            self.assertIn(marker, tpl, msg=f"缺结构行：{marker}")
        self.assertIn("{% if item.emoji %}", tpl)
        # human 主行回退 desc 的模板分支
        self.assertIn("{% if item.human %}", tpl)
        self.assertIn("{{ item.desc | e }}", tpl)

    def _payload(self) -> dict[str, object]:
        return {
            "mode": "detail",
            "title": "插件详情：<i>甲</i>",
            "persona_line": "<script>persona</script>",
            "command_hint": "/help <x>",
            "entries": [],
            "functions": [
                {
                    "name": "绑定<QQ号>",
                    "emoji": "🔗",
                    "human": '发「qbind <QQ号>」确认 <script>alert(1)</script> "x"',
                    "desc": "d<b>",
                    "words_line": "发送：转账 <金额> 等 4 种说法",
                    "description": "z&y",
                }
            ],
            "footer_text": "f<i>",
            "meta_line": "第 1 / 1 页 · 本页 1-1 / 共 1 项 <b>",
        }

    def test_template_escapes_injection_keeps_literals_visible(self) -> None:
        # 部署 venv htmlrender 0.6.x 缺省 autoescape=False（探针实测），
        # 模板逐插值 `| e` 后注入面必须关闭，占位符字面可见。
        from jinja2 import Environment, FileSystemLoader

        env = Environment(loader=FileSystemLoader(str(PLUGIN_ROOT / "templates")))
        out = env.get_template("help.html").render(**self._payload())
        for raw_tag in ("<script>", "<i>", "<b>"):
            self.assertNotIn(raw_tag, out, msg=f"原样透传：{raw_tag}")
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", out)
        # 八仓 human 的 `<…>` 占位（`<金额>`/`<QQ号>` 类）不再被 HTML 吞掉。
        self.assertIn("&lt;QQ号&gt;", out)
        self.assertIn("&lt;金额&gt;", out)
        self.assertIn("&#34;x&#34;", out)
        fn = env.get_template("help.html").render(
            **{**self._payload(), "mode": "function"}
        )
        self.assertIn("z&amp;y", fn)

    def test_template_no_double_escape_under_future_autoescape(self) -> None:
        # `| e` 返回 Markup：将来 htmlrender 开全局 autoescape 也保持单重转义。
        from jinja2 import Environment, FileSystemLoader

        env = Environment(
            loader=FileSystemLoader(str(PLUGIN_ROOT / "templates")),
            autoescape=True,
        )
        out = env.get_template("help.html").render(**self._payload())
        self.assertIn("&lt;script&gt;", out)
        self.assertNotIn("&amp;lt;", out, msg="双转义：Markup|e 被再escape")


if __name__ == "__main__":
    unittest.main()
