"""菜单快照测试（Plan06 T4）：生态注册仓的真实触发词面 vs extra.menu_data。

跨仓机制 = 静态 AST 扫描：不装载他仓、不要求 nonebot 环境，目录缺失自动
skipTest（单仓运行不误红）。断言组：

- (a) 每仓 ``__plugin_meta__.extra`` 有 ``menu_meta``，family=="amia" 且 group 非空；
- (b) 覆盖率：该仓 on_command 主名+别名必须与 menu_data trigger_condition
  分词**全词/全 pattern 相等**（REGEX_ONLY 白名单仓走自然语/正则入口，豁免词面比对）；
- (c) 幽灵=0：每个登记词剥正则转义后必须能在该仓源码字符串常量中找到，
  menu_data 声明自身的字面量与各仓 tests/ 目录均不计入候选（防恒真/稀释）；
- (d) 重复=0：同仓 func 名唯一，跨仓 (group, func) 组合唯一。
  口径说明：跨仓同词允许（菜单按仓分页，不构成可见重复），可见重复的形态是
  同分组同功能名，故比对键取 (group, func) 而非设计行文里的 (name, trigger)。

排除项：maimaidx 的 ``command/mai_theme.py`` 死模块不进覆盖面。
"""

from __future__ import annotations

import ast
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

AIMA = Path(__file__).resolve().parents[2]  # = src/Aima
PLUGIN_ROOT = Path(__file__).resolve().parents[1]  # = Amia-plugin-help

REPOS: dict[str, str] = {
    "Amia-plugin-maimaidx": "Amia-plugin-maimaidx",
    "maimai_sync": "Mizuki-plugin-Maimai-sync/plugins/maimai_sync",
    "maimai_expand": "Mizuki-plugin-Maimai-Expand/plugins/maimai_expand",
    "Amia-plugin-maimai-coach": "Amia-plugin-maimai-coach",
    "Amia-plugin-qbind": "Amia-plugin-qbind",
    "Amia-plugin-welcome": "Amia-plugin-welcome",
    "Amia-plugin-mizukisync": "Amia-plugin-mizukisync",
    "Amia-plugin-economy": "Amia-plugin-economy",
    "Amia-plugin-Maimai-Manage-T": "Amia-plugin-Maimai-Manage-T",
}
# 死模块的命令词不进覆盖面（设计 §4 B1 / 黑板 09 F6 同口径）。
EXCLUDED_COMMAND_FILES: dict[str, set[str]] = {
    "Amia-plugin-maimaidx": {"mai_theme.py"},
}
# 墓碑命令豁免（仅 (b) 词面覆盖比对）：economy b8a7553（2026-12-20）砍除菜单
# 「赛季/赛季任务」死链，但保留 on_command 墓碑——手敲旧词仍回下线回执，死链
# 不进菜单是正确行为。只豁免下表两词、只对该仓，不得扩大豁免面。
TOMBSTONED_COMMANDS: dict[str, set[str]] = {
    "Amia-plugin-economy": {"赛季", "赛季任务"},
}
# 自然语/正则入口仓：豁免 (b) 的词面比对，(c)(d) 仍强制。
# 口径对齐设计 §6：coach 全正则、maimaidx 含正则条目；qbind 不豁免——
# 其登记词全走 on_command，(b) 全词比对实测通过，无须白名单。
REGEX_ONLY_REPOS = {"Amia-plugin-maimai-coach", "Amia-plugin-maimaidx"}

_REPO_CACHE: dict[str, dict[str, Any]] = {}


def _parse(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"))


def _const(node: ast.AST | None) -> Any:
    return node.value if isinstance(node, ast.Constant) else None


def _dict_value(node: Any, wanted: str) -> Any:
    if not isinstance(node, ast.Dict):
        return None
    for key, value in zip(node.keys, node.values):
        if isinstance(key, ast.Constant) and key.value == wanted:
            return value
    return None


def _resolve_name(tree: ast.AST, name: str) -> Any:
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return node.value
    return None


def _extra_node(root: Path) -> Any:
    tree = _parse(root / "__init__.py")
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__plugin_meta__" for t in node.targets
        ):
            value = node.value
            if not isinstance(value, ast.Call):
                continue
            extra = None
            for kw in value.keywords:
                if kw.arg == "extra":
                    extra = kw.value
            if isinstance(extra, ast.Name):
                extra = _resolve_name(tree, extra.id)
            return extra
    return None


def _read_menu(extra: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """逐键读常量：detail_des 允许引用模块常量（expand 常量化后非字面量）。"""

    meta_node = _dict_value(extra, "menu_meta")
    meta: dict[str, Any] = {}
    if isinstance(meta_node, ast.Dict):
        for key, value in zip(meta_node.keys, meta_node.values):
            name = _const(key)
            if isinstance(name, str):
                meta[name] = _const(value)
    data_node = _dict_value(extra, "menu_data")
    if isinstance(data_node, ast.Dict):
        items: list[ast.AST] = [data_node]
    elif isinstance(data_node, ast.List):
        items = list(data_node.elts)
    else:
        items = []
    entries: list[dict[str, Any]] = []
    for item in items:
        entry: dict[str, Any] = {}
        if isinstance(item, ast.Dict):
            for key, value in zip(item.keys, item.values):
                name = _const(key)
                if isinstance(name, str):
                    entry[name] = _const(value)
        entries.append(entry)
    return meta, entries


def _callable_name(func: ast.expr) -> str:
    attr = getattr(func, "attr", None)
    return attr or (func.id if isinstance(func, ast.Name) else "")


def _command_literals(node: ast.Call) -> set[str]:
    words: set[str] = set()
    head = _const(node.args[0]) if node.args else None
    if isinstance(head, str):
        words.add(head)
    for kw in node.keywords:
        if kw.arg != "aliases":
            continue
        for element in getattr(kw.value, "elts", []) or []:
            alias = _const(element)
            if isinstance(alias, str):
                words.add(alias)
    return words


def _scan_commands(root: Path, excluded: set[str]) -> tuple[set[str], int]:
    commands: set[str] = set()
    regex_count = 0
    for py in sorted(root.rglob("*.py")):
        if any(bad in py.parts for bad in ("__pycache__", ".venv", "tests")):
            continue
        if py.name in excluded:
            continue
        try:
            tree = _parse(py)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _callable_name(node.func)
            if name == "on_command":
                commands |= _command_literals(node)
            elif name == "on_regex":
                regex_count += 1
    return commands, regex_count


def _declared_menu_ids(tree: ast.AST) -> set[int]:
    """menu_data 声明内字符串常量的 AST 节点 id，幽灵比对不认声明自身。"""

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__plugin_meta__" for t in node.targets
        ):
            if not isinstance(node.value, ast.Call):
                continue
            extra = None
            for kw in node.value.keywords:
                if kw.arg == "extra":
                    extra = kw.value
            if isinstance(extra, ast.Name):
                extra = _resolve_name(tree, extra.id)
            data = _dict_value(extra, "menu_data")
            if data is None:
                return set()
            return {
                id(sub)
                for sub in ast.walk(data)
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str)
            }
    return set()


def _repo_strings(root: Path) -> set[str]:
    strings: set[str] = set()
    for py in root.rglob("*.py"):
        parts = py.parts
        # M2：各仓 tests/ 的 fixture 词不算真实命令面证据。
        if any(bad in parts for bad in ("__pycache__", ".venv", "tests")):
            continue
        try:
            tree = _parse(py)
        except SyntaxError:
            continue
        declared = _declared_menu_ids(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in declared
            ):
                strings.add(node.value)
    return strings


def _strip_regex(word: str) -> list[str]:
    parts = re.split(r"[\[\](){}|\\*+?.^$]", word)
    return [part.strip() for part in parts if part.strip()] or [word]


def _menu_words(entries: list[dict[str, Any]]) -> set[str]:
    """设计 §1 口径：trigger_condition 以 " / " 分隔为登记词；
    schema v2 逐字键 words[] 的列表项同样计入登记词面。"""

    words: set[str] = set()
    for entry in entries:
        raw_words = entry.get("words")
        if isinstance(raw_words, (list, tuple)):
            for raw in raw_words:
                token = str(raw).strip()
                if token:
                    words.add(token)
        for piece in re.split(r"\s*/\s*", str(entry.get("trigger_condition") or "")):
            token = piece.strip()
            if token:
                words.add(token)
    return words


def _repo_view(repo: str) -> dict[str, Any]:
    cached = _REPO_CACHE.get(repo)
    if cached is not None:
        return cached
    root = AIMA / REPOS[repo]
    extra = _extra_node(root)
    meta, entries = _read_menu(extra)
    words = _menu_words(entries)
    commands, _ = _scan_commands(
        root, EXCLUDED_COMMAND_FILES.get(repo, set())
    )
    view = {
        "root": root,
        "meta": meta,
        "entries": entries,
        "words": words,
        "commands": commands,
        "strings": _repo_strings(root),
    }
    _REPO_CACHE[repo] = view
    return view


def _command_covered(command: str, words: set[str]) -> bool:
    """M1：全词/全 pattern 比对。子串路径（command in word）会让短词搭长词
    便车、把真实命令面掩盖掉，已废弃；正则形登记词仅接受剥转义后的整段核心
    等于触发词。"""

    for word in words:
        if command == word:
            return True
        if any(ch in word for ch in "\\*+?()[]{}|^$.") and command in _strip_regex(
            word
        ):
            return True
    return False


def _ghost_words(words: set[str], strings: set[str]) -> list[str]:
    """登记词（剥正则转义后）须在声明处以外的仓源码字符串常量中找到。"""

    ghosts: list[str] = []
    for word in sorted(words):
        cores = (
            _strip_regex(word)
            if any(ch in word for ch in "\\*+?()[]{}|^$.")
            else [word]
        )
        if not all(any(core in text for text in strings) for core in cores):
            ghosts.append(word)
    return ghosts


class MenuSnapshotTests(unittest.TestCase):
    """静态比对：B1-B9a 注册面与真实命令面（闸门轮基线，全绿为准入）。"""

    def _views(self) -> Any:
        for repo, rel in REPOS.items():
            if not (AIMA / rel).is_dir():
                self.skipTest(f"仓目录缺失：{repo}")
            yield repo, _repo_view(repo)

    def test_a_every_ecosystem_repo_registers_family_and_group(self) -> None:
        for repo, view in self._views():
            meta = view["meta"]
            self.assertEqual(meta.get("family"), "amia", msg=f"{repo} family")
            self.assertTrue(str(meta.get("group") or "").strip(), msg=f"{repo} group")
            self.assertTrue(view["entries"], msg=f"{repo} menu_data 为空")

    def test_b_command_surface_is_covered_by_menu_words(self) -> None:
        for repo, view in self._views():
            if repo in REGEX_ONLY_REPOS:
                continue
            tombstoned = TOMBSTONED_COMMANDS.get(repo, set())
            missing = sorted(
                command
                for command in view["commands"]
                if command not in tombstoned
                and not _command_covered(command, view["words"])
            )
            self.assertEqual(missing, [], msg=f"{repo} 命令面未覆盖")

    def test_c_no_ghost_trigger_words(self) -> None:
        for repo, view in self._views():
            ghosts = _ghost_words(view["words"], view["strings"])
            self.assertEqual(ghosts, [], msg=f"{repo} 幽灵词")

    def test_d_no_duplicate_menu_entries(self) -> None:
        seen_funcs: dict[tuple[str, str], str] = {}
        for repo, view in self._views():
            funcs = [str(entry.get("func") or "") for entry in view["entries"]]
            self.assertEqual(
                len(funcs),
                len(set(funcs)),
                msg=f"{repo} 同仓 func 名重复",
            )
            group = str(view["meta"].get("group") or "")
            for func in funcs:
                key = (group, func)
                self.assertNotIn(
                    key,
                    seen_funcs,
                    msg=f"(group, func) 跨仓重复：{key}",
                )
                seen_funcs[key] = repo

    def test_e_substring_registration_is_not_misjudged_as_covered(self) -> None:
        """防回归（第 4 项）：登记词仅为真实触发词的子串时，不得判为已覆盖；
        且仅出现在 menu_data 声明自身的词必须被判为幽灵（M1 恒真路径封堵）。"""

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "__init__.py").write_text(
                "from nonebot import on_command\n"
                "from nonebot.plugin import PluginMetadata\n"
                "__plugin_meta__ = PluginMetadata(\n"
                '    name="Fake", description="d", usage="u",\n'
                "    extra={\n"
                '        "menu_meta": {"family": "amia", "group": "测试"},\n'
                '        "menu_data": [\n'
                '            {"func": "查分", "trigger_condition": "舞萌帮"},\n'
                '            {"func": "全新", "trigger_condition": "全新幽灵"},\n'
                "        ],\n"
                "    },\n"
                ")\n"
                'on_command("舞萌帮助")\n',
                encoding="utf-8",
            )
            meta, entries = _read_menu(_extra_node(root))
            self.assertEqual(meta.get("family"), "amia")
            words = _menu_words(entries)
            commands, _ = _scan_commands(root, set())
            self.assertEqual(commands, {"舞萌帮助"})
            self.assertFalse(
                _command_covered("舞萌帮助", words),
                msg="子串登记词不得搭便车判为已覆盖",
            )
            self.assertTrue(_command_covered("舞萌帮", {"舞萌帮"}))
            ghosts = _ghost_words(words, _repo_strings(root))
            # "舞萌帮" 因命中真实命令 "舞萌帮助" 的字面而不算幽灵；
            # "全新幽灵" 只存在于 menu_data 声明自身，必须被点名。
            self.assertEqual(ghosts, ["全新幽灵"])


class GateBehaviorTests(unittest.TestCase):
    """闸行为单测（设计 §6(e) 进程内面）：合成加载 help 包并喂假插件。

    即闸提交前跑过的合成冒烟三断言：带标记展示 / 不带标记不展示 /
    第三方假 family 不展示（且 env 放行后可见）。
    """

    @classmethod
    def setUpClass(cls) -> None:
        import nonebot

        nonebot.init()
        cls.package_name = "amia_help_gate_test"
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

    def _plugin(self, plugin_id: str, extra: dict[str, Any]) -> SimpleNamespace:
        from nonebot.plugin import PluginMetadata

        return SimpleNamespace(
            name=plugin_id,
            module_name=plugin_id,
            metadata=PluginMetadata(
                name=f"插件 {plugin_id}",
                description="说明",
                usage="首行说明",
                extra=extra,
            ),
        )

    def test_marked_plugin_shows_and_button_labels_use_verb_prefix(self) -> None:
        marked = self._plugin(
            "marked",
            {
                "menu_meta": {"family": "amia", "group": "测试"},
                "menu_data": [
                    {"func": "测试面板", "trigger_condition": "测试面板"},
                ],
            },
        )
        infos = self.gensokyo.collect_help_infos([marked])
        self.assertEqual([info.name for info in infos], ["插件 marked"])
        rows, _ = self.gensokyo.build_index_keyboard(infos, 1)
        first = rows[0][0]["render_data"]["label"]
        self.assertTrue(first.startswith("查看"), msg=f"按钮 label={first!r}")

    def test_unmarked_plugin_is_hidden_including_fallback_line(self) -> None:
        # 脚本假插件形态（GH-2 口径）：有 metadata、无 menu_meta、带裸 menu_data。
        unmarked = self._plugin("unmarked", {"menu_data": [{"func": "裸条目"}]})
        bare = SimpleNamespace(
            name="pjsk_card",
            module_name="pjsk_card",
            metadata=None,
        )
        infos = self.gensokyo.collect_help_infos([unmarked, bare])
        self.assertEqual(infos, [])

    def test_foreign_family_plugin_is_hidden_until_env_allows_it(self) -> None:
        foreign = self._plugin(
            "third-party",
            {
                "menu_meta": {"family": "picmenu", "group": "其他"},
                "menu_data": [{"func": "菜单", "trigger_condition": "菜单"}],
            },
        )
        self.assertEqual(self.gensokyo.collect_help_infos([foreign]), [])
        with patch.dict(
            os.environ, {"AMIA_HELP_FAMILIES": "amia, picmenu"}, clear=False
        ):
            infos = self.gensokyo.collect_help_infos([foreign])
        self.assertEqual([info.name for info in infos], ["插件 third-party"])


if __name__ == "__main__":
    unittest.main()
