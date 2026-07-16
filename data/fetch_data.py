"""Download the LeTourDataSet CSVs and land them under data/raw/."""

import urllib.request
from pathlib import Path

BASE = "https://raw.githubusercontent.com/thomascamminady/LeTourDataSet/master/data"
RAW_DIR = Path(__file__).parent / "raw"

FILES = {
    "men_riders": f"{BASE}/men/TDF_Riders_History.csv",
    "men_stages": f"{BASE}/men/TDF_Stages_History.csv",
    "women_riders": f"{BASE}/women/TDFF_Riders_History.csv",
    "women_stages": f"{BASE}/women/TDFF_Stages_History.csv",
}


def fetch_all() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        dest = RAW_DIR / f"{name}.csv"
        urllib.request.urlretrieve(url, dest)
        print(f"{name}: {dest} ({dest.stat().st_size:,} bytes)")


if __name__ == "__main__":
    fetch_all()
