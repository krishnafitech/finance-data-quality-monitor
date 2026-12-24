# Finance Data Quality Monitor

Most load problems in planning and reporting models come from the same few places. A new ERP account that nobody mapped. A cost center that does not exist as a level yet. A mapping that points to a retired account. A load that does not tie back to the trial balance. These are usually found after the numbers are already in a report.

Finance Data Quality Monitor runs these checks on a schedule, before and after each load. It keeps history, so every report shows what is new and what was fixed since the last run.

## Checks

- Blank key fields (Critical): rows with a blank period, account or cost center
- Non-numeric amount (Critical)
- Source mapped twice (Critical): one source account maps to more than one plan account
- Mapping to missing member (Critical): the plan account does not exist in the model
- Mapping to inactive member (Warning)
- Unmapped source account (Critical above 100,000, otherwise Warning), with the amount at stake
- Missing level member (Critical): the cost center is not a level in the model
- Inactive level member (Warning)
- Control total break (Critical): extract total by period does not match the control total
- Load difference (Critical): mapped source by period, account and level does not match what was loaded

Control totals and the plan load are optional. Without them the monitor runs the mapping and member checks only.

## Install

```
pip install -e .
```

## Run the demo

```
finance-dq-monitor demo --out demo_data
```

## Demo output

`docs/demo` holds the output of `finance-dq-monitor demo --out docs/demo`: the synthetic input files, the reports, and `demo_output.txt` with what the command prints. All names and numbers are invented.

## Run on your files

```
finance-dq-monitor run \
  --source gl_extract.csv \
  --mapping account_mapping.csv \
  --members plan_members.csv \
  --control control_totals.csv \
  --load plan_load.csv \
  --out reports
```

Input columns:

- source: `Period, Source_Account, Cost_Center, Amount`
- mapping: `Source_Account, Plan_Account`
- members: `Dimension, Member, Active` (Dimension is `Account` or `Level`, Active is Y or N)
- control: `Period, Total`
- load: `Period, Plan_Account, Level, Amount`

Each run writes `reports/<run>/issues.csv`, `resolved.csv` and `report.md`, updates `reports/latest_issues.csv` and appends one line to `reports/history.csv`.

## Schedule it

Exit codes: 0 when there are no Critical issues, 1 when there are, 2 for an input error.

Cron, every weekday at 7:00:

```
0 7 * * 1-5 cd /path/to/feeds && finance-dq-monitor run --source gl.csv --mapping map.csv --members members.csv --out reports || mail -s "Finance DQ: critical issues" team@example.com < reports/latest_issues.csv
```

Windows Task Scheduler: create a basic task that runs `finance-dq-monitor` with the same arguments, and add an action on a non-zero exit code.

## Known limits

- Works on CSV extracts. It does not connect to an ERP or a planning tool directly.
- Dimension names other than Account and Level need a change in `Settings`.
- Reconciliations allow an absolute difference of 1.0 by default (`amount_tolerance` in `Settings`).

## Tests

```
pip install -r requirements-dev.txt
python -m pytest -q
```

## Notes

- Demo data is synthetic.
- Tolerances and dimension names sit in `Settings` in `finance_dq_monitor/core.py`.

## License

Copyright (c) 2026 Krishna Singh. All rights reserved.

You may read this code and run it for your own learning and evaluation. You may not redistribute it, sell it or reuse it in other software without written permission. See [LICENSE](LICENSE).
