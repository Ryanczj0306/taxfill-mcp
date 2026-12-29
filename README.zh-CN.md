# taxfill-mcp

[English](README.md) · 简体中文

**让你的 AI 助手准备一份纸质美国报税表：taxfill 填写官方 PDF，核对算术，并告诉你具体如何签名和邮寄。**

![Status: pre-release](https://img.shields.io/badge/status-pre--release-orange)
![CI](https://github.com/Ryanczj0306/taxfill-mcp/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

> [!WARNING]
> taxfill-mcp **不是税务建议**，**不是报税代理**（也不是付费报税人）。它产出的一切都是**供你审阅的草稿**：每个数字由你核对，
> 每份表格由你签名，税表由你自己提交。它**不电子申报**（按设计只做打印后邮寄的纸质申报）。它只做**个人**报税表，
> 不做公司报税表。以 MIT 许可证开源，按"现状"提供，**无担保**。
>
> 本页是 [README.md](README.md) 的简体中文入口。英文文档是正式版本；两者如有出入，以英文为准。

## 功能

AI 负责访谈和推理；taxfill 负责算术、PDF 字段填写、一致性检查和报税的后续手续。

- **从引导式访谈到填好的表格。** 你的 MCP 助手（Claude Code、Claude Desktop/Cowork、Copilot、Codex CLI）会问对问题，
  读取你的 W-2 和 1099，并填写美国国税局（IRS）和州税务机关的官方 PDF。不知道的值留空，绝不编造。
- **不必信任大模型的心算。** 税额来自确定性的计算引擎，所用的逐年税法数据都注明出处。强制的核验关口检查每张表格自身的
  加减、跨表一致性和被截断的文字，并把 PDF 与助手交给它的引擎结果比对；助手还会查看渲染出的每一页。有些表格
  [没有可核对的算式（英文）](docs/COVERAGE.md)。
- **最后一公里也帮你做完。** 先用平实的语言给出结论（退税还是补税），再给出个人化的付款 / 打印 / 签名 / 邮寄清单。
- **私密且免费。** taxfill 在你的电脑上运行，不会把任何关于你的信息发往任何地方：没有云端、没有账户、没有遥测。
  它唯一的下载是从税务机关自己的网站获取空白表格（某个州的网站阻止脚本下载时，改用同一网址在 Internet Archive
  上的完全相同的副本）；有表格包的表格都会校验其 checksum（没有表格包的表格只记录 checksum，不做比对）。你的 AI
  助手会看到你提供给它的文件和回答，受其服务商的数据政策约束；taxfill 会在自己的错误信息里遮盖形似 SSN 的值。

## 快速开始

> **预发布（pre-release）：** 目前从源码检出运行。它**尚未发布到 PyPI**，所以 `uvx taxfill-mcp` 和一键安装的 `.mcpb`
> 包都还不能用。已知的缺口：[FAQ（英文）](docs/USER_GUIDE.md#faq)。

你需要 [`uv`](https://docs.astral.sh/uv/)（它会替你安装 Python）和 `git`。

**1. 安装、自检、离线试用。**

```bash
git clone https://github.com/Ryanczj0306/taxfill-mcp
cd taxfill-mcp
uv sync                 # 创建虚拟环境，安装各个包
uv run taxfill doctor   # 离线自检：每一行是 [ok]、[warn]、[FAIL] 或 [info]，如需修复，修复方法写在它下面
uv run taxfill demo     # 用一位虚构的纳税人跑一遍真实的工具：离线，在一个临时文件夹里
uv run taxfill tools    # 列出所有工具（服务器由你的 AI 助手自己启动）
```

`taxfill doctor` 从不联网，也不读取任何关于你的信息；只要有一项 FAIL，它就以退出码 1 结束。`taxfill demo`
只使用虚构的纳税人，从不碰你的工作区，也从不下载（`--list` 列出所有场景；每个场景演示什么、必须得到哪些结果：
[示例（英文）](docs/EXAMPLES.md)）。

**2. 连接你的 AI 助手**：使用检出目录的**绝对路径**，并安装工作流技能（skill），让助手遵守 taxfill 的规则
（填表前由你确认每一个值；核验关口必须通过）。`uv run taxfill doctor --clients` 会把下面每一段配置连同你的真实路径
一起打印出来（这段输出含有你的主目录路径，请不要贴到公开的 issue 里）。

- **Claude Code** — 为所有项目添加服务器，然后安装技能：
  ```bash
  claude mcp add --scope user taxfill -- uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill-mcp
  mkdir -p ~/.claude/skills/taxfill && cp skills/claude/SKILL.md ~/.claude/skills/taxfill/
  ```

- **Claude Desktop / Cowork** — 把下面的内容合并进 `claude_desktop_config.json` 的 `mcpServers` 对象（Settings →
  Developer → Edit Config），然后重启应用；再在开启代码执行（code execution）的前提下，把 `skills/claude` 文件夹
  复制为 `taxfill`（文件夹名必须与技能名相同），把它打成 ZIP，作为技能上传（[说明](https://support.claude.com/en/articles/12512180-use-skills-in-claude)）：
  ```json
  { "mcpServers": { "taxfill": {
      "command": "uv",
      "args": ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"] } } }
  ```

- **Codex CLI** — 用 `codex mcp add` 添加服务器，或者自己把同样的表写进 `~/.codex/config.toml`；然后把
  [`skills/codex/AGENTS.md`](skills/codex/AGENTS.md) 复制到你运行 Codex 的文件夹（或 `~/.codex/AGENTS.md`）：
  ```bash
  codex mcp add taxfill -- uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill-mcp
  ```
  ```toml
  [mcp_servers.taxfill]
  command = "uv"
  args = ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"]
  ```

- **VS Code（GitHub Copilot）** — 把下面的内容保存到 Copilot 自己的 MCP 配置文件 `~/.copilot/mcp-config.json`
  （如果设置了 `COPILOT_HOME`，则是 `$COPILOT_HOME/mcp-config.json`），对所有工作区生效；或者保存为某个工作区根目录下的
  `.mcp.json`。两者都使用顶层的 `mcpServers` 对象（[VS Code 文档（英文）](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration)）。
  然后把 [`skills/copilot/instructions.md`](skills/copilot/instructions.md) 复制到你所打开工作区的
  `.github/copilot-instructions.md`：
  ```json
  { "mcpServers": { "taxfill": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--project", "/ABSOLUTE/PATH/TO/taxfill-mcp", "taxfill-mcp"],
      "tools": ["*"] } } }
  ```
  旧的 `.vscode/mcp.json`（顶层是 `"servers"` 对象）是 VS Code 的 Local harness 所用的格式；Local harness 已弃用，
  将于 2027 年 2 月移除。新配置请使用上面的文件。

**3. 对你的助手说：** *"帮我准备 2025 年的联邦税表。"*（用英文说 *"Help me prepare my 2025 federal return."* 也可以。）
先填好[报税情况自述表（中文版）](docs/INTAKE_WORKSHEET.zh-CN.md)，访谈会快很多。

看不到工具？先运行 `uv run taxfill doctor`，修好所有 `[FAIL]` 行；再检查路径是否为绝对路径，并彻底重启客户端。
如果 Claude Desktop 报 `spawn uv ENOENT`，把 `"command"` 改成 `which uv` 打印出的完整路径。更多内容：
[故障排除（英文）](docs/USER_GUIDE.md#troubleshooting)。

## 不用 AI 助手：在浏览器里，或作为 Mac App 使用（开发中）

`taxfill web` 是一个中英文的本地应用，尚未发布：可以从源码检出运行，或者从源码构建一个 Mac App。它用简单的问题了解你的签证、在美天数
和家庭情况，告诉你该用哪张联邦税表和理由（或者还缺哪项信息），并保存你从 W-2、1099 等税表上抄下来的数字。
在规则覆盖你的情况时，它会填好 2025 年的联邦报税表，在表格旁边解释每个金额，让你逐项核对，再生成一份 PDF，由你自己签名、寄出；
没有核对完的草稿，每一页都有标记。2026 年目前只能估算：收到 W-2 以前先用最近一份工资单，结果填在官方表格上，每一页都标明不能提交，
并列出还要等什么、等到什么时候。它还能检查你已经提交的 2025 年联邦报税表：你手动输入主要的几行，或者让它读取报税软件保存的 PDF；
它把这些数字与你的税务文件对比，重新计算税额，给出原因和来源，并填好更正申报的表格供你核对。夫妻当中至少有一位不是全年都是税务居民的，它会把选择合报（税法第 6013 条）
和不作选择的数字放在一起对照，由两个人自己决定。卖出雇主给的股票（RSU、ESPP、期权），它会算出成本；国外银行存款的利息，它会换算成美元。
哪些情况它不算、哪些数字仍可能有误，见[已知限制（英文）](docs/dev/WEB_LIMITS.md)。另有用虚构人物走一遍的练习。
2025 年的州税目前只支持加州和纽约州，条件是全年住在那里，而且只有工资、利息和股息；它会算出金额，并生成一份供你照着抄的草稿。
其他州税它不算，也不会替你提交任何东西。它只在你自己的电脑上（127.0.0.1）响应。怎么使用和删除，见一页的
[使用说明](docs/web-app/GUIDE.zh-CN.md)；构建方法（英文）：[浏览器](docs/USER_GUIDE.md#the-web-app-taxfill-web)、[Mac App](desktop/README.md)。

## 一次会话如何进行

```
INTAKE → EXTRACT & CONFIRM → ESTIMATE & ROADMAP → RESIDENCY & SCOPE → POSITIONS → FILL → VERIFY → SUMMARY → FILE & PAY
```

依次是：访谈 → 读取并确认文件 → 估算与路线图 → 税务居民身份与需要报税的州 → 立场决策 → 填表 → 核验 → 总结 →
报税与付款。填表前你确认每一个读取出的值，打印前你批准总结。你采取的每一个立场都连同其法律依据记录在
`RECONCILIATION.md` 里，这就是你的审计轨迹。进度保存在本地工作区（`~/taxfill-workspace/<year>/`），过几天也可以接着做。

## 覆盖范围

支持哪些联邦和州的表格、哪些税务年度，以 [docs/COVERAGE.md](docs/COVERAGE.md) 为准：那里的表格由表格包自动生成，
始终与代码一致。尚未定稿的规划年度（目前是 2026 年）只用于规划：除 1040-ES 预估税凭单外，`fill_form` 拒绝填写该年度的
表格。正式报税前请先查看该页。

不支持公司报税表：Form 1065、1120、1120-S 和 5472。以你个人名义经营的生意填在 Form 1040 的 Schedule C 上，收入和支出由你提供。

## 隐私

以下与[用户指南（英文）](docs/USER_GUIDE.md)的 “Privacy, in plain words” 一节相同，如有出入，以英文版为准。

- **taxfill 在本地运行。** 引擎、服务器和命令行都在你的电脑上运行，不会把任何关于你的信息发往任何地方。你的
  **AI 助手**则是另一回事：它会读取你提供给它的文件和回答（除非你运行本地模型，否则就是云端模型），受其服务商的
  数据政策约束——请据此决定与它分享什么。
- **唯一的联网**是从税务机关自己的网站下载空白税表；如果某个州的网站拦截脚本下载，则改用同一网址在 Internet Archive 上完全相同的存档副本。凡是有表格包的表格，无论从哪里下载都会校验其 checksum（没有表格包的表格只记录下载到的 checksum，没有预先固定的值可供比对，也不会使用存档副本）。
- **没有遥测、没有账户、没有上传。** taxfill 自己不保存任何日志。
- **错误信息会脱敏。** 任何错误在回显某个值之前，都会先遮盖形似身份号码的内容（SSN/ITIN 格式、长串数字）——引擎自己的错误和命令行都是如此，因为工具错误会出现在助手的会话记录里。
- **工具结果带有本地绝对路径。** `fetch_blank`、`fill_form` 和工作区工具会返回每个文件的完整路径（包含你的主目录），因为助手要把它交给自己的文件工具（很多只接受绝对路径）；分享会话记录前请先检查。只提到某个文件的错误信息会把主目录显示为 `~`，你输入的任何路径也都可以用 `~/` 开头。
- **你的数据保存在一个你自己拥有的地方：** `~/taxfill-workspace/<year>/`（可用 `TAXFILL_WORKSPACE` 改到别处；早期版本留下的 `./taxfill-workspace` 仍可继续使用）。保存的个人资料和原始文件都在这里。填好的 PDF 则保存在助手调用 `fill_form` 时 `out_path` 指向的位置：技能文件会让助手使用当年的 `drafts/` 文件夹（`~/taxfill-workspace/<year>/drafts/`），所以下面的清除命令也会删除它们；如果你让助手存到了别的文件夹，这些文件需要你自己删除。
- 你在本地保存的任何文件都含有敏感数据——请保持操作系统的磁盘加密处于开启状态（FileVault / BitLocker）。
- 随时可以用一条命令 `uv run --project /ABSOLUTE/PATH/TO/taxfill-mcp taxfill purge <year>` 清除工作区（从 PyPI 安装后只需 `taxfill purge <year>`）：它会先覆写文件内容再删除；在写时复制（copy-on-write）文件系统和 SSD 上只能尽力而为，如实的说明见 [SECURITY.md](.github/SECURITY.md)。用完之后，也请删除你自己另外保存的文件。
- 发现隐私或安全问题，请通过 [SECURITY.md](.github/SECURITY.md) 里的私密渠道报告，不要公开提 issue。

## 文档

| 如果你想…… | 阅读 |
|---|---|
| 先整理好你的材料 | [报税情况自述表（中文版）](docs/INTAKE_WORKSHEET.zh-CN.md) · [English](docs/INTAKE_WORKSHEET.md) |
| 离线试用：用虚构的纳税人跑一遍真实的工具 | [示例（英文）](docs/EXAMPLES.md)（`uv run taxfill demo`） |
| 了解九个步骤、示例报税、故障排除、隐私和 FAQ | [用户指南（英文）](docs/USER_GUIDE.md) |
| 查询 MCP 工具、calc 运算，或给不支持 MCP 的助手用的 `taxfill` 命令行 | [工具参考（英文）](docs/TOOLS.md) |
| 查看每个表格、每个年度的覆盖情况 | [覆盖范围（英文）](docs/COVERAGE.md) |
| 浏览全部文档 | [文档索引（英文）](docs/README.md) |
| 第一次参与贡献（只用虚构数据） | [Your first contribution（英文）](.github/CONTRIBUTING.md#your-first-contribution) |
| 报告 bug、算错的数字或缺少的表格（不要附任何真实数据） | [新建 issue](https://github.com/Ryanczj0306/taxfill-mcp/issues/new/choose) |
| 私下报告安全或隐私问题 | [SECURITY（英文）](.github/SECURITY.md) |

## 许可

[MIT](LICENSE)。按"现状"提供，无任何担保。不是税务建议；税表由你自己审阅、签名并提交。
