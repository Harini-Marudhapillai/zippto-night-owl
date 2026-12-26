"""Customer intelligence: segments, cohorts, RFM, value proxy and night-to-day behaviour."""
import numpy as np, pandas as pd
from src.common import CFG, query
from src.experiments.ab import bootstrap_ci


def rfm(orders: pd.DataFrame) -> pd.DataFrame:
    """RFM scores (1-5) on cleaned orders. Monetary = GMV less refunds; value proxy = 16-week variable margin."""
    end = orders.order_date.max() + pd.Timedelta(days=1)
    o = orders.assign(net=orders.gmv - orders.refund_amount, value=orders.variable_margin - orders.refund_amount)
    g = o.groupby("customer_id").agg(last=("order_date", "max"), frequency=("order_id", "size"),
                                     monetary=("net", "sum"), value_proxy=("value", "sum"), city=("city", "first"))
    g["recency_days"] = (end - g["last"]).dt.days
    score = lambda s: np.ceil(s.rank(pct=True) * 5).astype(int)
    g["r"], g["f"], g["m"] = score(-g.recency_days), score(g.frequency), score(g.monetary)
    g["rfm_segment"] = np.select(
        [(g.r >= 4) & (g.f >= 4), (g.f >= 4), (g.r >= 4) & (g.f <= 2), (g.r <= 2) & (g.f <= 2)],
        ["Champions", "Loyal / slipping", "Recent, low frequency", "At risk / dormant"], "Core")
    return g.drop(columns="last")


def cohorts() -> pd.DataFrame:
    """Share of each signup-month cohort active in each observed week."""
    d = query("""SELECT strftime(c.signup_date, '%Y-%m') AS cohort, o.week, COUNT(DISTINCT o.customer_id) AS active
                 FROM orders o JOIN customers c USING (customer_id) GROUP BY ALL""")
    size = query("SELECT strftime(signup_date, '%Y-%m') AS cohort, COUNT(*) n FROM customers GROUP BY 1")
    d = d.merge(size, on="cohort")
    d["retention_pct"] = 100 * d.active / d.n
    return d.pivot(index="cohort", columns="week", values="retention_pct")


def segment_summary() -> pd.DataFrame:
    """New (signed up within 90 days of launch) vs older, and night/day behaviour, by city."""
    return query(f"""
      WITH o AS (SELECT customer_id, COUNT(*) AS n, COUNT(*) FILTER (WHERE is_night) AS night,
                 COUNT(*) FILTER (WHERE since_launch AND NOT is_night) AS day_post FROM orders GROUP BY 1)
      SELECT c.city, c.segment,
             CASE WHEN c.signup_date >= TIMESTAMP '{CFG['launch_ist']}' - INTERVAL 90 DAY
                  THEN 'newer (<=90d)' ELSE 'established' END AS tenure,
             COUNT(*) AS customers, AVG(COALESCE(n, 0)) AS orders_16w, AVG(COALESCE(day_post, 0)) AS day_orders_8w
      FROM customers c LEFT JOIN o USING (customer_id) GROUP BY ALL ORDER BY ALL""")


def night_to_day() -> pd.DataFrame:
    """Do night users order more in the day? Three views, from weakest to strongest evidence."""
    d = query("""SELECT e.customer_id, e.experiment_group,
        COUNT(order_id) FILTER (WHERE NOT since_launch) pre,
        COUNT(order_id) FILTER (WHERE since_launch AND NOT is_night) post,
        COUNT(order_id) FILTER (WHERE since_launch AND is_night) night
      FROM experiment e LEFT JOIN orders o USING (customer_id) GROUP BY ALL ORDER BY 1""")
    a, b = d[d.night > 0], d[d.night == 0]
    rows = []

    def add(method, x, y, note):
        lo, hi = bootstrap_ci(x.to_numpy(), y.to_numpy(), 1000)
        rows.append(dict(method=method, group_a=x.mean(), group_b=y.mean(), difference=x.mean() - y.mean(),
                         ci_low=lo, ci_high=hi, caveat=note))

    add("Raw: night users vs others, day orders (8w)", a.post, b.post,
        "Confounded: heavier users are more likely to try night")
    add("Change from pre-launch: night users vs others", a.post - a.pre, b.post - b.pre,
        "Groups are chosen on post-launch behaviour; still biased")
    add("Randomised: free-delivery vs control, day orders", d[d.experiment_group == "free_delivery"].post,
        d[d.experiment_group == "control"].post, "Causal for the fee waiver, not for night access")
    return pd.DataFrame(rows)
