from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.data import DataStore, TushareUniverseSync


def main() -> None:
    parser = argparse.ArgumentParser(description="按交易日同步 TuShare 全市场 A 股日线，可安全重复执行。")
    parser.add_argument("--start", required=True, help="开始日期 YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="结束日期 YYYY-MM-DD")
    parser.add_argument("--data-root", default=os.environ.get("QTRADE_DATA_DIR", "data"), help="数据目录")
    args = parser.parse_args()

    def progress(completed: int, total: int, message: str) -> None:
        print(f"[{completed}/{total}] {message}", flush=True)

    result = TushareUniverseSync(DataStore(Path(args.data_root))).sync(args.start, args.end, progress=progress)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
