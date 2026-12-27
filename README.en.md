# BikeTripLab

[中文](README.md) · [Data](docs/DATA.md) · [Methods](docs/METHODS.md) · [Review protocol](docs/PROTOCOL.md) · [Tests](docs/TESTING.md) · [Verification](docs/VERIFY.md)

BikeTripLab builds a daily review queue for station-based bike trips. It compares a trip with similar historical rides, groups trips by behavior, and lets reviewers inspect source records without seeing which algorithm selected them. The interface and detailed guides are in Simplified Chinese. CLI flags, JSON keys and CSV headers use English.

![Full August dashboard showing all test trips by return date and selected trips below](docs/images/overview.png)

The screenshots show the full August 2025 run with 455,786 test trips and 8 clusters. On first launch the bundled sample yields 11,730 test trips and 4 clusters.

The public records describe journeys. They contain no adjudicated violations, rider identities, payments or GPS paths. Scores measure unusualness. A high score alone cannot establish misconduct.

## Run locally

**Browse examples without installing anything.** Download and extract the repository and open [docs/index.html](docs/index.html) in a browser. The page works offline and shows the 3,050 quota selections from August and September 2025. Open the first August trip to see why a ride returned in a different month moved from rank 172 to rank 1. Use the full application for CSV import, alternative rankings and blind reviews.

Use Python 3.12 or 3.13. The web interface also needs Node.js `^20.19 || >=22.12` and npm. Start in the repository root.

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

Substitute 3.12 in the first command if needed. Open [the local app](http://127.0.0.1:8721/). The first run analyzes the bundled sample and creates a SQLite database. Once installed, this mode works offline. A separate Windows x64 portable build, if supplied, starts with `Start.cmd` after extraction.

Keep this single-user service on loopback. It has no user authentication. The [runbook](docs/RUNBOOK.md) covers an optional MySQL setup, Docker Compose, storage and backups. The native MySQL configuration uses `requirements-mysql.txt` and `DATABASE_URL` in a local `.env`. Keep that file, `runtime/` and `output/` private.

## Explore the app

| Screen | What to check |
| --- | --- |
| 分析总览 | Pick a date to see all test trips returned that day. Switch to 按小时 and pick an hour to see departures across all test days. Select 候选名单 to narrow either list to the review queue. |
| 异常订单 | Compare ranking policies, inspect the [evidence panel](docs/images/evidence.png) and export filtered rows. |
| 行为模式 | Inspect trip clusters and their hourly distributions. |
| 时空分布 | Explore weekday/hour cells and [station links](docs/images/spatial.png). Links connect endpoints and do not trace routes. |
| 对比实验 | Compare coverage, overlap, duration discrepancies and ablations. |
| 盲评复核 | Review cases with methods and ranks hidden. Give a reason for each decision. |
| 数据工作台 | Download a 400-trip example, run a full public experiment or import a local CSV. |

## Use your own CSV

Upload a comma-delimited UTF-8 or GB18030 file with a header, up to 96 MiB and 1,000,000 rows through the web app. Remove identifying fields before upload. At least 80 valid rows, four distinct return times and eight rows per chronological partition are required.

Use these headers for automatic mapping. Keep station IDs as text so that leading zeros survive.

```csv
started_at,ended_at,start_station_id,end_station_id,distance_m,duration_s,start_station_name,end_station_name
```

The first five fields are required. Omit duration to derive it from the timestamps. This disables comparison with a separate duration field. Use ISO dates with clock times such as `2025-06-10 08:30:00` and choose the correct IANA time zone. The CLI defaults to `Asia/Shanghai` for custom files. Data splits follow return time, approximately 25%, 30%, 20% and 25% for history, fitting, validation and testing. Trips sharing a return timestamp stay together.

```bash
python -m biketriplab analyze --csv trips.csv --timezone Europe/Helsinki --distance m --duration s --out output/mine
```

The analysis commands assume an activated virtual environment. On Windows you can also replace `python` with `.\.venv\Scripts\python.exe`. CLI analysis needs only Python dependencies and writes files separately from the web database.

## Reproduce the public runs

For a quick check of the bundled sample and published summaries, run `python scripts/verify_results.py` with the Python standard library. After exporting the demo, `python scripts/verify_results.py --output output --mode demo` also checks its row-level results. Keep `private/key.json` and `review.csv` locally for full verification.

If a shared export omits the review files, append `--without-review-key` to the row-level command. This limits review checks to dates, the initial review state and the size of the deduplicated candidate pool. It skips anonymous IDs, method membership and evidence in the review sheet. Rank and quota checks still run. The flag requires `--output`.

To run and check all three experiments, use the following commands.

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

The [pattern check](scripts/inspect_patterns.py) uses only the standard library. It needs `patterns.csv` and `test-scores.csv.gz` in both `output/full` and `output/september`. Add `--json` to see hourly and weekday counts for all trips and the daily top 50 under the quota policy. The day of return determines the queue. Weekdays and hours refer to local departure times.

The final command checks the three local runs against the published `results/` and the raw data. Compare the additional tables in `output/sensitivity`, `output/validation` and `output/matched` with their published counterparts separately.

After both full monthly runs, use `python scripts/pages/rebuild.py output --out docs/index.html --check` to compare the offline page byte for byte with a fresh rendering. Omit `--check` to regenerate the file. The [builder](scripts/pages/rebuild.py) and [template](scripts/pages/page.template) assume the published months, eight clusters and a daily budget of 50. To publish this read-only demo on GitHub Pages, choose branch deployment and select the `/docs` directory. This also publishes the other guides and images in that directory.

Choose a fresh output directory for each run to protect completed reviews. `report.json` records settings and split sizes. `candidates.csv` contains the quota queue. `test-scores.csv.gz` includes all test rows and ranks unless `--summary-only` is set. Only give `review.csv` to a blind reviewer. Keep `private/key.json` with the study coordinator. Reviewers enter `review`, `explain` or `unclear` in `judgement` and a reason in `note`. Summary rates appear after all cases have been rated.

```bash
python -m biketriplab tally --key output/full/private/key.json --ratings output/full/review.csv --out output/full/ratings.json
```

The [demo](results/demo/) draws 12,000 real trips without replacement from each month, May through August 2025. It has 47,029 valid records and 11,730 test trips. The [five monthly files](biketriplab/resources/sources.json) contain 2,064,357 raw trips. The downloader checks file sizes and SHA-256 digests. The August and September test sets have 455,786 and 319,740 trips, respectively. Both experiments use May returns as historical references, June for fitting and July for validation. The September run skips August returns and reuses the same earlier partitions.

## Findings with a daily budget of 50

| Month | Ranking | Selected | Same station | Directed station pairs | Duration gap over 60 s |
| --- | --- | ---: | ---: | ---: | ---: |
| [August](results/full/) | Contextual Isolation Forest | 1,550 | 1,546 | 283 | 22 |
| August | Proportional quota | 1,550 | 67 | 1,353 | 53 |
| August | Global IQR | 1,550 | 142 | 1,361 | 54 |
| [September](results/september/) | Contextual Isolation Forest | 1,500 | 1,488 | 295 | 25 |
| September | Proportional quota | 1,500 | 67 | 1,267 | 64 |
| September | Global IQR | 1,500 | 189 | 1,305 | 67 |

In August, 19,850 trips (4.36%) returned to the start station, yet these trips took 1,546 of 1,550 places under the contextual forest. We introduced a quota that multiplies the daily budget by the same-station share and rounds to the nearest integer, with halves rounded up. All remaining places go to trips between different stations. Each group retains its original score order. September provides a separate monthly check. Quotas broadened coverage relative to the original forest. Global IQR covered more pairs and selected slightly more duration gaps in both months. The gap is the absolute difference between recorded duration and elapsed time from the timestamps. It shares inputs with the scoring pipeline, and no human ratings are included. Neither precision nor recall for actual fraud can be inferred.

The [matched comparison](results/matched/) applies the same daily allocation to each ranking method to separate the effect of group shares from the ordering within groups. In September the base and contextual forests then selected 67 and 64 duration gaps, respectively. The data do not establish an advantage for the contextual features on this check. See also the [sensitivity runs](results/sensitivity/) and [local benchmarks](results/performance/).

[Cluster names](results/full/patterns.csv) summarize patterns in training data. Use actual station IDs and timestamps to count trips meeting a condition. In August, 96 selected trips belonged to cluster 7 (short same-station trips). Of these, 67 returned to the start station and 29 ended elsewhere. In cluster 1 (long weekday evening trips), 226 of the 828 selected trips started between 16:00 and 19:59 on a weekday and 113 started on a weekend.

A [wider validation grid](docs/VALIDATION.md) reused the July validation data after the main experiment. A minimum of 400 reduced log-duration error, but only 1.106% of validation trips still used a matching directional station pair. Nine clusters narrowly led the expanded grid. The published comparisons retain the original choices of 30 and 8. See the [additional tables](results/validation/) for the trade-offs.

### How much do exceptionally long bookings affect the list?

One September record spans about 114 days between checkout and return. The data cannot distinguish riding time, stops or delayed closure. In a post hoc check we kept the fitted models and scores fixed, applied 24-hour and 4-hour ceilings to recorded duration, recalculated group shares and filled all 50 places each day.

Trips longer than four hours made up only 1,111 of 319,740 September trips (0.35%) but took 917 of the original 1,500 quota places (61.13%). Among trips up to four hours, the contextual forest covered 284 directed pairs and the new quota list covered 1,065. Just 583 records appeared on both the new and original quota lists. Coverage still expanded, while the individual selections changed substantially. These limits apply only to this sensitivity check. After generating both monthly runs, run `python scripts/duration_sensitivity.py output --check` to compare with the [six published scenarios](results/duration_sensitivity.csv). The [script](scripts/duration_sensitivity.py) uses the Python standard library.

## Test and package

Separate Windows source copies passed all 73 pytest cases and 9 Playwright browser tests. The browser tests ran in Chrome. This installation used verified cached wheels and the npm cache after an online PyPI connection failed during TLS negotiation. See the [test notes](docs/TESTING.md) for scope and limitations.

For a portable Windows x64 build, use 64-bit CPython 3.13, install the pinned runtime packages and build the frontend as above. Download the [official Python 3.13.7 embeddable ZIP](https://www.python.org/ftp/python/3.13.7/python-3.13.7-embed-amd64.zip) into `dist/` without extracting it. From the repository root run the [packager](scripts/build_portable.py).

```powershell
.\.venv\Scripts\python.exe scripts/build_portable.py --embed dist/python-3.13.7-embed-amd64.zip --dir dist/BikeTripLab
```

The script checks the archive digest and runtime dependency versions before assembling `dist/BikeTripLab-windows-x64.zip`. Use a fresh destination name for each build. Extract the ZIP into a writable directory, open the folder containing the launchers and run `.\Start.cmd --check --port 0` to test the sample, queries and report export on a free port. Share the original ZIP so the test database stays local.

## License and credit

Original software is available under the [MIT License](LICENSE). Journeys © City Bike Finland via Helsinki Region Transport (HSL). Station data © HSL. Both datasets were accessed on 2026-12-27 under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This project samples, filters, aggregates, ranks and matches records. Preserve attribution, license information and changes when redistributing data. See [provenance](docs/ORIGINS.md) and [third-party notices](docs/THIRD_PARTY.txt).
