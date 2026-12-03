# Staffing Forecast

**Turn last month's sales into next week's staffing plan, hour by hour.**

A small, tested Python tool that forecasts how many people a food-service store needs on the floor
each hour of the coming week. It keeps labor at a target share of sales and never staffs below
safe minimums. It runs from a plain sales CSV from any point-of-sale system and ships with a
synthetic-data generator, so you can try it in one command without real business data.

![Sample headcount heatmap](docs/sample_heatmap.png)

---

## The problem

Labor is usually a restaurant's largest controllable cost. In a multi-unit food business, a typical
schedule gets built from habit: "we always have four on Friday night." Demand doesn't follow habit.
It moves with the day of the week, the hour, the season and local events. The result is a mix of
two problems:

- **Overstaffed lulls.** People stand around at 3 PM on a Tuesday and labor % creeps past target.
- **Understaffed rushes.** Long lines at 7 PM on a Saturday, slower service, lost sales and a burned-out crew.

A manager who runs several stores can't hand-check every hour of every day. This tool does the
math the same way every week and points the manager at the few hours that need a human decision.

## How it works, in plain language

For every hour the store is open next week:

1. **Look back three weeks.** Take the same weekday and hour from each of the last three weeks.
   Next Monday at noon looks at the last three Mondays at noon. An hour with no sales on a day the
   store was open counts as $0, so slow hours aren't overstated.
2. **Average them.** That average is the projected sales for the hour. Three weeks is recent
   enough to follow the season and long enough that one odd day doesn't dominate.
3. **Adjust for known events.** A holiday, a local game or a big catering order goes in a small
   override file: "Saturday 4 PM to close, 40% busier" or "closed on the holiday."
4. **Convert sales into labor dollars.** Multiply projected sales by the labor target.
   At a 24% target, a $300 hour can afford $72 of labor.
5. **Convert labor dollars into people.** Divide by the average hourly wage and round to whole
   people. At $16/hour, $72 of labor is 4.5 people, which rounds to 5.
6. **Apply common-sense floors and a ceiling.** Never fewer than one person while open. Two at
   opening for setup, two at closing for cleaning, and no more than the kitchen can physically hold.
7. **Flag what needs a human look:**
   - **Outlier:** one of the three history days was far off the average, such as a one-off spike
     or a storm. Check it, and exclude it if it won't repeat.
   - **Event:** a manual override changed this hour.
   - **Cap:** demand wanted more people than the store can fit.
   - **History:** fewer than three weeks of data for that weekday.

Finally it totals **body-hours** (people x hours) and **projected labor dollars** for the week,
and compares them with the **labor budget**.

### One hour, worked through

Next Monday, 12 PM, from the sample run:

| Step | Value |
|---|---|
| Last three Mondays at 12 PM | $236, $304, $236 |
| Trailing average (projected sales) | **$258.61** |
| x 24% labor target | $62.07 of labor |
| / $16.00 average hourly pay | 3.88 people |
| Round to whole people | **4** |
| Floor at 12 PM (mid-day) | 1, already met |
| **Scheduled** | **4 people** |

## Sample output

`python -m staffing_forecast demo` prints:

```
Demo Store: staffing forecast for Mon Oct 26 - Sun Nov 01, 2026
History: 2026-10-05 to 2026-10-25 (3-week trailing mean), method: labor_pct, target labor 24% at $16.00/hr

People on the floor by hour
           10a 11a 12p  1p  2p  3p  4p  5p  6p  7p  8p  9p  body-hrs     sales  labor %
---------------------------------------------------------------------------------------
Mon 10/26        3   4   3   2   1   2   3   5   5   3            31     2,093    23.7%
Tue 10/27        2   3   3   2   1   2   3   4   5   3            28     1,994    22.5%
Wed 10/28        2   4   4   2   2   2   3   4   5   3            31     2,080    23.9%
Thu 10/29        4  6!  5!   2  3!   2  5!   6   7   4            44     2,961    23.8%
Fri 10/30        4   5   4   3   2   3  5!  8!  8!  7!  3!        52     3,584    23.2%
Sat 10/31    2   3   5   6   4   4  5!  7!  7!  8!  6!  4!        61     4,160    23.5%
Sun 11/01    3   4   5   5   4   3  4!   4   5   6                43     2,873    24.0%
---------------------------------------------------------------------------------------
! = flagged hour (see flags below)

Week totals
  Projected sales        $   19,744.05
  Scheduled body-hours             290
  Projected labor $      $    4,640.00   (23.5% of sales)
  Labor budget           $    4,738.57   (24% of projected sales)
  Under budget by        $       98.57
  Body-hours at target %         296.2   (schedule is -6.2, -$98.57: rounding, floors, cap)

Flags
  Thu 10/29  [12p, 1p, 3p, 5p]  OUTLIER: 2026-10-22 ran +41% to +53% vs. the average (check it; exclude it if it was a one-off)
  Fri 10/30  [5p, 6p, 7p, 8p, 9p]  EVENT x1.25 Local high school football game
  Fri 10/30  [7p]  CAP wanted 9
  Sat 10/31  [4p, 5p, 6p, 7p, 8p, 9p]  EVENT x1.40 Halloween evening
  Sun 11/01  [4p]  OUTLIER: 2026-10-11 ran -41% vs. the average (check it; exclude it if it was a one-off)
```

How to read it:
- **Thursday's flags are the ones that matter.** One Thursday in the history had an unplanned
  rush, which inflates next Thursday's lunch. A manager can confirm it was a one-off and add that
  date to `exclude_dates`.
- **Friday at 7 PM hits the 8-person cap.** The sales math wanted 9 people.

All of the sample data is synthetic.

### Files written to `output/`

| File | What it is |
|---|---|
| `headcount_grid.csv` | The schedule-ready grid: one row per day, one column per hour, plus body-hours, projected sales and labor $. |
| `forecast_detail.csv` | Every intermediate number for every hour: the history values, average, event multiplier, labor target, unrounded people, floor and flags. Built for auditing the math. |
| `summary.txt` | The console report above. |
| `headcount_heatmap.png` | The chart at the top of this page. Flagged hours have a dashed outline. |

## Quickstart

Requires Python 3.9+.

```bash
git clone https://github.com/charliescarborough1/staffing-forecast.git
cd staffing-forecast
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m staffing_forecast demo     # generate sample data -> forecast -> write output/
pytest                               # run the tests
```

Or run the two steps yourself:

```bash
python -m staffing_forecast generate --weeks 8 --out data/sample_sales.csv
python -m staffing_forecast forecast --sales data/sample_sales.csv --events events.example.csv
```

`pip install -e .` also installs a `staffing-forecast` command that does the same thing.

### Using your own data

Export hourly (or per-ticket) sales from any POS as CSV. Either layout works:

| Layout | Columns |
|---|---|
| Hourly | `date, hour, net_sales` (optional `order_count`) |
| Per ticket | `timestamp, net_sales`, bucketed into hours automatically |

`sales` or `amount` are also accepted for the sales column. Then:

```bash
python -m staffing_forecast forecast --sales path/to/your_sales.csv --week-start 2026-11-02
```

Without `--week-start`, it forecasts the week after your data ends.

**Optional Square adapter.** `staffing_forecast/adapters/square.py` exports completed Square
orders straight into the hourly format. It isn't needed for anything else and reads credentials
only from environment variables:

```bash
pip install requests
export SQUARE_ACCESS_TOKEN=...   SQUARE_LOCATION_ID=...
python -m staffing_forecast square-export --days 21 --timezone America/Chicago --out data/sales.csv
```

## Configuration

All settings live in [`config.yaml`](config.yaml). The defaults describe a fictional "Demo Store."

| Setting | Default | Meaning |
|---|---|---|
| `store.name` | `Demo Store` | Shown on the report and chart. |
| `hours.<Day>` | `[11, 21]` ... | Open and close hours (24h). The close hour is exclusive. Use `closed` for a closed day. |
| `labor.hourly_pay_rate` | `16.00` | Average hourly wage of the scheduled crew. |
| `labor.target_labor_pct` | `0.24` | Labor $ as a share of sales. |
| `labor.weekly_budget` | `null` | A fixed weekly labor budget. If null, the budget is projected sales x target %. |
| `staffing.method` | `labor_pct` | `labor_pct` (sales x target % / pay rate) or `thresholds` (one extra person each time hourly sales pass a cutoff). |
| `staffing.rounding` | `nearest` | `nearest` (2.5 -> 3) or `up` (2.1 -> 3). |
| `staffing.thresholds` | `[100, 250, 450]` | $/hour cutoffs for person 2, 3, 4. Used only by the `thresholds` method. |
| `staffing.max_staff` | `8` | Most people on the floor in any hour. |
| `staffing.min_staff.all_day` | `1` | Minimum while open. |
| `staffing.min_staff.opening` | `2 for 1 hr` | Opening floor (setup). |
| `staffing.min_staff.closing` | `2 for 2 hrs` | Closing floor (cleaning, close-out). |
| `staffing.min_shift_hours` | `0` (off) | For example `3`: every extra person gets at least a 3-hour block, placed over the busiest window. |
| `staffing.lone_hours_run_thin` | `false` | If `true`, a single busy hour doesn't earn an extra shift. |
| `forecast.history_weeks` | `3` | How many trailing weeks are averaged. |
| `forecast.statistic` | `mean` | `mean` or `median`. Median ignores a single odd day. |
| `forecast.exclude_dates` | `[]` | History dates to ignore, such as an outage or a private event. |
| `flags.deviation_pct` | `0.40` | Flag a history day that is 40% or more away from the hour's average... |
| `flags.deviation_min_sales` | `75` | ...but only for hours averaging at least $75, which skips noise in tiny hours. |

### Event and holiday overrides

[`events.example.csv`](events.example.csv) shows the format:

```csv
date,multiplier,start_hour,end_hour,note
2026-10-30,1.25,17,22,Local high school football game
2026-10-31,1.40,16,22,Halloween evening
2026-11-26,0,,,Thanksgiving - closed
```

A multiplier of `1.25` means 25% busier. Leave the hours blank to apply it to the whole day.
A whole-day `0` closes the store.

## Project layout

```
staffing_forecast/
  config.py      load + validate config.yaml
  data_io.py     read POS-agnostic sales CSVs and event files
  forecast.py    trailing averages -> projected sales -> week plan
  staffing.py    sales -> labor $ -> people; floors, cap, optional shift rules (pure functions)
  flags.py       outlier / event / cap / thin-history flags
  report.py      grid CSV, detail CSV, console table, heatmap
  synthetic.py   fake-but-realistic sales: weekday/weekend, lunch + evening rush, seasonality, noise
  cli.py         demo / generate / forecast / square-export commands
  adapters/square.py   optional Square export (env-var credentials)
tests/           unit tests for the math, parsing, generator and an end-to-end run
```

## Design choices and limits

- **Simple on purpose.** A three-week same-hour average is easy for a store manager to check by
  hand, and it holds up well for week-ahead planning. Every number is in `forecast_detail.csv`.
- **Floors beat the formula.** Safety and service minimums come first. The report shows how many
  body-hours the floors and rounding add, so the cost of those rules is visible.
- **Flags, not silent fixes.** The tool surfaces outliers but doesn't drop them on its own. A
  manager knows whether the spike was a one-off.
- **Not a scheduler.** It says how many people each hour needs, not which people. Shift
  assignment, availability and labor-law rules (breaks, minors' hours) are the next layer up.
- **Possible extensions:** weather-adjusted projections, per-role staffing (front vs. kitchen),
  a multi-store roll-up, and forecast-vs-actual accuracy tracking.

## License

[MIT](LICENSE)
