"""菜单快照测试（Plan06 T4）：生态注册仓的真实触发词面 vs extra.menu_data。

跨仓机制 = 静态 AST 扫描：不装载他仓、不要求 nonebot 环境，目录缺失自动
skipTest（单仓运行不误红）。断言组：

- (a) 每仓 ``__plugin_meta__.extra`` 有 ``menu_meta``，family=="amia" 且 group 非空；
- (b) 覆盖率：该仓 on_command 主名+别名 ⊆ menu_data trigger_condition 分词并集
  （REGEX_ONLY 白名单仓走自然语/正则入口，豁免词面比对）；
- (c) 幽灵=0：每个登记词剥正则转义后必须能在该仓源码字符串常量中找到；
- (d) 重复=0：同仓 func 名唯一，跨仓 (group, func) 组合唯一。

排除项：maimaidx 的 ``command/mai_theme.py`` 死模块不进覆盖面。
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path
from typing import Any

AIMA = Path(__file__).resolve().parents[2]  # = src/Aima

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
# 自然语/正则入口仓：豁免 (b) 的词面比对，(c)(d) 仍强制。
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
    return getattr(func, "attr", None) or (func.id if isinstance(func, ast.Name) else "")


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


def _repo_strings(root: Path) -> set[str]:
    strings: set[str] = set()
    for py in root.rglob("*.py"):
        parts = py.parts
        if "__pycache__" in parts or ".venv" in parts:
            continue
        try:
            tree = _parse(py)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                strings.add(node.value)
    return strings


def _strip_regex(word: str) -> list[str]:
    parts = re.split(r"[\[\](){}|\\*+?.^$]", word)
    return [part.strip() for part in parts if part.strip()] or [word]


def _repo_view(repo: str) -> dict[str, Any]:
    cached = _REPO_CACHE.get(repo)
    if cached is not None:
        return cached
    root = AIMA / REPOS[repo]
    extra = _extra_node(root)
    meta, entries = _read_menu(extra)
    words: set[str] = set()
    for entry in entries:
        for piece in re.split(r"\s*/\s*", str(entry.get("trigger_condition") or "")):
            piece = piece.strip()
            if piece:
                words.add(piece)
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
    for word in words:
        if command == word or command in word:
            return True
        if command in "".join(_strip_regex(word)):
            return True
    return False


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
            missing = sorted(
                command
                for command in view["commands"]
                if not _command_covered(command, view["words"])
            )
            self.assertEqual(missing, [], msg=f"{repo} 命令面未覆盖")

    def test_c_no_ghost_trigger_words(self) -> None:
        for repo, view in self._views():
            strings = view["strings"]
            ghosts = []
            for word in sorted(view["words"]):
                cores = (
                    _strip_regex(word)
                    if any(ch in word for ch in "\\*+?()[]{}|^$.")
                    else [word]
                )
                if not all(
                    any(core in text for text in strings) for core in cores
                ):
                    ghosts.append(word)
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


if __name__ == "__main__":
    unittest.main()
