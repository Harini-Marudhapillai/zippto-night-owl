"""Order cleaning with a row-level audit trail."""
import pandas as pd
from src.common import CFG


def to_ist(created_at: pd.Series) -> pd.Series:
    """A trailing 'Z' means UTC (+05:30 applied); otherwise the value is already IST. Invalid -> NaT."""
    utc = created_at.str.endswith("Z")
    text = created_at.str.rstrip("Z").str.replace("T", " ", regex=False)
    ts = pd.to_datetime(text, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    return ts.where(~utc, ts + pd.Timedelta(minutes=330))


def normalise_city(city: pd.Series) -> pd.Series:
    """Map every spelling to one of four canonical names. Unknown spellings become NaN."""
    return city.str.strip().str.lower().map(CFG["city_aliases"])


def is_night(ts: pd.Series) -> pd.Series:
    """Night is 00:00:00 up to, but excluding, 04:00:00 IST."""
    return ts.dt.hour < CFG["night_end_hour"]


def clean_orders(raw: pd.DataFrame, customers: pd.DataFrame, stores: pd.DataFrame, riders: pd.DataFrame):
    """Return (delivered orders with linked refunds, audit log, standardised intermediate rows)."""
    audit = []

    def log(issue, before, affected, action, after):
        audit.append(dict(issue=issue, rows_before=int(before), rows_affected=int(affected),
                          action=action, rows_after=int(after)))

    df = raw.copy()
    n = len(df)
    utc = df.created_at.str.endswith("Z")
    df["created_ist"] = to_ist(df.created_at)
    log("UTC timestamps", n, utc.sum(), "Converted to IST (+05:30)", n)
    log("Already-IST timestamps", n, (~utc).sum(), "Kept unchanged", n)
    canon = normalise_city(df.city)
    log("City spelling variants", n, (df.city != canon).sum(), "Mapped to 4 canonical names", n)
    df["city"] = canon
    for c in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
        df[c] = pd.to_numeric(df[c].replace("", None), errors="coerce")
    refund = df.status.eq("REFUNDED")
    bad_time = df.created_ist.isna()
    bad_money = (df.gmv.isna() | df.discount.isna() | df.delivery_fee.isna() | (df.discount < 0)
                 | (df.delivery_fee < 0) | (refund & (df.gmv >= 0)) | (~refund & (df.gmv <= 0)) | df.city.isna())
    log("Invalid timestamps", n, bad_time.sum(), "Removed", n - bad_time.sum())
    log("Invalid money or unknown city", n, (bad_money & ~bad_time).sum(), "Removed", n - (bad_time | bad_money).sum())
    df = df[~(bad_time | bad_money)]
    log("Missing delivery minutes (cancelled/refund rows)", len(df), df.delivered_minutes.isna().sum(),
        "Expected for these statuses; retained", len(df))
    log("Discount larger than GMV", len(df), ((df.discount > df.gmv) & (df.gmv > 0)).sum(),
        "Flagged only; no correction rule exists", len(df))

    # Duplicates: exact copies first, then the same order re-ingested by the other source system.
    n = len(df)
    exact = raw.loc[df.index].duplicated()
    df = df[~exact]
    log("Exact duplicate rows", n, exact.sum(), "Kept first copy", len(df))
    n = len(df)
    business = ["customer_id", "store_id", "rider_id", "city", "created_ist", "status", "gmv", "discount",
                "delivery_fee", "promised_minutes"]
    conflicts = df.drop_duplicates(["order_id", *business]).order_id.duplicated().sum()
    log("Same order ID with conflicting business values", n, conflicts, "Checked; none may be silently dropped", n)
    if conflicts:
        raise ValueError(f"{conflicts} order IDs carry conflicting values. Review before deduplicating.")
    df = df.sort_values(["order_id", "source_system"], kind="stable")  # 'app' (native IST) sorts first
    again = df.order_id.duplicated()
    df = df[~again]
    log("Cross-system duplicate order IDs", n, again.sum(), "Same order after IST/city fix; kept app row", len(df))
    intermediate = df.copy()

    n = len(df)
    test = df.is_test.str.lower().eq("true")
    df = df[~test]
    log("Test orders", n, test.sum(), "Excluded", len(df))

    refunds = df[df.status == "REFUNDED"]
    orders = df[df.status != "REFUNDED"]
    log("Refund rows (negative)", len(df), len(refunds), "Moved to refunds, linked via ID without '-R'", len(orders))
    n = len(orders)
    orders = orders[orders.status == "DELIVERED"].copy()
    log("Cancelled / non-delivered", n, n - len(orders), "Excluded", len(orders))

    n = len(orders)
    bad_ref = (~orders.customer_id.isin(customers.customer_id) | ~orders.store_id.isin(stores.store_id)
               | ~orders.rider_id.isin(riders.rider_id))
    orders = orders[~bad_ref]
    log("Unknown customer, store or rider", n, bad_ref.sum(), "Excluded", len(orders))
    city_bad = orders.city != orders.store_id.map(stores.set_index("store_id").city)
    log("Order city differs from store city", len(orders), city_bad.sum(), "Flagged only", len(orders))
    log("Delivered orders missing delivery minutes", len(orders), orders.delivered_minutes.isna().sum(),
        "Would count as not on time", len(orders))

    linked = refunds.assign(order_id=refunds.order_id.str.replace(r"-R$", "", regex=True))
    orphan = ~linked.order_id.isin(orders.order_id)
    log("Refunds without an eligible order", len(linked), orphan.sum(), "Excluded", (~orphan).sum())
    amount = -linked[~orphan].groupby("order_id").gmv.sum()
    orders["refund_amount"] = orders.order_id.map(amount).fillna(0.0)
    over = orders.refund_amount > orders.gmv + 0.01
    log("Refund larger than order GMV", len(orders), over.sum(), "Flagged only", len(orders))
    return orders.reset_index(drop=True), pd.DataFrame(audit), intermediate
