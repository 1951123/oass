"""Check an output directory against the paper's tables and numerical exports."""
import argparse
import csv
from itertools import zip_longest
from math import isclose
from pathlib import Path

EXPECTED = Path(__file__).resolve().parent / "expected"


def equivalent(actual, expected):
    if actual == expected:
        return True
    if not actual or not expected:
        return False
    try:
        if all(v.lstrip("-").isdigit() for v in (actual, expected)):
            return False
        return isclose(float(actual), float(expected), rel_tol=1e-10, abs_tol=1e-12)
    except ValueError:
        return False


def verify(out):
    for name in ("accuracy", "risk", "timing", "indexed", "bitmap", "priority", "tasks"):
        path = out / (name + ".csv")
        with path.open(newline="") as a, (EXPECTED / path.name).open(newline="") as b:
            for line, (row, ref) in enumerate(zip_longest(csv.reader(a), csv.reader(b)), 1):
                if row is None or ref is None or len(row) != len(ref):
                    raise ValueError(f"{path}:{line}: inconsistent dimensions")
                for col, (x, y) in enumerate(zip(row, ref), 1):
                    if not equivalent(x, y):
                        raise ValueError(f"{path}:{line}:{col}: got {x}, expected {y}")
    if (out / "tables.tex").read_text() != (EXPECTED / "tables.tex").read_text():
        raise ValueError("Manuscript tables or decomposition coordinates differ")
    for name in ("rq1-budget-curves", "rq2-b8-order-spread", "rq2-decomposition"):
        with (out / (name + ".pdf")).open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise ValueError(f"Invalid PDF header for {name}")
    print("Matched 7 CSVs, Tables 2–11 and Figure 4 coordinates. Found all three figure PDFs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/paper"))
    verify(parser.parse_args().out)
