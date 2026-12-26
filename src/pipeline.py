"""End-to-end ETL: raw files -> intermediate -> cleaned DuckDB database."""
import logging, sys
import duckdb, numpy as np, pandas as pd
from src.common import CFG, DB, PROCESSED, ROOT
from src.ingestion.load import extract, load_raw
from src.cleaning.clean import clean_orders, is_night
from src.economics.margin import add_order_economics, store_nights, allocate_store_cost

log = logging.getLogger("pipeline")


def run(zip_file=None) -> None:
    """Build the analytics database. Pass a ZIP to refresh data/raw first."""
    if zip_file:
        extract(zip_file)
    t = load_raw()
    stores = t["stores"].assign(night_enabled=t["stores"].night_enabled.str.lower().eq("true"))
    customers = t["customers"].assign(signup_date=pd.to_datetime(t["customers"].signup_date))
    assign = t["experiment_assignment"]
    orders, audit, inter = clean_orders(t["orders"], customers, stores, t["riders"])

    invalid = (~assign.experiment_group.isin(["free_delivery", "control"])) | assign.customer_id.duplicated(keep=False) \
        | ~assign.customer_id.isin(customers.customer_id)
    audit.loc[len(audit)] = ["Invalid experiment assignments", len(assign), int(invalid.sum()),
                             "Excluded", int((~invalid).sum())]
    assign = assign[~invalid]

    launch = pd.Timestamp(CFG["launch_ist"])
    start = pd.Timestamp(CFG["first_week_start"])
    ts = orders.created_ist
    orders["order_date"] = ts.dt.normalize()
    orders["hour"] = ts.dt.hour
    orders["week"] = (orders.order_date - start).dt.days // 7 + 1
    orders["since_launch"] = ts >= launch
    orders["is_night"] = is_night(ts)
    orders["period"] = np.where(orders.is_night, "night", "day")
    orders["hour_band"] = pd.cut(orders.hour, [-1, 3, 11, 16, 20, 23],
                                 labels=["00-04 night", "04-12 morning", "12-17 afternoon",
                                         "17-21 evening", "21-24 late"]).astype(str)
    orders["on_time"] = orders.delivered_minutes <= orders.promised_minutes
    orders = add_order_economics(orders, t["cost_rider_by_hour"], t["costs"])
    nights = store_nights(orders, stores, launch, t["costs"]["night_store_cost_per_store_per_night_inr"])
    orders = allocate_store_cost(orders, nights)
    orders["experiment_group"] = orders.customer_id.map(assign.set_index("customer_id").experiment_group)

    seen = orders[orders.since_launch].groupby("customer_id").is_night.agg(["any", "all"])
    seg = pd.Series(np.select([seen["all"], seen["any"]], ["night_only", "both"], "day_only"), index=seen.index)
    customers = customers.merge(assign[["customer_id", "experiment_group"]], on="customer_id", how="left")
    customers["segment"] = customers.customer_id.map(seg).fillna("inactive_since_launch")
    orders["segment"] = orders.customer_id.map(seg).fillna("inactive_since_launch")

    keep = ["order_id", "customer_id", "store_id", "rider_id", "city", "created_ist", "order_date", "hour", "week",
            "since_launch", "is_night", "period", "hour_band", "gmv", "discount", "delivery_fee", "promo_code",
            "promised_minutes", "delivered_minutes", "on_time", "refund_amount", "net_revenue", "rider_cost",
            "packaging_cost", "variable_margin", "night_store_cost", "margin", "experiment_group", "segment"]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    (PROCESSED / "intermediate").mkdir(exist_ok=True)
    inter.to_csv(PROCESSED / "intermediate" / "orders_standardised.csv.gz", index=False)
    audit.to_csv(ROOT / "reports" / "data_quality.csv", index=False)

    DB.unlink(missing_ok=True)
    frames = {"orders": orders[keep], "customers": customers, "stores": stores, "store_nights": nights,
              "experiment": assign, "audit_log": audit, "raw_orders": t["orders"]}
    with duckdb.connect(str(DB)) as con:
        for name, frame in frames.items():
            con.register("frame", frame)
            con.execute(f"CREATE TABLE {name} AS SELECT * FROM frame")
            con.unregister("frame")
    log.info("Built %s: %s delivered orders", DB.name, f"{len(orders):,}")


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else None)
