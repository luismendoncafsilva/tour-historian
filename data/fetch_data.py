"""Download the LeTourDataSet CSVs and land them under data/raw/."""

import logging
import urllib.error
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

logger = logging.getLogger(__name__)


def fetch_all() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        dest = RAW_DIR / f"{name}.csv"
        # Download to a sibling temp file so a failed fetch can't leave a truncated
        # CSV behind for `make build` to happily read.
        tmp = dest.with_name(dest.name + ".part")
        try:
            urllib.request.urlretrieve(url, tmp)
            if tmp.stat().st_size == 0:
                raise OSError("downloaded file is empty")
            tmp.replace(dest)
        except (urllib.error.URLError, OSError) as e:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"failed to download {name} from {url}: {e}") from e
        logger.info("%s: %s (%s bytes)", name, dest, f"{dest.stat().st_size:,}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    fetch_all()
