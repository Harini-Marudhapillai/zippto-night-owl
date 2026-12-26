"""Intention-to-treat analysis of the night free-delivery experiment (unit = assigned user)."""
import numpy as np, pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests
from src.common import CFG, query


def user_table() -> pd.DataFrame:
    """One row per assigned user, zero-filled. Night store cost is fixed, so margin here is variable margin."""
    return query("""
      SELECT e.customer_id, e.experiment_group, c.city, c.signup_date,
        COUNT(o.order_id) FILTER (WHERE NOT since_launch) AS pre_orders,
        COUNT(o.order_id) FILTER (WHERE since_launch) AS orders,
        COUNT(o.order_id) FILTER (WHERE since_launch AND is_night) AS night_orders,
        COUNT(o.order_id) FILTER (WHERE since_launch AND NOT is_night) AS day_orders,
        COALESCE(SUM(gmv) FILTER (WHERE since_launch), 0) AS gmv,
        COALESCE(SUM(net_revenue) FILTER (WHERE since_launch), 0) AS net_revenue,
        COALESCE(SUM(variable_margin) FILTER (WHERE since_launch), 0) AS variable_margin,
        COALESCE(SUM(variable_margin - refund_amount) FILTER (WHERE since_launch), 0) AS margin_after_refunds
      FROM experiment e JOIN customers c USING (customer_id) LEFT JOIN orders o USING (customer_id)
      GROUP BY ALL ORDER BY e.customer_id""")


def two_prop_z(x1, n1, x0, n0):
    p1, p0, p = x1 / n1, x0 / n0, (x1 + x0) / (n1 + n0)
    z = (p1 - p0) / np.sqrt(p * (1 - p) * (1 / n1 + 1 / n0))
    return z, 2 * stats.norm.sf(abs(z))


def bootstrap_ci(a, b, n=None, seed=CFG["seed"]):
    """95% percentile interval for mean(a) - mean(b)."""
    rng = np.random.default_rng(seed)
    n = n or CFG["bootstrap_samples"]
    d = [rng.choice(a, len(a)).mean() - rng.choice(b, len(b)).mean() for _ in range(n)]
    return np.percentile(d, [2.5, 97.5])


def balance(u: pd.DataFrame) -> pd.DataFrame:
    t, c = u[u.experiment_group == "free_delivery"], u[u.experiment_group == "control"]
    rows = [("Sample ratio (50/50 chi-square)", len(t), len(c), stats.chisquare([len(t), len(c)]).pvalue),
            ("Pre-launch orders per user", t.pre_orders.mean(), c.pre_orders.mean(),
             stats.ttest_ind(t.pre_orders, c.pre_orders, equal_var=False).pvalue),
            ("City mix (chi-square)", np.nan, np.nan,
             stats.chi2_contingency(pd.crosstab(u.city, u.experiment_group)).pvalue)]
    day = lambda g: (pd.Timestamp(CFG["launch_ist"]) - pd.to_datetime(g.signup_date)).dt.days
    rows.append(("Tenure at launch (days)", day(t).mean(), day(c).mean(),
                 stats.ttest_ind(day(t), day(c), equal_var=False).pvalue))
    return pd.DataFrame(rows, columns=["check", "free_delivery", "control", "p_value"])


def effects(u: pd.DataFrame) -> pd.DataFrame:
    """Treatment minus control, with 95% CI, effect size and Holm-adjusted p-values."""
    t, c = u[u.experiment_group == "free_delivery"], u[u.experiment_group == "control"]
    rows = []

    def add(name, a, b, p, test, ci=None):
        diff = a.mean() - b.mean()
        sd = np.sqrt((a.var() + b.var()) / 2)
        lo, hi = ci if ci is not None else bootstrap_ci(a, b)
        rows.append(dict(metric=name, free_delivery=a.mean(), control=b.mean(), difference=diff,
                         lift_pct=100 * diff / b.mean() if b.mean() else np.nan, ci_low=lo, ci_high=hi,
                         effect_size_d=diff / sd if sd else 0.0, p_value=p, test=test))

    for name, col in [("Conversion: any order", "orders"), ("Conversion: any night order", "night_orders")]:
        a, b = (t[col] > 0).astype(float), (c[col] > 0).astype(float)
        add(name, a, b, two_prop_z(a.sum(), len(a), b.sum(), len(b))[1], "two-proportion z")
    a, b = (t.night_orders >= 2)[t.night_orders > 0].astype(float), (c.night_orders >= 2)[c.night_orders > 0].astype(float)
    add("Night repeat (buyers only, not ITT)", a, b, two_prop_z(a.sum(), len(a), b.sum(), len(b))[1],
        "two-proportion z")
    for name, col in [("Orders per user", "orders"), ("Night orders per user", "night_orders"),
                      ("Day orders per user", "day_orders")]:
        add(name, t[col], c[col], stats.ttest_ind(t[col], c[col], equal_var=False).pvalue, "Welch t")
        rows[-1]["mann_whitney_p"] = stats.mannwhitneyu(t[col], c[col]).pvalue
    for name, col in [("GMV per user", "gmv"), ("Net revenue per user", "net_revenue"),
                      ("Variable margin per user", "variable_margin"),
                      ("Margin after refunds per user", "margin_after_refunds")]:
        add(name, t[col], c[col], stats.ttest_ind(t[col], c[col], equal_var=False).pvalue, "Welch t")
    aov = lambda g: (g.gmv[g.orders > 0] / g.orders[g.orders > 0])
    add("AOV per buyer (not ITT)", aov(t), aov(c), stats.ttest_ind(aov(t), aov(c), equal_var=False).pvalue, "Welch t")
    out = pd.DataFrame(rows)
    out["p_holm"] = multipletests(out.p_value, method="holm")[1]
    out["significant"] = out.p_holm < 0.05
    return out


def weekly() -> pd.DataFrame:
    """Night orders per assigned user by week and group, with the difference and its 95% CI."""
    d = query("""
      WITH w AS (SELECT DISTINCT week FROM orders WHERE since_launch),
      u AS (SELECT e.customer_id, experiment_group, week, COUNT(order_id) AS n FROM experiment e CROSS JOIN w
            LEFT JOIN (SELECT customer_id, week, order_id FROM orders WHERE is_night AND since_launch) o
            USING (customer_id, week) GROUP BY ALL)
      SELECT week, experiment_group, AVG(n) AS mean, VAR_SAMP(n) AS var, COUNT(*) AS users
      FROM u GROUP BY ALL ORDER BY ALL""")
    t, c = (d[d.experiment_group == g].set_index("week") for g in ("free_delivery", "control"))
    se = np.sqrt(t["var"] / t.users + c["var"] / c.users)
    diff = t["mean"] - c["mean"]
    return pd.DataFrame({"week": t.index, "free_delivery": t["mean"], "control": c["mean"], "difference": diff,
                         "ci_low": diff - 1.96 * se, "ci_high": diff + 1.96 * se}).reset_index(drop=True)


def novelty_test() -> dict:
    """Per-user slope of weekly night orders, compared between groups (respects repeated measures)."""
    d = query("""SELECT e.customer_id, experiment_group, week FROM experiment e
                 LEFT JOIN (SELECT customer_id, week FROM orders WHERE is_night AND since_launch) o USING (customer_id)""")
    weeks = np.sort(d.week.dropna().unique())
    m = pd.crosstab(d.customer_id, d.week).reindex(columns=weeks, fill_value=0)
    m = m.reindex(d.customer_id.unique(), fill_value=0)
    x = weeks - weeks.mean()
    slope = pd.Series(m.to_numpy() @ x / (x ** 2).sum(), index=m.index)
    g = d.drop_duplicates("customer_id").set_index("customer_id").experiment_group
    a, b = slope[g.reindex(slope.index) == "free_delivery"], slope[g.reindex(slope.index) == "control"]
    diff, se = a.mean() - b.mean(), np.sqrt(a.var() / len(a) + b.var() / len(b))
    return dict(slope_difference_per_week=diff, ci_low=diff - 1.96 * se, ci_high=diff + 1.96 * se,
                p_value=stats.ttest_ind(a, b, equal_var=False).pvalue)
