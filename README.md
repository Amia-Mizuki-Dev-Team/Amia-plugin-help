# Amia-plugin-help

`Amia-plugin-help` 是 **Amia_晓山瑞希** 的统一帮助菜单插件。当前代码版本：**019**。

它直接读取 NoneBot 当前已加载插件的元数据，把 `PluginMetadata` 与 `extra.menu_data` 汇总为统一的帮助信息；默认生成 Markdown 蓝字菜单，`image` 模式下使用本地 HTML 模板生成图片菜单。

在 Gensokyo 环境中默认发送 **Markdown 蓝字菜单**（`AMIA_HELP_MENU_STYLE=image` 时回退 **Markdown 图片 + 动态 Keyboard**）；在 NapCat 或其他普通 OneBot v11 环境中，则自动回退为 **普通图片 + 可手动发送的命令提示**。

## 规范遵循

本插件遵循并依照 [Amia-Docs-Technical-Specifications](https://github.com/Amia-Mizuki-Dev-Team/Amia-Docs-Technical-Specifications/releases/tag/spec-v1.2) 进行构建。

- 遵循级别：部分遵循（含例外）
- 规范版本：spec-v1.2
- 例外清单：SPEC-3.1, SPEC-3.2, SPEC-4.5, SPEC-3.3, SPEC-9.2
- 最后核对日期：2026-12-25

例外按 SPEC-13.4 过渡例外形态登记（条款 | 影响角色 | 收敛触发条件 | owner | 期限 | 状态）：

- 生态共性：
  - SPEC-3.1 | 组件仓库与依赖组件 | 生态目录命名整改批次完成重命名与全部调用点迁移 | owner: 生态治理 | 期限: 生态合规整改项目 | 状态: 过渡。仓名含大写与连字符，不符合目录名约束；全生态同形，重命名属破坏性变更。
  - SPEC-3.2 | 组件维护者 | 治理确定 NoneBug / pytest 迁移方案 | owner: 生态治理 | 期限: 生态合规整改项目 | 状态: 过渡。`tests/` 以 Python 标准库 unittest 编写；部署 venv 无官方 nonebot.tests。
  - SPEC-4.5 | 安装执行者 | 治理裁定依赖声明载体归属 | owner: 生态治理 | 期限: 生态合规整改项目 | 状态: 过渡。本仓无 `pyproject.toml` 与 `requirements.txt`；Python 依赖版本锁以部署根为准。
- 本仓结构性偏离：
  - SPEC-3.3 | 组件维护者 | 按职责拆分 `gensokyo.py` 的后续批次合入 | owner: help 维护者 | 期限: Plan06 后续轮 | 状态: 过渡。`gensokyo.py` 超过生产单文件行数上限；本批净删不增，拆分另案登记。
  - SPEC-9.2 | 组件维护者与第三方插件 | 生态插件批次切到 `extra.menu_data` 后完成跨仓迁移 | owner: help 维护者 | 期限: Plan06 后续轮 | 状态: 过渡。本仓已改写 `hide_from_menu` 并双读旧键 `menu_ignore` 兼容第三方；单一文案来源随闸门轮收敛。

其余不符合项随 Plan06 生态合规整改推进，不在本清单登记。

## 主要能力

- 按生态标记（`extra.menu_meta.family`）聚合已加载插件，不需要维护一份独立的静态菜单；
- 首页 → 插件详情 → 功能详情三级导航；
- `AMIA_HELP_MENU_STYLE=md`（默认）时 Gensokyo 通道改发纯文字 markdown + 行内蓝字链接菜单；`image` 或探测不过时回退旧图片菜单；
- 首页和插件详情均支持分页；
- 默认每页最多 12 项，Keyboard 每行最多 3 个按钮；
- Gensokyo 支持 `uploadpicv2`、Markdown 图片与动态 Keyboard；
- 非 Gensokyo OneBot 自动使用普通图片回退；
- PicMenu Next 不再是生产运行时依赖；
- htmlrender/Playwright 截图失败时可自动重启 renderer 并重试，重试截图参数按渲染器能力探测决定；
- 配置同时支持系统环境变量与 NoneBot dotenv；
- 图片上传带 TTL/LRU 风格缓存，降低重复上传开销。

## 指令

| 指令 | 作用 |
| --- | --- |
| `/help` / `帮助` | 打开帮助首页 |
| `/help 3` | 打开第 3 个插件的功能列表 |
| `/help 3 1` | 打开第 3 个插件的第 1 个功能详情 |
| `/help --page 2` | 打开帮助首页第 2 页 |
| `/help 3 --page 2` | 打开第 3 个插件功能列表第 2 页 |

`/help` 与 `帮助` 命令词归本插件所有（入口 matcher priority=0 且 block），其余插件的帮助页使用各自的命令词。

## 工作流程

```text
/help
  │
  ├─ 收集 PluginMetadata / extra.menu_data
  ├─ 过滤不应展示的功能
  ├─ 计算分页与 Keyboard
  ├─ htmlrender 渲染本地帮助图片
  │
  ├─ Gensokyo
  │    ├─ uploadpicv2 上传图片
  │    ├─ 生成 Markdown 图片正文
  │    └─ 附带 keyboard.content.rows
  │
  └─ 其他 OneBot
       └─ 普通图片 + 手动命令回退
```

## 帮助数据来源

插件按当前运行时状态生成帮助内容，并且只展示自家生态登记的插件。

### extra.menu_meta（生态闸）

已加载插件的 `PluginMetadata.extra["menu_meta"]["family"]` 必须落在允许集内（环境变量 `AMIA_HELP_FAMILIES`，逗号分隔，默认 `amia`）才会进入菜单。未标记的插件整员不展示——包括旧的 usage/description 说明行回退；第三方插件与无命令的脚本目录因此自然出局。`menu_meta` 另约定 `group`（注册必填，进重复判定口径）、`help_command`（一级插件菜单组级帮助命令词，2026-12-26 新增，见「帮助数据来源」schema v3 节）与 `order` / `icon` / `channel_template`（预留位，当前渲染不消费）。注意：菜单双端的「组行」指插件行（emoji 取该插件首个带表情条目），与 `menu_meta.group` 无绑定关系。

`order` 为预留字段：当前没有任何消费方读取它，首页排序仍按名称 casefold，消费方批次另立。跨仓出现同一触发词是允许的：菜单按仓分页组织，不构成可见重复；重复判定口径为仓内 func 名唯一 + 跨仓 (group, func) 组合唯一，快照测试即按此口径断言。

### PluginMetadata

普通插件通过 NoneBot 的 `PluginMetadata` 提供名称、描述、用法等信息。

### extra.menu_data

如果插件在 `PluginMetadata.extra["menu_data"]` 中声明功能信息，本插件会把它转换成插件功能列表和详情页。带生态标记但未注册 `menu_data` 的插件仍保留一行说明回退，保证自家插件不缺席。

**schema v2（加性契约，与八仓补写批逐字一致）**：条目可携带 `human`（一句话人话：发什么＋得到什么，含最常见示例，≤40 字）与 `emoji`（单个表情符号）；并允许以 `name` / `words[]` / `desc` 逐字拼写替代 v1 的 `func` / `trigger_condition` / `brief_des`（v1 键继续双读）。渲染口径：条目行 = emoji+名 组行、`human` 主行（缺省回退 `desc`/`brief_des`）、触发词小字行「发送：A / B / C」（超 3 词收拢为「等 N 种说法」，词面取 `words[]`，缺省按 `" / "` 拆 `trigger_condition`）。首页卡片与 md 摘要行的 emoji 取该插件首个带表情条目。分区约束：帮助菜单本体走人设温度；功能回执与错误/空态文案保持平实，不受本契约影响。

**schema v3（加性契约，2026-12-25 消费端落地；2026-12-26 IA 变更移除 `home` 键）**：条目可携带三个可选键（`command`/`label`/`order`），缺省行为即 v2 兼容行为：

| 键 | 类型 | 缺省 | 语义 |
| --- | --- | --- | --- |
| `command` | str | 无 → 详情链接 | 二级插件页蓝字直发的触发词字面量：不含 bot 前缀（按词面原样发送）、单命令、禁参数占位（含 `<` 或 `>` 即判非法）、可含空格、换行折叠为单行 |
| `label` | str | ＝func | 蓝字链接显示名；func 仍是身份键（(group, func) 跨仓唯一、`/help N M` 定位不变） |
| `order` | int | 声明序（list 下标） | 插件内稳定排序，键=(order, 声明下标)；非 int（含 bool）忽略＝声明序 |

`home` 键已随 2026-12-26 IA 变更废弃删除（首页改一级插件菜单，不再做条目入选）。

回退制（严格制）：二级插件页功能蓝字仅当条目有合法 `command` 时直发该字面量（quote 编码同蓝字链接契约）；否则回退 `/help N M` 详情链接——不做词面推导、不起第二套命令推导。首页为一级插件菜单（见下节），不再承载功能蓝字。键盘、图片路径保持全详情链接。三键走独立键读取，不经 `trigger_condition`/`condition`/`command` 旧别名链（旧链一字不变；旧形态条目只有 `command` 无 `trigger_condition` 时 `condition` 仍等于 `command`，同词再进直发，无害）。

一级插件菜单（2026-12-26 用户 IA 裁决，home 申报制废弃）：首页＝每已加载插件组一条蓝字链接（label＝插件名＋既有 emoji 口径，每行 3 个满行排、组间无空行、末行可不足），无功能链接、无单独门行——首页本身就是门；二级＝插件功能菜单（`/help N` 全量详情，功能直发见上），三级＝功能详情。命令解析序：组 `menu_meta.help_command`（形状校验同条目级 `command`：非空单行、禁 `<`/`>`，非法→回退）→ `AMIA_HELP_PLUGIN_HELP_FALLBACK` 代报映射（逗号分隔「插件标识:帮助词」，插件标识＝`plugin_id` 同源口径——与 `HelpInfo.plugin_id` 及快照测试 REPOS 扫描键一致，casefold 匹配；默认 `Amia-plugin-economy:经济帮助,Amia-plugin-maimaidx:mai帮助,Amia-plugin-qbind:qbind帮助`，部署方可改；显式空串＝无代报，全部回退 `/help N` 详情链接；缺标识或缺帮助词的条目跳过）→ `/help N` 详情链接回退。零插件空态沿用既有空态文案；分页窗口语义不变。旧 `home` 条目键与 `AMIA_HELP_HOME_FALLBACK` 配置随本次 IA 变更废弃删除（四仓 home 键清理另路并行）。

校验分层：运行时（help 消费端）只做形状校验——`command`（及组级 `help_command`）须非空单行字符串且不含 `<>`、`order` 须 int 且非 bool、`label` 须非空字符串；非法即产生缺省（无 command → 详情链接、无 order → 声明序、无 label → func、非法 `help_command` → 兜底映射或 `/help N`），不崩溃。注册面合法性、墓碑碰撞、词面一致性全部由快照测试静态把关：`command` 须 ∈ 该仓注册面（on_command 主名∪别名∪regex 字面词∪on_message 手工登记表）、∉ 墓碑豁免表、且 ∈ 该条目自身触发词面。

迁移状态：首批四仓已迁 `command` 键（coach 14 条——正则仓按 on_plain_regex 字面词口径、sync 3 条、expand 4 条、Manage-T 2 条；需参数或裸发仅回引导的条目按契约省略）。当前回退详情总数 33 条＝未迁移 28 条（maimaidx 11、economy 11、qbind 3、welcome 1、mizukisync 1、help 自身 1）＋首批有意省略 5 条（coach Rating目标推算/友人对战、sync 绑定/授权、expand 科技下埋）。economy（冻结）与只读仓无 `command` 键，严格制下回退详情链接，迁移待逐次授权。组级新增 `help_command`（一级插件菜单，2026-12-26）；`menu_meta.order` 仍为预留字段（见上节）。

如果插件声明 `PluginMetadata.extra["hide_from_menu"]`（SPEC-9.2 逐字键）或旧键 `menu_ignore`，本插件会跳过该插件，不在菜单中展示。

## Gensokyo 与回退策略

### Gensokyo

`AMIA_HELP_MARKDOWN_MODE=auto` 时，插件会调用 `get_version_info` 判断当前 OneBot 是否为 Gensokyo，并缓存探测结果 300 秒。

确认是 Gensokyo 后：

1. 本地生成帮助图片；
2. 调用 `AMIA_HELP_GENSOKYO_UPLOAD_URL` 上传图片；
3. 校验上传结果中的公开 HTTP/HTTPS URL、宽度和高度；
4. 发送 Markdown 图片；
5. 同一消息附带动态 Keyboard。

如果图片上传失败、响应非法或运行环境并非 Gensokyo，会按下面的顺序回退（先本地图片路径，最后普通图片消息）。

- 图床上传失败时优先改用本地 `file:///` 图片路径，交给 Gensokyo 按 Markdown 规则自动上传，
  图片、文字与按钮仍保持单条消息；仅当本地缓存也失败时才回退普通图片消息。

### md 蓝字菜单（默认）

`AMIA_HELP_MENU_STYLE=md`（默认值）且 Gensokyo markdown 探测通过时，`/help` 改发纯文字 markdown 菜单：不出图、不带键盘，功能入口全部为行内蓝字链接。

- 蓝字行内链接契约：`[名称](mqqapi://aio/inlinecmd?command=<命令文本经 urllib.parse.quote>&enter=&reply=)`；翻页/返回等 help 导航链接的命令文本与键盘按钮 `action.data` 同源（复用 `AMIA_HELP_BUTTON_COMMAND_PREFIX` 前缀推导），点击即向 Bot 发送该命令；
- 首页＝一级插件菜单：每插件组一条蓝字（每行 3 个），命令解析 help_command → 兜底映射代报 → `/help N`（见「帮助数据来源」一级插件菜单节）；二级插件页功能蓝字：有合法 `command` 的条目直发该字面量（schema v3，不含前缀），无 `command` 或形状非法回退 `/help N M` 详情链接（严格制）；
- 首页结构：人设标题行（`AMIA_HELP_PERSONA_TEXT`，空串关闭沿用现有约定）→ 反馈引用块（仅 `AMIA_HELP_GROUP_ID` / `AMIA_HELP_GROUP_URL` 配置有值时输出对应行，不硬编码群号）→「✨ 蓝字点一下，功能就出发咯~」→ 输入提示行 → 一级插件菜单（每插件组一条蓝字，每行 3 个满行排、组间无空行、末行可不足，客户端自动换行；零插件出空态文案）→ 页码与翻页蓝字链接；
- 插件详情页 / 功能详情页同样用蓝字链接表达功能导航与返回；分页沿用现有窗口机制（`AMIA_HELP_BUTTON_PAGE_SIZE`）；功能详情页标题为「emoji 功能名」（无 emoji 则纯名），触发词行人话化：命令字面量大于 1 时只报主命令（「发 X 就行，大小写随意，我都认。」），单命令省略该行，插件 `detail_des` 说明原文不动；
- 探测不通过、非 Gensokyo 通道或 `AMIA_HELP_MENU_STYLE=image` 时，走原有图片菜单 / 文本降级路线，行为不变（例外：`words_line` 人话化经 `_template_function` 同源作用于图片详情页别名列举行，CHANGELOG 已声明；其余图片 / 降级行为不变）；
- text 降级（`compat.strip_markdown`）会把 mqqapi 蓝字链接还原为「名称：命令」纯文本，不向用户暴露裸链接。

mqqapi 蓝字点击发令链路已验证（2026-12-25）；净化后响应与 v3 直发形态待实机复验（入口净化为段边界截断＋半角/全角 marker，已回归覆盖；见 `compatibility.yml` direct_send）。

### 普通 OneBot / NapCat

普通 OneBot 不需要 Gensokyo 图床。插件直接发送图片；如果 Keyboard 不可用，会附上对应的手动命令提示。

## 图片渲染稳定性

帮助图由 `nonebot-plugin-htmlrender` 使用 `templates/help.html` 渲染。出图入口按已装渲染器的 API 面能力探测选择（新版 `render_template` / 旧版 `template_to_pic`，不依赖版本号），部署 venv 的实测结论见 `compatibility.yml`。

当前实现对截图过程使用异步锁，避免共享 Chromium renderer 并发冲突。首次截图异常时会自动：

1. 关闭共享 renderer（旧版入口则为重启其自带浏览器）；
2. 重新创建浏览器会话；
3. 重试时按渲染器能力探测结果传参：仅当 `render_template` 的签名声明支持
   `device_pixel_ratio` / `timeout_seconds` 时才传入（`compatibility.yml` 记录实测结论）；
4. 探测结果缓存于模块级，不做版本号字面量分支。

模板中的首页卡片限制最大高度，标题最多显示两行，避免超长插件名导致整页布局失控。视觉重做批（019）：暗色 OKLCH 冷蓝灰（hue 260、底 `oklch(17%)`）、1280 容器、8px 间距系、≤2 字体族（Segoe UI Variable + Cascadia Mono）、`prefers-reduced-motion` 关闭动效；头部为人设行（`AMIA_HELP_PERSONA_TEXT`，可含颜文字）+ 标题，页脚为签名（`AMIA_HELP_FOOTER_TEXT`）+ 页码/范围信息行。Gensokyo md 卡片同步追加摘要行（索引页组行 = emoji+插件名；详情/功能页条目行 = emoji+功能名｜human，缺省回退 desc）；Keyboard 按钮 label 维持动词开头口径不变。

## 配置

示例：

```env
AMIA_HELP_PREFIX_ENABLED=true
AMIA_HELP_PREFIX_TEXT=欢迎使用 Amia_晓山瑞希。
AMIA_HELP_DOCS_URL=
AMIA_HELP_GROUP_URL=
AMIA_HELP_GROUP_ID=
AMIA_HELP_QBIND_TEXT=未绑定用户请先发送 qbind 绑定
AMIA_HELP_FOOTER_TEXT=Amia_晓山瑞希 Powered By HX-Wrdzgzs
AMIA_HELP_PERSONA_TEXT=Amia_晓山瑞希 帮你找功能 (๑>ᴗ<๑)

AMIA_HELP_MARKDOWN_MODE=auto
AMIA_HELP_MENU_STYLE=md
AMIA_HELP_PLUGIN_HELP_FALLBACK=Amia-plugin-economy:经济帮助,Amia-plugin-maimaidx:mai帮助,Amia-plugin-qbind:qbind帮助
AMIA_HELP_GENSOKYO_UPLOAD_URL=http://127.0.0.1:15630/uploadpicv2
AMIA_HELP_GENSOKYO_ACCESS_TOKEN=
AMIA_HELP_UPLOAD_TIMEOUT_SECONDS=15
AMIA_HELP_IMAGE_CACHE_TTL_SECONDS=3600
AMIA_HELP_IMAGE_CACHE_MAX_ENTRIES=64
AMIA_HELP_BUTTON_PAGE_SIZE=12
AMIA_HELP_BUTTON_COMMAND_PREFIX=/
AMIA_HELP_FAMILIES=amia

RENDER_BACKEND=playwright
```

### 配置说明

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `AMIA_HELP_PREFIX_ENABLED` | `true` | 是否显示帮助前缀 |
| `AMIA_HELP_PREFIX_TEXT` | `欢迎使用 Amia_晓山瑞希。` | 自定义前缀 |
| `AMIA_HELP_DOCS_URL` | 空 | 外部帮助文档地址 |
| `AMIA_HELP_GROUP_URL` | 空 | 官方群邀请链接 |
| `AMIA_HELP_GROUP_ID` | 空 | 交流群号文本 |
| `AMIA_HELP_QBIND_TEXT` | `未绑定用户请先发送 qbind 绑定` | qbind 提示；已绑定用户不会看到该行（qbind 未装载或查询失败时保守显示） |
| `AMIA_HELP_FOOTER_TEXT` | `Amia_晓山瑞希 Powered By HX-Wrdzgzs` | 图片页脚签名 |
| `AMIA_HELP_PERSONA_TEXT` | `Amia_晓山瑞希 帮你找功能 (๑>ᴗ<๑)` | 图片菜单头部人设行（仅菜单图，不进回执/错误文案）；空串=关闭该行，超 120 字截断并 WARNING |
| `AMIA_HELP_MARKDOWN_MODE` | `auto` | `auto` 自动探测；`on` 强制启用；`off` 禁用 Gensokyo Markdown |
| `AMIA_HELP_MENU_STYLE` | `md` | 主菜单样式：`md`=纯文字 markdown+行内蓝字链接（仅 Gensokyo markdown 探测通过时生效）；`image`=旧图片菜单 |
| `AMIA_HELP_PLUGIN_HELP_FALLBACK` | `Amia-plugin-economy:经济帮助,Amia-plugin-maimaidx:mai帮助,Amia-plugin-qbind:qbind帮助` | 一级插件菜单代报帮助映射：逗号分隔「插件标识:帮助词」，插件标识＝`plugin_id`（casefold 匹配）；显式空串＝无代报（全部回退 `/help N`）；部署方可改 |
| `AMIA_HELP_GENSOKYO_UPLOAD_URL` | `http://127.0.0.1:15630/uploadpicv2` | Gensokyo 图片上传接口 |
| `AMIA_HELP_GENSOKYO_ACCESS_TOKEN` | 空 | 上传接口 Bearer Token |
| `AMIA_HELP_UPLOAD_TIMEOUT_SECONDS` | `15` | 图片上传超时，最低 1 秒 |
| `AMIA_HELP_IMAGE_CACHE_TTL_SECONDS` | `3600` | 上传结果缓存 TTL |
| `AMIA_HELP_IMAGE_CACHE_MAX_ENTRIES` | `64` | 缓存最大条目数，最大限制 64 |
| `AMIA_HELP_BUTTON_PAGE_SIZE` | `12` | 每页按钮数量，范围 1–12 |
| `AMIA_HELP_BUTTON_COMMAND_PREFIX` | `/` | Keyboard 生成命令使用的前缀 |
| `AMIA_HELP_FAMILIES` | `amia` | 允许进入菜单的生态族标记，逗号分隔 |

所有这些设置都会优先读取进程环境变量；若未设置，再读取 NoneBot driver 的 dotenv 配置。

## 官方群链接行为

设置 `AMIA_HELP_GROUP_URL` 后：

- Gensokyo Markdown 卡片会在“官方网站”下一行显示“加入官方群”链接；
- 普通图片回退消息会在图片前的前缀文本中显示该链接；
- Markdown 前缀不会重复插入同一群链接。

邀请链接和访问令牌只应保存在部署机环境变量或 NoneBot dotenv 中，不要提交到 Git。

## 图片上传保护

Gensokyo 上传前会进行以下检查：

- 图片不能为空；
- 图片大小不得超过 10 MiB；
- 必须能够读取图片尺寸；
- 上传接口必须返回 2xx；
- URL 必须是有效的 `http://` 或 `https://` 公网形式；
- width/height 必须是正整数。

相同图片会按上传地址 + SHA-256 内容哈希命中缓存，避免短时间内重复上传。

## 目录中的关键文件

```text
__init__.py          插件元数据、/help matcher 与顶层异常回退
config.py            环境变量 / NoneBot dotenv 配置
gensokyo.py          分页、渲染、上传、Gensokyo/普通 OneBot 消息适配
compat.py            Markdown / Keyboard 兼容载荷
md_menu.py           md 蓝字菜单纯函数构造（行内链接 / 分组 / 分页）
templates/help.html  本地帮助图片模板
tests/               单元测试
CHANGELOG.md         版本更新记录
```

## 测试

部署根环境下可执行（路径均为相对部署根）：

```powershell
& '.venv/Scripts/python.exe' -m unittest discover -s src/Aima/Amia-plugin-help/tests -v
& '.venv/Scripts/python.exe' -m compileall -q src/Aima/Amia-plugin-help
```

测试覆盖包括：

- 帮助参数解析；
- 0/1/12/13/25/41 条目的分页边界；
- Keyboard 行列与翻页按钮；
- Gensokyo Markdown 载荷；
- 普通图片回退；
- 上传缓存与异常边界；
- NoneBot dotenv 配置读取；
- renderer 失败后的重启与重试；
- 官方群链接位置与去重；
- 插件排除键（`hide_from_menu` / `menu_ignore`）与条目级隐藏键；
- 生态闸：带标记展示、未标记（含说明行回退）与外族标记不展示、env 放行；
- 九仓命令面/菜单词 AST 快照（覆盖、幽灵、重复三组断言；词面含 v2 `words[]`）；
- schema v2 消费与视觉重做：human/emoji/words 归一、human 缺失回退 desc、发送行「等 N 种说法」收拢、索引 emoji/人设行/页码行载荷、md 摘要行与 keyboard label 不变量、模板关键结构与视觉 token 断言；
- schema v3 消费：command/label/order 独立读取与形状容错（非法键产生缺省）、显式 command 直发与无 command 详情回退、label 显示名覆盖、order 组内稳定排序；快照测试注册面/墓碑/词面三组静态断言（regex 字面词扫描含 coach 自定义 on_plain_regex）；
- 一级插件菜单：首页插件按钮三态（help_command 直发/兜底映射代报/`/help N` 回退）、3/行满行无孤行、二级页直发与回退、help_command 非法容错（路由级＋形状级）、兜底空串无代报、兜底映射配置解析、分页窗口语义不变；
- md 蓝字菜单：行内链接逐字契约与编码、流式排版（无组头、跨组连续满行、组间无空行、末行可不足）与每行链接数、反馈引用块条件显隐、翻页/导航链接、`AMIA_HELP_MENU_STYLE` 路由闸、text 降级 mqqapi 还原；
- 入口参数净化：段边界截断（reply 段＋被引 text 段真形、数字粘连边界）、半角/全角 marker 截断、翻页与带参数命令兼容；
- 绑定提示行的整行开关。

真实 QQ 客户端中的按钮行为、Playwright 浏览器环境和 Gensokyo 图床仍应在部署机进行集成验证。

## 更新日志

完整更新记录见 [CHANGELOG.md](./CHANGELOG.md)。

当前 019 版本主要包含：帮助菜单视觉重做（恋萌式暗色卡片：人设头部、emoji 组行、条目 human 主行+触发词小字行、页脚签名+页码行，1280 容器 / OKLCH hue260 / ≤2 字体族 / 减弱动效）、menu_data schema v2 加性消费（`words[]`/`human`/`emoji` 与逐字拼写双读回退）、Gensokyo md 卡片摘要行同步；018 的生态闸与菜单快照测试全部保留。

## 代码核验与十月状态（2026-10-14）

2026-10-03 至 10-06 的提交新增 Gensokyo Markdown 图片帮助分页，恢复动态图片菜单与 NapCat 普通图片回退，修复菜单按钮可见性、dotenv 配置读取，并加入可配置官方交流群链接。文档中各命令、渲染行为应以 `gensokyo.py` 与 `templates/help.html` 的当前实现为准，而不是旧 PicMenu Next 依赖。当前 PluginMetadata 版本为 **018**。
