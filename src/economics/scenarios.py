"""Break-even analysis and decision scenarios built from the measured data and the experiment."""
import json
import pandas as pd
from src.common import RAW, query


def city_base() -> pd.DataFrame:
    """Per city: orders per store-night, variable margin with and without the fee, and the control demand rate."""
    d = query("""
      WITH n AS (SELECT city, SUM(night_store_cost) store_cost, COUNT(*) store_nights FROM store_nights GROUP BY 1),
      o AS (SELECT city, COUNT(*) orders, SUM(variable_margin) vm,
                   AVG(variable_margin) FILTER (WHERE experiment_group = 'control') vm_paid,
                   COUNT(*) FILTER (WHERE experiment_group = 'control') control_orders,
                   AVG(refund_amount) refund_per_order
            FROM orders WHERE is_night AND since_launch GROUP BY 1),
      u AS (SELECT city, COUNT(*) users, COUNT(*) FILTER (WHERE experiment_group = 'control') control_users
            FROM customers GROUP BY 1)
      SELECT * FROM o JOIN n USING (city) JOIN u USING (city) ORDER BY city""")
    d["orders_per_store_night"] = d.orders / d.store_nights
    d["margin_now"] = d.vm - d.store_cost
    d["breakeven_now"] = store_night_cost() / (d.vm / d.orders)
    d["breakeven_fee"] = store_night_cost() / d.vm_paid
    d["orders_if_fee"] = d.control_orders / d.control_users * d.users
    d["margin_if_fee"] = d.orders_if_fee * d.vm_paid - d.store_cost
    d["margin_if_fee_after_refunds"] = d.margin_if_fee - d.orders_if_fee * d.refund_per_order
    night_fee = query("SELECT MAX(delivery_fee) f FROM orders WHERE is_night AND since_launch").f[0]
    shortfall = (-d.margin_if_fee_after_refunds).clip(lower=0)
    d["breakeven_night_fee_after_refunds"] = night_fee + shortfall / d.orders_if_fee  # optimistic: demand held fixed
    return d


def store_night_cost() -> float:
    return json.loads((RAW / "cost_sheet.json").read_text(encoding="utf-8"))["night_store_cost_per_store_per_night_inr"]


def scenarios() -> pd.DataFrame:
    """8-week night contribution under each option. Assumes no spill-over of lost night orders to the day."""
    b = city_base()
    viable = b.margin_if_fee > 0
    rows = [("A. Keep as is (half of users free)", b.margin_now.sum()),
            ("B. Charge the night fee to everyone, all cities", b.margin_if_fee.sum()),
            (f"C. Fee to everyone, night only in {', '.join(b.city[viable]) or 'no city'}", b.margin_if_fee[viable].sum()),
            ("D. Stop night delivery", 0.0)]
    out = pd.DataFrame(rows, columns=["option", "night_contribution_8w"])
    out["vs_current"] = out.night_contribution_8w - b.margin_now.sum()
    return out


def recommendation() -> dict:
    """Rule-based decision derived from the scenario and city results (no preset answer)."""
    b, s = city_base(), scenarios()
    best = s.loc[s.night_contribution_8w.idxmax()]
    keep = list(b.city[b.margin_if_fee > 0])
    drop = [c for c in b.city if c not in keep]
    if not keep:
        headline = "Stop night delivery: no city covers its night store cost even with the fee charged."
    else:
        headline = (f"Modify, do not continue as is: end free night delivery and run night delivery in "
                    f"{', '.join(keep)}" + (f"; withdraw it from {', '.join(drop)}." if drop else "."))
    thin = [r.city for r in b.itertuples() if r.city in keep and r.margin_if_fee_after_refunds <= 0]
    return dict(headline=headline, keep=keep, drop=drop, best_option=best.option,
                best_value=best.night_contribution_8w, thin=thin)
