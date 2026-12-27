# 安装、运行与导入

[返回主页](../README.md) · [公开数据](DATA.md) · [核对结果](VERIFY.md) · [测试](TESTING.md)

## 选择运行方式

| 使用场景 | 操作 | 数据位置 |
| --- | --- | --- |
| 已有 Windows x64 便携包 | 完整解压，双击 `启动系统.cmd` 或 `Start.cmd` | 解压目录下的 `runtime`，固定使用 SQLite |
| 本地运行网页 | 按[主页](../README.md)安装 Python 依赖并构建前端，再执行 `python -m biketriplab serve` | 默认 `runtime/lab.sqlite3`，可改用 MySQL |
| 只复现实验 | 安装 `requirements.txt` 后直接运行 `analyze` | 自选导出目录，不写网页数据库 |
| 容器部署 | 使用仓库的 `compose.yaml` | 独立的 MySQL 和应用数据卷 |

下文命令均从源码根目录执行，假设已激活虚拟环境。Windows PowerShell 可直接将 `python` 替换为 `.\.venv\Scripts\python.exe`，将 `npm` 替换为 `npm.cmd`。浏览器访问 [http://127.0.0.1:8721/](http://127.0.0.1:8721/)。便携版遇到端口冲突会改用空闲端口，以终端显示的网址为准。同一解压目录重复启动会复用已有服务。请先正常停止该目录的服务，再运行 `Start.cmd --check --port 0`。目录已被占用时自检返回退出码 2，未执行测试。

## 第一次使用

完成安装后，运行 `python -m biketriplab serve`。启动时若数据库中没有已完成批次，程序会分析随包提供的 48,000 条真实抽样记录。首次启动可用 `--no-demo` 跳过此步骤。访问[健康检查](http://127.0.0.1:8721/api/health)可确认服务和数据库已连通，分析进度请在“数据工作台”查看。

1. 等待“分析总览”出现。内置样本通过清洗 47,029 条，8 月测试 11,730 条。若打开了其他批次，可从右上角切回“赫尔辛基 · 公开样本”。
2. 在每日还车趋势图选择日期，先查看当天归还的全部测试行程。切到“候选名单”即可查看当日入选记录。默认每个还车日最多取 50 条，改变查看方式不会重新训练模型。
3. 在“异常订单”打开单条记录，核对历史分布和来源。表格导出沿用当前筛选条件，覆盖所有匹配页。右上角“导出报告”下载统计 ZIP，逐笔记录、问题行号和盲评表各有单独入口。
4. 要调整每日名额、历史样本门槛、簇数或树数，进入“数据工作台”选择数据源，展开“算法参数”，再点“运行分析”。相同版本、来源内容与参数会复用已有批次。队列按提交顺序串行执行，运行中和等待中的任务合计最多四个。
5. 退出时在终端按 `Ctrl+C`，等待任务结束。服务意外中止后，重启会标记上次未完成的任务。排除问题后用原配置重新提交即可。

## 使用本地 CSV

在“数据工作台”下载示例，或从运行中的服务获取 [400 条公开记录](http://127.0.0.1:8721/api/template.csv)。示例只演示格式。将其再次上传会采用自定义时间划分，不能重现公开全量实验。

### 结构与单位

填写下面的字段名可以自动匹配，也可以在页面逐列指定。一个 CSV 列只能映射到一个字段。

| 映射键 | 常用列名 | 含义和约束 |
| --- | --- | --- |
| `start` | `started_at`、借车时间 | 必填，借车时刻 |
| `end` | `ended_at`、还车时间 | 必填，须晚于借车时刻 |
| `a` | `start_station_id`、借车站编号 | 必填，保留前导零，去除首尾空格后 1 至 64 个字符 |
| `b` | `end_station_id`、还车站编号 | 必填，与起点使用同一套站号 |
| `meters` | `distance_m`、里程 | 必填，有限正数，单位选米或千米 |
| `seconds` | `duration_s`、时长 | 选填，有限正数，单位选秒或分钟 |
| `origin` | `start_station_name`、借车站名称 | 选填，缺省显示起点站号 |
| `destination` | `end_station_name`、还车站名称 | 选填，缺省显示终点站号 |

- 文本使用 UTF-8 或 GB18030，英文逗号分隔，首行为 5 至 128 个非空、互异且不超过 120 个字符的列名。网页允许单个 `.csv` 文件，文件名不超过 140 个字符，大小最多 96 MiB。网页和命令行均限制每文件最多 100 万条数据。
- 时间至少精确到分钟，例如 `2025-06-10 08:30:00`。同一列统一使用带偏移的时间或本地时间。无偏移时间按所选 IANA 时区解释，带偏移时间先按绝对时刻解析再转入所选时区。遇到夏令时回拨歧义或跳时空缺时，无偏移记录会被标为无效。来源采用赫尔辛基当地时间时选 `Europe/Helsinki`。
- 没有独立记录时长时，留空该项映射，系统用还车减借车计算时长，并停用时长差核对。若已映射时长列，其中的空值和非正值按问题行处理。
- 至少 80 条通过检查的行程，至少 4 个不同还车时刻，每个时间分区至少 8 条。按还车时间依次划分约 25%、30%、20%、25% 用于参照、训练、验证和测试。同一还车时刻保持在同一分区。单日订单很少时请适当降低每日名额，否则当天全部记录都可能入选。
- 处理前先删除姓名、手机号、支付流水、用户标识等无关字段。上传动作会将**整个原文件**保存到本机，即使某列未做映射。网页不提供多用户隔离。

### 命令行指定列名

下例适用于列名为“租借时刻、归还时刻、始站代码、终站代码、里程千米、时长分钟”的文件。将 JSON 保存为 UTF-8 的 `mapping.json`，按实际表头调整。提供映射文件时须完整列出所有要使用的列。

```json
{
  "start": "租借时刻",
  "end": "归还时刻",
  "a": "始站代码",
  "b": "终站代码",
  "meters": "里程千米",
  "seconds": "时长分钟"
}
```

```bash
python -m biketriplab analyze --csv trips.csv --mapping mapping.json --distance km --duration min --timezone Asia/Shanghai --out output/mine
```

若表头已自动匹配，可省略 `--mapping mapping.json`。命令行默认单位为米和秒，自定义 CSV 的默认时区为 `Asia/Shanghai`。网页每次更换 CSV 都会恢复米、秒和上海时区。若识别到 HSL 的借还时间、两端站号与米制里程五个标准列名，网页会预选 `Europe/Helsinki`。上传前请核对数据的实际单位和时区。同一文件换名再上传会复用第一次导入时的文件名。

## 重建公开数据批次

通过网页选择“8 月全量实验”或“9 月独立复验”时，缺失的官方文件会自动下载。命令行可先运行 `fetch`，也可以把获取的月度原文件放到 `runtime/data/` 后离线运行。程序会逐一核对文件长度和 SHA-256。五个行程文件合计约 182 MB，分析还需要内存和额外存储空间。下载无需 API 密钥。

```bash
python -m biketriplab fetch --september
python -m biketriplab sample --output output/rebuilt-demo.csv.gz
python -m biketriplab analyze --source demo --out output/demo
python -m biketriplab analyze --source full --out output/full
python -m biketriplab analyze --source september --out output/september
python scripts/verify_results.py --output output --raw-dir runtime/data
```

仅运行 8 月全量实验可去掉 `fetch` 的 `--september`。`sample` 重建独立抽样文件，`--source demo` 始终读取随包样本。若已有 `review.csv`，使用新的 `--out` 目录复跑，防止覆盖真实判断。完整核查的目录要求见[验证说明](VERIFY.md)。

| 参数 | 作用 |
| --- | --- |
| `--daily 50` | 每个还车日选取上限，允许 1 至 200 |
| `--trees 128` | 每次拟合的孤立树数，允许 16 至 300 |
| `--width 4` | 历史参照的小时段宽度，可取 2、3、4、6、8、12 |
| `--minimum 0` | 自动选择历史门槛，手动可选 10、20、30 |
| `--clusters 0` | 自动选择模式数，手动可选 3 至 8 |
| `--seed 2027` | 随机种子，允许 0 至 2,147,483,644 |
| `--quick` | 跳过三个消融版本及时间戳时长重训，复现完整实验时请省略 |
| `--summary-only` | 省略全体测试记录的压缩明细，其余表照常输出 |

### 看懂输出

| 文件 | 可以核对的内容 |
| --- | --- |
| `report.json` | 来源、分区、参数、模型选择表、逐日统计、环境版本和计时 |
| `sources.csv`、`quality-issues.csv` | 每个文件的质量检查统计，以及未通过记录的文件名、记录号和原因 |
| `thresholds.csv`、`clusters.csv`、`patterns.csv` | 历史样本门槛、聚类候选参数和最终测试集模式 |
| `methods.csv`、`coverage.csv`、`overlap.csv` | 辅助时长差、名单构成和两两重叠 |
| `spatial.csv` | 官方数据的端点坐标匹配与里程偏差核查 |
| `candidates.csv` | 按日期和配额名次排序的入选行程 |
| `test-scores.csv.gz` | 全部测试行程、各方法得分和每日名次 |
| `review.csv`、`private/key.json` | 盲评工作表和独立保存的解盲对应表，见[复核流程](PROTOCOL.md) |

要让分析结果出现在网页数据库，请在网页新建批次，或在**服务已停止**时运行以下命令。`seed` 与 `serve` 共用批次状态，同一数据库只应有一个任务执行进程。

```bash
python -m biketriplab seed --source full
python -m biketriplab serve
```

## 数据库与备份

原生运行默认把 SQLite 放在 `runtime/lab.sqlite3`，网页上传原件保存在 `runtime/uploads/`，官方文件缓存在 `runtime/data/`。需要改动位置时，将 [`.env.example`](../.env.example) 复制为项目根目录的 `.env`，取消相应行的注释并填写路径。要让网页和命令行都能找到同一批文件，可同时设置 `BIKETRIP_HOME` 和 `BIKETRIP_DATA`，或为 CLI 指定 `--data`。

### 使用现有 MySQL

准备一个专用的 UTF-8 数据库和可在此库建表、建索引、读写数据的账号。避免以管理员账号运行应用。安装驱动后，在 `.env` 中填写实际连接地址。密码中的 URL 保留字符需要百分号编码。

```bash
python -m pip install -r requirements-mysql.txt
```

```dotenv
DATABASE_URL=mysql+pymysql://lab:YOUR_PASSWORD@127.0.0.1:3306/biketriplab?charset=utf8mb4
```

重启服务，核对左下角显示 MySQL。切换连接地址只会切换数据源，原 SQLite 批次不会自动迁移。停止服务后再备份 SQLite，连同整个运行目录一起保存。使用 MySQL 时还需对专用数据库单独备份，确保与运行目录对应。

### 使用 Docker Compose

[Compose 配置](../compose.yaml)通过容器内部网络连接 MySQL 8.4，宿主机只发布本机 Web 端口。首次启动前，在 `.env` 中设置两个不同的随机字母数字密码 `MYSQL_PASSWORD` 和 `MYSQL_ROOT_PASSWORD`，可选设置 `BIKETRIP_PORT`。初始化后修改变量不会自动重置已存在数据库卷中的密码。

```bash
docker compose config --quiet
docker compose up --build -d
docker compose ps
docker compose logs --tail 80 web
```

使用 `docker compose down` 停止并保留数据卷。准备升级时先备份。仓库提供容器配置，当前实测覆盖原生 SQLite 和 MySQL，未做 Compose 实机启动验证。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 访问根路径找不到页面 | 在 `frontend` 中运行 `npm ci` 和 `npm run build`，然后重启服务，让 FastAPI 挂载 `frontend/dist`。 |
| 默认端口已占用 | 运行 `python -m biketriplab serve --port 8722`，浏览器改用相同端口。 |
| 文件缺失或 SHA-256 校验失败 | 对照[清单](../biketriplab/resources/sources.json)保留旧文件备查，换用空目录执行 `fetch --september --data runtime/retry`，后续分析加同一 `--data`。不要跳过校验。 |
| 下载到一半无法联网 | 可手动取得对应月的官方 CSV 并按 `2025-05.csv` 等原名放入数据目录，重新运行会先核验现有文件。 |
| 清洗数量低于预期 | 导出问题行号，检查时区、列映射、单位和非正值。单条记录可触发多个原因，请按记录号去重统计。 |
| 想隔离一次新测试 | 停止原服务，设置新的 `BIKETRIP_HOME` 并确保未连接共用的 `DATABASE_URL`，或单独使用 `analyze --out`。 |
| 页面没有时长差或站点图 | 前者需要独立的记录时长，后者只对官方数据启用。 |

分享复现结果时附上程序版本、数据文件指纹、参数及汇总表。不要公开 `.env`、运行目录、上传原件、盲评答案或解盲对应表。
