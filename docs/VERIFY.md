# 独立核对实验结果

[返回主页](../README.md) · [数据来源](DATA.md) · [安装与分析](RUNBOOK.md) · [测试记录](TESTING.md)

从源码根目录运行 [verify_results.py](../scripts/verify_results.py)。核验只用 Python 3.12 或 3.13 标准库。它直接读取文件，不调用应用内的清洗、排序、评分或配额函数，不联网，也不连接数据库。通过时退出码为 0，发现不一致或缺少所需文件时退出码为 1。

## 先检查仓库内的材料

```bash
python scripts/verify_results.py
```

脚本核对随包样本的来源分布、记录号唯一性、站点表摘要、三份报告与 24 张汇总表。它根据验证集表格复算参照门槛和簇数的选择，检查时间分区、每日配额、时差计数、模式规模、名单交并比，以及九月复验沿用的五月至七月分区。

补充检查覆盖五档预算、五个种子和四十组种子对，核对交集与并集计数、Jaccard 汇总及默认设置与主实验的一致性。性能部分从已保存的各轮计时复算中位数、接口 P95 和最大值。重新测量耗时请按[性能测试说明](TESTING.md)执行。

八月和九月另有[相同配额对照](../results/matched/)。七种排序方法在同一天获得相同的同站与异站名额。静态检查读取 `metadata.json`、`daily.csv`、`totals.csv`、`paired.csv` 和 `departure_hours.csv`，按两个月共 61 天核对 427 行日统计、14 行月统计、24 个配对比较与 96 行出发小时分布。分层方法在这组对照中的结果应与主实验的配额名单一致。日均差采用分层方法减去对照方法的顺序。脚本复算胜、平、负天数，并检查区间上下界没有超出观测差值的范围。

## 复跑并逐条检查

生成本地结果需要已安装[项目依赖](../requirements.txt)。只试用随包真实样本时，以下两条命令即可完成离线分析与核验。

```bash
python -m biketriplab analyze --source demo --out output/demo
python scripts/verify_results.py --output output --mode demo
```

继续复现八月全量实验和九月复验时，保留上一步的 `output/demo`，再执行以下命令。只有下载步骤需要联网。

```bash
python -m biketriplab fetch --september --data runtime/data
python -m biketriplab analyze --source full --data runtime/data --out output/full
python -m biketriplab analyze --source september --data runtime/data --out output/september
python scripts/verify_results.py --output output --raw-dir runtime/data
```

| 实验子目录 | 原始记录 | 通过检查 | 测试记录 | 每日最多 50 条的配额名单 | 待复核并集 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [demo](../results/demo/) | 48,000 | 47,029 | 11,730 | 1,550 | 257 |
| [full](../results/full/) | 1,738,062 | 1,702,499 | 455,786 | 1,550 | 367 |
| [september](../results/september/) | 2,064,357 | 2,022,244 | 319,740 | 1,500 | 348 |

表中三组共享部分来源，不能相加。九月复验跳过八月归还的 455,786 条，仍纳入八月出发、九月归还的有效行程。演示样本的入选比例与全量结果不同。

## 参数与目录

- `--mode demo`、`--mode full` 或 `--mode september` 只核对相应实验，略过跨月比较、敏感性和性能检查。省略该参数时检查三组。
- `--results results` 指定公开参考结果的父目录，默认使用仓库中的 [results](../results/)。`--output output` 指向另行生成的本地明细父目录，脚本自行追加 `demo`、`full` 或 `september`。请用默认参数保留全部方法与 `test-scores.csv.gz`。自定义数据、`--quick` 和 `--summary-only` 生成的结果不适用于此对照。
- 如果已有完整输出，可跳过分析。复跑时选一个新的父目录，例如把 `--out output/demo` 改为 `--out output/retry/demo`，对应核验参数为 `--output output/retry --mode demo`。分析器会保护已有的复核表。
- `--raw-dir runtime/data` 根据[清单](../biketriplab/resources/sources.json)检查文件长度和 SHA-256，再用指定种子重新抽取记录号，逐格比对随包样本的八个原字段。演示与八月模式需要五至八月文件，涉及九月时再加九月文件。
- 同时指定 `--output` 和 `--raw-dir` 时，脚本还从原始记录独立核对剔除原因及分月数量，按来源文件和记录号逐一匹配测试明细。演示模式直接使用随包抽样完成这一步。没有原文件时，八月和九月全量明细仍可核对排序与统计，但会跳过逐条来源匹配。
- 取得的共享明细不含盲评对照文件时，可使用 `python scripts/verify_results.py --output output --without-review-key`。有月度原始文件时再加 `--raw-dir runtime/data`。此模式会提示核验范围受限，只检查盲评日期、初始状态和候选并集条数，无法审核匿名编号、方法归属或复核表证据。自行复算时请保留原始空表和编号映射，使用默认的完整核验。

## 单独复核相同配额对照

若只生成了八月全量明细，可运行 `python scripts/verify_results.py --mode full --output output`。九月对应 `--mode september`。脚本按日把每种方法自己的排名分为同站和异站两组，各自截取规定数量，直接重建入选集合，再复算时差、空间差额、两项同时出现的数量、站点对覆盖、与分层名单交集、时长与里程中位数。出发小时的分组分母根据借车星期和小时热力图核实。无需另外准备 `output/matched`。

全部明细齐备后，可用 [matched_quota.py](../scripts/matched_quota.py) 重新生成含 10,000 次按日配对重采样区间的四张表，另存到 `output/matched`。这一步依赖项目分析环境。核验工具始终以 `--results` 目录下的 `matched` 作为公开对照。

```bash
python scripts/matched_quota.py --output output --out output/matched
```

## 超长订单对名单的影响

这是在检查跨月案例后增加的事后分析，独立于主实验和前述核验命令。使用 [duration_sensitivity.py](../scripts/duration_sensitivity.py) 读取 8 月与 9 月的完整测试明细，按原分层森林的日排名保留先后顺序。先保留全部记录复原原名单，再各自保留记录时长不超过 86,400 秒和 14,400 秒的行程。恰好等于上限的行程保留。时长指 `seconds` 字段，包含实际骑行以外可能发生的停留。

在每个还车日的保留集合中，直接排序取前 50 条。另一份名单以当天保留的同站数除以保留总数，乘 50 后四舍五入，按该名额取同站组的前若干条，用异站组补足 50 条。模型分数、行为簇和训练数据均保持原样。这个对照只回答“已打分的行程中，哪些还会入选”，没有测量剔除超长行程后重新训练的效果。

```bash
python scripts/duration_sensitivity.py output --check
python scripts/duration_sensitivity.py output
```

第一条命令逐格比较[公开表](../results/duration_sensitivity.csv)，第二条输出 CSV。两条命令只需 Python 标准库。也可把 `output` 换为配套的 02 号 ZIP 文件路径。

| 结果字段 | 含义 |
| --- | --- |
| `max_seconds`、`monthly_slots`、`retained` | 时长上限（all 为不限）、全月名单总名额、保留的测试行程数 |
| `removed_from_original`、`overlap` | 原配额名单中超过上限的条数、新旧两份配额名单的交集条数，均与不限时长的配额名单比较 |
| `same_before`、`same_after`、`pairs_before`、`pairs_after` | 同一时长限制下，直接排序与重算配额后的同站数、有向站点对数 |
| `changed_quota_days` | 有多少天重算后的同站名额与原来不同 |
| `quota_cluster_1`、`quota_cluster_7` | 重算配额后第 1 簇与第 7 簇的入选数量 |

两个月共 61 天，两种限制下的同站名额取整后都与原来相同。每个原入选且仍符合时长条件的行程都被保留。9 月限定不超过 4 小时后，第 1 簇入选数从 811 降到 484，第 7 簇从 84 变为 85。名单构成的变化集中在部分行为簇，不能把原名单的簇占比当作城市整体骑行比例。

## 如何理解核验结果

1. **候选队列**　脚本按还车日读取压缩明细，验证九种方法每天的名次均为从 1 到当日总量的完整排列。常规方法的分数应按名次非递增。配额法保持分层分数及组内次序，前 k 条中同站数等于 `floor(k × 同站总数 / 当日总数 + 0.5)`。检查覆盖全部 k，包括第 50 名之后。压缩表使用 12 位有效数字，舍入后并列的原始分数无法凭此文件恢复完整精度。
2. **辅助核对**　脚本重算时长差、各方法的站点对覆盖、模式入选数和名单交集。通过站号与站名双重匹配的异站行程可复算端点球面距离，再核对三个差额门槛。按时间戳时长重训的模型免于时长差评价。历史站点可能迁移，时长差和里程差都不能充当已确认违规标签。
3. **盲评**　逐条检查会在本机读取 `private/key.json` 和 `review.csv`，验证候选并集去重、方法归属及证据字段。脚本忽略判断和理由列，不生成或更改人工意见。原始报告中的空白复核状态与另行完成的真实复核应分开保存。请勿将解盲表与复核答案提交到公共仓库。
4. **可复现范围**　核验会对照默认实验报告，忽略运行耗时和环境字段。浮点比较使用相对容差 `1e-10` 和绝对容差 `1e-11`。若平台、依赖或训练过程造成聚类及候选名单变化，检查会指出差异。请对照环境版本、参数和数据指纹定位原因，保留差异记录。脚本不会重新拟合模型或重新执行自助抽样，也不能证明原始测量准确、异常识别精确率或实际欺诈召回率。

核验工具自身的[回归测试](../tests/test_verification.py)涵盖跨月泄漏、错误配额、名次重复、配额改变分数、重复复核编号、错误的时差评价及相同配额对照表中的改动。安装开发依赖后可单独运行 `python -m pytest -q tests/test_verification.py`。
