"""Copy the source files into data/raw (never modified) and read them with validation."""
import json, zipfile
from pathlib import Path
import pandas as pd
from src.common import RAW

SCHEMA = {
    "orders": ["order_id", "customer_id", "store_id", "rider_id", "city", "created_at", "source_system", "status",
               "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test"],
    "customers": ["customer_id", "city", "signup_date"],
    "stores": ["store_id", "city", "night_enabled"],
    "riders": ["rider_id", "city"],
    "experiment_assignment": ["customer_id", "experiment_group", "assigned_at"],
    "cost_rider_by_hour": ["hour", "rider_cost_per_order"],
}


def extract(zip_file) -> None:
    """Extract only the expected files, flattening paths (safe against zip path traversal)."""
    wanted = {f"{n}.csv" for n in SCHEMA} | {"cost_sheet.json", "questions.md", "README.md"}
    RAW.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_file) as z:
        for member in z.namelist():
            name = Path(member).name
            if name in wanted and "__MACOSX" not in member:
                (RAW / name).write_bytes(z.read(member))


def load_raw() -> dict:
    """Read every CSV as text and check the expected columns exist."""
    tables = {}
    for name, cols in SCHEMA.items():
        path = RAW / f"{name}.csv"
        if not path.exists():
            raise FileNotFoundError(f"Missing {path.name} in data/raw")
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        if missing := set(cols) - set(df.columns):
            raise ValueError(f"{path.name} is missing columns: {sorted(missing)}")
        tables[name] = df
    tables["costs"] = json.loads((RAW / "cost_sheet.json").read_text(encoding="utf-8"))
    return tables
