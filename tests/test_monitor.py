import pandas as pd
import pytest

from finance_dq_monitor.cli import main
from finance_dq_monitor.core import compare_runs, run_checks
from finance_dq_monitor.demo import PLANTED, synthetic_data


def test_finds_every_planted_problem():
    issues = run_checks(*synthetic_data())
    assert issues["Check"].value_counts().to_dict() == PLANTED


def test_clean_feed_passes():
    source = pd.DataFrame({"Period": ["2026-06"] * 2, "Source_Account": ["600", "610"],
                           "Cost_Center": ["CC1", "CC2"], "Amount": [100.0, 50.0]})
    mapping = pd.DataFrame({"Source_Account": ["600", "610"], "Plan_Account": ["A600", "A610"]})
    members = pd.DataFrame({"Dimension": ["Account", "Account", "Level", "Level"],
                            "Member": ["A600", "A610", "CC1", "CC2"], "Active": ["Y"] * 4})
    control = pd.DataFrame({"Period": ["2026-06"], "Total": [150.0]})
    load = pd.DataFrame({"Period": ["2026-06"] * 2, "Plan_Account": ["A600", "A610"],
                         "Level": ["CC1", "CC2"], "Amount": [100.0, 50.0]})
    assert run_checks(source, mapping, members, control, load).empty


def test_unmapped_amount_is_reported():
    issues = run_checks(*synthetic_data())
    row = issues[(issues.Check == "Unmapped source account") & (issues.Period == "2026-04")].iloc[0]
    assert row.Key == "69990" and row.Amount_At_Stake == 250000.0 and row.Severity == "Critical"


def test_compare_runs_marks_new_open_and_resolved():
    prev = pd.DataFrame({"Check": ["A", "B"], "Severity": ["Critical"] * 2, "Period": ["p", "p"],
                         "Key": ["k1", "k2"], "Detail": ["", ""], "Amount_At_Stake": [1.0, 2.0]})
    cur = pd.DataFrame({"Check": ["A", "C"], "Severity": ["Critical"] * 2, "Period": ["p", "p"],
                        "Key": ["k1", "k3"], "Detail": ["", ""], "Amount_At_Stake": [1.0, 3.0]})
    labelled, resolved = compare_runs(cur, prev)
    assert labelled["Status"].tolist() == ["Open", "New"]
    assert resolved["Check"].tolist() == ["B"]


def test_missing_column():
    source, mapping, members, control, load = synthetic_data()
    with pytest.raises(ValueError, match="Plan_Account"):
        run_checks(source, mapping.drop(columns=["Plan_Account"]), members)


def test_cli_exit_codes_and_history(tmp_path):
    assert main(["demo", "--out", str(tmp_path)]) == 1
    args = ["run", "--source", str(tmp_path / "source.csv"), "--mapping", str(tmp_path / "mapping.csv"),
            "--members", str(tmp_path / "members.csv"), "--control", str(tmp_path / "control.csv"),
            "--load", str(tmp_path / "plan_load.csv"), "--out", str(tmp_path / "rep")]
    assert main(args + ["--label", "run1"]) == 1
    assert main(args + ["--label", "run2"]) == 1
    run2 = pd.read_csv(tmp_path / "rep" / "run2" / "issues.csv")
    assert set(run2["Status"]) == {"Open"}
    assert len(pd.read_csv(tmp_path / "rep" / "history.csv")) == 2
    assert main(["run", "--source", "nope.csv", "--mapping", "x", "--members", "y"]) == 2
