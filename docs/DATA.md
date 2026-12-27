# 数据来源、版本与使用条件

本项目使用芬兰赫尔辛基与埃斯波有桩共享单车公开行程。数据获取日为 2026-12-27。代码、数据和第三方依赖分别适用各自的许可。

## 行程

© City Bike Finland，数据经 Helsinki Region Transport（HSL）提供。数据集 *Journeys made by city bikes*，采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。见 [HSL 开放数据主页](https://www.hsl.fi/en/hsl/open-data)、[芬兰开放数据目录原始记录](https://avoindata.suomi.fi/data/api/3/action/package_show?id=helsingin-ja-espoon-kaupunkipyorilla-ajatut-matkat) 及 [月度文件目录](https://dev.hsl.fi/citybikes/od-trips-2025/)。

| 原始文件 | 字节 | 原始记录 | 基础检查通过 |
|---|---:|---:|---:|
| [2025-05.csv](https://dev.hsl.fi/citybikes/od-trips-2025/2025-05.csv) | 33,132,112 | 376,140 | 369,914 |
| [2025-06.csv](https://dev.hsl.fi/citybikes/od-trips-2025/2025-06.csv) | 34,075,651 | 387,257 | 379,718 |
| [2025-07.csv](https://dev.hsl.fi/citybikes/od-trips-2025/2025-07.csv) | 44,750,359 | 508,931 | 497,180 |
| [2025-08.csv](https://dev.hsl.fi/citybikes/od-trips-2025/2025-08.csv) | 40,965,131 | 465,734 | 455,687 |
| [2025-09.csv](https://dev.hsl.fi/citybikes/od-trips-2025/2025-09.csv) | 28,730,811 | 326,295 | 319,745 |
| 合计 | 181,654,064 | 2,064,357 | 2,022,244 |

SHA-256 与长度记录在 `biketriplab/resources/sources.json`。在源码根目录完成 Python 环境安装后运行以下命令。首条下载 5 个月的文件到 `runtime/data/` 并逐份校验，第二条另存可比较的抽样副本。已有同名文件时先核验，校验失败会中止。数据提供者若修订历史文件，先保留旧版并核实差异，为新版另建清单和结果。

```sh
python -m biketriplab fetch --september
python -m biketriplab sample --output output/hsl-demo.csv.gz
```

**抽样与修改。** 发行包中的 `biketriplab/resources/hsl-demo.csv.gz` 为 2025 年 5 至 8 月每月各取 12,000 条的等额分层样本。用 CPython 3.13 的 `random.Random(2027 + i).sample` 在每个月的 CSV 记录序号中独立无放回抽取，i 从 0 开始。依原顺序输出，保留源字段值和待清洗行，并附上 `_source` 文件名与 `_line` 序号（表头计 1）。转换为 UTF-8、LF 换行、gzip 压缩。随附文件 SHA-256 为 `0fe1db1234ada85e75c9de467f7327d79bbfcf359940e889d31a309cc9124adf`。跨平台压缩器可能生成不同字节流，须比较解压后的 CSV。样本的 47,029 条有效行与全量数据有重合，不能相加，样本占比也不能直接外推到全季。

**分析口径。** 出发和归还时间使用 Europe/Helsinki 本地时区。起终站号保留前导零，里程单位为米，记录时长单位为秒。原文件按出发月归档，实验按还车时刻分区。5 月建背景、6 月训练、7 月验证、8 月探索，9 月复验跳过 8 月的还车记录，仍需读取 8 月文件以接收跨月行程。5 月初缺少 4 月出发的跨月行程。排除重复、时间错误、站号无效及里程或时长非正等记录，再计算特征、模型分数、复核队列和聚合统计。结果目录中的统计表及界面展示均为加工结果。保留同站往返和正值极端行程。数据没有账户标识、连续轨迹、处罚信息或确认异常标签。

## 站点坐标

© Helsinki Region Transport（HSL），*HSL city bicycle stations*，采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。来源为 [芬兰开放数据目录原始记录](https://avoindata.suomi.fi/data/api/3/action/package_show?id=hsl-n-kaupunkipyoraasemat) 与 [ArcGIS 原始 CSV](https://opendata.arcgis.com/datasets/726277c507ef4914b0aec3cbcfcbfafc_0.csv)。原始文件按字节保留为 `biketriplab/resources/hsl-stations.csv`，共 457 行数据、75,944 字节，SHA-256 为 `3ce4f8db140d1132fb73a08da33b12f7e6740d231b4515792ca858df3ea48e1f`。

条目最后修改日期为 2021-04-23。项目只在起终点的编号与芬兰语名称均匹配时使用坐标，计算端点球面距离、绘制站点和有向联系。线段只连接端点。原始站点可能迁移或改名，历史坐标仅用于评分后的辅助核对。自有数据禁用此项。

## 再分发与个人数据

分享原始数据、样本、结果或其修改版时，请保留以上署名、数据链接和许可链接，注明自己的修改。数据提供者未认可或背书本项目。MIT 仅覆盖项目原创代码。使用者须为自行导入的文件确认使用权限并事先去除身份信息。请勿公开运行目录、上传资料或私人复核表。

**Attribution for reuse.** Trip records © City Bike Finland via HSL. Station data © Helsinki Region Transport (HSL). Both datasets are available under CC BY 4.0. Links and versions are listed above. Trip records were sampled, annotated with provenance, filtered, scored and aggregated. Coordinates were matched to station names and identifiers for a post-scoring comparison. Retain attribution and describe further modifications. The data providers do not endorse this project.
