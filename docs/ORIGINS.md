# 数据出处、软件许可与参考范围

[返回主页](../README.md) · [数据获取与校验](DATA.md) · [第三方声明](THIRD_PARTY.txt)

## 参考过的同类项目

2026 年 12 月 27 日阅读了 hosssu 的 [Helsinki city bike app 项目说明](https://github.com/hosssu/helsinki-city-bike-app)。阅读范围为 README，当时对应的 Git blob 标识为 `496b9e502faef05af1082d0e415bf3bb77276595`。参考点是如何引导使用者从获取开放数据走到查询行程与站点。

BikeTripLab 从数据提供者直接取得文件，独立编写清洗、历史参照、排序、聚类、实验、复核和可视化代码。项目未复制上述应用的源码、界面布局、文案、图像、数据库或模型。两者使用同一城市的开放数据，字段名与站名沿用数据提供者的命名。

## 行程记录

- 数据为 2025 年 5 至 9 月按出发月导出的赫尔辛基与埃斯波共享单车行程。版权归 City Bike Finland，经 Helsinki Region Transport（HSL）提供，2026 年 12 月 27 日获取。
- [官方数据目录](https://avoindata.suomi.fi/data/api/3/action/package_show?id=helsingin-ja-espoon-kaupunkipyorilla-ajatut-matkat)和 [HSL 开放数据说明](https://www.hsl.fi/en/hsl/open-data)列出来源与使用条件。原始文件的大小和 SHA-256 见[版本清单](../biketriplab/resources/sources.json)。固定下载路径见[获取脚本](../biketriplab/sources.py)。
- 内置样本对 5 至 8 月文件逐月不放回抽样，增加原文件和记录序号并压缩保存。导入示例节选自此样本。9 月文件用于追加月份复验。报告和图表经过质量筛查、日期分区、特征计算、排序、聚类和统计汇总。

## 站点坐标

HSL 提供[站点目录](https://avoindata.suomi.fi/data/api/3/action/package_show?id=hsl-n-kaupunkipyoraasemat)与 [ArcGIS 数据导出](https://opendata.arcgis.com/datasets/726277c507ef4914b0aec3cbcfcbfafc_0.csv)。项目于 2026 年 12 月 27 日取得[站点表](../biketriplab/resources/hsl-stations.csv)，对应数据项修改日期为 2021 年 4 月 23 日。文件指纹和匹配规则见[坐标核查代码](../biketriplab/spatial.py)。

项目在完成排序后才核对站号和芬兰语站名，计算两端球面距离并汇总端点与流量。地图中的直线只连接借车站和还车站。旧表可能漏收新站或保留旧位置，不能从连线还原真实行驶路径。

## 如何保留署名

两份数据均按 [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) 使用。分享数据、图表或报告时，请保留提供者、来源链接与许可链接，并标明自己的变更。下面的文本可随项目原样导出的公开数据统计结果附上。

> Journeys © City Bike Finland via [Helsinki Region Transport](https://www.hsl.fi/en/hsl/open-data). [Station coordinates](https://avoindata.suomi.fi/data/api/3/action/package_show?id=hsl-n-kaupunkipyoraasemat) © HSL. Retrieved 2026-12-27 under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). BikeTripLab selected, filtered, matched, ranked and aggregated records.

HSL 和 City Bike Finland 均未为本项目背书。原创软件按 [MIT 许可](../LICENSE) 分发。第三方程序库、字体及图标沿用各自许可。自有 CSV 的合法来源、处理权限和再分发范围由导入者另行确认。
