# 更新日志

本文件记录 `Amia-plugin-help` 的重要变更。当前代码版本标记为 **019**。

## [2026-12-26] - IA 变更：首页＝一级插件菜单（home 申报制废弃）

### 新增

- 一级插件菜单（用户 IA 裁决）：首页改为每已加载插件组一条蓝字链接——label＝插件名＋既有 `_info_emoji` 口径，命令解析序 `menu_meta.help_command`（组级新键，形状校验同条目级 `command`：非空 str/单行/禁 `<>`，非法→回退）→ `AMIA_HELP_PLUGIN_HELP_FALLBACK` 代报映射 → `/help N` 详情链接回退。每行 3 个满行排（9 插件＝3 行，末行可不足），无功能链接、组间无空行、无单独门行（首页本身就是门）；分页窗口语义不变，零插件空态沿用。
- `AMIA_HELP_PLUGIN_HELP_FALLBACK` 配置（逗号分隔「插件标识:帮助词」；默认 `Amia-plugin-economy:经济帮助,Amia-plugin-maimaidx:mai帮助,Amia-plugin-qbind:qbind帮助`；插件标识口径＝`plugin_id`——与 `HelpInfo.plugin_id` 及快照测试 REPOS 扫描键同源，casefold 匹配，已在 config docstring/README 文档化；`config.plugin_help_fallbacks` 单点解析；显式空串（含纯空白）＝无代报，全部回退 `/help N`；缺标识或缺帮助词条目跳过）。
- 二级插件页功能蓝字直发恢复：有合法 v3 `command` 的条目直发 command 字面量（quote 编码、不含前缀），无则 `/help N M` 详情链接——`_md_direct_command` 消费点由首页移至二级页（首页不再用它）。三级详情/键盘/图片路径不变。
- 测试：首页插件按钮三态（9 组夹具：help_command 直发/兜底代报/`/help N` 回退）/ 3/行满行无孤行 / 二级直发与回退 / help_command 非法容错（路由级＋E6 形状级）/ 兜底空串无代报 / 兜底映射配置解析 / 分页窗口；旧用例不删凑绿——路由直发/回退/label/占位拒绝断言移二级页（注释理由）、排版断言按新口径反转更新（注释理由）、无条目插件空态断言反转（空态只在零插件时出现）。

### 调整

- **有意行为变更**（防后续误判回归）：首页功能区（home 入选蓝字）移除——`home` 键与 `AMIA_HELP_HOME_FALLBACK` 配置、`_v3_home`/`_home_selected_indexes`/`home_fallback_funcs`/`DEFAULT_HOME_FALLBACK`、`_md_plugin_gate_link` 全部废弃删除；无条目插件仍有按钮（`/help N` 详情页含插件说明回退行），空态只在零插件时出现。`md_menu.MenuGroup` 无消费方删除；`build_index_md` 的 `groups`/`plugin_links` 双参数合并为 `plugin_links`（3/行）。
- 文档同步：README home 节改写为一级插件菜单节（help_command 键＋兜底映射＋3/行＋二级直发）；compatibility.yml `home_curation` 标 superseded、新增 `plugin_index` 登记（实机待验）。四仓 home 键清理另路并行（不在本仓范围）。
- 审查顺手批（终轮）：旧用例 `test_index_md_plugin_gate_links_four_per_line` 改名 `test_index_md_plugin_links_three_per_line_suppress_empty_hint`（断言不动，名随新排版口径）；新增自定义兜底映射端到端用例（自定义词替换默认直发词、不叠加，映射外插件回退 `/help N`）；`plugin_help_fallbacks` docstring 补「重复插件标识取后者」。

### 已知

- 一级插件菜单实机复验待用户（插件按钮三态＋二级直发）；`compatibility.yml` plugin_index 已登记。

## [2026-12-25] - schema v3 home 键：首页入选申报制＋二级插件门

### 新增

- schema v3 第四键 `home`（条目级可选 bool）：`_v3_home` 形状校验（非 bool → None＝缺省，非法值按契约忽略不触发申报制），`_normalise_function` 独立读取；说明行回退条目（「插件说明」）补 home 缺省键，保持与 `_normalise_function` 输出 shape 对称。
- 首页入选申报制（lead 裁决口径）：插件组内任一条目带显式 home 键 → 该组走申报制（home=true 上首页，false/缺省不上）；整组零 home 键 → `AMIA_HELP_HOME_FALLBACK` 兜底名单按 func 名匹配（casefold）；兜底配置显式空串（含纯空白）＝全组展示（兼容口径）。入选返回原始 pm_data 下标，`/help N M` 回退链接编号与详情页位置一致（不错位）。
- `AMIA_HELP_HOME_FALLBACK` 配置（逗号分隔 func 名名单；默认 9 条 curated 名单 `账户,交易,转账与对战,B50 与 AP50 出图,谱面与分数线查询,曲目检索,个人身份绑定,群成员通知开关,登录设备管理`，部署方可改，空串＝全显；`config.home_fallback_funcs` 单点解析，未设置与显式空串区分）。
- 首页底部二级插件门（`_md_plugin_gate_link`）：每插件组一条 `/help N` 蓝字（label＝插件名＋既有 emoji 口径，command 与键盘按钮 action.data 同源），每行 4 个满行排；门按窗口作用域（与功能区同窗口，翻页语义不变），保证零入选组（申报全 false 或兜底未命中，如 Manage-T）仍可达。
- 测试：申报组过滤 / 零键组兜底匹配（默认名单＋自定义名单）/ 兜底空串全显 / 非法 home 容错（路由级＋E6 形状级）/ 跨组连续满行无孤行 / 二级门 4/行 / 二级页全量不受 home 影响 / home_fallback_funcs 配置解析；旧用例不删——5 个旧路由用例夹具补 home=true（夹具注释注明理由）。

### 调整

- **有意行为变更**（防后续误判回归）：首页功能区由「全量条目按组展示」改为「只收 home 入选条目」；排版由「插件组之间空一行」改为跨组连续满行（每行 4 个、组间无空行、末行可不足）——`test_index_md_flows_without_group_headers` 断言按新口径更新（旧用例不删，注释注明理由）；`test_router_reuses_command_derivation_with_prefix` 的「首页无插件蓝字」断言随二级插件门失效（插件蓝字以门链接重现），同注释更新。
- 二级插件页/三级功能页/键盘/图片路径全量不变（home 只影响首页）。
- 文档同步（终轮审查批）：README 首页排版口径改「跨组连续满行、组间无空行、末行可不足」并补二级门一句；README 配置表与 .env 示例补 `AMIA_HELP_HOME_FALLBACK` 行；「零 home 组」措辞改「零入选组（申报全 false 或兜底未命中，如 Manage-T）」（本文件 / README / compatibility.yml）；compatibility.yml known_issues 单列「首页满行观感实机待验」；兜底名单解析测试钉完整 9 条 frozenset。

### 已知

- 首页入选（申报制/兜底名单/二级门）实机复验待用户；`compatibility.yml` home_curation 已登记。

## [2026-12-25] - menu_data schema v3 消费端：显式 command 直发恢复

### 新增

- schema v3 消费（契约 01-architect-contract.md §2-§5）：条目可携带 `command`（首页蓝字直发触发词字面量，不含前缀、禁参数占位）/ `label`（显示名，缺省 func）/ `order`（组内稳定排序，缺省声明序）三个可选键；`_normalise_function` 三键独立读取（不经 trigger_condition/condition/command 旧别名链，旧链一字不变），运行时只做形状校验（非法 → 无 command 回详情 / 无 order 按声明序 / 无 label 按 func，不崩溃）。
- 首页功能蓝字直发恢复（`_md_direct_command` 单开关，签名与旧版一致）：有合法 command 的条目直发 command 字面量（quote 编码同蓝字链接契约）；否则回退 `/help N M` 详情链接（严格制，不做词面推导——words[0] 推导已于上一轮随死代码清理移除）。二级/三级页、键盘、图片路径保持全详情链接。
- `_template_function` 新增 `command`/`label` 输出；`_md_link_label` 显示名取 label（缺省 func），emoji 前缀口径不变。
- 快照测试演进（E1-E6）：`_scan_commands` 增返 regex 字面词（覆盖 nonebot `on_regex` 与 coach 自定义 `on_plain_regex`；剥转义口径、转义字面如「待收 SSS\+」原样保留、`(?:` 组语法冒号残留剥除）；新增三组静态断言——(f) 显式 command ∈ 注册面（主名∪别名∪regex 字面词∪手工登记表；REGEX_ONLY 仓豁免词面比对但不豁免本断言）、(g) ∉ 墓碑豁免表（单源沿用）、(h) ∈ 该条目自身词面；`MANUAL_RULE_WORDS` 首批为空（on_message 自定义规则词面 AST 不可枚举，按契约口径豁免并注释）；E6 形状容错用例（order 非法类型 "3"/3.5/True/None、label 非 str、command 空串/含 `<>`/非 str → 缺省；command 含空格「待收 SSS+」合法直发）。
- `md_menu.build_index_md` 空态门控改 blocks（fix-r3 审查遗留 Minor）：窗口内全为空组（有插件无条目）时也出空态提示；构造器级与路由级用例各一。

### 调整

- **有意行为变更**（契约 §7.6，防后续误判回归）：参数化占位命令（如 `转账 <金额>`，command 含 `<` 或 `>`）禁直发、回退详情链接——`tests/test_md_menu.py` 参数化直发用例随之反转（条目现带显式 command 键，断言理由从「推不出主命令」变为「占位 command 被形状校验拒绝」）；旧用例不删。
- pm_data 组内排序生效：`_plugin_to_info` 按 (order, 声明下标) 稳定排序，单点生效于全部路径（md/图片/键盘/文本摘要）；order 改变 pm_data 顺序 → `/help N M` 编号随之变（展示与导航同源，无错位）。
- 首批四仓已迁 `command` 键（coach 14 / sync 3 / expand 4 / Manage-T 2，注册面证据见各仓 menu_data 注释；需参数或裸发仅回引导的条目按契约省略回退详情）；当前回退详情总数 33 条＝未迁移 28 条（maimaidx 11、economy 11、qbind 3、welcome 1、mizukisync 1、help 自身 1）＋首批有意省略 5 条（coach Rating目标推算/友人对战、sync 绑定/授权、expand 科技下埋）；economy（冻结）与只读仓无 command 键，严格制下回退详情链接，迁移待逐次授权。
- 说明行回退条目（「插件说明」）补 command/label/order 缺省键，保持与 `_normalise_function` 输出 shape 对称。
- commit 卫生补记：4daf8b5 搭车 fix-r3 empty_hint 门控修复（lead 授权）。

### 已知

- v3 直发实机复验待用户（蓝字直发＋详情回退两形态）；`compatibility.yml` direct_send 已同步更新。

## [2026-12-25] - 实机修复轮：段边界净化 / 首页流式排版 / 直发暂回退

### 修复

- 引用污染真形（取证报告 L3/L3b/L5）：Gensokyo-NewQQ 把引用转成 reply 段＋被引正文独立 text 段，`extract_plain_text` 丢 reply 段却保留被引文本段 → 参数混入被引全文且全程无 marker，marker 截断失效致「没有找到对应的帮助页面」。新增 `gensokyo.sanitize_help_message`：对 CommandArg 消息段迭代、遇首个非 text 段即止、只拼接其前文本段；调用点单一入口（`__init__.py` 直接传 `args`，不再走 `extract_plain_text`）。
- `sanitize_help_argument` 保留纯字符串入口（兼容）并补全角 marker 变体「［reply：…］」（L5），自最早 marker 起截断；marker 逻辑由 `sanitize_help_message` 复用，不设第二套副本。
- 回归补 L3（reply＋被引 text）、L3b（数字粘连边界）、L5（全角 marker）用例；旧 L1/真 reply/翻页/带参用例不删。

### 调整

- 首页 md 改流式排版（用户选定排版A）：组头蓝字链接移除，全部功能蓝字每行 4 个「 | 」分隔、插件组之间空一行；单功能组不再占两行，空组不占行。插件详情页仍可达（功能详情→返回插件）；二级/三级页结构不变。`MenuGroup` 收缩为仅 `links` 字段（组头字段无消费方，审查 standing criteria）。
- 首页功能蓝字直发暂回退（用户过渡裁决）：command 暂回退 `/help N M` 详情链接——`menu_data` 推不出语义主命令（取证报告②：严格 on_command 主名口径会复活 economy 赛季死链、多条误回退）；待 schema v3 显式 command 字段落地后恢复直发（另阶段）。`_md_direct_command` 与 `_template_function.main_command` 随无消费方删除（审查 standing criteria）；`_words_line` 人话行保留（图片模板与功能详情页仍消费）。

### 已知

- 实机复验待用户：bot 重启后点击蓝字验证净化后响应（段边界截断＋全角 marker 已回归覆盖）；直发恢复待 schema v3（另阶段）。

## [2026-12-25] - md 蓝字菜单（AMIA_HELP_MENU_STYLE，默认）

### 新增

- 新模块 `md_menu.py`：md 蓝字菜单纯函数构造器（分组/编码/引用块/翻页/每行链接数），输入为现有扫描/过滤/分页后的数据，输出 markdown 字符串，便于单测。
- 蓝字行内链接逐字契约：`[名称](mqqapi://aio/inlinecmd?command=<命令文本经 urllib.parse.quote>&enter=&reply=)`；命令文本复用 `gensokyo._command` 推导（含 `AMIA_HELP_BUTTON_COMMAND_PREFIX` 前缀），无第二套实现。
- 新开关 `AMIA_HELP_MENU_STYLE`（md|image，默认 md）：md 模式仅在 Gensokyo markdown 探测通过时生效；探测不过、非 Gensokyo 通道或 `image` 值走既有图片/文本降级路线，行为一行不改（用户裁决④：旧图片菜单保留为开关回退）。
- md 首页结构：人设标题行（`AMIA_HELP_PERSONA_TEXT`，空串关闭沿用现有约定）+ 反馈引用块（仅 `AMIA_HELP_GROUP_ID` / `AMIA_HELP_GROUP_URL` 配置有值时输出对应行，不硬编码群号，用户裁决③）+「✨ 蓝字点一下，功能就出发咯~」+ 输入提示行「想打字也行：聊天框里敲 / 开头就能使唤我」+ 按插件分组的功能链接行（「 | 」分隔、每行 4 个）+ 页码与翻页蓝字链接；插件详情 / 功能详情页同样用蓝字链接表达导航与返回；分页沿用现有窗口机制。
- `compat.strip_markdown` 降级补强：text 模式把 mqqapi 蓝字链接还原为「名称：命令」纯文本，不再向用户暴露裸链接；markdown 无 keyboard 路径行为不变。
- `tests/test_md_menu.py`：构造器（契约编码/label 净化/分组/每行链接数/引用块条件显隐/空态/页码导航）、路由（前缀命令推导/三级页面/未找到与越界页/`menu_style` 路由闸）、降级（mqqapi→纯文本）用例。

### 调整

- `gensokyo.py` 仅新增 md 路由接线（`_render_md_menu` 与三级页面适配函数）；构造逻辑全部在 `md_menu.py`。空态文案提取为 `EMPTY_ENTRIES_HINT` 常量，图片路径与 md 菜单共用（字面不变）。
- 顶部提示文案更换为自家 A 版（用户批准）：「😎😎😎 蓝字 都是可以点的~」→「✨ 蓝字点一下，功能就出发咯~」；输入提示行同步更换为「想打字也行：聊天框里敲 / 开头就能使唤我」（前缀随 `AMIA_HELP_BUTTON_COMMAND_PREFIX` 自适应；默认文案仅 `md_menu.py` 单源）。
- 首页功能蓝字改直发该功能主命令（`menu_data` 触发词面首词，on_command 主名口径，`_template_function.main_command` 单源；纯信息条目回退 `/help N M`）；二级插件详情页保持 `/help N M` 详情查询入口（用户裁决：首页直发，详情页退居查询）。
- 功能详情页人话化：标题改「emoji 功能名」（无 emoji 纯名）；别名罗列行「发送：a / b / c 等 N 种说法」改「发 主命令 就行，大小写随意，我都认。」（仅命令字面量大于 1 输出，单命令省略；图片模板 words_line 同源受益）；插件 `detail_des` 原文不动。

### 修复

- 审查 Major：md 菜单功能链接（首页组内 / 插件详情页）label 补 emoji 前缀，无 emoji 保持纯名；`inline_cmd_link` 净化只换破坏字符，emoji 原样保留（新增路由回归断言）。
- 快照测试增设墓碑命令豁免表 `TOMBSTONED_COMMANDS`（economy b8a7553：菜单「赛季/赛季任务」死链已砍、on_command 墓碑保留，手敲旧词仍回下线回执）；仅豁免该两词、仅对该仓。
- 实机 bug（2026-12-25 用户复现）：点击蓝字回「没有找到对应的帮助页面」——Gensokyo 把引用以文本形态 `[reply:msg_idx=…]` + 被引全文拼进消息文本，`extract_plain_text` 后混入参数尾部致 `parse_help_request` 返回 None；新增 `gensokyo.sanitize_help_argument` 入口单点净化（截断 marker 起尾部）；真 Reply 段形态本就被 `extract_plain_text` 丢弃，兼容保持。

### 已知

- md 蓝字模式实机点击待用户 /help 验证（mqqapi enter/reply 语义与官方 bot markdown 开通门槛无官方文档，社区源码 Medium-High 置信），已登记 `compatibility.yml`。
- 实机验证（2026-12-25）：点击发令链路已验证（用户真实 bot，md 菜单按分组渲染）；净化后响应与直发形态待实机复验（见 `compatibility.yml` direct_send）。

## [2026-12-20] - CI：挂接白皮书规范门禁

### Added

- 从白皮书真源 vendor 门禁脚本 `ci/spec_check.py` 与红线清单 `ci/spec-redlines.txt`（来源路径与更新方式见 `ci/SOURCE.md`）
- `.github/workflows/spec-gate.yml`：每次 push/PR 跑 `python ci/spec_check.py --component README.md --redlines ci/spec-redlines.txt`，红灯即告警

## [019] - 2026-12-19

本轮为帮助菜单视觉重做 + menu_data schema v2 消费批（参考风格为恋萌式主菜单口头规格）。

### 新增

- schema v2 加性消费：`menu_data` 条目识别 `human`（≤40 字人话）、`emoji`（单个表情）、`words[]` 与 `name`/`desc` 逐字拼写；v1 键（`func`/`trigger_condition`/`brief_des`/`detail_des`）双读回退不变，缺省时模板主行回退 desc、条目不带表情。
- 触发词小字行「发送：A / B / C」，超 3 词收拢为「等 N 种说法」；词面 `words[]` 优先，缺省按 `" / "` 拆 `trigger_condition`（`开|关` 类正则形词整段保留）。
- `templates/help.html` 重排：人设头部（`AMIA_HELP_PERSONA_TEXT`，可含颜文字）、emoji 领头条目/卡片行、human 主行 + words 小字行、页脚签名 + 页码/范围信息行（`_meta_line`）；暗色 OKLCH 冷蓝灰 hue 260（底 `oklch(17%)`）、1280 容器、8px 间距系、≤2 字体族（Segoe UI Variable + Cascadia Mono）、`prefers-reduced-motion` 关闭动效。
- Gensokyo md 卡片摘要行：索引页组行 `- emoji 插件名`，详情/功能页条目行 `- emoji 功能名｜human`（缺失回退 desc）；Keyboard 按钮 label 维持动词开头、不带 emoji，口径不变。
- `tests/test_menu_v2.py`：v2 归一/逐字拼写、human→desc 回退、发送行三形态、渲染载荷（persona/emoji/meta 行）、md 摘要与 label 不变量、模板视觉 token 与关键结构断言；快照测试登记词面纳入 `words[]`。

### 分区口径

- 帮助菜单本体 = 人设温度区；功能回执、错误与空态文案保持平实专业，未随本轮回摆（空态两段文案逐字未动）。

### 已知

- 1280 新模板与 md 摘要行的实机出图/渲染观感归 tester 视觉验收；`menu_meta.group` / `icon` 仍为预留位（组行=插件行口径已在 README 固定）。

## [018] - 2026-12-19

本轮为 Plan06 闸轮：生态闸上线、菜单快照测试、htmlrender 出图入口按能力选择。闸为独立提交，回滚仅需 revert 该提交。

### 新增

- 生态 family 闸：collect 只聚合 `extra.menu_meta.family` ∈ `AMIA_HELP_FAMILIES`（逗号分隔，默认 `amia`）的插件；未标记插件连同说明行回退一律不展示，脚本假插件与第三方抢词插件（含 PicMenu 的「发送『帮助』」引导）就此出局。
- `tests/test_menu_snapshot.py`：AST 静态扫九仓 on_command 主名+别名 vs menu_data 登记词，断言组 =（a）family/group 注册、（b）覆盖率（coach/maimaidx 走正则入口白名单豁免）、（c）幽灵=0（词面剥正则转义）、（d）重复=0（同仓 func 唯一 + 跨仓 group/func 组合唯一）；目录缺失自动跳过；maimaidx 死模块 `mai_theme.py` 排除。
- 闸行为单测（合成加载 + 假插件三断言）：带标记展示、不带标记不展示、外族标记不展示且 env 放行后可见；快照比对按「查看 」按钮 label 前缀口径。
- htmlrender 出图入口按能力探测选择（无版本字面量）：新版走 `render_template`（重试参数由签名探测决定），仅装 0.6.x 时走 `template_to_pic` 并以 `shutdown_browser` 重启后重试一次；两者皆无保持文本回退。

### 调整

- 说明行回退仅保留给带生态标记但未注册 menu_data 的自家插件。
- 删除未被引用的 `TEMPLATE_BASE_URL` 常量；`_reset_renderer` 对无该 API 的旧版安装直接跳过。
- README/`compatibility.yml` 回填闸轮与 htmlrender 实测结论（部署 venv 0.6.7 有 `template_to_pic` 出图入口；升级 ≥0.8 属部署根变更，待授权）。

### 已知

- `template_to_pic` 分支为自动化证据（单测），实机出图 smoke 归 tester 复跑；NapCat keyboard 回读未验证项继续挂账。

## [017] - 2026-12-19

本轮为 help 仓自身清理（Plan06 T1 / T4 前置死代码 / T5 / T6 / T7）；生态闸门与菜单快照测试在后续独立提交。

### 新增

- 插件排除键 `hide_from_menu`（SPEC-9.2 逐字键），同时双读旧键 `menu_ignore` 兼容第三方现行写法。
- qbind 绑定状态过滤：qbind 已装载且用户已绑定时，帮助前缀不再显示绑定提示；qbind 缺席或查询异常时按展示类降级保守显示。
- htmlrender 渲染参数能力探测：运行时 `inspect.signature(render_template)` 探测一次并缓存，签名声明支持才在重试时传 `device_pixel_ratio` / `timeout_seconds`，不做版本字面量分支。
- Gensokyo 内容按钮 label 动词开头（查看 <插件/功能>），`visited_label` 显示进行态；导航按钮「帮助首页」改名「回到首页」。
- README 补首个 H2「规范遵循」声明段（spec-v1.2，四槽位 + 六字段例外清单）。

### 调整

- `__plugin_meta__.name`：`Mizuki 文字帮助` → `Amia 图片帮助`；入口 matcher 变量同步弃旧名。
- 绑定提示默认文案改为 `未绑定用户请先发送 qbind 绑定`。
- README 测试路径修正为 `src/Aima/Amia-plugin-help`；空态文案改为「原因 + 下一步」。
- `compatibility.yml`：分页证据由硬计数改为机制描述；回填 htmlrender 实测结论（部署 venv 实装 0.6.7，包内无 `render_template`，出图路径当前走文本回退，待部署根升级或后续双 API 适配）。

### 移除

- `menu.py` 全文件与 `collect_capabilities` 调用点、CapabilityProvider 合并分支：外部菜单兼容层为死代码，能力合并分支只产出无触发词的重复条目；`tests/test_release010.py` 相关断言随之删除。
- 硬编码隐藏名单「很忙」：全工作区没有任何插件注册该命令，名单本身即幽灵。
- 「`pjsk帮助` 由独立 PJSK 帮助插件处理」注释与 README 行：工作区不存在该插件；README 指令节改为注明 `/help` 与 `帮助` 命令词归属。

## [未发布] - 2026-10-22

本轮解决一次 `git stash pop` 遗留的冲突，并把两条并行演进的改动合成一致状态。

### 新增

- 「反馈提交」链接：`FEEDBACK_SUBMISSION_URL` 与 `render_feedback_link()`，出现在帮助前缀与 Gensokyo 卡片。

### 调整

- htmlrender 0.8 适配：改用 `render_template` 的新签名（重试用 `device_pixel_ratio=1.0`、`timeout_seconds=60.0`），不再使用已移除的 `shutdown_render` / `device_scale_factor` / `screenshot_timeout`；渲染失败时 `aclose()` 后清空共享 renderer 再重试，重试仍失败则保持清空；兼容 `RenderedImage.data` 与裸 bytes；图床不可用时先走本地 `file:///` 图片路径回退。
- README 的 Gensokyo 小节补一条本地图片回退说明，与实现一致。

### 修复

- `config.py` / `gensokyo.py` / `README.md` / `tests/test_help.py` 共 9 处冲突标记清除（一律保留上游侧），插件恢复可导入，且未丢失 stash 侧独有的 htmlrender 0.8 适配。
- 合并后 `python -m unittest discover -s tests` → `Ran 16 tests` / `OK`；`nb run` 实测 `Succeeded to load plugin "Amia-plugin-help"`。

## [016] - 2026-10-06

本轮更新集中在帮助菜单的 Gensokyo Markdown/Keyboard 交互、普通 OneBot 回退链路、配置读取与图片渲染稳定性。

### 新增

- 新增 Gensokyo Markdown 帮助卡片分页：
  - 首页与插件详情均按页展示；
  - 默认每页最多 12 项；
  - Keyboard 每行最多 3 个按钮；
  - 支持 `/help --page N` 与 `/help <插件序号> --page N`。
- 新增动态 Keyboard，按钮可直接进入插件、功能详情或切换页面。
- 新增 `AMIA_HELP_GROUP_URL` 配置，用于在帮助卡片中显示“加入官方群”链接。
- 新增图片上传缓存，按图片内容哈希复用 Gensokyo `uploadpicv2` 结果，并限制缓存大小。
- 新增 htmlrender 截图串行锁，避免并发截图互相影响。

### 调整

- 帮助数据改为直接聚合已加载插件的 `PluginMetadata`、`extra.menu_data` 与 `amia-core` 的 `CapabilityProvider`。
- PicMenu Next 不再作为生产运行时依赖；帮助图片由本插件本地模板直接渲染。
- Gensokyo Markdown 正文不再重复展开 Keyboard 按钮命令，缩短消息体；不支持 Keyboard 时仍通过按钮的 `unsupport_tips` 或普通消息回退提供可执行命令。
- “很忙”功能从帮助菜单展示列表中隐藏。
- `AMIA_HELP_GROUP_URL` 在 Gensokyo Markdown 中调整到“官方网站”下一行；普通图片回退仍在图片前的前缀文本中展示。
- 帮助卡片标题限制为最多两行，并限制卡片最大高度，避免长插件名撑高整页。
- `/help` 继续作为通用帮助入口；`pjsk帮助` 仍由独立 PJSK 帮助插件处理。

### 修复

- 修复仅从 `os.environ` 读取配置的问题：现在也会读取 NoneBot driver 的 dotenv 配置。
- 修复 Gensokyo/普通 OneBot 场景中帮助图片与按钮回退链路不一致的问题。
- 修复 Keyboard 命令提示在 Markdown 正文中重复显示的问题。
- 修复官方群链接重复或位置不符合预期的问题。
- 修复 htmlrender/Playwright 共享浏览器会话异常后直接退化为纯文本的问题。

### 稳定性

- htmlrender 首次截图失败时会：
  1. 记录异常类型；
  2. 关闭并重建共享 renderer；
  3. 使用 `device_scale_factor=1.0` 重试；
  4. 将截图超时放宽到 60 秒。
- Gensokyo 图片上传会校验：
  - 图片非空且不超过 10 MiB；
  - 本地可读取图片尺寸；
  - HTTP 状态码有效；
  - 返回 URL 必须是公开的 HTTP/HTTPS 地址；
  - width/height 必须是正整数。
- Gensokyo 自动识别结果带 300 秒缓存，避免每次帮助请求都调用版本探测 API。

### 配置

本轮涉及的主要配置项：

- `AMIA_HELP_MARKDOWN_MODE=auto|on|off`
- `AMIA_HELP_GENSOKYO_UPLOAD_URL`
- `AMIA_HELP_GENSOKYO_ACCESS_TOKEN`
- `AMIA_HELP_UPLOAD_TIMEOUT_SECONDS`
- `AMIA_HELP_IMAGE_CACHE_TTL_SECONDS`
- `AMIA_HELP_IMAGE_CACHE_MAX_ENTRIES`
- `AMIA_HELP_BUTTON_PAGE_SIZE`
- `AMIA_HELP_BUTTON_COMMAND_PREFIX`
- `AMIA_HELP_PREFIX_ENABLED`
- `AMIA_HELP_PREFIX_TEXT`
- `AMIA_HELP_DOCS_URL`
- `AMIA_HELP_GROUP_URL`
- `AMIA_HELP_GROUP_ID`
- `AMIA_HELP_QBIND_TEXT`
- `AMIA_HELP_FOOTER_TEXT`

邀请链接与访问令牌只应保存在部署机环境变量或 NoneBot dotenv 配置中，不应提交到仓库。

### 本轮参考提交

- `0a387c6` — add Gensokyo markdown help pagination
- `4f599cc` — restore dynamic image menu and NapCat fallback
- `7918f4e` — hide busy command from menu
- `614a6e2` — remove visible keyboard command hints
- `053ce78` — add configurable official group link
- `d0aa773` — read dotenv settings from NoneBot config
- `361a43f` — place official group link under website，并补强渲染重试与卡片布局

> 这是仓库首次建立独立 CHANGELOG；更早版本暂不在此文件中追溯。
