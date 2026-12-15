"""Command line entry point.

  finance-dq-monitor demo --out demo_data
  finance-dq-monitor run --source gl.csv --mapping mapping.csv --members members.csv \
      [--control control.csv] [--load plan_load.csv] --out reports

Each run writes a dated folder and keeps history in <out>/latest_issues.csv,
so the next run can show new and resolved issues.

Exit codes: 0 = no Critical issues, 1 = Critical issues found, 2 = input error.
A scheduler (cron, Windows Task Scheduler, a CI job) can alert on exit code 1.
"""
import argparse
import os
import sys
from datetime import datetime

import pandas as pd

from .core import Settings, compare_runs, run_checks, summarize
from .demo import synthetic_data


def _read(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False) if path else None


def execute(source, mapping, members, control, load, out, settings, label=None):
    label = label or datetime.now().strftime("%Y-%m-%d_%H%M%S")
    issues = run_checks(source, mapping, members, control, load, settings)
    latest = os.path.join(out, "latest_issues.csv")
    previous = pd.read_csv(latest, dtype={"Period": str, "Key": str}) if os.path.exists(latest) else None
    issues, resolved = compare_runs(issues, previous)
    run_dir = os.path.join(out, label)
    os.makedirs(run_dir, exist_ok=True)
    issues.to_csv(os.path.join(run_dir, "issues.csv"), index=False)
    resolved.to_csv(os.path.join(run_dir, "resolved.csv"), index=False)
    text = summarize(issues, resolved, label)
    with open(os.path.join(run_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write(text)
    issues.drop(columns=["Status"]).to_csv(latest, index=False)
    history = os.path.join(out, "history.csv")
    row = pd.DataFrame([{"Run": label, "Critical": int((issues["Severity"] == "Critical").sum()),
                         "Warning": int((issues["Severity"] == "Warning").sum()),
                         "Info": int((issues["Severity"] == "Info").sum()), "Resolved": len(resolved)}])
    row.to_csv(history, mode="a", header=not os.path.exists(history), index=False)
    print(text)
    return 1 if (issues["Severity"] == "Critical").any() else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="finance-dq-monitor",
                                description="Scheduled checks on mappings, missing members and unmapped rows.")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo", help="write synthetic files and run the checks on them")
    d.add_argument("--out", default="demo_data")
    r = sub.add_parser("run", help="run the checks on your files")
    r.add_argument("--source", required=True, help="ERP extract: Period, Source_Account, Cost_Center, Amount")
    r.add_argument("--mapping", required=True, help="Source_Account, Plan_Account")
    r.add_argument("--members", required=True, help="Dimension, Member, Active")
    r.add_argument("--control", help="optional control totals: Period, Total")
    r.add_argument("--load", help="optional plan load: Period, Plan_Account, Level, Amount")
    r.add_argument("--tolerance", type=float, default=1.0)
    r.add_argument("--label", help="run folder name (default: timestamp)")
    r.add_argument("--out", default="reports")
    a = p.parse_args(argv)

    try:
        if a.cmd == "demo":
            files = synthetic_data()
            os.makedirs(a.out, exist_ok=True)
            for name, df in zip(["source", "mapping", "members", "control", "plan_load"], files):
                df.to_csv(os.path.join(a.out, f"{name}.csv"), index=False)
            files = [_read(os.path.join(a.out, f"{n}.csv"))
                     for n in ["source", "mapping", "members", "control", "plan_load"]]
            return execute(*files, os.path.join(a.out, "reports"), Settings(), "demo")
        files = [_read(x) for x in (a.source, a.mapping, a.members, a.control, a.load)]
        return execute(*files, a.out, Settings(amount_tolerance=a.tolerance), a.label)
    except (ValueError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
