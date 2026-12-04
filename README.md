# clause-audit

把国家标准 PDF 拆成「一条一张图 + 一段可检索文字 + 一条可填写记录」的目录，并在本地页面逐条核对、回写 Markdown。

**零安装、纯静态**：服务端只用 Windows 自带的 PowerShell，前端是单文件 HTML。日常核对不依赖 Python / Node / 第三方包，也不需要联网。只有从 PDF 拆解新标准时才需要 Python（仅标准库）。

## 快速开始

1. 双击 `start.bat`（默认 8765 端口并自动打开浏览器；可带参数，例如 `start.bat -Port 9000 -NoOpen`）。
2. 页面打开后点「选择标准目录」，用 Chrome / Edge 选中拆解好的标准目录（例如 `GB50174-2017`）。工具一次授权该目录，自动读取目录里的同名汇总 md（`GB50174-2017.md`）秒开章节列表。
3. 点章节卡片即按需读取该章的 `正文条目.md` / `条文说明.md` / `核对记录.md` 和截图；左栏条文、中栏说明、右栏记录。
4. 每条记录点「编辑本条」进入编辑态，此时才能点 `符合 / 不符合 / 不适用 / 待核实` 或写说明；点「完成」写回该章 `核对记录.md`，点「取消」放弃修改。浏览器后退键可直接返回目录。
5. 再点「选择标准目录」可加载另一本；右上角下拉只在当前页面会话内保留历史，重启后清空。

要求：Windows 7+（PowerShell 5.1+）、Chrome 或 Edge。

## 标准目录结构

核对工具读取的是已经拆解好的目录，一本标准一个文件夹：

```
<标准号>/
├── <标准号>.md          汇总信息文件（顶层是 JSON 块，工具靠它秒开目录页）
├── 01_总则/
│   ├── 正文条目.md      条款号 + 识别文字 + 截图链接
│   ├── 条文截图/        一条一图，跨页为 _p1 / _p2
│   ├── 条文说明.md
│   ├── 条文说明/
│   └── 核对记录.md      ## 条款号 + **结论**：待核实
└── 02_.../
```

汇总 md 由 `skill/scripts/build_index.py` 生成，不要手写。截图目录名以汇总 md 里的 `imageDir` 为准（附录是 `附录A表格/`）。

## 从 PDF 拆解一本新标准

完整流程见 [`skill/SKILL.md`](skill/SKILL.md)：六步流水线（取结构 → 聚合行与锚点 → 裁图 → 生成 md → 生成汇总 md → 自检）。

脚本只用 Python 标准库。本仓库不含标准 PDF 与拆解产物，请自行准备 `原文/` 与 `拆解/` 目录；以下命令从它们的父目录（项目根）执行，例如：

```bash
python clause-audit/skill/scripts/verify.py --root 标准文件与拆解/拆解/<标准号>
python clause-audit/skill/scripts/build_index.py --root 标准文件与拆解/拆解/<标准号> --title "标准名称"
```

收尾判据：`verify.py` 0 错误；正文条数 = 核对记录条数；每条都有截图。

## 目录结构

```
clause-audit/
├── start.bat             零安装启动入口
├── serve.ps1             PowerShell TcpListener 纯静态文件服务
├── web/index.html        单文件前端（内联 CSS/JS）
├── skill/                拆解 skill：SKILL.md + 六步流水线脚本
└── legacy/               旧 Python 实现与配置样例，仅作参考
```

`serve.ps1` 只提供静态文件：没有 `/api/*`、不上传、不写缓存；所有标准文件读写都在浏览器里通过目录句柄完成，后端不接触标准文件。

为什么必须选目录而不是单个 md：`showOpenFilePicker()` 只授权选中的那一个文件，页面读不到同目录的正文和截图，也无法写回 `核对记录.md`，进入章节必然二次授权。选一次目录后，目录页仍只读汇总 md 秒开，进章节零弹窗。

## GitHub 仓库与在线演示

仓库：<https://github.com/highlight0226/clause-audit>（公开，默认分支 `main`）。

在线演示：<https://highlight0226.github.io/clause-audit/>（GitHub Pages，纯静态）。打开后点「选择标准目录」选中本机的标准文件夹即可核对；标准文件只在浏览器本地读写，不会上传到网站。需 Chrome / Edge。

本机直接 `git push` 到 github.com 会触发网络重置，推送请走 API 脚本（只访问 `api.github.com`）：

```bash
node tools/push_via_api.mjs --probe      # 先探连通
node tools/push_via_api.mjs --dry-run    # 看待推送提交，不写远端
node tools/push_via_api.mjs              # 正式推送
```

凭证取自环境变量 `GITHUB_TOKEN`，或 `git credential fill` 中保存的 token。脚本用 Git Data API 逐提交重建，保证本地与远端 SHA 一致；遇到网络重置立即中止，不会改用 `git push`。

## 记录格式

```markdown
## 13.2.3

**结论**：符合

- 疏散距离 40m/22m 已按表 13.2.3-1 核对
```

结论只允许 `符合 / 不符合 / 不适用 / 待核实`，写在记录首行 `**结论**：X`。进度口径：已判定 = 符合 + 不符合 + 不适用（待核实不算完成）。合并说明用范围标题，例如 `### 13.1.2～13.1.4`。

## 条款原文以截图为准

OCR 文字只当索引，不替原文猜字。强条以发布公告为准（GB 50174-2017 为 8.4.4、13.2.1、13.2.4、13.3.1、13.4.1），不靠黑体推断。
