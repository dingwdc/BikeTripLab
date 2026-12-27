# 测试与性能测量

[返回主页](../README.md) · [安装](RUNBOOK.md) · [独立结果校验](VERIFY.md) · [原始计时](../results/performance/)

## 复跑功能测试

以下命令从项目根目录执行，使用已激活的 Python 3.12 或 3.13 虚拟环境。开发依赖包括原生 MySQL 驱动、pytest、Ruff、HTTP 客户端和性能测量工具。

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m ruff check biketriplab tests scripts
python -m ruff format --check biketriplab tests scripts
python -m pytest -q
python scripts/verify_results.py
```

### 核对汇总表与逐笔结果

[独立校验脚本](../scripts/verify_results.py)只用 Python 标准库。默认核对公开样本、站点和三组实验报告与汇总表，检查复验分区、相同配额下的排序对照、预算变化、不同种子下的名单及性能汇总。完成默认命令行分析后可进一步核对逐笔记录。保留完整分析参数和 `test-scores.csv.gz`，将三组结果依次放在 `output/demo`、`output/full`、`output/september`。

```bash
python scripts/verify_results.py --output output --mode demo
python scripts/verify_results.py --output output --raw-dir runtime/data
```

第一条只需演示批次。第二条需要全部三个批次和五份月度原始文件，并从原始记录核实明细来源。获取数据和导出各批次的命令见[独立结果校验](VERIFY.md)。核验默认使用仓库中的 `results/` 作为参考。另行导出的敏感性、扩展验证和同配额对照表应分别与相应公开表格比较。

#### 缺少盲评文件的共享明细

自行导出时在本机保留 `private/key.json` 和 `review.csv`，按上面的默认命令完整核验。如收到的演示明细省略了这些文件，可以显式缩小盲评核验范围。

```bash
python scripts/verify_results.py --output output --mode demo --without-review-key
```

该选项必须与 `--output` 同用。盲评部分只检查日期、初始状态和各方法候选合并去重后的总数，跳过匿名编号、方法归属与复核表中的证据字段。逐日排名、配额和其他明细检查照常执行。实测演示明细完整核验通过，移除盲评文件的副本在默认核验时退出码为 1，加上该选项后通过并显示“核验范围受限”。

### 从明细复算行为模式

用默认参数生成 8 月全量实验和 9 月复验后，在根目录运行[复算脚本](../scripts/inspect_patterns.py)。它只使用标准库，读取 `output/full` 和 `output/september` 各自的 `patterns.csv` 与 `test-scores.csv.gz`。公开汇总目录没有逐笔分数，无法直接用于这一步。

```bash
python scripts/inspect_patterns.py --output output
python scripts/inspect_patterns.py --output output --json
```

第一条命令输出对照表，第二条向标准输出写入 JSON。脚本按 `cluster` 编号归组，簇名来自训练集。每个还车日取 `rank_balanced <= 50` 的行程，星期和小时按当地出发时间统计，站号按字符串比较并保留前导零。每千条入选数等于簇内入选数除以该簇全部测试行程数再乘 1,000。脚本核对 `patterns.csv` 中的规模、入选数、每千条入选数、峰值小时、同站占比和周末占比，发现不一致会报错退出。

两种输出均已用 775,526 条测试明细复算。下表最后三列只统计入选行程，同一行程可同时满足时间和站点条件。“周中傍晚”指周一至周五 16:00 至 19:59 出发。

| 还车月 | 编号与训练簇名 | 全簇条数 | 入选 | 其中周中傍晚 | 其中周末 | 其中异站 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 8 月 | 1 周中傍晚长程 | 88,271 | 828 | 226 | 113 | 828 |
| 9 月 | 1 周中傍晚长程 | 61,473 | 811 | 236 | 75 | 811 |
| 8 月 | 7 短时同站借还 | 5,449 | 96 | 3 | 42 | 29 |
| 9 月 | 7 短时同站借还 | 3,656 | 84 | 2 | 28 | 17 |

在 JSON 的 `months["2025-08"].clusters` 中按 `id` 查找簇。`all` 为全体，`selected` 为入选行程。`hours` 从 0 时开始，`weekdays` 从周一开始。`weekday_blocks` 和 `weekend_blocks` 各分六个四小时段，`weekday_16_19` 对应上表的周中傍晚。`different_gt_3600` 和 `different_gt_14400` 只统计记录时长严格超过相应秒数的异站行程。

### 浏览器测试

在同一虚拟环境下进入 `frontend`，确保 Playwright 启动的 `python` 能导入后端依赖。以下命令适用于已激活虚拟环境的终端。Windows PowerShell 若受脚本执行策略限制，可使用 `npm.cmd` 和 `npx.cmd`。

```bash
cd frontend
npm ci
npm run build
npx playwright install chromium
npm run e2e
cd ..
```

也可以使用已安装的 Chrome 跳过浏览器下载。下面是 Windows PowerShell 的示例，从项目根目录执行，浏览器路径按实际安装位置修改。

```powershell
$env:BTL_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
$env:BTL_CHROME = "C:\Program Files\Google\Chrome\Application\chrome.exe"
Set-Location frontend
npm.cmd ci
npm.cmd run build
npm.cmd run e2e
Set-Location ..
```

[Playwright 配置](../frontend/playwright.config.ts)会启动[独立测试服务](../scripts/ui_server.py)，使用临时 SQLite 数据库并监听 `127.0.0.1:18721`。测试前请确保该端口空闲。失败时可在 `frontend/test-results/` 查看保留的截图与跟踪文件。测试产生的意见只保存在临时数据库中。

## 已验证的功能

本次记录来自 Windows 环境，使用 Python 3.13.7、Node.js 22.14.0 和 npm 11.1.0。73 个 pytest 用例和 9 组 Playwright 浏览器用例通过。浏览器测试使用 Chrome 157.0.8103.80。pytest 记录了一条来自 Starlette 测试客户端的 HTTPX 兼容性弃用提示，当前接口断言均通过。容器配置与原生数据库测试分开，未完成 Docker Compose 的实机启动验证。

| 测试入口 | 核心断言 |
| --- | --- |
| [数据清洗](../tests/test_clean.py) | 编码、单位、站号前导零、重复和多重错误、夏令时、相同时刻不跨分区、抽样来源 |
| [排序与参照](../tests/test_methods.py) | 中秩与分位数对照直接计算结果、方向性和回退、门槛选择、常数组、极端校准、同分顺序、各前缀的配额 |
| [站点核查](../tests/test_spatial.py) | 文件完整性、距离、站号和名称双重匹配 |
| [导出与复核](../tests/test_export.py) | 重复编号、缺少理由、电子表格特殊字符、未完成时隐藏各组汇总 |
| [接口](../tests/test_api.py) | 请求来源、参数边界、导入重试、重复提交、分页计数、按条件导出、解盲信息隔离 |
| [同配额对照](../tests/test_matched.py) | 按同一天的观测值做配对重抽样，核对均差、区间和胜平负日数 |
| [独立校验](../tests/test_verification.py) | 核对发布表、抽样来源和冻结分区，检查各方法在相同配额下的组内排序，识别改动的排名、分数、汇总或盲评编号，验证缺失对照表时的默认报错与显式有限核验 |
| [行为模式复算](../tests/test_inspect_patterns.py) | 第 50 和 51 名、跨月出发、站号前导零、严格时长阈值、无入选的簇、汇总不符与无效字段，核对报错时无残缺 JSON 输出 |
| [浏览器交互](../frontend/e2e/lab.spec.ts) | 按日和小时核对图表与列表条数、模式和地图联动、阈值与消融、主题和报告下载、盲评进度、390 像素宽度、无时长列导入、更换 CSV 后重置单位和时区、忽略迟到的旧响应、前进后退恢复批次和筛选、刷新保留页码、切换批次时禁用旧导出入口 |

抽样回归可直接核对四个结果。测试分区为 11,730 条，验证门槛为 20，选择 4 簇，31 天每天最多 50 条共选 1,550 条。盲评表初始没有已填判断。自定义导入在不提供记录时长时应隐藏时长差指标和时间戳重训结果。

## 从独立源码副本验证安装

2026 年 12 月 27 日在 Windows x64 上单独复制了发布所需的源码、依赖清单、前端锁文件、公开样本、站点表、统计结果、说明和测试。副本从空虚拟环境开始，没有沿用原安装目录、前端构建产物、运行数据库、上传文件或本机配置。该测试检查随源码分发的材料是否足够，未向远程仓库推送内容。

| 步骤 | 实测记录 |
| --- | --- |
| Python 安装 | 直接连接 PyPI 时 TLS 握手提前结束。保留证书验证，将本机 pip 缓存中的 wheel 与同一缓存内的 PyPI 官方索引按名称、版本、平台标签和 SHA-256 核对后，使用 `--no-index --find-links` 安装。先安装 29 个运行依赖，再安装 15 个 MySQL 与开发依赖，两个阶段的 `pip check` 均通过。 |
| 前端构建 | 依据 `package-lock.json` 执行 `npm ci --offline --no-fund --no-audit`，从本机缓存安装 60 个包。`npm run build` 完成 TypeScript 类型检查和 Vite 构建。 |
| 仅运行依赖 | 默认 `analyze --source demo` 和 `verify_results.py --output output --mode demo` 通过，核对了全部 11,730 条测试明细。 |
| 本机网页 | 在独立空闲端口启动 SQLite 服务。Chrome 加载总览和候选表，“异常订单”默认每页 12 条。检查过程中未观察到页面脚本报错或第三方页面请求。8 月 1 日筛选导出 50 条，报告 ZIP 可完整读取，盲评初始为 0 / 257。 |
| 开发环境 | Ruff、pytest、Playwright 和公开结果静态核验通过。首次网页服务和自动化测试服务使用不同端口及数据库，验收后均已关闭。 |

后续回归测试继续使用上述隔离环境。新版 Python 源码在另一份独立副本中通过 73 个用例，更新后的前端重新构建后通过 9 组浏览器测试。

这次安装验证了带有可信依赖缓存的全新环境。没有验证从空缓存在线下载全部依赖。仓库没有附带 wheel 目录或 npm 缓存。一般安装请按[主页](../README.md)执行，只有本机已具备与锁文件匹配的完整缓存时才可用 npm 离线选项。需要在无网络环境重装时，可先在相同平台和 Python 版本的联网环境中使用以下命令准备 wheel 目录。

```powershell
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: -r requirements-dev.txt --dest dist/wheels
```

在离线机器上创建虚拟环境，并将上述目录复制到对应位置。只运行 SQLite 网页或分析时可以将下方清单改为 `requirements.txt`。

```powershell
.\.venv\Scripts\python.exe -m pip install --no-index --find-links dist/wheels -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
```

### Windows 便携包验收

使用该独立环境和[打包脚本](../scripts/build_portable.py)重新制作 Windows x64 压缩包。脚本校验的官方 `python-3.13.7-embed-amd64.zip` 的 SHA-256 为 `f6cca216a359be84797cabb54149ce5e062afb16cc7567eb7fc51cacb2d86b65`。制作步骤和下载链接见[项目主页](../README.md)。

1. 将生成的 ZIP 解压到含中文及空格的目录。验收进程的 PATH 仅保留 Windows 系统目录。运行 `.\启动系统.cmd --check --no-browser --port 53178`，指定一个由验收进程预先占用的本机端口。程序选用其他空闲端口并成功完成查询和统计报告导出。传入无效外部数据库配置时仍使用包内本地 SQLite。
2. 第一个程序仍在运行时从同一目录再次启动。第二个程序提示已有服务并返回成功。数据库只有 1 个分析批次、11,730 条测试行程和 257 条待复核记录，SQLite 完整性快速检查通过。
3. 第一个程序完成验收后自动退出。随后使用 `.\Start.cmd --check --port 0` 验证英文启动器，复用了原有批次。两个临时服务的端口均已释放。日常自测运行这一条即可，无须手工制造端口占用。

### 扩大参数搜索范围

主实验选择的历史参照门槛 30 和 8 簇均是原候选范围的上界。[扩展验证](VALIDATION.md)只用 5 至 7 月数据复算原有候选，再将历史门槛扩至 400、聚类数扩至 12。此项使用同一验证集，属于补充探索。测试分区和已发布的主实验名单保持原样。

```bash
python scripts/validation_range.py --data runtime/data --out output/validation
```

输入文件下载见[数据说明](DATA.md)。该脚本核对原候选的门槛和聚类指标，扩展范围的结果可同[公开表格](../results/validation/)比较。上述独立源码安装测试重跑了内置演示，未在该副本重新下载五个月的原始文件或重训所有全量实验。

## CSV 规模测试

[基准脚本](../scripts/benchmark.py)读取校验通过的 HSL 2025 年 6 月文件。前两组按原顺序取前 20,000 和 100,000 条，第三组使用全部 387,257 条。每组独立按自定义导入规则做顺序分区，执行默认分析、消融、聚类和复核表准备。此处按单文件导入，不执行官方跨月批次的坐标核查。

```bash
python -m biketriplab fetch --data runtime/data
python scripts/benchmark.py --data runtime/data --repeats 3 --output output/performance/scale.json
```

实测机器为 AMD Ryzen 9 7845HX，12 核 24 线程，可见内存 31.2 GiB。NumPy 2.3.5、pandas 2.3.3、scikit-learn 1.8.0。每组串行启动三个独立进程，数值库限制为单线程。下表各列分别取三次中位数，分项中位数相加可能与总耗时中位数略有差别。

| 原始行程 | 通过清洗 | 测试行程 | 读取与清洗 / 秒 | 分析与汇总 / 秒 | 合计 / 秒 | 进程峰值 / MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20,000 | 19,635 | 4,909 | 0.265 | 1.241 | 1.498 | 209.4 |
| 100,000 | 98,193 | 24,548 | 1.223 | 3.015 | 4.234 | 256.8 |
| 387,257 | 379,718 | 94,930 | 5.144 | 9.020 | 14.176 | 419.9 |

合计耗时从读取文件前计到分析汇总完成，排除解释器启动、模块导入、文件下载、样本切分、数据库写入及结果导出。进程峰值包括解释器和模块导入。较小的两组是同一个月文件的前缀，不能据此推算其他城市、分布或整季数据的处理时间。详见[逐次测量](../results/performance/scale.json)。

## 本机 HTTP 接口测试

先按[运行手册](RUNBOOK.md)配置数据库和前端。以 SQLite 为例，在没有其他进程使用该数据库时运行以下命令。若网页中已有每天 50 条的默认全量批次，可直接启动服务。

```bash
python -m biketriplab seed --source full
python -m biketriplab serve
```

服务运行后，在另一个终端激活相同环境并运行以下命令。使用 MySQL 时先停止服务，切换数据库并准备相同批次，重启后把结果文件名改为 `mysql.json`。

```bash
python scripts/benchmark.py --base http://127.0.0.1:8721 --kind full --requests 50 --output output/performance/sqlite.json
```

脚本选择匹配来源、已完成且每日名额为 50 的批次。每个接口预热 5 次，再通过本机回环地址上的单条持久连接串行请求 50 次，计到响应体全部接收，排除客户端 JSON 解析。测试库包含 455,786 条 8 月测试行程。P50 是中位数，P95 是第 95 百分位，单位均为毫秒。

| 查询内容 | SQLite P50 | SQLite P95 | MySQL P50 | MySQL P95 |
| --- | ---: | ---: | ---: | ---: |
| 批次报告 | 7.15 | 7.66 | 9.73 | 10.97 |
| 默认候选首页 | 2.94 | 3.55 | 4.86 | 5.39 |
| 8 月 1 日候选 | 2.68 | 3.12 | 4.93 | 5.62 |
| 全部测试行程第 2 页 | 2.74 | 3.42 | 4.75 | 5.47 |
| 盲评页面数据 | 3.26 | 3.81 | 6.88 | 8.02 |
| 统计报告 ZIP | 5.69 | 6.26 | 9.95 | 11.36 |

**分页计数改动**　已完成批次的测试行程固定。无额外筛选或只按日期筛选时，接口直接读取报告中的日总数，需要候选总数时逐日取名额与日总数的较小值后求和。涉及站点、模式等筛选时仍执行符合条件的计数查询。全部行程第 2 页的 P95 在 SQLite 上由 57.93 毫秒降至 3.42 毫秒，在 MySQL 上由 186.22 毫秒降至 5.47 毫秒。

该变化针对常见分页操作。批次报告等部分接口的耗时上涨，后台负载、报告体积和缓存状态都可能影响结果。这里没有测量公网延迟、并发吞吐、浏览器绘制或持续高负载下的表现。可直接核对 [SQLite 改动前](../results/performance/sqlite-before.json)、[SQLite 改动后](../results/performance/sqlite.json)、[MySQL 改动前](../results/performance/mysql-before.json)和 [MySQL 改动后](../results/performance/mysql.json)的逐次记录。
