# plugins

`rning/plugins` 是 Codex 插件市场，市场名称为 `rning`。当前提供 Cortex、Cortex SE 工程开发流程插件，以及 Pixelwright 像素素材制作插件。

## 目录结构

```text
.
├── .agents/plugins/marketplace.json
├── README.md
└── plugins/
    ├── cortex/
    │   ├── .codex-plugin/plugin.json
    │   ├── hooks/
    │   ├── scripts/
    │   └── skills/
    ├── cortex-se/
    │   ├── .codex-plugin/plugin.json
    │   ├── hooks/
    │   ├── scripts/
    │   └── skills/
    └── pixelwright/
        ├── plugin.json
        ├── mcp.json
        ├── scripts/
        ├── src/pixelwright/
        ├── lua/
        └── skills/
```

插件说明和通用验证流程统一维护在本 README。市场配置中的来源路径相对于仓库根目录解析。

## 安装

先安装 Codex CLI，并确认当前版本支持 `codex plugin`。以下命令使用 Bash；Windows 可使用 Git Bash。

### 从 GitHub 安装

注册市场：

```bash
codex plugin marketplace add rning/plugins
```

按需要安装插件：

```bash
# 安装 Cortex
codex plugin add cortex@rning

# 安装 Cortex SE
codex plugin add cortex-se@rning
```

查看市场及插件状态：

```bash
codex plugin marketplace list
codex plugin list --marketplace rning --available --json
```

`@rning` 对应 [marketplace.json](.agents/plugins/marketplace.json) 顶层的 `name`。安装完成后，新建 Codex 会话使用插件；桌面端未刷新时重启应用。Hook 需要按宿主要求完成信任设置，安装成功不等于 Hook 已实际运行。

### 从本地源码安装

从仓库根目录注册本地来源：

```bash
codex plugin marketplace add "$PWD"
codex plugin add cortex@rning
# 需要 Cortex SE 时执行：
codex plugin add cortex-se@rning
```

GitHub 来源和本地源码来源使用同一个市场名称。切换来源时通过 `codex plugin marketplace list` 核对当前配置及注册结果，确认安装来源指向目标仓库或源码目录。

## 更新

### 更新从 GitHub 安装的插件

先刷新市场的 Git 快照，再安装所需的新版本：

```bash
codex plugin marketplace upgrade rning
codex plugin add cortex@rning
# 已使用 Cortex SE 时，也更新它：
codex plugin add cortex-se@rning
```

`marketplace upgrade` 刷新市场来源；随后通过 `plugin add` 安装所选插件。完成后用 `codex plugin list --marketplace rning --json` 核对版本及状态，并新建会话验证更新结果。

需要清除某个插件的旧安装缓存并重新安装时，以 Cortex 为例：

```bash
codex plugin remove cortex@rning
codex plugin add cortex@rning
```

Cortex SE 使用 `cortex-se@rning`。重新安装会改变本机安装状态，不是只读检查。

### 修改本地源码后更新

本节用于明确要求更新安装的场景。仅做插件验证时，按下文选择隔离环境或可完整恢复的本地环境；验证引起的安装、市场或 Hook 信任变更必须在结束后恢复，不能作为永久升级保留。

1. 明确改动范围，执行下文的通用插件验证流程。
2. 更新实际修改插件的清单版本；Codex 兼容格式的本地迭代可使用 `plugin-creator` 的缓存标记辅助脚本，相关边界见“安装与版本核对”。
3. 确认市场配置指向待验证的源码，再从本地市场重新安装并核对安装资源。`marketplace upgrade` 针对 Git 市场快照，不能替代本地源码的版本更新。
4. 在新会话中验证安装版的发现、触发及实际行为。
5. 发布到 GitHub 时提交源码、版本及必要的市场配置，并推送仓库。其他设备再执行上述 GitHub 更新步骤。

发布前确认 `.agents/plugins/marketplace.json` 已纳入 Git；如果它被全局忽略规则过滤，可在仓库根目录执行 `git add -f .agents/plugins/marketplace.json` 后再提交。不要为了更新某个插件而修改全局 Git 忽略规则。

## 插件说明

### Cortex

#### 概述

Cortex 是用于工程设计、源码追踪、计划、实施和验证的技能集合。具体约束以各技能文件为准。

```text
需求 → using-cortex 路由
     → 必要的 code-tracing / systematic-debugging
     → brainstorming 需求分析、澄清及设计
     → writing-plans 完整方案及一次确认
     → executing-plans 或 subagent-driven-development
     → 适用的 testing / requesting-code-review
     → verification-before-completion
```

只读分析、代码审查和不写文件的代码答复按各自入口执行，不强制走实施确认流程。`testing` 只在用户显式调用时进入。

| 技能 | 职责 |
| --- | --- |
| [using-cortex](plugins/cortex/skills/using-cortex/SKILL.md) | 路由、范围与确认状态 |
| [brainstorming](plugins/cortex/skills/brainstorming/SKILL.md) | 需求澄清、设计、修订前重新取证及语义核对 |
| [code-tracing](plugins/cortex/skills/code-tracing/SKILL.md) | 与当前结论相关的完整源码链路 |
| [writing-plans](plugins/cortex/skills/writing-plans/SKILL.md) | 完整方案、调用链、逐文件伪代码、验证与唯一方案确认 |
| [executing-plans](plugins/cortex/skills/executing-plans/SKILL.md) | 直接执行已确认计划 |
| [subagent-driven-development](plugins/cortex/skills/subagent-driven-development/SKILL.md) | SDD 任务简报、实施与审查交接 |
| [code-standards](plugins/cortex/skills/code-standards/SKILL.md) | 生成代码与新增单测的质量约束 |
| [systematic-debugging](plugins/cortex/skills/systematic-debugging/SKILL.md) | 先证明根因，再交接修复 |
| [requesting-code-review](plugins/cortex/skills/requesting-code-review/SKILL.md) | 基于证据的只读审查 |
| [testing](plugins/cortex/skills/testing/SKILL.md) | 显式测试点、纳入完整方案的测试映射及执行 |
| [verification-before-completion](plugins/cortex/skills/verification-before-completion/SKILL.md) | 根据最终证据报告结果与未完成项 |

#### 工作流程

每个实施方案固定确认一次。设计时明确预期结果、既有业务依赖和实际复杂度，并说明实施后如何核对。通常分别给出调用链和逐文件伪代码。只有整项都是有证据的机械编辑或纯人工展示文案的同义修正时，才可合并说明，并写一句判定依据。消费者未知、机器匹配的日志、业务条件和技能指令变更均用常规格式。验证时按最终 diff 再核对。

方法级单测优先选独立用例。若唯一相关断言无法单独运行，方案可列明目标断言、最小测试组、命令和附带用例，一次确认后执行，并核对目标用例实际运行。

实施方案内列出可核对的功能、约束和验证项，给每项分配稳定编号、预期结果和验证方法。主控在完整方案确认后用现有 `begin` 登记，在 `$HOME/.sessions/<session_id>/acceptance.md` 建立当前实施任务的清单。纯问答、只读和方案讨论沿用原流程。修复与复验更新同一项，失败记录保留首次现象、修正和复验结果。下一项实施获准且上一任务结案或明确交接后才替换报告。最终回复附简短验收状态链接及关键结果，未验证、失败和已修项写明处置。现有 Stop 核对本轮证据、报告文件及链接，漏交链接时可只补链接。[登记与报告协议](plugins/cortex/skills/code-tracing/references/evidence-contract.md#implementation-delivery)。


两版使用相同的交付格式。以下示例中的“验收通过”链接到当前任务的 `acceptance.md`。

- **一次通过**　验收通过，3/3 项。成功下单只推送一次，校验失败时没有推送，旧客户端回归通过。
- **修复后通过**　验收通过，3/3 项。F1 首次下单触发两次推送，移除重复调用后复验只推送一次，关联回归通过。

执行方式在方案中提前写明，默认直接执行，用户指定 SDD 时将任务及恢复记录纳入方案。完整方案后的明确 `y` 或实施指令批准当前方案；回答澄清问题或选择设计方向只更新输入。方案批准后直接实施和验证，不另行确认设计、计划、执行方式或已纳入方案的测试方案。

```text
异议 / 新方向 / 设计收窄 / 口径变化
  → 暂停受影响的实施
  → 回看需求、既有约束和新意见
  → 重新读取相关实现上下文
  → 核对入口、校验、调用、分支、值或状态、生命周期与最终边界
  → 核对新方向的可行性、语义及影响
  → 展示修订后的完整方案
  → 确认当前版本一次 → 实施
```

候选字段、表达式或简化路径必须与需求结果、值定义、计算和发生阶段一致；冲突要作为新的设计决定呈现。用户明确改变目标时记录新目标并重新核对。旧证据仅能复用仍适用的事实，文件未变化不等于新方向已被证明。

技能切换和任务恢复保留可恢复的有效批准。局部实施细节、进度和测试结果更新不重置批准；文件或目标范围、关键调用/分支/状态、输出口径、接口或外部边界、验证范围、执行方式变化则更新完整方案后确认。验证失败先证明根因；符合批准关键决定与范围的修正直接实施并重验，改变方案的修正重新取证和出方案。

Cortex 主会话在 `$HOME/.sessions/<session_id>/context.md` 仅保存用户明确提出、当前仍有效的需求和约束，路径使用用户 HOME 和宿主真实会话 ID，不随项目或工作目录变化。AI 可以总结和去重，但不得改变含义、补充推导出的要求或自动增加验收要求。方案、进度、结果、下一步、审批记录、待清理事项、未决问题及历史记录均不写入 context。具体规则见 [Current Task Context](plugins/cortex/skills/using-cortex/references/task-context.md)。

收到新输入时先读取并对照既有需求和约束。明确的补充、替换或撤销只更新相应内容，保留其他有效约束；有冲突或歧义时在对话中询问，明确前保持受影响的已保存内容不变，不记录待决问题或猜测的解决方式。问题或异议不授予实施权限。设计和执行前对照 context；仅进度、测试结果或普通问答变化时不改写。可控压缩前确认需求约束已保存，恢复后重新读取。SessionStart 和 UserPromptSubmit Hook 通过脚本读取并注入文件，AI 负责需求分析、总结和更新；加载不证明正确理解或遵守。实际方案、批准和进度从原对话、实际文件或已有授权记录核对，不从 context 推断，也不自动新建替代记录。完整方案的一次批准规则保持不变；自动压缩前语义保存的宿主边界详见任务上下文规则。

`testing` 保留显式调用入口。测试点、操作、预期、命令映射、报告和可读批准基线任务应在完整方案确认前呈现；已纳入批准内容的测试直接执行，独立发起 testing 则呈现完整测试方案并确认一次。报告语义与命令映射变化必须更新方案，结果及勾选更新不改变批准基线。

### Cortex SE

#### 概述

Cortex SE 是 Cortex 的便捷版：保留公共工程规则，减少部分技能，取消额外方案批准，并移除内置 Go 专属要求。共有规则以 Cortex 为基准保持一致；中文注释、英文日志属于公共规则，两版均保留。具体职责和约束见 [skills](plugins/cortex-se/skills/) 目录。

Cortex SE 同样要求基于源码证据、明确实施路径并验证结果。明确的实施请求可以在建立相关上下文和具体计划后继续执行；只有影响结果、契约、归属或范围的实质选择需要询问。用户只要求分析、设计或计划时，交付对应结果，不进入实施。

整项改动均有证据表明是机械编辑或纯人工展示文案的同义修正时，方案可合并说明调用链与逐文件伪代码，并写明依据。业务条件、技能指令或消费者不明确的文字使用常规形式；常规方案涉及两个生产实现文件时给出 Mermaid 时序图和独立伪代码。单测优先选可独立运行的目标用例。若唯一相关断言无法拆分，在计划列出最小测试组、目标断言、命令与附带用例，再按请求范围执行并核实目标实际运行。

Cortex SE 在明确实施请求与具体计划成立后直接登记功能、约束与验证项，在 `$HOME/.sessions/<session_id>/acceptance.md` 维护当前任务的清单。主控逐项验证需求覆盖、实际复杂度及既有业务影响，修复后用实际复验证据勾选受影响项。下一项实施获准且前一任务结案或交接后替换清单，长时间问答不会累积报告。纯问答、只读审查、仅保存指定方案和维护需求快照沿用各自规则。最终回复附验收状态链接、关键结果及异常处置，既有 Stop 对有效报告只需补缺少的链接。详见 [SE 登记与验收协议](plugins/cortex-se/skills/code-tracing/references/evidence-contract.md#implementation-delivery)。

Cortex SE 通过 SessionStart 和 UserPromptSubmit Hook 自动加载当前会话的需求与约束。AI 负责结合既有约束理解新输入、澄清冲突并更新文件；context 仅保留用户明确的当前有效需求和约束，不保存方案、进度、结果、授权记录、未决问题或历史。需求未变时无需改写；恢复后先读取，可控压缩前确认最新需求已保存。自动压缩前语义保存的宿主限制见任务上下文规则。

Cortex SE 同样使用 `$HOME/.sessions/<session_id>/context.md`；文件存在就读，缺失直接新建，不查找旧名、不做迁移或回退。新需求只替换受影响内容，保留其他有效约束；冲突先在对话中澄清，明确前不覆盖受影响的已存需求。方案、实际授权及进度从对话、实际文件或已有授权记录恢复，不从 context 推断，也不自动新增替代记录。详见 [Current Task Context](plugins/cortex-se/skills/using-cortex/references/task-context.md)。SE 仍按明确实施请求直接推进，只对未决实质选择询问一次；验证可隔离进行，也可本地执行后完整恢复。

```text
需求 → using-cortex 路由
     → 按需 code-tracing / systematic-debugging
     → brainstorming 分析需求、明确范围并设计；必要时澄清实质未知项
     → 行为改动先 writing-plans 明确如何实施
     → executing-plans 直接执行；用户指定时使用 subagent-driven-development
     → code-standards / requesting-code-review
     → verification-before-completion
```

#### 技能入口

| 技能 | 职责 |
| --- | --- |
| [using-cortex](plugins/cortex-se/skills/using-cortex/SKILL.md) | 请求路由、来源证据、范围与完成要求 |
| [brainstorming](plugins/cortex-se/skills/brainstorming/SKILL.md) | 分析需求、明确范围并设计；仅对未解决的实质选择询问 |
| [code-tracing](plugins/cortex-se/skills/code-tracing/SKILL.md) | 追踪与当前结论有关的源码路径 |
| [writing-plans](plugins/cortex-se/skills/writing-plans/SKILL.md) | 明确行为改动的实施路径，或交付用户请求的计划 |
| [executing-plans](plugins/cortex-se/skills/executing-plans/SKILL.md) | 执行已获授权的工作 |
| [subagent-driven-development](plugins/cortex-se/skills/subagent-driven-development/SKILL.md) | 用户要求时协调委派实施 |
| [code-standards](plugins/cortex-se/skills/code-standards/SKILL.md) | 生成或编辑代码的质量要求 |
| [systematic-debugging](plugins/cortex-se/skills/systematic-debugging/SKILL.md) | 证明观察到的失败根因 |
| [requesting-code-review](plugins/cortex-se/skills/requesting-code-review/SKILL.md) | 基于源码证据审查改动 |
| [verification-before-completion](plugins/cortex-se/skills/verification-before-completion/SKILL.md) | 用当前验证证据报告结果和缺口 |

### Pixelwright

Pixelwright 26.1130.1 把“先规划每个原生像素的颜色，再通过 Aseprite 逐层绘制”做成可复用流程。版本号沿用 Cortex 的“年末两位.月日.修订号”格式。规划者冻结完整 RLE 色图，实施者按图绘制，独立代理验证实际 ASE 的图层、像素和指定几何，再审查干净组合画面与原生细节；组合复核后才推进下一层。最终交付一个可编辑多图层 ASE、合成图和可使用的图集及元数据。

- 入口：[pixelwright 技能](plugins/pixelwright/skills/pixelwright/SKILL.md)、[原生像素契约与十个工具](plugins/pixelwright/skills/pixelwright/references/spec.md)、[角色交接](plugins/pixelwright/skills/pixelwright/references/roles.md)。
- 本机准备 Python 3.11+（含 `venv`、`ensurepip`）和 Aseprite。在游戏项目内首次调用 `doctor(project_root=游戏根目录绝对路径, aseprite_path=Aseprite可执行文件绝对路径)` 时，Pixelwright 在 `<游戏根目录>/.venv` 创建或复用独立环境，按插件随附的 `requirements.txt` 安装依赖。`doctor` 返回实际使用的 `python_executable`。依赖版本相符且可以导入时，后续连接直接使用该环境，可离线启动。
- Godot 项目以 `project.godot` 所在目录为根。创建素材时，将已有美术子目录作为 `resource_dir`，用 `create_asset(..., aseprite_path=...)` 绑定可执行文件，再用 `doctor(asset_path=...)` 验证实际配置隔离。已有素材可以凭自身的归属标记找到已准备的项目环境。
- 不传绑定时仍支持宿主转发的 `ASEPRITE_BIN` 或 PATH。安装命令为 `codex plugin add pixelwright@rning`；仅验证时沿用下文的可恢复安装流程，不永久激活。创建素材始终显式传入项目根目录和既有资源目录，不能把插件 cwd 当作调用项目；运行时不修改全局环境。
- 每个素材仅保留一个当前多图层 `asset.aseprite`；计划与状态归入当前 `state.json`。候选和逐层检查导出只在素材自己的 `.work`，提交或导出通过后清理。所有项目文件留在调用项目资源目录。
- 大图计划可先写进资源目录内 JSON，再用 `submit_plan(plan_file=...)` 冻结；[示例生成器](plugins/pixelwright/scripts/example_plan.py) 提供一个先验定义的 4×4 样例。不得从已绘制图片倒推计划。
- 支持精确不透明/透明 RGBA、原生整数几何检查、受限矩形修订、静态状态/朝向图集；不支持半透明、任意混合、动画、缩放旋转输出或生成式图片替代。独立角色依赖宿主真实代理隔离，身份字符串仅用于审计。

代表性请求：“使用 Pixelwright，在本项目已有美术目录中规划一个像素素材，先定义每层完整原生色图，交由 Aseprite 精确绘制，独立校验与看图，通过组合后再规划下一层，最终交付单个分层 ASE 与图集。”缺少项目位置、设计约束或真实代理能力时，应明确缺口，不能伪造规划、独立审查或审美通过。

验证按下文完整流程执行，额外覆盖真实 Aseprite 逐层绘制/重开、独立像素和几何错误分类、透明空层、组合门槛、矩形外保护、陈旧证据失效、图集像素/元数据/留白、500 KB 预览及 `.work` 清理。先做组件验证，再临时安装，核对实际来源/版本，并在新宿主会话调用安装版完成真实路径；所有本地变更精确恢复。结构或单次烟测不代表完整验证通过。

## 通用插件验证流程

本节适用于本仓库的两个插件，也可作为其他插件的验证指南。先按下文准备隔离环境或可完整恢复的本地环境，再在所选源码根目录选择待验证插件，进入该插件目录运行组件校验示例：

```bash
cd plugins/cortex
# 验证 Cortex SE 时，改为 cd plugins/cortex-se
```

本节是新建或修改 Codex 插件时可复用的验证指南，适用于纯 Skills 插件及包含 MCP、Apps、Hooks、Scripts 或 Assets 的插件。根据插件声明的实际组件选择检查项；不要求插件采用某一种工程流程或固定数量的技能。

```text
定义能力与验收标准
  → 确定插件格式及实际组件
  → 结构、路径、依赖校验
  → 独立子会话审查 + 主会话复核
  → 按组件进行功能验证
  → 本地安装/刷新 → 版本与安装资源核对
  → 新会话使用安装版进行端到端行为验证
  → 汇总全部结果和未完成项
  → 最终报告保存必要证据摘要
  → 清理过程产物并核对结果
```

### 完整验证的验收条件

新建或修改插件后请求“验证插件”，默认执行本节完整流程。不能由执行者自行缩小为源码检查、脚本检查或工具结构校验，也不能因为换了会话而省略步骤。

独立子会话审查、所选环境内安装及资源核对、新会话中的安装版行为验证均是必需阶段。已安装版本与待验证源码一致时，可核验该安装；否则在所选环境内安装或刷新。本地验证须在结束后恢复验证前的安装及配置状态。组件未声明可记为不适用，但不能把必需阶段标为不适用。

开始前明确所需工具、目标宿主、安装来源和测试环境。若子会话工具、安装权限、Hook 信任、外部依赖或目标宿主能力不可用，应记录阻塞和具体缺口，报告“完整验证未完成”，而不是改称另一种验证范围或笼统报告通过。外部写入和不可逆操作仍须其自身授权。

### 验证环境与恢复

- 验证可以使用隔离环境，也可以使用本地环境并在结束后完整恢复。两种方式均须遵守已授权的验证范围；正式源码的已批准修改和用户既有工作不属于应回退的验证副作用。
- 隔离验证使用源码副本，将安装、市场、配置、Hook 信任、依赖、缓存、临时文件、证据库和会话 context 放在独立目录。仅设置 `CODEX_HOME` 不足以隔离 `$HOME/.sessions`；核对实际宿主及子进程的 HOME、用户目录和其他状态路径，不直接复制整份日常配置。
- 本地验证前保存受影响资源的原始状态，并明确新增产物及恢复方式。结束后恢复验证引起的源码、安装、市场、配置、Hook 信任、权限、依赖、缓存和会话数据变更，清理新增产物；不得整体回退工作区或清空共享目录来代替精确恢复。
- 启动前核实解析后的路径、子进程继承环境及有效权限，排除其他插件对待验证插件的干扰；临时改变的插件启用状态也须恢复。沙箱或缓存问题优先使用进程局部设置处理，也允许在授权范围内进行可恢复的本地调整。两种方式均不可行，或仍缺少 Bash 执行、宿主能力时，才将相应检查记为阻塞。认证按宿主支持方式提供，不把凭证写入报告。
- 无论验证成功、失败或中断，都须停止本次进程、恢复本地变更并清理新增产物。隔离方式核对日常资源未改变；本地方式核对受影响资源已恢复原始状态，保留无关用户改动。最终报告列明验证及清理结果，恢复失败或残留不能被功能检查通过掩盖。子会话及子代理遵守相同规则。

以下是隔离方式的 Bash 前缀示例。`validation_root` 是本次创建的隔离根，`validation_source` 是其中的源码副本；先按上述规则核实路径与权限。路径必须是宿主可识别的绝对路径，Windows Git Bash 可用 `cygpath -am` 转换，不能把 MSYS 路径直接用作原生 Windows 进程的 HOME。

```bash
: "${validation_root:?Set the verified isolated root}"
: "${validation_source:?Set the isolated source copy}"
mkdir -p "$validation_root"/{home,codex,tmp,cache,appdata,localappdata}
validation_codex_dir="$validation_root/codex"
validation_env=(env
  HOME="$validation_root/home" USERPROFILE="$validation_root/home"
  CODEX_HOME="$validation_root/codex"
  APPDATA="$validation_root/appdata" LOCALAPPDATA="$validation_root/localappdata"
  XDG_CONFIG_HOME="$validation_root/home/.config" XDG_DATA_HOME="$validation_root/home/.local/share"
  TEMP="$validation_root/tmp" TMP="$validation_root/tmp" TMPDIR="$validation_root/tmp"
  XDG_CACHE_HOME="$validation_root/cache"
  PIP_CACHE_DIR="$validation_root/cache/pip" UV_CACHE_DIR="$validation_root/cache/uv"
  PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1)
```

该前缀不自动创建受限宿主权限，也不能阻止工具忽略环境变量；有效隔离和实际行为必须单独核实。

采用本地方式时，先完成原始状态记录，将 `validation_source` 和 `validation_codex_dir` 分别设为实际源码根目录和宿主配置目录；可使用 `validation_env=(env PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1)`，按实际需要补充进程局部设置。后续命令共用该前缀，不能误用隔离方式的目录或遗漏本地恢复。

### 等待与无进展处理

以下规则适用于所有验证阶段的命令、子会话、子代理和其他异步任务：

- 等待开始时记录任务标识、当前阶段、预期结果和最近一次有效进展时间；每 30 秒检查一次实际进展，单次阻塞等待不得超过 30 秒。
- 有效进展必须能对应验收目标，例如任务阶段推进、新结果完成或产物内容发生有意义的变化。进程存活、心跳、空轮询、重复日志、“仍在等待”以及仅更新时间戳不算有效进展，不得重置无进展计时。
- 连续 120 秒无有效进展，停止继续盲等，转入排查：核实任务是否实际派发、工具是否返回、是否存在阻塞，以及实际进程和子进程状态。无终端输出或等待事件未展示目标标识，均不能单独证明任务卡死或未派发；必须结合实际记录和结果判断。
- 仅在阻塞已处理，或已有证据表明任务正在产生有效进展时恢复等待。保留既有批准和已完成步骤，不重复派发完成任务，也不重复执行相同的空等待。
- 需要终止时，先明确要终止的任务和进程范围；发出终止指令后核实实际进程及子进程状态，并检查结果和产物是否仍在更新。控制工具返回、停止信号已发送或控制会话退出，不能单独作为实际任务已停止的证据。
- 向用户报告无进展后的排查结果或阻塞原因，不用重复状态消息代替实际进展。确实无法继续时，将对应验收项记录为“未完成”并保留具体缺口；只有实际结果证明不满足验收标准时才记为“失败”，不得因超时缩小验证范围或报告通过。

### 1. 定义验证范围

先列出插件解决的用户问题、支持与不支持的能力、目标宿主和运行环境。为每项能力定义可观察的成功结果、必要输入、依赖及错误行为，再选择相应工具和场景。

新插件应验证所有声明的组件及组合路径。修改既有插件时，验证改动部分及受影响的组件交接，同时检查插件整体的发现、加载和关键入口；不要将其他人的改动混入本次结果。

若目录属于 Git 仓库，在插件根目录检查工作树和暂存区；非 Git 项目可使用文件清单与版本记录确定范围。

```bash
git status --short -- .
git diff --stat -- .
git diff --cached --stat -- .
```

### 2. 确定格式并校验结构

先选择目标平台支持的规范，不混用不同格式的字段与校验工具：

- Portable Agent Plugins 包使用根目录 `plugin.json`，按声明的 `$schema` 校验；可包含根目录 `skills/`、`mcp.json` 及资源。
- Codex 兼容格式使用 `.codex-plugin/plugin.json`，可声明 `.mcp.json`、`.app.json`、技能及其他支持的资源。根目录存在已识别的 portable 清单时，应先检查平台对清单和兼容层的优先级规则。
- 检查名称、版本、描述、作者及目标平台要求的元数据；检查 JSON/YAML、目录层级、资源引用、相对路径和依赖声明。
- 所有声明的文件必须存在且可读。脚本所需的解释器、库、网络及认证条件应明确；模板占位符不能冒充完整配置。
- 未声明或不支持的组件应标为不适用，不能要求每个插件都具有 Skills、MCP 或 Hooks。

官方 `plugin-creator` 辅助校验器与通用 JSON Schema 校验并非同一覆盖范围。使用前确认当前工具支持的包格式；不能用兼容层通过的结果证明 portable 清单或公开发布审核也通过。

### 3. 执行适用的工具校验

以下示例从待验证插件根目录运行，使用 Bash（Windows 可用 Git Bash）。Python 版本及其他依赖以实际工具要求为准；Windows 可设置 `PYTHONUTF8=1` 读取 UTF-8 文件。工具不在下列目录时，调整变量；社区 `skills-ref` 需要已安装并位于 PATH 或已激活其虚拟环境。

```bash
plugin_root="$PWD"
plugin_codex_dir="$validation_codex_dir"
plugin_skill_creator="$plugin_codex_dir/skills/.system/skill-creator"
plugin_plugin_creator="$plugin_codex_dir/skills/.system/plugin-creator"
```

**清单校验。** 根据格式选择入口。下面对 portable 格式只演示 JSON 语法检查：还必须使用匹配其 `$schema` 的 JSON Schema 校验器完成规范校验；未执行时应记录缺口。当前 `plugin-creator` 的本地辅助脚本以 `.codex-plugin/plugin.json` 为入口。

```bash
if test -f "$plugin_root/plugin.json"; then
  "${validation_env[@]}" python -m json.tool "$plugin_root/plugin.json" > /dev/null || exit 1
  printf '%s\n' 'JSON syntax passed; validate the declared portable schema separately.'
elif test -f "$plugin_root/.codex-plugin/plugin.json"; then
  "${validation_env[@]}" python "$plugin_plugin_creator/scripts/validate_plugin.py" "$plugin_root" || exit 1
else
  printf '%s\n' 'No supported plugin manifest found.' >&2
  exit 1
fi
```

**技能校验。** 插件有 Skills 时，逐个校验实际声明或按规范发现的技能，而不是只校验修改过的技能。以下示例使用默认 `skills/`；兼容清单若指定其他目录，应按实际声明调整。没有技能是“不适用”，不是技能校验通过。

```bash
plugin_skill_count=0
for plugin_skill in "$plugin_root"/skills/*; do
  test -f "$plugin_skill/SKILL.md" || continue
  plugin_skill_count=$((plugin_skill_count + 1))
  "${validation_env[@]}" python "$plugin_skill_creator/scripts/quick_validate.py" "$plugin_skill" || exit 1
  "${validation_env[@]}" skills-ref validate "$plugin_skill" || exit 1
done
if test "$plugin_skill_count" -eq 0; then
  printf '%s\n' 'Skill validation: not applicable, or verify a custom declared skill path.'
fi
```

**改动格式检查。** 对 Git 项目分别检查已暂存和未暂存差异。范围外问题单独归属，不擅自修改，也不将失败的全树检查报告为通过。

```bash
"${validation_env[@]}" git diff --check -- . || exit 1
"${validation_env[@]}" git diff --cached --check -- . || exit 1
```

工具检查只覆盖其支持的格式、配置或结构，不能证明指令语义正确、功能可用、模型实际遵循，或发布审核已经通过。

### 4. 独立子会话审查与主会话复核

启动新的、只读子会话进行独立审查。给它待验证插件路径、声明能力、验收标准和范围，不传递主会话的预设结论；子会话不得再次派生审查者或修改源码。保留子会话标识及审查结果。

主会话须复核每项结论引用的实际文件、调用路径和影响，处理已证明的问题；子会话一句“通过”不能代替这次复核。子会话不可用时，这一阶段是阻塞项，不能直接省略。

对于技能、工具描述、Hook 和引用资料，检查：

- 用户目标、触发条件、输入、步骤、输出及停止条件是否清晰；显式用户指令的优先级是否明确。
- 是否存在无意义重复、语义冲突、前后矛盾、循环交接或缺失前置条件。
- 多技能或多工具是否职责重叠，是否能从一个组件的结果正确进入下一组件。
- 引用、元数据和依赖是否有效；示例是否与真实能力、参数和结果一致。
- 授权边界是否与实际操作匹配；缺少输入或依赖时是否会编造结果或执行未经授权的操作。
- 正文是否只包含与该能力有关的约束，详细资料是否按需引用，避免将某个具体插件的工作流当成所有插件的必备流程。

每个问题记录位置、触发条件、影响和证据。文本重复不一定是缺陷，必要的独立入口约束可保留；证据不足的问题应列为开放问题，不冒充已证明的故障。

### 5. 按实际组件进行功能验证

| 组件 | 检查内容 |
| --- | --- |
| Skills | 是否被正确发现；应触发和不应触发的请求；资源加载、步骤及输出是否符合该技能自身的约定 |
| MCP / Apps | 连接与发现、认证、参数和结果 schema、工具选择、读写边界、空结果及错误返回；需要时使用 MCP Inspector 直接调用工具 |
| Hooks | 实际声明的事件是否触发；参数、环境、依赖、超时、退出状态及失败处理是否正确；平台要求的信任设置是否完成 |
| Scripts | 依赖是否齐全；代表性输入、边界和错误输入的结果是否正确；文件或外部服务副作用是否在约定范围内 |
| Assets / UI | 引用文件能否加载；内容与工具结果是否一致；有 UI 时检查渲染、错误和状态恢复 |

先验证组件，再验证完整插件。组件不存在时标为不适用。外部访问、写入或破坏性操作应在已授权范围及合适测试环境中验证，不能因“做校验”自动获得权限。

代码测试根据组件的实际契约和改动选择有验证价值的用例，优先复用相关既有测试；不要用无关测试通过代替当前能力验证，也不要为了凑校验数量创建恒真断言或复述实现的测试。

### 6. 安装与版本核对（有副作用）

在所选宿主配置待验证源码和 marketplace，再安装待验证插件。正式源码的版本更新应属于已批准的开发修改，不混入验证操作。隔离方式安装最终源码的副本；本地方式先保存原安装、市场和配置状态，结束后恢复。安装和状态变更均须属于已批准的验证范围。

Codex 本地 marketplace 安装示例：将名称替换为已经配置并校验过的实际名称，不复制某个具体插件的标识。

```bash
plugin_name='my-plugin'
plugin_marketplace='my-marketplace'
"${validation_env[@]}" codex plugin marketplace add "$validation_source"
"${validation_env[@]}" codex plugin add "${plugin_name}@${plugin_marketplace}"
"${validation_env[@]}" codex plugin list
```

对于已有 Codex 兼容格式的插件，在所选源码目录中核对市场名称并校验清单。需要更新版本或缓存标记时，在开发阶段按获批文件范围处理，不把该写入混入验证命令；portable 包不能假设该兼容格式辅助脚本适用。

```bash
plugin_marketplace_path="$(cd "$plugin_root/../.." && pwd)/.agents/plugins/marketplace.json"
plugin_marketplace=$("${validation_env[@]}" python "$plugin_plugin_creator/scripts/read_marketplace_name.py" --marketplace-path "$plugin_marketplace_path") || exit 1
"${validation_env[@]}" python "$plugin_plugin_creator/scripts/validate_plugin.py" "$plugin_root" || exit 1
```

上面的示例使用本仓库的市场配置位置；其他插件应按所选源码实际目录设置 `plugin_marketplace_path`。非默认 marketplace 应向辅助脚本提供其实际路径，并确认来源指向待验证源码。检查最终清单及 diff 后执行已授权的安装；本地市场变更须恢复，不得用手工配置掩盖来源不一致。

安装完成后核对：

- 插件名、来源、版本及安装/启用状态与预期一致。
- 安装结果包含实际声明的技能、脚本、Hook、服务配置和资源，引用可被加载。
- 原样复制的本地资源可比较文件内容；经过生成或格式转换的资源按打包映射检查，不能一律要求源文件和转换产物字节相同。
- 在新任务中验证发现、触发、组件功能和端到端结果；更新服务元数据后按宿主要求刷新连接。

安装缓存存在、配置文件存在或版本一致，不足以证明所有组件已经运行成功。

### 7. 新会话验证安装版的端到端行为

完成前一阶段安装及资源核对后，启动新的验证会话，在目标宿主中启用安装版插件并运行代表性请求。使用安装路径，不能继续读取开发源码就当作安装版测试；原会话的静态推演不能代替此阶段。保留新会话标识、提示词、实际选择的技能/工具、参数、结果和错误，以便后续版本比较。

新会话与只读审查子会话职责不同：前者执行安装版的行为案例，后者独立检查源码和指令。使用支持独立上下文的子会话或新任务机制，不能只在原上下文中口头假设已切换。

| 场景 | 验证目标 |
| --- | --- |
| 直接请求某项声明能力 | 使用正确组件并完成约定结果 |
| 用不同表达表达同一目标 | 仍能正确识别能力，不依赖唯一关键词 |
| 缺少必要输入 | 按约定询问或返回明确错误，不编造输入 |
| 不属于插件能力的请求 | 不误触发或扩大职责 |
| 边界输入、空结果、依赖不可用 | 按约定处理，不伪装为成功 |
| 需要先前结果的跟进请求 | 正确传递标识、状态和上下文 |
| 涉及写入、权限或不可逆操作 | 授权与实际操作范围一致 |
| 多个组件协作 | 交接数据、执行顺序和输出语义一致 |

插件声明的特定业务规则应转化为该插件自己的测试场景，不作为通用插件校验标准。静态审查、场景推演和实际模型/组件调用分别记录；没有真实运行就不能报告运行时行为已验证。

### 8. 记录结果与回归范围

| 状态 | 记录要求 |
| --- | --- |
| 通过 | 明确验证对象、命令/请求及实际证据 |
| 失败 | 保留退出状态、错误、触发条件及影响 |
| 未执行 / 不适用 | 说明组件不存在、工具缺失、环境限制或未授权范围 |
| 证据不足 | 说明尚不能证明的关联或结果以及所需证据 |

逐项记录结构工具、独立子会话审查、主会话复核、组件功能、本地安装、资源核对和新会话行为验证的结果与证据。只有必需阶段均完成、没有未解决的阻断问题且过程产物清理核对完成，才可报告“完整验证通过”。任一阶段未执行、失败或证据不足，应报告“完整验证未完成”并列出缺口；任一工具的成功不能代替其他阶段。

修改名称、描述、schema、认证、Hook、资源或组件交接后，重跑受影响的案例，并检查整体发现、加载和关键入口。保存旧版与新版的实际结果，定位差异；没有执行的项目必须保留在报告中，不能用“插件通过验证”概括尚未验证的能力。

### 9. 过程产物清理

所有插件校验均应完成此收尾步骤：

- 创建产物时集中使用自有临时目录，记录路径、归属及用途；将临时文件与源码、用户既有文件、实际安装资源和正式工具分开。
- 校验结束且相关任务及实际进程不再使用产物后，将插件版本、校验工具和命令、会话标识、请求与结果、失败或缺口、必要输入输出摘要及清理结果归入最终报告。保留最终报告；临时日志、快照和报告草稿不作为永久交付物。未完成或失败的校验也应先记录实际状态，再清理已停止任务的产物。
- 删除本次创建的全部过程产物，包括测试项目、临时脚本和配置、原始日志、查询清单、模拟数据与临时证据库、子代理恢复记录、临时依赖环境及下载包。隔离宿主中的测试安装、信任配置和测试会话数据随隔离目录清理；本地验证则恢复原有安装和状态，精确删除本次新增的测试数据，保留既有会话、用户数据和无关改动。需保留的复用工具必须明确为正式工具；仅因未来可能使用，不得默认保留临时目录中的工具环境。
- 删除前核实目标的解析后绝对路径及归属；临时目录内产物核对目录边界，外置或本地宿主中的产物按已记录的本次验证关联逐项处理，不得清空共享数据目录。只删除清单内产物；无归属依据的文件保持原样并记录。
- 清理后重新检查目录、文件及外置临时记录是否仍有残留，更新最终报告中的临时路径引用，避免留下失效链接。报告实际清理范围和结果；失败或残留应明确列出，不能只凭删除命令返回成功宣称清理完成。

### 参考规范与工具范围

- [OpenAI：Package your plugin](https://developers.openai.com/plugins/build/plugins)：包格式、路径、组件声明及本地来源。
- [OpenAI：Build skills](https://developers.openai.com/plugins/build/skills)：技能编写、依赖及代表性请求。
- [OpenAI：Connect and test your plugin](https://developers.openai.com/plugins/deploy/connect-chatgpt)：先验证组件，再验证完整插件。
- [Agent Skills 规范](https://agentskills.io/specification)及 [skills-ref](https://github.com/agentskills/agentskills/tree/main/skills-ref)：技能格式和参考校验器。

以目标平台当前规范和当前工具实际支持的范围为准；本指南不代表公开插件目录的审核或认证。
