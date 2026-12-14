---
name: std-decompose
description: 把国家标准 PDF 拆成"逐条可核对"的多栏目录（编号只读栏 md、条款级截图、0 号审核记录），并接入本地核对工具；也用于重建、扩充或排查已有拆解目录。栏目数量与排列按标准实际情况定制，样板为 GB 50174-2017《数据中心设计规范》。触发词：拆解标准、条文拆解、标准拆解、条款截图、核对工具、GB50174 拆解。
---

# 标准条文拆解

把一本国标 PDF 变成「一条一张图 + 一段可检索文字 + 一条可填写记录」的结构化目录，供逐条合规核对。

## 目录约定

```
标准/                            ← 项目根（GitHub 仓库 clause-audit）
├── clause-audit/                工具本体：serve.ps1 + web/ + skill/
│   └── skill/                   本 skill（scripts/ 为六步流水线）
└── 标准文件与拆解/
    ├── 原文/
    │   ├── 已拆解/GB50174-2017.pdf   已拆标准原件，保留不动
    │   └── 待拆解/GBTxxxxx-YYYY.pdf  待拆标准（命名去斜杠）
    └── 拆解/GB50174-2017/        拆解产物，每章一个目录
        └── GB50174-2017.md       标准信息汇总（schema 2，build_index.py 生成）
```

新增一本标准：把 PDF 放 `原文/待拆解/`（命名去斜杠，如 `GBT41783-2022.pdf`），先按下面的「执行前确认」和用户定好栏目，再拆解到 `拆解/<标准号>/`，最后跑 `build_index.py` 生成同名汇总 md 并把原件移到 `原文/已拆解/`；工具一次选标准目录即可识别，无需改代码。

## 执行前确认（必须先做）

拆解前**不要直接开跑**，先和用户确认以下六项，并把结果写进本次拆解的配置。不同标准的栏目数和页码范围差别很大，照搬样板会拆错：

1. **要拆分识别哪些文件**：原文 PDF 的完整路径；若正文、条文说明、附录分在不同 PDF，逐个列出。
2. **文档中的章节范围**：正文与说明各自的 PDF 页码区间（`--body-pages` / `--note-pages`），以及是否有附录、附录在第几页。页码从 structure 的页序算起，页面图编号 = 页序 + 1。
3. **预设几个栏目**：默认样板是 `1-正文条目` + `2-条文说明` + `0-审核记录`（3 栏）。按标准实际内容确认是否需要更多栏（如 `3-对照表`、`3-附录`），或更少（只有正文 + 审核记录，2 栏）。
4. **如何生成和排列**：每栏给出编号、文件名、栏标题、条目标题级别（`###` 普通栏 / `##` 附录整表栏）、图片目录名。规则固定：编号 1…N 的栏按编号从左到右显示且只读；0 号栏固定最右，是唯一可编辑的审核记录；`annotations.md` 不参与编号，只做文字标注。
5. **正文文字来源**：先探测 PDF 文字层是否可用（取一条中文正文，`NFKC` 归一化后若中文字符占比 <20% 或出现整片乱码，判定不可用）。**发现不可用时必须停下来询问用户**，不要自行决定：

   - 方案 A：填入公开电子版文字作「参考文字」（`fill_reftext.py`），改正明显 OCR 错字，明确标注「以截图为准」；
   - 方案 B：保持纯截图骨架，不填文字，核对时逐图看原文；
   - 方案 C：换一个文字层可读的源文件（官方可复制文本、其他渠道 PDF）；
   - 方案 D：**OCR 自动填字**（`ocr_fill.py` + `fill_ocr.py`）——把 OCR 识别的文字作为正文内容填入，用于文字层乱码时替代 / 正确率高时预校正，仍以截图为准、校对模式逐条修正。
   - 方案 E：**从 ima 知识库取正文**（ima connector）——文字层 CID 乱码、且标准已存进 ima 时优先选。ima 服务端解析的正文通常比本地 OCR 更完整（表格/公式/条款结构保留好），但仍是「参考文字」，关键数值按截图核。

   **文字层不可用时的方案优先顺序**（按文字质量 + 获取成本 + 可靠性排序，供询问用户时作推荐依据）：

   0. **探测文字层**：可读则直接用，不进入任何方案（GB 50174 属此类）。不可读（CID 乱码/扫描页）才从下面选。
   1. **E · ima 正文**：标准在 ima 且库可读时首选——最快最完整，表格/公式/结构保留好；库「限制导出」读不到时顺延。
   2. **A · 公开电子版**：与 E 同类（现成好文字），只是来源不在 ima；填前跑错字初筛。
   3. **D · 本地 OCR**：随时可做、可复现，兜底可靠。实测 GB/T 36448 的 OCR 157 条仅 1 处格式疑点，反而优于公开电子版（45 条 9 处错字）——所以它是可靠的第三顺位，不是最差。
   4. **B · 纯截图骨架**：都不行时的保守选择，不填文字、逐图核对，工作量最大。
   - **C · 换源文件是横切方案**：不占固定顺位；任何时候拿到文字层可读的官方 PDF，直接回到第 0 步，质量最高，但依赖能否找到。
   - **铁律不变**：无论哪个来源，关键数值/A-B-C 等级字母/限值都以截图为准，来源优先级只决定文字填得多快多准，不决定最终判定。

   用户选定后再继续。选定 A 时，把参考文字单独存成 `work/public_text.json`（编号→正文），用 `fill_reftext.py --root ... --text ...` 填入；只填第一栏（要求），第二栏因编号对齐但内容是测试/说明，填同一份文字会误导。

   **方案 E（ima 正文）流程**：
   1. 用 ima 的「查库 → 查内容 → 读内容」链路：`get_knowledge_base_list` 找知识库 → `search_knowledge_chunk_pro` 按标准号定位条目拿 `media_id` → `fetch_media_content` 读完整正文。**注意**：部分知识库「限制导出」，MCP 读不到正文（报"该文件获取失败"），此时退回方案 D；能读的库再继续。
   2. 把正文落盘到 `work/ima_fulltext.md`（保留 `#`/`##`/`###` 标题与表格），再按标准实际情况选用：
      - 若章节结构与原书一致 → 用 `build_md.py --text work/ima_fulltext.md ...` 直接生成（同方案 A）；
      - 若有跨章合并/错位分节等复杂结构 → 参照 `GBT41783-2022/work/build_compose.py` 写配置化组装脚本（按章节 JSON 指定条款号与拆分规则）。
   3. 无论哪种，文首标注「正文来自 ima 电子版参考文字，以截图为准」，校对模式可逐条修正。
   - **ima 只能取文字，不能下载 PDF**：MCP 没有下载接口、客户端也不保证缓存原文件；原文 PDF 仍需用户手动导出放到 `原文/待拆解/`。但正文这一步省掉了 OCR，且 ima 表格/公式质量高（GBT41783 实测 12 张表完整带入）。

   **方案 D（OCR 自动填字）流程**：
   ```bash
   # 1. 安装（实测 Python 3.13 可用组合）
   #    ⚠ 旧包 rapidocr_onnxruntime 1.4.4 要求 py<3.13，装不了；用新版 rapidocr 3.10.x
   pip install rapidocr --no-deps
   pip install "numpy<3" opencv-python-headless pyclipper Shapely PyYAML tqdm omegaconf requests colorlog six
   #    可选：从 PDF 渲染整页图 pip install pymupdf
   # 2. OCR 提取：复用 probe.py 的 lines.json 锚点，按 y 坐标切分到条款
   python ocr_fill.py --lines work/lines.json --pages work/pages \
       --out work/ocr_text.json [--kind body] [--pdf 原文/待拆解/xxx.pdf --dpi 300]
   # 3. 填入正文（纯文本、无行内标记；文件头声明 OCR 来源，幂等可重跑，保留截图 + 以截图为准）
   python fill_ocr.py --root 拆解/<标准号> --text work/ocr_text.json [--columns 1]
   ```
   **装包坑**：`rapid_table` 要 `opencv_python`，与 `rapidocr` 的 `opencv-python-headless` 冲突，所以 `rapidocr` 用 `--no-deps` 装再手动补依赖；不要直接 `pip install rapidocr`（pip 解析会报 ResolutionImpossible）。

   `ocr_fill.py` 后端可换 `--backend rapidocr|paddleocr`（有 GPU 用 paddleocr）；`fill_ocr.py` 用 `--map id_map.json` 把 md 编号映射到 OCR 编号（如 `7.3.a→6.3.1`）。**铁律不变**：OCR 填的字是占位正文，尚未逐条核对，关键数字/等级字母按截图校准；校对模式逐条改（check.md 覆盖层，接受才写回）。

   **GB/T 36448 实测参数**（CID 字体全乱码、字母列项多、页面更高）：
   ```bash
   # 整页图 144dpi（1191×1684），页脚 y≈777，正文右边界 x≈560
   ANCHORS=(ch6letters/*-letter-anchors.json)   # 字母列项锚点，必须合并否则 6.2.1.a 等切不出
   python ocr_fill.py --lines work/lines.json --pages work/pages6 --png-dpi 144 \
       --footer 770 --x1 560 --extra-anchors "${ANCHORS[@]}" \
       --fill-from-crops 拆解/GBT36448-2018 --out work/ocr_text.json
   ```
   - `--footer` 默认 535 是 GB50174 页脚；GB/T 36448 必须传 770，否则 y>535 的 6.5.1/6.10.x 等被当页脚丢掉。
   - `--x1` 默认 372；GB/T 36448 正文到 x≈560，不传会切掉右侧。
   - `--extra-anchors`：字母列项锚点（`letter_items.py` 产出）必须与数字锚点合并，否则 `6.2.1.a` 这类编号只切出父级 `6.2.1`。
   - `--fill-from-crops`：probe 漏锚点的条款（6.5.1/6.10.x 等）直接 OCR 其**条款截图**补齐，比整页切更准。GB/T 36448 实测 157/157 全覆盖。
   - 实测 OCR 质量优于公开电子版：45 条公开文字有 9 处疑似错字（穴余/焦装箱/5001x），OCR 填的 157 条仅 1 处格式疑点。

6. **表格处理方式**：若标准含附录整表或正文表格，先用 `table_survey.py` 评估（见「六步流水线」步骤 4 的分支），把每张表的复杂度与 RapidTable 适用性列给用户，由用户逐张决定 A 自动提取 / B 人工整理 / C 保持截图。**不要自动提取表格**——RapidTable 结构识别准但文字填充不可靠。

**方案 A / D 填字后的错字初筛**：两种来源都可能有错字（公开电子版多为 OCR 产物、本地 OCR 也会错）。填完后跑 `proofread_text.py` 出**疑似错字报告**，只标记不改原文：

```bash
# 方案 A：填之前先看公开电子版文字
python proofread_text.py --text work/public_text.json --out work/疑似错字报告.md
# 方案 A 已填入 md / 方案 D 已填入 md
python proofread_text.py --root 拆解/<标准号> --source ref  --out work/疑似错字报告.md   # 参考文字行
python proofread_text.py --root 拆解/<标准号> --source ocr  --out work/疑似错字报告.md   # 文件头声明 OCR 的正文段
# 需要模型参与时导出 prompt（在支持 LLM 的环境跑，或交对话逐条审）
python proofread_text.py --text work/public_text.json --out ... --llm-prompt work/审稿prompt.txt
```

规则词典抓已知错字（`穴余/冗余`、`焦装箱/集装箱`、`5001x/500lx`）、标准号破折号、列表缺括号、科学计数缺指数、数值缺单位、CID 乱码残留等；**「缺单位/缺指数」标「不可猜，须看截图」**。OCR 校正后再跑一次：两个独立信源都指向同一处，可信度更高。确认后的修正——少量在校对模式逐条改（check.md），成批则扩充 `fill_reftext.py` 的 FIXES。

确认时用这样的表格向用户复述并征得同意：

| 编号 | 文件名 | 栏标题 | 条目级别 | 图片目录 | 来源 |
|---:|---|---|---|---|---|
| 1 | `1-正文条目.md` | 正文条目 | `###` | `1-正文条目_图片/` | 原文 PDF 第 10–58 页 |
| 2 | `2-条文说明.md` | 条文说明 | `###` | `2-条文说明_图片/` | 原文 PDF 第 63–115 页 |
| 3 | 按需增删 | | | | |
| 0 | `0-审核记录.md` | 审核记录 | 固定 | 无 | 工具生成 |

## 每章的产物

```
10_网络与布线系统/
├── 1-正文条目.md        条款号 + 识别文字 + 截图链接（表格保留为 md 表）
├── 1-正文条目_图片/     一条一图；跨页 10.2.13_p1.png、_p2.png
├── 2-条文说明.md        按条分节；合并说明写成 10.2.3～10.2.5
├── 2-条文说明_图片/     一条一图；独立插图另存 附图1_图9_图名.png
├── 0-审核记录.md        ## 条款号 + **结论**：待核实（唯一可编辑）
└── annotations.md       文字标注，按需生成，不参与编号
```

截图目录**按栏一一对应**：`<栏号>-<栏名>_图片/`，与该栏 md 同名。这样栏数增减、换标准都不用改目录规则，工具也不会把第二栏的新图放进第一栏目录。

多栏时照此规律扩展：`3-xxx.md` 是第三个只读栏，排在 `2-` 之后、`0-` 之前。

## 六步流水线（scripts/）

所有脚本（除 OCR/表格的可选依赖外）只用标准库，参数用 `--help` 查。以下命令**从项目根目录执行**（`work/` 是临时目录）。以 GB 50174-2017 为例。

**主链是六步**（1 取结构 → 2 锚点 → 3 裁图 → 4 生成 md → 5 汇总 → 6 自检），其中**三个决策分支**按条件插入，不是每本标准都走：

| 分支 | 在哪一步 | 触发条件 | 用什么脚本 |
|---|---|---|---|
| 层级探查 | 步骤 2 **之前** | 编号级数不明 / 数字字母混用 | `catalog.py`（定 `--min-level/--max-level`、`--schemes`） |
| 文字来源 | 步骤 4 **之前** | 文字层不可用（确认项 5 选了 A 或 D） | `fill_reftext.py` / `ocr_fill.py`+`fill_ocr.py` |
| 表格处理 | 步骤 4 **之后** | 有附录整表或正文表格（确认项 6） | `table_survey.py` 评估 → 用户逐张定 A/B/C |
| 关系与引用 | 步骤 4 **之后** | 多栏需要对应表 / 质检引用 | `refs.py`、`relations.py`、`letter_items.py` |

下面按主链顺序讲，每个分支在对应步骤处标注。

**1. 取结构**（runs 级 bbox 是后续一切的基础）

```bash
sh <workbuddy-pdf>/scripts/run.sh 标准文件与拆解/原文/已拆解/GB50174-2017.pdf work/doc.json -f structure -q --json
sh <workbuddy-pdf>/scripts/run.sh 标准文件与拆解/原文/已拆解/GB50174-2017.pdf work/pages  -f png --dpi 200 -q --json
```

`run.sh` 的绝对路径随安装位置变化，用 `--help` 确认；页面图命名 `page-0001.png`，编号 = structure 页序 + 1。

**2. 聚合行与锚点**

> **分支① 层级探查（本步之前）**：编号级数不明时先跑 `catalog.py`，详见下方「目录树与统计」小节。它直接产出 `probe.py --expect` 要的叶子清单，别靠肉眼猜级数。

```bash
python clause-audit/skill/scripts/probe.py --structure work/doc.json --out work/lines.json \
    --body-pages 10-58 --note-pages 63-115 --expect work/clauses.txt --report work/probe-report.md
```

四级编号标准（如 GB/T 36448-2018）加 `--min-level 2 --max-level 4`；默认 `3 3` 级，GB 50174 行为不变。

- 同一页内 y 相差 ≤3pt 的 run 合并成一行；
- 行首 x ≤115 且匹配 `N.N.N`（或 `--max-level 4` 时的 `N.N.N.N`）即条款锚点（先归一化：去空格、`O/o`→`0`、`．`→`.`）；
- **叶子归约**：有子级的编号（如 `6.2.2`）降为分组标题，只有叶子编号（如 `6.2.2.1`）成为可核对条目；
- `--expect` 传一份**叶子编号**清单，脚本会报「漏抓/多抓」，这是发现 PDF 丢块的主要手段；清单里的编号也会做 OCR 归一化。

**3. 裁图**

```bash
python clause-audit/skill/scripts/crop.py --lines work/lines.json --pages work/pages \
    --out 标准文件与拆解/拆解/GB50174-2017/13_消防与安全/1-正文条目_图片 --kind body --from 45 --to 50 \
    --manifest work/crops-body.json
```

- 上下边界取**相邻锚点 y 的中点**再偏移（GAP≈4pt）；`run.y` 是字形顶面不是基线，用固定偏移必切进上一条；
- 裁完再过一遍墨迹 bbox 去掉上下空白；
- 页脚用 `• N •` 定位下边界，别用固定页高（不同书页脚位置不同）；
- **页面渲染 DPI 必须与 `--dpi` 一致**：`crop.py --dpi` 默认 200，若页面图按 144 渲染就必须显式传 `--dpi 144`，否则裁图整体偏移；
- GB/T 36448 版式：正文横向到 x≈560 points，页脚 y≈777，用 `--x1 560 --footer 770`；中文路径下 PDF 渲染会失败，在 PDF 所在目录用相对文件名调用；
- 跨页：本页末行以 `。；：!?` 结尾就不续页，否则接下一页并命名 `_p1/_p2`；
- **`--no-continue`：禁用跨页续页**。条款都在本页写完的标准（如 Uptime Tier）必须加，否则 footer 附近无文字时 `last_line` 返回空被当成"未写完"，会把下一页的下一条标题裁进本条截图；
- **`--skip 2.2,2.3,…`：这些编号只作裁切边界、不输出截图**。多级条款里父级标题（如 `2.4 Tier IV`）被叶子归约掉时，它的标题行夹在上一条末尾和下一条之间，不把它作为边界就会混进上一条截图。做法：把父级标题锚点并入 `lines.json`（按页/y 排序），`--skip` 列父级编号，叶子截图照常输出。
- **父级标题混入问题的最佳解法：直接用 structure 的标题块 y 裁图**。像 Uptime Tier 这类 PDF，structure 里每个条款标题（叶子 `role=body` + 父级 `role=heading`）都有独立的 block 和精确 `source.box.y`。把所有编号标题块按 (page,y) 排序，每条裁「本标题 y → 下一个标题 y（含父级）」，跨页裁到页底不续页，就能保证叶子截图绝不混入父级标题——比 probe 锚点 + `--skip`/`--no-continue` 更可靠。参考实现 `.work/TIA942C/crop_topo.py`。例外：个别条款号粘连在上一条正文末尾（如 2.3.3 粘在 "b) …需求。2.3.3" 里）没有独立块，需手工补锚点。
- **验证方法：缩略图拼图批量核对**——把所有截图缩略后拼成网格，每张标文件名，一眼就能看出哪张开头条款号对不上、哪张混入了下一条标题。比逐张打开快得多。

**4. 生成 md**

> **分支② 文字来源（本步之前）**：按确认项 5 的决定——文字层可读直接用；选 A 用 `fill_reftext.py` 填参考文字；选 D 用 `ocr_fill.py`+`fill_ocr.py` 自动填字；选 E 从 ima 读正文落盘到 `work/ima_fulltext.md` 再组装。命令见「执行前确认」的方案 D / E。

```bash
python clause-audit/skill/scripts/build_md.py --text work/body.md --lines work/lines.json \
    --crops work/crops-body.json --out 标准文件与拆解/拆解/GB50174-2017 \
    --kind body --file 1-正文条目.md --record-file 0-审核记录.md \
    --title "GB 50174-2017《数据中心设计规范》" \
    --meta "标准：GB 50174-2017（2017-05-04 发布，2018-01-01 实施）" --record
```

文字优先用「官方电子版可复制的文本」；只有扫描件时才用 PDF 文字层，并接受 OCR 噪声（见下）。

**每栏跑一次**，用 `--file` 指定该栏文件名（如 `2-条文说明.md`、`3-对照表.md`），用 `--heading` 指定条目标题级别（附录整表栏用 `##`）。**图片目录默认跟 `--file` 同名**（`1-正文条目.md` → `1-正文条目_图片/`），只有要放到别处时才用 `--imgdir` 覆盖。`--record` 配合 `--record-file` 写出 0 号审核记录，每条 `**结论**：待核实`；只在生成第一栏时带 `--record`，避免重复覆盖。

多级标准同样传 `--min-level 2 --max-level 4`；父级编号自动写成 `## 节标题`，节归属按编号前缀现算（`6.2.2.1` 归 `6.2.2`，其后的 `6.2.3` 回到 `6.2`）。合并说明范围 `6.2.2.1～6.2.2.4` 会自动展开校验。级数、叶子归约正则与 `probe.py` 共用 `scripts/clause_num.py`，不要两边各写一份。

**非数字条目号**：若条目号是 `abc`、`A.1`、`GB50016-2014` 这类不带空格的 token（常见于引用标准章、附录表），给 `build_md.py` 传 `--plain-ids`：按 `### <id> <标题>` 收条目、`## <id> <节名>` 收节标题，不做数字叶子归约与范围展开。文本没有 `# 章号 章名` 时用 `--chapter-num 5` 指定输出章目录号。`probe.py` 的数字锚点不适用于这类条目，通常直接由人工/电子版文本生成 md，不需要截图。

**统一编号层 `clause_id.py`**（多形式多级）：把编号抽象成「段序列 + 段类型」，段类型支持 `num`（6.2.1）、`alpha`（7.3.a / A.1）、`circled`（①）、`cn`（十二）、`roman`（Ⅳ）、`bracket`（（1）），可任意组合。对外提供 `parse_id / match_id / parse_any / norm_id / compare_id / parent_id / chain_id / is_prefix_id / leaf_ids / expand_id_range / build_tree`。

**对应关系表 `relations.md`（schema 4 表格驱动显示）**：本质是**一张分栏表格**，以类 CSV 形式逐行存储，显示时**相同单元格合并**（像表格的 rowspan/colspan）：

```markdown
```csv
行号 | 要求 | 测试 | 附录
1 | 6.3.1 | 7.3.a | A.1
2 | 6.3.2 | 7.3.b | A.1      ← 附录栏与上行同值，显示时合并
3 | 6.4.2.4.1 | 7.4.2.d | A.2
4 | 6.4.2.4.2 | 7.4.2.d | A.2   ← 测试栏与上行同值合并；一对二拆成两行
```
```

- **行号**（首列）：不显示，作为**审核记录 md 的索引**（`## 行号`）。行 = 核对单元，审核记录逐行独立。
- **单元格**：**每格只填一个条款号**（原文 md 标题号）。一对多/多对一/多对多一律拆成多行，不写同格多值。
- **单元格合并**：显示时相邻行同栏同值 → 纵向合并（`grid-row: span N`），只影响展示，不改审核记录。一对多就是"多行 + 某栏合并"。
- **栏数任意**：表头有多少栏就显示多少栏；不用把 7.3.a 强行映射成 6.3.1 写进 md 标题，各栏保留原始编号。
- 向后兼容 schema 1/2/3（JSON 块），`parseGrid` 优先识别 `csv` 块。

迁移脚本：`grid_from_relations.py` 把旧 schema 转 CSV 表格，并把审核记录从「条款号索引」迁为「行号索引」：

```bash
python clause-audit/skill/scripts/grid_from_relations.py --root 拆解/GBT36448-2018 [--dry-run]
# verify.py 自动按 schema 4 的 CSV 行号核对审核记录
```

`restore_orig_ids.py` 可从图片链接名还原被映射篡改的标题并重建 relations（旧章迁移用）：

```bash
python clause-audit/skill/scripts/restore_orig_ids.py --root 拆解/GBT36448-2018 \
    --map work/letter_map_merged.json [--dry-run]
```

汇总 md 在检测到任一章有此文件时自动写顶层 `relationsFile: relations.md`。

> **注意：以下 `relations.py` 生成的是旧格式（schema 1/2/3，关系类型 `one-to-one` 等），仅用于旧章迁移/兼容。新建关系请直接写 schema 4 CSV 表格**（格式见上）。旧文件可用 `grid_from_relations.py` 转成 CSV。

```bash
# 从 refs.json 生成（旧格式）
python clause-audit/skill/scripts/relations.py --refs work/refs7.json \
    --out 章节/relations.md --title "第6章 ↔ 第7章" --from-col 2 --to-col 1
# 从 letter-map 生成（逐列项精确）
python clause-audit/skill/scripts/relations.py \
    --letter-map work/letters/7_3-letter-map.json --from-clause 7.3 \
    --out 章节/relations.md --title "6.3 ↔ 7.3"
# 校验
python clause-audit/skill/scripts/relations.py --check 章节/relations.md --ids 章节/1-要求.md
```

关系类型：`one-to-one`（1:1）、`one-to-many`（1:N）、`many-to-one`（N:1）、`group`（N:M 复杂组）、`missing`（无对应项，写进 `missing[]`）。校验会查非法编号、来源重复、关系类型与条目数是否匹配、目标条目是否存在。前端章节页顶部显示「对应关系」条（组数与类型标签），无文件时自动隐藏。

**章节页的树形层级**：叶子条目是分条的最基础单位。前端从条目的节号与编号链收集全部层级节点，逐级生成节标题行；**某父级没有实际条目时也生成占位行**（标注「无对应内容」），方便对应与补充。占位行不参与核对统计、不写审核记录。`clauseChain` 支持数字、数字+字母、附录、合并范围等编号形式；有 `relations.md` 的章即使层级浅也显示树。

**引用抽取与检查 `refs.py`**：把条款间的对应关系显式化并质检。两种模式：

```bash
# 显式引用：第7章列项写「符合 6.3.1 要求」，按锚点 y 精确绑定来源
python clause-audit/skill/scripts/refs.py --lines work/lines.json \
    --from-prefix 7 --to-prefix 6 --out work/refs.json --title "第7章→第6章"

# 同号隐式：正文栏与说明栏编号相同即对应（GB50174 模式）
python clause-audit/skill/scripts/refs.py --md 章节/1-正文条目.md \
    --md2 章节/2-条文说明.md --implicit --title "正文↔说明"
```

显式模式从 PDF 文字层抓 `6.x.y` 编号 token（中文乱码也能抓，只认编号），剔除 `GB/T 2887—2011` 这类标准号，按 `(来源,目标)` 去重；支持 `6.2.1a)` 这种带字母后缀的引用。输出引用边 JSON 与检查报告：无效目标、无引用目标、无引用来源、多对一/一对多。GB/T 36448 实测 53 条边全部匹配（含 `7.3.a→6.3.1`、`7.5.b→6.5.2`），0 异常；GB50174 同号模式实测 18 条边。

**目录树与统计 `catalog.py`**：拆解前先看标准真实的编号层级，尤其是数字与字母混用的标准：

```bash
python clause-audit/skill/scripts/catalog.py --md work/body.md --title "第6章 要求"
python clause-audit/skill/scripts/catalog.py --lines work/lines.json --expect-out work/expect.txt
python clause-audit/skill/scripts/catalog.py --md work/body.md --expect work/expect.txt
```

输出多级目录树（含父级层级，无内容的父级也会列出）、编号总数、叶子条目数、最大深度、各级数量与段类型统计。`--expect-out` 直接生成 `probe.py --expect` 用的叶子清单；`--expect` 会报漏抓/多抓。这一步替代人工猜级数：先看清层级，再决定 `--min-level/--max-level` 与哪些父级该降为节。

**子级编号形式可以逐父级声明**（GB/T 36448 的 6.2.1 下是 a/b/c，6.2.2 下却是 6.2.2.1）：

```bash
# schemes.json: {"6.2.1":"alpha","6.2.2":"num","6.2.3":"alpha","7.3":"alpha"}
python catalog.py --lines work/lines.json --schemes schemes.json
# children.txt: 每行 "父级<TAB>孤立子项"，如 6.2.1<TAB>a
python catalog.py --lines work/lines.json --schemes schemes.json --children children.txt
```

`clause_id.py` 的 `set_child_scheme / load_schemes / child_id` 会把孤立子项 `a` 补全成 `6.2.1.a`（depth 4），与 `6.2.2.1` 同级。两级告警：

- `detect_mixed_children`：同一父级下混用多种子项形式（如 `6.2.1.a` 和 `6.2.1.1` 并存）。
- `detect_sibling_scheme_conflicts`：兄弟条款的子项形式不同（如 `6.2.1` 下是 a/b/c、`6.2.2` 下是 6.2.2.1）——这种各自内部统一、但同层写法不同的情况最容易误判。

子项层级由父级决定，**不能靠数 `a` 自身得出**。

**跨章合并展示章**：若两章正文编号逐条对应、只是章号不同（如 GB/T 36448 的 6 章「要求」与 7 章「试验方法」：`6.2.2.1` ↔ `7.2.2.1`），在拆解阶段就并成一个章目录、做成两栏，不要在汇总 md 里做跨章链接：

```bash
# 第一栏：6 章原文，同时写出 0 号审核记录
python clause-audit/skill/scripts/build_md.py --text work/require.md --lines work/lines-req.json \
    --crops work/crops-req.json --out 拆解/GBT36448-2018 \
    --file 1-要求.md --imgdir 1-要求_图片 --chapter-name "要求与试验方法" \
    --min-level 2 --max-level 4 --record

# 第二栏：7 章原文映射到 6 章编号，写进同一个章目录；不生成 07_ 章目录
python clause-audit/skill/scripts/build_md.py --text work/test.md --lines work/lines-test.json \
    --crops work/crops-test.json --out 拆解/GBT36448-2018 \
    --file 2-试验.md --imgdir 2-试验_图片 --chapter-name "要求与试验方法" \
    --map-chapter 7:6 --min-level 2 --max-level 4
```

**「数字条款 ↔ 字母列项」对齐**（GB/T 36448 的第 6/7 章大量如此）：

- 第 6 章是 `6.3.1`、`6.9.1` 这类数字条款，第 7 章对应位置是一个条款号下挂 `a) b) c)` 列项（如 `7.3` 下 a～g 分别对应 `6.3.1`～`6.3.7`）。单纯 `--map-chapter 7:6` 会把 `7.3` 映射到节号 `6.3`，两栏错位。
- `letter_items.py` 从 structure 识别字母列项锚点，并从列项文字里的「符合 6.x.y 要求」自动提取映射；缺失的用 `--map-only` 人工补齐。生成 `<条款>-letter-anchors.json` 和 `<条款>-letter-map.json`。
- 把字母锚点并入 `lines.json`，`crop.py --only 7.3.a,7.3.b,…` 即可一条一图。
- `build_md.py --letter-map <map.json> --map-chapter 7:6` 把 `7.3.a` 改写成 `6.3.1`，与第 6 章条目号一致。

要点：

- 两次都要给**同一个 `--chapter-name`**，否则会落到两个章目录；
- 次级章目录用 `--chapter-dir 06.03` 生成 `06.03_制冷要求/`，`build_index.py` 会解析成章号 `6.3`；
- `--map-chapter 7:6` 同时映射条款号、节号、章号、裁图清单的键和锚点页码；截图文件名仍保留原来的 `7.x`，链接指向第二栏自己的图片目录；
- `probe.py --expect` 仍按原章号（7.x）写；`crop.py --out` 指向合并章下的 `2-试验_图片/`；
- 只在第一栏带 `--record`，审核记录只有一份；`build_index.py` 自动扫出两栏，前端无需任何改动。

> **分支③ 表格与关系（本步之前）**：有表格先跑 `table_survey.py` 评估并让用户逐张决定（见「已知坑」第 8 条）；多栏要生成 `relations.md`（schema 4 CSV 表格）时用 `refs.py`/`relations.py`/`letter_items.py`，见下方对应小节。**这两个分支都不改编号 md**。

**5. 生成标准信息汇总 md**

```bash
python clause-audit/skill/scripts/build_index.py --root 标准文件与拆解/拆解/GB50174-2017 \
    --id GB50174-2017 --title "数据中心设计规范" --date 2026-12-04
```

输出 `标准文件与拆解/拆解/GB50174-2017/GB50174-2017.md`：`schema: 2`，顶层含 `annotationsFile`（默认 `annotations.md`），每章含 `dir/num/title/entries/notes/images/record/imageDir/columns[]`；`columns` 每项为 `{num,file,title,heading,imageDir}`，按编号升序、不含 0 号。核对工具首页只读这一个文件秒开目录页，进章节才读该章文件——**新标准必须生成它，否则工具无法加载**。

脚本默认自动扫描章目录下的 `1-*.md`…`N-*.md` 生成 columns、`0-*.md` 作为审核记录。若栏目命名不符合这个规律，用 `--column 编号:文件名:栏标题:条目级别[:图片目录]`（可重复）显式指定，用 `--record` 指定 0 号文件，用 `--annotations-file` 改标注文件名。

**章级差异**用 `--chapter-opt` 显式声明，可重复：

```bash
--chapter-opt 13:cols=2,1,display=items \
--chapter-opt 14:display=whole,appendix=yes
```

- `cols=2,1` 决定**本章显示哪几栏及顺序**（不同章节可以不同栏数）；
- `display=items` 拆分成条目，`display=whole` 整章按整体显示，`display=refs` 为**引用标准章**，`display=table` 为**表格章**（markdown 表格每行是一个条目）；
- **表格章表头已泛化**：前端 `buildTableThead(header)` 从 md 的表头行动态生成，支持**单行表头**（GB50174 附录A：`|序号|项目|A级|B级|C级|备注|`）与**两行表头**（44463：`|序号|类型|评估指标|指标分级要求|…|` + `| | | |基准|增强|先进|`，父表头相同相邻列自动 colspan、子表头为空的父列 rowspan=2）。末尾固定追加「审核记录」列。`parseTableEntries` 把每个 `##` 分部单独成表、表头存进 `sections[].header`，每行成一条目（cells=该行各格）。
- **表格条目 id**：44463 用纯数字 `1/2/3`，自动生成序号用 `A-01-01`（分部号-行号）这类——`MD_ENTRY_RE` / `verify.MD_ENTRY` / `build_index.MD_ENTRY` 三处正则已统一支持 `[字母-]数字[-数字]`。GB50174 附录A 93 行 id 为 `A-01-01`~`A-11-06`；`build_index` 用 `--chapter-opt 章号:display=table` 后会按表格行重算 entries。`←` 表示与左边一格相同=合并单元格（仅 44463 有）。
- **表格章必须显式标记**：在汇总 md 的章上写 `"display": "table"`（用 `--chapter-opt 章号:display=table` 生成）。**不要靠正文里的表头文字猜**——普通条目自身也可能带同样的表格，会被误判成整章表格。前端 `isTableChapter(text,chapter)` 和 `verify.py` 都以 display 为准，仅对未标记的老数据退回旧指纹兼容。
- **引用标准章不是必须存在的**。若标准里有「规范性引用文件 / 引用标准 / 引用标准名录」这类章节，用 `refs` 标记，并按每条引用标准写一个条目：`### GB50016 GB 50016 建筑设计防火规范`（前半是不带空格的 id，后半是原文标准号与名称；审核记录用 `## GB50016`）。审核记录仍是普通的逐条结论、不写关联字段；界面显示 `↗` 链接可跳到对应标准（详见「与核对工具对接」）。
- `appendix=yes|no` 覆盖附录判定；不写时沿用「单栏 + `##` 级标题」推断；
- 出现四级以上编号时自动写 `maxLevel`，前端目录页据此显示可折叠的条款树（点击才按需加载章节，不影响秒开）；三级标准不会多写这个字段。

统计口径：条目 = 第一栏按 `heading` 计的条数，说明 = 标题含「说明」的栏条数，截图 = 该章所有图片目录的 png/jpg 数之和；`--stdout` 可先预览不写文件。拆解目录有改动后要重跑一次，保持统计不过期。

**6. 自检**

```bash
python clause-audit/skill/scripts/verify.py --root 标准文件与拆解/拆解/GB50174-2017 \
    --index 标准文件与拆解/拆解/GB50174-2017/GB50174-2017.md [--strict]
```

查：每章是否有编号栏与 0 号审核记录、链接是否存在、是否有孤儿图、第一栏条数与审核记录是否一致、结论值是否合法、每条是否都挂了图（**附录整表栏 `display=whole` 与引用标准章 `display=refs` 跳过缺图检查**——前者按页切整表、后者按标准列表分条目，都没有逐条截图）、`annotations.md` 引用的条款号与栏号是否有效；带 `--index` 时读取汇总 md 的 `display` 决定跳过哪些章，并核对 columns/record 与目录现状一致。

**7. 生成标准目录汇总（跨标准，可选）**

拆完一本或多本后，生成「拆解」级的标准总目录，供核对工具在选上级目录时直接读到各规范中文名与统计：

```bash
python clause-audit/skill/scripts/build_catalog.py --root 标准文件与拆解/拆解
```

输出 `拆解/标准目录.md`：顶层 JSON（`schema: 1`，`standards[]` 每项 `id/title/chapters/entries/notes/images/generated`）+ 人读表格。脚本扫描每个 `<标准号>/<标准号>.md` 的顶层 JSON 块抽取，不会漏标准；`--stdout` 可预览。核对工具选「拆解」上级目录时读这个文件，把中文名显示在下拉与首页标准卡片（没有该文件时退回只显示目录名，兼容旧目录）。新增/更新标准、或重跑 build_index 后，要重跑一次本脚本保持统计不过期。

## md 格式约定（核对工具依赖，改格式前先看这里）

| 元素 | 写法 | 工具行为 |
|---|---|---|
| 章标题 | `# 13 消防与安全 · 条文说明` | 忽略 |
| 元信息 | `> 说明文字由 PDF 文字层识别…` | 显示在页首 |
| 节 | `## 13.1 一般规定` | 插入灰色分隔条 |
| 条目 | `### 13.1.2` | 一条一行 |
| 合并说明 | `### 13.1.2～13.1.4` | 范围内每个条款都显示该说明（也认 `、` `~` `-`） |
| 截图（普通栏 `###`） | `原文截图：[13.1.2.png](1-正文条目_图片/13.1.2.png)（PDF 第 45 页）` | 挂在该条目，图片开关 + 页码 |
| 截图（整表栏 `##`） | `- [附录A-表A-01.png](1-正文条目_图片/附录A-表A-01.png)（PDF 第 49 页）` | **必须用列表式**；整表栏走 `parseAppendix`，不认 `原文截图：` 行内格式 |
| 截图（章级共用） | 文件头 `> 原文截图：[名](1-正文条目_图片/名.png)（PDF 第 60 页）` | 写在文件头 `>` 行，由 `openChapter` 渲染到章节**末尾**的 `.chapter-figs`（引用标准章等共用一张/几张整页图时用） |

**三种截图格式不能混用**：普通栏用 `原文截图：` 行内式，整表栏用列表式，章级共用图用文件头 `>` 行。写错格式 → `images` 解析为 0、截图不显示。可用 Node 加载 `web/index.html` 的 `parseEntries`/`parseAppendix` 对每章实跑，比对 md 里图片引用数与解析到的 `images` 数，快速排查（第16章章级图的 `parseEntries` 为 0 是预期，它走章级渲染）。
| 表题 | `**表 13.2.3-1 直通疏散…**` | 渲染为表题 |
| 表格 | 标准 md 表格 | 渲染成真表格 |
| 审核记录 | `## 13.1.2` + `**结论**：符合`（写在 `0-审核记录.md`） | 最右栏结论按钮与统计，唯一可编辑 |
| 文字标注 | `annotations.md` 顶层 JSON 块 | 正文/说明文字的加粗、下划线、高亮、批注叠加显示 |

条款属性（强制/推荐）不写进 md，界面不展示；核对时以截图原文用词为准。编号只读栏（1…N）在工具里永不写入，审核记录与标注分别写各自文件。

## 经验参数（GB 50174 这本书实测）

- 页宽（points）：正文 `x 36–360`，条文说明 `x 36–368`；说明页正文更宽，别复用同一边界。
- 页码偏移：正文 `印刷页码 = PDF 页序 − 10`，条文说明 `− 9`（说明部分前一页无页码）。
- 强条：文本层丢失黑体，**以住建部公告为准**（GB 50174-2017 为 8.4.4、13.2.1、13.2.4、13.3.1、13.4.1），不靠字形推断。

## 已知坑与处置

1. **structure 在个别页丢块**（GB 50174 的 PDF 23/37/46/47 页）：表现为某些条款没有锚点。用 `probe.py --expect` 发现后，人工在页面图上定位 y 坐标补进 `PATCH`，不要整页放弃。
2. **OCR 变体**：`1.O.2`（字母 O）、`0M4`、`己实现`、`A/B/C 级` 丢字母、`&lt;` 实体、`$8^{\circ}\text{C}$` 这类 LaTeX 残留。生成后统一清洗，**但不要替原文猜字**；等级字母缺失就在文首统一提示"以截图为准"。
3. **双栏图文混排页**（说明部分常见）：文字层整页错乱。判定方式是该区域内"中文 <6 字的短行占比 >0.5"，命中就停止取字，在该条末尾标注"以截图为准"，并在页首列出受影响条款。
4. **一条说明覆盖多条款**：原书标题常是「13.1.2～13.1.4 …」。md 就写范围，不要拆成单条再挂到第一个条款下；也不要当成"文字层串行"打补丁。
5. **附录跨行合并单元格**：逐行切图会错位。改为**按页切整表**（附录 A 共 11 张），行内容用结构化 md 表列出，合并单元格写「（同 A）」。
6. **表内公式**：PDF 转出来的 `$ V\left( {\mathrm{m}}^{3}\right) $` 必须人工清洗成 `V(m³)`，否则界面显示乱码。
7. **CID 字体无中文文字层**（GB/T 36448 全书）：PDF 没有 `/ToUnicode` 表，中文是矢量轮廓，取字只剩 29 个拉丁字母乱码（如 `犌犅／犜` = `GB/T`）和全角标点。这不是普通 OCR 噪声，中文正文**根本不在文字层里**，无法靠清洗还原。按第 5 项确认文字来源后再动手；不要花时间逆向 CID 映射。骨架模式用 `build_skeleton.py`，只写条款号 + 截图 + 页码。字母列项跨页延续（如 6.2.1 的 r) 在下一页开头，被相邻锚点边界截断）用 `letter_items.py --extra-items 字母@页序:y` 补录，须先截图核对。
8. **表格提取（RapidTable 只作选项，不自动提取）**：面对附录/整表截图，先用 `table_survey.py` 扫描并**评估**，逐张让用户决定（A 自动提取 / B 人工整理 / C 保持截图），脚本不改原文：
   ```bash
   pip install rapidocr rapid_table onnxruntime   # 可选；不装则 --no-infer 只做基础评估
   python table_survey.py --root 拆解/<标准号> --out work/表格评估.md
   python table_survey.py --images a.png b.png --out work/表格评估.md   # 显式逐张
   ```
   报告列每张表的位置/页/复杂度（简单·中等·复杂·非表格）/RapidTable 适用性/理由。**实测结论**（GB50174 附录A 表A-01）：RapidTable 能正确识别合并单元格结构（rowspan/colspan），但**文字填充不可靠**——相邻两格的限值会粘成一串（`不宜小于800m不宜小于100m`）、丢整列；所以适用性是「结构可用、文字须按截图核对」。非表格示意图（如 GB/T 36448 附录A 的示意图）会被判「非表格/不适合」，勿用。**铁律**：任何自动提取的表格都不直接采信，仍以截图为准。

## 与核对工具对接

```bash
clause-audit/start.bat             # 零安装：Windows PowerShell + web/ 静态前端
powershell -Sta -File clause-audit/serve.ps1 -Port 8766 -NoOpen
```

`serve.ps1` 是 TcpListener **纯静态文件服务**：只 GET/HEAD，没有 `/api/*`、不上传、不写缓存；源码 ASCII-only（避开 PS 5.1 中文编码坑）。不需要 Python/Node/第三方包。前端就是 `web/index.html` 单文件（内联 CSS/JS，仅 Chrome/Edge）。

- 数据源永远是 md，工具不建库；结论写回 0 号审核记录（如 `0-审核记录.md`），文字标注写回 `annotations.md`，编号只读栏永不写入（UTF-8 无 BOM）。
- 启动后不自动加载：首页点「选择标准目录 / 上级目录」，用 Chrome/Edge 选两种入口之一：
  - **单标准目录** `拆解/<标准号>/`：加载该标准，行为同前；
  - **上级目录** `拆解/`：自动列出其下所有含同名信息文件的标准（只列目录名，点某个才读汇总 md，懒加载）。一次授权，进章节**不再弹窗**。
- **加载入口必须是目录，不能是单个 md 文件**：`showOpenFilePicker()` 只授权该文件，读不到同目录的正文/截图，也写不回核对记录，进章节必然二次授权——这是浏览器安全限制。
- **引用标准章链接**（`display=refs`）：条目号即链接目标，审核记录**不写任何字段**。条目号必须**不带空格**（`parseRecord` 的 `/^##\s+(\S+)\s*$/` 只认无空格 id）；标准号带空格/斜杠时，写 `### GB50016 GB 50016 建筑设计防火规范`——前半是无空格 id（`GB50016`，链接与审核记录索引用）、后面是原文标准号与名称（显示用）。按钮文字从标题里自动提取原文标准号（如 `↗ GB 50016`）。点击在新窗口打开目标标准（`window.open` + postMessage `clause-audit-load` 传目录句柄，当前窗口审核不丢）：已加载→直接用句柄；上级入口进来→从 `S.parentHandle` 取子目录句柄；单标准入口且未加载→弹一次目录选择框授权。新会话需重新授权（浏览器不持久化句柄）。整章共用的整页截图写在文件头 `> 原文截图：`，显示在章末。
- 右上角「换标准」只在当前页面会话保存历史，重启清空；不写 `config.json`。
- 工具文件夹可单独复制给别人，目标机只需 Windows 自带 PowerShell 5.1+ 和 Chrome/Edge；`runtime/` 已移除。

## 完成判据

- `verify.py --index` 0 错误 0 提示；
- `build_index.py` 已生成 `schema: 2` 的同名汇总 md，且与拆解目录现状一致（可 `--stdout` 生成后与现有文件 diff 确认）；
- 各文件 schema 对齐：汇总 md `schema:2`、relations 表格 `schema:4`（CSV 块）、check.md `schema:3`（若有校对）、`relations.md` 行号与 0 号审核记录 `## 行号` 一一对应；
- 第一栏条数 = 0 号审核记录条数（GB 50174 为 254，含附录 12 个分部）；
- 普通栏每条都有截图，跨页条目有 `_p1/_p2`（附录整表栏 `display=whole` 按页切图、引用标准章 `display=refs` 用章级共用图，都不要求逐条截图）；
- 开工前六项配置已与用户确认，栏目数量与排列与汇总 md 的 columns 一致；
- 抽查 5 条：截图首行是条款号、末行不是半句、无相邻条款残留；
- 强条数量与发布公告一致。
