"""The 12 business questions: SQL (sql/qNN.sql) plus an independent pandas implementation."""
import pandas as pd
from src.common import ROOT, query

QUESTIONS = [
    "Delivered orders after cleaning (16 weeks)", "Net GMV by city since launch, ranked",
    "Night share of orders since launch (%)", "AOV: night vs day", "On-time %: night vs day",
    "Contribution margin per order: night vs day", "City with most negative night CM per order",
    "Night repeat rate (%)", "Refund rate (% of GMV): night vs day", "Duplicate order rows removed",
    "Raw rows with UTC timestamps", "Night orders per assigned user and % lift"]

MEANING = [
    "The base for every other metric.",
    "Bengaluru and Mumbai carry most of the business; compare with their night margins in Q7.",
    "Night is a sizeable minority of demand.",
    "Night baskets are smaller, so each order earns less gross margin.",
    "Night promises 15 minutes and day promises 10, so the two percentages use different targets.",
    "Night covers its variable costs but not the store's fixed night cost.",
    "Low-volume cities cannot spread the fixed store cost.",
    "Repeat use exists, but it is not proof that night delivery creates retention.",
    "Refunds are attributed to the original order's time.",
    "Exact copies and cross-system copies of the same order.",
    "All come from legacy_pos and were converted to IST.",
    "Randomised estimate of the effect of waiving the fee."]


def sql_text(number: int) -> str:
    return (ROOT / "sql" / f"q{number:02d}.sql").read_text(encoding="utf-8")


def run_sql(number: int) -> pd.DataFrame:
    return query(sql_text(number))


def _by_period(s: pd.Series, name: str, digits=2) -> pd.DataFrame:
    return s.round(digits).rename(name).rename_axis("period").reset_index()


def run_python(number: int) -> pd.DataFrame:
    """Recompute one answer in pandas, used to reconcile against the SQL."""
    o = query("SELECT * FROM orders")
    s = o[o.since_launch]
    night = s[s.is_night]
    nights = query("SELECT * FROM store_nights")
    one = lambda **kw: pd.DataFrame([kw])
    if number == 1:
        return one(delivered_orders=len(o))
    if number == 2:
        r = (s.gmv - s.refund_amount).groupby(s.city).sum().sort_values(ascending=False).round(2)
        return pd.DataFrame({"rank": range(1, len(r) + 1), "city": r.index, "net_gmv": r.values})
    if number == 3:
        return one(night_share_pct=round(100 * s.is_night.mean(), 2))
    if number == 4:
        return _by_period(s.groupby("period").gmv.mean(), "aov")
    if number == 5:
        return _by_period(100 * s.on_time.fillna(False).astype(bool).groupby(s.period).mean(), "on_time_pct")
    if number == 6:
        g = s.groupby("period").variable_margin.agg(["sum", "size"])
        g.loc["night", "sum"] -= nights.night_store_cost.sum()
        return _by_period(g["sum"] / g["size"], "cm_per_order")
    if number == 7:
        g = night.groupby("city").variable_margin.agg(["sum", "size"])
        r = ((g["sum"] - nights.groupby("city").night_store_cost.sum()) / g["size"]).sort_values().round(2)
        return r.rename("night_cm_per_order").rename_axis("city").reset_index()
    if number == 8:
        c = night.customer_id.value_counts()
        return one(night_customers=len(c), repeaters=int((c >= 2).sum()),
                   night_repeat_pct=round(100 * (c >= 2).mean(), 2))
    if number == 9:
        g = s.groupby("period")[["refund_amount", "gmv"]].sum()
        return _by_period(100 * g.refund_amount / g.gmv, "refund_rate_pct", 3)
    raw = query("SELECT order_id, created_at FROM raw_orders")
    if number == 10:
        return one(duplicate_rows_removed=int(raw.order_id.duplicated().sum()))
    if number == 11:
        return one(utc_rows=int(raw.created_at.str.endswith("Z").sum()))
    users = query("SELECT * FROM experiment").experiment_group.value_counts().sort_index()
    n = night.experiment_group.value_counts().reindex(users.index)
    per = n / users
    return pd.DataFrame({"experiment_group": users.index, "assigned": users.values, "night_orders": n.values,
                         "night_orders_per_user": per.round(4).values,
                         "lift_pct": (100 * (per / per["control"] - 1)).round(2).values})


def answer_text(number: int, df: pd.DataFrame) -> str:
    """Compact one-line rendering of a result frame."""
    def fmt(v):
        return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}" if abs(v) >= 1 else f"{v:.3f}"
    if number in (1, 3, 10, 11):
        return fmt(df.iloc[0, 0])
    if number == 7:
        return f"{df.city[0]} (₹{df.night_cm_per_order[0]:,.2f})"
    if number == 8:
        return f"{df.night_repeat_pct[0]}% ({df.repeaters[0]:,} of {df.night_customers[0]:,})"
    if number == 2:
        return "; ".join(f"{r.rank}. {r.city} ₹{r.net_gmv:,.0f}" for r in df.itertuples())
    if number == 12:
        d = df.set_index("experiment_group")
        return (f"free {d.night_orders_per_user['free_delivery']}, control {d.night_orders_per_user['control']}, "
                f"lift {d.lift_pct['free_delivery']}%")
    return "; ".join(f"{a}: {fmt(b)}" for a, b in df.itertuples(index=False))


def answer_table() -> pd.DataFrame:
    rows = []
    for i, q in enumerate(QUESTIONS, 1):
        rows.append(dict(no=i, question=q, answer=answer_text(i, run_sql(i)),
                         interpretation=MEANING[i - 1], sql=sql_text(i)))
    return pd.DataFrame(rows)
