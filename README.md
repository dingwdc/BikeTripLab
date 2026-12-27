# BikeTripLab · 共享单车异常订单检测与行为模式分析

[English](README.en.md) · [运行与导入](docs/RUNBOOK.md) · [数据与许可](docs/DATA.md) · [算法说明](docs/METHODS.md) · [实验与盲评](docs/PROTOCOL.md) · [测试结果](docs/TESTING.md) · [独立校验](docs/VERIFY.md)

如果每天只能复核 50 条骑行记录，哪些行程会排在前面？BikeTripLab 按还车日生成候选名单。你可以查看每笔行程的历史参照、切换排序方法、分析不同骑行模式，并导出可复查的结果。

![8 月全量总览，按还车日显示全部测试行程的数量，下方展示候选记录](docs/images/overview.png)

截图来自 2025 年 8 月全量实验，共 455,786 条测试行程、8 个行为簇。首次启动使用内置公开样本，应看到 11,730 条测试行程、4 个行为簇。

**适用范围**　公开数据只有借还车记录，没有支付、账户、实际路线和违规判定。这里的“订单”指一次借还车行程。模型分数描述偏离程度，候选记录需要结合其他证据复核。

## 快速开始

**只看真实案例**　下载并解压本仓库，在浏览器中打开 [docs/index.html](docs/index.html) 即可离线查看 2025 年 8 月与 9 月的 3,050 条分组配额候选。选择“8 月探索”并打开第一条，可以看到一笔跨月归还的行程如何从原排序第 172 名变为当日第 1 名。静态页面只展示预先计算的结果。导入自己的 CSV、改换排序方法或开展盲评时，请启动完整工作台。

已有 Windows x64 便携包时，完整解压到可写目录，双击 `启动系统.cmd` 或 `Start.cmd`。首次启动会从本地样本计算结果，保留终端窗口即可。下面的步骤用于源码包。

准备 Python 3.12 或 3.13，以及 Node.js 20.19 以上的 20.x 版本或 22.12 及以上版本。在项目根目录运行以下命令。

**Windows PowerShell**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Set-Location frontend
npm.cmd ci
npm.cmd run build
Set-Location ..
.\.venv\Scripts\python.exe -m biketriplab serve
```

**macOS / Linux**

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
(cd frontend && npm ci && npm run build)
python -m biketriplab serve
```

使用 Python 3.12 时，把第一条命令中的 `3.13` 改为 `3.12`。打开 [本机工作台](http://127.0.0.1:8721/)。默认 SQLite 会自动建表。初次安装依赖需要联网，构建完成后可离线运行内置样本。系统面向单机使用，没有公网账号与权限管理。

## 从总览查到原始行程

1. **分析总览**　检查当前批次和测试日期。点击日趋势图中的日期，查看当天还车的全部测试行程。切换到“按小时”后，点击柱形可查看各天在该小时出发的全部测试行程。进入列表后可切换至“候选名单”。
2. **异常订单**　切换分组配额、分层孤立森林、基础孤立森林或全局 IQR。点开一行，核对起终站、时长、同类分布、原文件和记录号。
3. **行为模式与时空分布**　从模式或站点对进入行程列表。官方数据可查看经过站号和站名核对的站间连线。连线仅描述起终点关系。
4. **对比实验与盲评复核**　比较名单构成、重叠程度和时长差异。盲评隐藏方法及得分，完成整批真实判断后才汇总支持率。
5. **数据工作台**　下载含 400 条真实公开行程的 CSV 示例，或导入自己的脱敏数据。网页接受带表头的 UTF-8 或 GB18030 文件，最多 96 MiB、100 万条记录。清洗后至少需要 80 条有效行程、4 个不同还车时刻，且每个时间分区至少有 8 条。确认借还时间、起终站号、里程、时区和单位，按需指定记录时长。批次之间可切换，处理结果保存在本机。

[查看单笔行程证据](docs/images/evidence.png) · [查看站间分布](docs/images/spatial.png) · [字段映射、MySQL 与排错](docs/RUNBOOK.md)

## 一个可以复验的发现

2025 年 8 月的 455,786 条测试行程中，19,850 条为同站借还，约占 4.36%。按分层孤立森林得分直接取每天前 50 条时，1,550 个名额中有 1,546 个落在同站行程上。为让异站行程也有复核机会，项目将每日名额乘以当天同站行程占比，四舍五入得到同站名额，其余分给异站行程。每组内部保留原分数顺序。8 月用于发现问题和探索改动，9 月沿用原有历史、训练及验证分区进行复验。

| 测试月 | 排序方法 | 复核名额 | 同站行程 | 不同有向站点对 | 时长差超过 60 秒 |
| --- | --- | ---: | ---: | ---: | ---: |
| 8 月 | 分层孤立森林 | 1,550 | 1,546 | 283 | 22 |
| 8 月 | 分组配额 | 1,550 | 67 | 1,353 | 53 |
| 8 月 | 全局 IQR | 1,550 | 142 | 1,361 | 54 |
| 9 月 | 分层孤立森林 | 1,500 | 1,488 | 295 | 25 |
| 9 月 | 分组配额 | 1,500 | 67 | 1,267 | 64 |
| 9 月 | 全局 IQR | 1,500 | 189 | 1,305 | 67 |

配额策略扩大了分层模型的站点对覆盖范围。全局 IQR 在两个月都覆盖了更多站点对，所选行程中也有更多记录时长与借还时间差不一致的情况。表中“时长差”取记录时长与时间戳跨度之差的绝对值，仅作辅助核查。公开结果没有人工标签，无法据此估计实际违规检出率。

进一步让所有方法使用同样的同站与异站名额，[对照结果](results/matched/totals.csv)显示，9 月基础森林和分层森林分别选出 67 条和 64 条时长差记录。历史参照有助于理解单笔行程，但现有证据不足以证明分层特征提高了识别效果。

### 怎样读行为簇名称

[8 月模式明细](results/full/patterns.csv)中，“短时同站借还”和“长时同站借还”两个簇分别有 5,449 和 14,431 条行程，时长中位数分别为 65 秒和 1,766 秒。簇名概括训练集中的常见特征。要回答某条行程是否同站、何时出发，需要核对这条记录的站号和时间戳。

- 簇 7“短时同站借还”有 96 条进入配额名单，其中 67 条同站、29 条异站。这也是该簇入选数高于全月同站名额的原因。
- 簇 1“周中傍晚长程”有 828 条入选，其中 226 条在周一至周五 16:00 至 19:59 出发，另有 113 条在周末出发。

### 超长订单对名单有多大影响

9 月最长的一笔记录从 5 月借出到 9 月归还，跨度约 114 天。借还记录无法区分骑行、停留或延迟结单。为检查这些长记录对结果的影响，项目在主实验完成后，固定模型和原有分数，分别限定记录时长不超过 24 小时、4 小时，再按日重算同站和异站名额，补足每日 50 条。

9 月超过 4 小时的行程只占测试集的 1,111/319,740（0.35%），却占原配额名单的 917/1,500（61.13%）。限定在 4 小时以内后，分层原排序与配额名单分别覆盖 284 和 1,065 个有向站点对。新旧配额名单只有 583 条相同。**覆盖仍然扩大，具体入选记录对时长上限很敏感。** 两个上限仅用于事后对照，未用于训练、主实验清洗或认定违规。详见[完整结果](results/duration_sensitivity.csv)和[复算说明](docs/VERIFY.md)。

## 复现实验

默认样本来自 2025 年 5 至 8 月的真实公开行程，每月不放回抽取 12,000 条。共 47,029 条通过清洗，测试集有 11,730 条。**演示结果与上表的全量实验分开计算。** 两次全量实验都用 5 月还车的记录建立历史参照，6 月训练，7 月验证。9 月复验跳过 8 月还车的行程，测试集有 319,740 条。

只检查仓库已有汇总，可直接执行 `python scripts/verify_results.py`，只需要 Python 标准库。生成 `output/demo` 后，可用 `python scripts/verify_results.py --output output --mode demo` 核对演示明细。自行复算时，请在本机保留 `private/key.json` 和 `review.csv` 供完整核验。

若收到的共享明细缺少盲评文件，可在上述含 `--output` 的明细核验命令末尾加 `--without-review-key`。此时盲评部分只核对日期、初始状态和去重后的候选并集条数，跳过匿名编号、方法归属与复核表证据。排名和配额仍逐条核对。详见[独立校验说明](docs/VERIFY.md)。

复现三个公开批次及补充分析时，在已激活的虚拟环境中执行以下命令。Windows 也可将 `python` 换成 `.\.venv\Scripts\python.exe`。纯命令行分析只需 Python 依赖。

```bash
python -m biketriplab analyze --source demo --out output/demo
python -m biketriplab fetch --september --data runtime/data
python -m biketriplab analyze --source full --data runtime/data --out output/full
python -m biketriplab analyze --source september --data runtime/data --out output/september
python scripts/inspect_patterns.py --output output
python scripts/sensitivity.py --data runtime/data --out output/sensitivity
python scripts/validation_range.py --data runtime/data --out output/validation
python scripts/matched_quota.py --output output --out output/matched
python scripts/verify_results.py --output output --raw-dir runtime/data
```

[行为模式复算脚本](scripts/inspect_patterns.py)只用 Python 标准库，读取 `output/full` 和 `output/september` 中的 `patterns.csv` 与 `test-scores.csv.gz`。脚本按簇编号分别统计全体与每天配额排名前 50 的行程。名单按还车日生成，星期和小时按当地出发时间统计。加 `--json` 可查看分时段明细。

最后一条命令把三个批次的明细与仓库中的 `results/` 及原始文件核对。另行生成的敏感性、扩展验证和同配额对照表可分别与下方公开表格比较。

完成两个月的全量分析后，在仓库根目录执行 `python scripts/pages/rebuild.py output --out docs/index.html --check`，可逐字节核对静态网页。去掉 `--check` 可用这两批结果重建页面。[重建脚本](scripts/pages/rebuild.py)与[模板](scripts/pages/page.template)使用本次实验的月份、每日 50 条名额和 8 个行为簇。若想通过 GitHub Pages 公开演示，在仓库设置中选择从分支部署，发布目录选 `/docs`。该目录中的其他说明和图片也会随之公开。

下载器校验五个文件的字节数和 SHA-256。5 至 9 月共 2,064,357 条原始行程。复跑时请指定新目录，避免覆盖已填写的盲评表。命令行导出和网页数据库各自独立，在网页中选择“8 月全量实验”或“9 月独立复验”可直接生成可交互的结果。

| 想核对的内容 | 对应材料 |
| --- | --- |
| 公开样本、8 月探索、9 月复验 | [演示](results/demo/) · [8 月](results/full/) · [9 月](results/september/) |
| 调大门槛和簇数的搜索范围后选择是否变化 | [验证范围分析](docs/VALIDATION.md) · [补充结果](results/validation/) |
| 预算和随机种子改变后名单是否稳定 | [敏感性结果](results/sensitivity/) · [复算脚本](scripts/sensitivity.py) |
| 限制超长记录后哪些结果会变 | [时长上限对照](results/duration_sensitivity.csv) · [复算脚本](scripts/duration_sensitivity.py) |
| 各方法获得相同比例的同站名额后表现如何 | [同配额对照](results/matched/) · [复算脚本](scripts/matched_quota.py) |
| 测试方法和耗时 | [测试说明](docs/TESTING.md) · [原始测量](results/performance/) |
| 准备二次开发 | [Python 分析与 FastAPI](biketriplab/) · [Vue 3、TypeScript 和 ECharts](frontend/src/) · [测试](tests/) |

## 测试与制作便携包

在独立的 Windows 源码副本中，73 个 pytest 用例和 9 组 Playwright 浏览器用例通过。测试使用已校验的本机依赖缓存。详细步骤和联网限制见[测试记录](docs/TESTING.md)。

如需自己制作 Windows x64 便携包，先用 64 位 CPython 3.13 安装运行依赖并构建前端。将[官方嵌入式 Python 3.13.7 压缩包](https://www.python.org/ftp/python/3.13.7/python-3.13.7-embed-amd64.zip)保存在项目根目录的 `dist` 目录，无需解压。在项目根目录执行以下命令。

```powershell
.\.venv\Scripts\python.exe scripts/build_portable.py --embed dist/python-3.13.7-embed-amd64.zip --dir dist/BikeTripLab
```

[打包脚本](scripts/build_portable.py)核验解释器压缩包的 SHA-256 和运行依赖版本，生成 `dist/BikeTripLab-windows-x64.zip`。目标目录及同名 ZIP 均须尚不存在。将成品另行解压，在包含启动器的目录运行 `.\Start.cmd --check --port 0`，程序会在空闲端口测试样本、查询及报告导出，然后自动退出。分发时请使用原 ZIP，将验收产生的数据库留在本地。

## 许可与分享

原创软件采用 [MIT 许可](LICENSE)。骑行记录 © City Bike Finland，经 Helsinki Region Transport（HSL）提供。站点表来自 HSL。两者按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用，获取日期为 2026 年 12 月 27 日。项目进行了抽样、清洗、聚合、排序和站点匹配。转载数据或其衍生结果时请保留署名、许可与修改说明。详见[来源与参考范围](docs/ORIGINS.md)和[第三方声明](docs/THIRD_PARTY.txt)。

分享源码前请检查文件清单。保留 `.env.example`，将真实配置、上传原件、数据库、复核表和解盲表留在本地。
