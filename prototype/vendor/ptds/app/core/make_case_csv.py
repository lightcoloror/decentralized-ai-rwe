"""Generates demo CSV files (TABLE adapter format) from synthetic_cases.json into ./cases/.

One CSV per time point, so the demo can import them one by one ("一次化验单 = 一次保存").
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from startorch_table import HEADER

REF = Path(__file__).resolve().parent


def rows_for(cases: dict, case_id: str, index: int) -> list:
    case = cases["cases"][case_id]
    tp = case["timepoints"][index]
    rows = []
    for code, spec in tp["values"].items():
        rows.append([code, spec[0], spec[1], spec[2] if len(spec) > 2 else "", tp["at"], "", ""])
    for code, value in dict(cases["base_flags"], **case.get("flags", {})).items():
        rows.append([code, value, "", "", tp["at"], "", ""])
    return rows


def write_csv(path: Path, rows: list) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8")


def main() -> None:
    cases = json.loads((REF / "synthetic_cases.json").read_text("utf-8"))
    out = REF / "cases"
    out.mkdir(exist_ok=True)
    for case_id in ("C2", "C10"):
        for index in range(len(cases["cases"][case_id]["timepoints"])):
            write_csv(out / f"{case_id}_t{index + 1}.csv", rows_for(cases, case_id, index))
    fix = cases["corrections"]["C7"]
    write_csv(out / "C7_fix.csv", [[fix["code"], fix["value"][0], fix["value"][1], "", fix["at"], "", ""]])


if __name__ == "__main__":
    main()
