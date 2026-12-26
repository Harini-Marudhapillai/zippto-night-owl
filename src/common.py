"""Shared paths, configuration, logging and database access."""
import json, logging, os
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
DB = Path(os.getenv("ZIPPTO_DB", PROCESSED / "zippto.duckdb"))
CFG = json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8"))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def query(sql: str, params=None):
    """Run SQL on the read-only analytics database and return a DataFrame."""
    if not DB.exists():
        raise FileNotFoundError("Database not built. Run: python -m src.pipeline <dataset.zip>")
    with duckdb.connect(str(DB), read_only=True) as con:
        return con.execute(sql, params or []).df()
