"""Run the full local pipeline from the raw Kaggle CSV.

The pipeline is intentionally explicit: every step is the same command used in
the README, so a failed run points at one stage instead of hiding it in a
notebook. The raw CSV is not committed; see data/raw/README.md.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
NON_PRODUCT_CODES = (
    "POST,DOT,M,C2,D,S,BANK CHARGES,AMAZONFEE,CRUK,PADS,B,ADJUST,"
    "GIFT_0001_10,GIFT_0001_20,GIFT_0001_30,GIFT_0001_40,GIFT_0001_50"
)


def run(command: list[str]) -> None:
    print("\n$", " ".join(command), flush=True)
    subprocess.run([sys.executable, *command], cwd=BASE_DIR, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-sql",
        action="store_true",
        help="Skip DuckDB reconciliation (useful when only runtime requirements are installed).",
    )
    args = parser.parse_args()

    raw = BASE_DIR / "data/raw/online-retail/Online_Retail.csv"
    if not raw.exists():
        raise SystemExit(
            f"Raw file not found: {raw}\n"
            "Download the Kaggle dataset first; see data/raw/README.md."
        )

    run(
        [
            "src/clean_data.py",
            "--input",
            "data/raw/online-retail/Online_Retail.csv",
            "--output",
            "data/processed/orders_clean.csv.gz",
            "--report",
            "data/processed/cleaning_summary.json",
            "--encoding",
            "cp1252",
            "--datetime-format",
            "%m/%d/%y %H:%M",
            "--timezone",
            "Europe/London",
            "--currency",
            "GBP",
            "--exclude-non-product",
            "--match-cancellations",
            "--non-product-codes",
            NON_PRODUCT_CODES,
        ]
    )
    run(
        [
            "src/rfm.py",
            "--input",
            "data/processed/orders_clean.csv.gz",
            "--output",
            "data/processed/rfm_scored.csv",
            "--summary",
            "data/processed/rfm_summary.json",
        ]
    )
    run(["src/eda.py"])
    run(["src/audit_data.py"])
    if not args.skip_sql:
        run(["src/verify_sql.py"])
    print("\nPipeline finished. Start the dashboard with:")
    print("  streamlit run app/streamlit_app.py")


if __name__ == "__main__":
    main()
