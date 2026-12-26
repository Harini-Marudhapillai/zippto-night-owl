"""Deterministic question router: analysed topics first, then metric + filters + grouping -> SQL."""
import re
from src.common import CFG, query
from src.ai_assistant import guard
from src.analytics import customers as C
from src.economics import scenarios as S
from src.experiments import ab
from src.forecasting import forecast as F

NO_DATA = (r"weather|marketing|competitor|acquisition|cac\b|ratings?\b|complaint|products?\b|sku|categor|inventory|salar|"
           r"chennai|delhi|pune|kolkata|yesterday|today|last (week|month)|january|february|march|april|august|"
           r"september|october|november|december|diwali|next year")
STOP = set("""place placed a an the is are was were be do does did of in on at for to by and or vs versus between what which who how
 many much me show tell give list get find there we our us zippto night nights day days daytime nighttime order orders
 ordered delivery deliveries city cities hour hours store stores week weeks weekly total number count average avg per
 each most highest best top lowest worst least fewest since launch after before all overall data compare comparison
 value rate percentage percent share gmv net aov margin contribution profit profitable profitability loss losing money
 refund refunds on time late minutes delivered customers customer users user free control group experiment volume
 amount revenue discount discounts fee fees rider cost costs has have had with from it its than more less make made
 makes spend please can you am pm rank ranked busiest peak midnight weeks 16 rs inr rupees bengaluru bangalore blr
 mumbai bombay gurugram gurgaon hyderabad hyd""".split())


def result(data, text, sql, source):
    return dict(ok=True, data=data, explanation=text, sql=sql, sources=source, mode="analysed data")


def cities_in(q):
    return sorted({name for alias, name in CFG["city_aliases"].items() if re.search(rf"\b{alias}\b", q)})


def topics(q):
    """Questions answered by the analysis modules rather than a single query."""
    cities = cities_in(q)
    py = lambda module: f"-- Calculated in {module}"
    if re.search(r"defin|what (is|does) .*(mean|night order|contribution margin|net revenue|since launch)|how is .*calculat", q):
        d = query("SELECT DISTINCT is_night, MIN(hour) first_hour, MAX(hour) last_hour FROM orders GROUP BY 1")
        return result(d, "Night = 00:00 to before 04:00 IST. Since launch = from 28 Sep 2026. Net revenue = 22% of "
                      "(GMV - discount) + delivery fee. Contribution margin = net revenue - rider cost - Rs 7 packaging "
                      "- night store cost (Rs 2,300 per store-night). Refunds are not deducted from margin.",
                      py("questions.md and cost_sheet.json"), "business definitions")
    if re.search(r"duplicate|utc|timezone|clean|data quality|test order|cancel|spelling|removed", q):
        d = query("SELECT * FROM audit_log")
        key = next((k for w, k in [("duplicate", "uplicate"), ("utc", "UTC"), ("timezone", "UTC"), ("test", "Test"),
                                   ("cancel", "Cancelled"), ("spelling", "City spelling")] if w in q), "")
        d = d[d.issue.str.contains(key)]
        text = "; ".join(f"{r.issue}: {r.rows_affected:,}" for r in d.itertuples() if r.rows_affected)
        return result(d, text or "See the table.", "SELECT * FROM audit_log", "cleaning audit log")
    if re.search(r"forecast|predict|demand|next (4|four)|future", q):
        city = cities[0] if len(cities) == 1 else "All cities"
        _, _, future, best = F.run(city)
        return result(future, f"{city}: about {future.forecast.sum():,.0f} night orders over the next 28 days "
                      f"({future.forecast.mean():.0f} per day), using {best}. Only 8 weeks of history, so this is indicative.",
                      py("src/forecasting/forecast.py"), "night orders since launch")
    if re.search(r"free.?deliver|waiv|experiment|a/?b test|control group|treatment|lift|novelty|significan", q) and not re.search(r"how many|number of|\baov\b|gmv", q):
        e = ab.effects(ab.user_table())
        w = ab.weekly()
        x = e.set_index("metric")
        n, m = x.loc["Night orders per user"], x.loc["Variable margin per user"]
        return result(e, f"Free delivery changed night orders per user by {n.lift_pct:.1f}% (95% CI of the difference "
                      f"{n.ci_low:.3f} to {n.ci_high:.3f}) and variable margin per user by Rs {m.difference:.2f}. "
                      f"The weekly lift went from {w.difference.iloc[0]:.3f} to {w.difference.iloc[-1]:.3f}. "
                      "These are all-city results for assigned users.", py("src/experiments/ab.py"), "experiment, orders")
    if re.search(r"habit|retention|retain|halo|also order|during the day|night (customers|users).*day|day.*night (customers|users)", q):
        d = C.night_to_day()
        r = d.iloc[2]
        return result(d, f"No day-time halo is detected. The randomised comparison differs by {r.difference:.3f} day "
                      f"orders per user (95% CI {r.ci_low:.3f} to {r.ci_high:.3f}). Night access itself was not randomised.",
                      py("src/analytics/customers.py"), "experiment, orders")
    if re.search(r"break.?even|is night.*profitable|why.*(los|unprofit|negative|money)|lose money|losing money", q):
        d = S.city_base()
        if cities:
            d = d[d.city.isin(cities)]
        cols = ["city", "orders_per_store_night", "breakeven_now", "breakeven_fee", "margin_now", "margin_if_fee",
                "margin_if_fee_after_refunds"]
        text = " ".join(f"{r.city}: {r.orders_per_store_night:.1f} night orders per store-night, needs "
                        f"{r.breakeven_now:.1f} to cover the store cost now ({r.breakeven_fee:.1f} with the fee charged)."
                        for r in d.itertuples())
        return result(d[cols], ("No, not at current volumes. " if "profitable" in q else "") + "The fixed night store cost is spread over too few orders. " + text,
                      py("src/economics/scenarios.py"), "orders, store_nights")
    if re.search(r"cfo|recommend|should|decision|continue|stop|close|shut|scenario|what if|option", q):
        r, d = S.recommendation(), S.scenarios()
        thin = f" Caveat: {', '.join(r['thin'])} is negative once refunds are deducted." if r["thin"] else ""
        return result(d, r["headline"] + thin, py("src/economics/scenarios.py"), "orders, store_nights, experiment")
    return None


# pattern -> (column name, SQL expression, label); first match wins
METRICS = [
    (r"repeat", "repeat_rate_pct", None, "Night repeat rate (%)"),
    (r"refund", "refund_rate_pct", "100.0*SUM(refund_amount)/SUM(gmv)", "Refund rate (% of GMV)"),
    (r"on.?time|late", "on_time_pct", "100.0*AVG(CAST(on_time AS INT))", "On-time delivery (%)"),
    (r"delivery time|minutes|how (fast|long)", "avg_minutes", "AVG(delivered_minutes)", "Average delivery minutes"),
    (r"aov|order value|basket", "aov", "AVG(gmv)", "Average order value (Rs)"),
    (r"net gmv", "net_gmv", "SUM(gmv-refund_amount)", "Net GMV (Rs)"),
    (r"gmv|sales", "gmv", "SUM(gmv)", "GMV (Rs)"),
    (r"(total|overall).*(margin|profit|loss)", "total_margin", "SUM(margin)", "Total contribution margin (Rs)"),
    (r"margin|profit|loss|money", "cm_per_order", "AVG(margin)", "Contribution margin per order (Rs)"),
    (r"revenue", "net_revenue", "SUM(net_revenue)", "Net revenue (Rs)"),
    (r"discount", "discounts", "SUM(discount)", "Discounts (Rs)"),
    (r"rider", "rider_cost_per_order", "AVG(rider_cost)", "Rider cost per order (Rs)"),
    (r"fee", "avg_delivery_fee", "AVG(delivery_fee)", "Average delivery fee (Rs)"),
    (r"customers|users", "customers", "COUNT(DISTINCT customer_id)", "Customers"),
    (r"share|percentage of orders", "night_share_pct", "100.0*AVG(CAST(is_night AS INT))", "Night share of orders (%)"),
    (r"orders?\b|volume|busiest|peak", "orders", "COUNT(*)", "Delivered orders"),
]


def metric_query(q):
    """Build SQL from the metric, city, period, hour, window and grouping named in the question."""
    found = next((m for m in METRICS if re.search(m[0], q)), None)
    if not found:
        return None
    _, column, expr, label = found
    where, notes, groups = [], [], []
    cities = cities_in(q)
    if cities:
        where.append("city IN (" + ",".join(f"'{c}'" for c in cities) + ")")
        notes.append(", ".join(cities))
    night, day = bool(re.search(r"night(?! (store|share))|midnight", q)), bool(re.search(r"\bday(time)?\b", q))
    hour = re.search(r"\b(\d{1,2})\s*(am|pm)\b|hour (\d{1,2})\b", q)
    if hour and not re.search(r"(12|midnight).*(to|-).*4", q):
        h = int(hour[3]) if hour[3] else int(hour[1]) % 12 + (12 if hour[2] == "pm" else 0)
        where.append(f"hour = {h}")
        notes.append(f"hour {h}:00 IST")
    if column != "night_share_pct":
        if night and day:
            groups.append("period")
        elif night:
            where.append("is_night")
            notes.append("night")
        elif day:
            where.append("NOT is_night")
            notes.append("day")
    if week := re.search(r"\bweek (\d{1,2})\b", q):
        where.append(f"week = {int(week[1])}")
        notes.append(f"week {int(week[1])}")
    if store := re.search(r"\bstore (\d+)\b|\bs(\d+)\b", q):
        number = int(store[1] or store[2])
        ids = query("SELECT store_id FROM stores").store_id
        match = [s for s in ids if int(re.sub(r"\D", "", s)) == number]
        if not match:
            return dict(ok=False, data=None, sql=None, sources=None, explanation=f"There is no store {number} in the data.")
        where.append(f"store_id = '{match[0]}'")
        notes.append(f"store {match[0]}")
    if re.search(r"free.?deliver", q) and not re.search(r"free.*control", q):
        where.append("experiment_group = 'free_delivery'")
        notes.append("free-delivery users")
    elif "control" in q and not re.search(r"free.*control|control.*free", q):
        where.append("experiment_group = 'control'")
        notes.append("control users")
    if re.search(r"before launch|pre.?launch", q):
        where.append("NOT since_launch")
        notes.append("before launch")
    elif re.search(r"16 weeks|all time|all weeks|after cleaning|in total|by week|weekly|\bweek \d", q):
        if not re.search(r"\bweek \d", q):
            notes.append("all 16 weeks")
    else:
        where.append("since_launch")
        notes.append("since launch")
    for pattern, col in [(r"(by|each|per|which|every) cit|cities", "city"), (r"(by|each|per|which) hour|hourly|busiest|peak", "hour"),
                         (r"(by|each|per|which|every) store|stores", "store_id"), (r"(by|each|per|which) week|weekly|trend", "week"),
                         (r"(by|each|per) (experiment )?group|free.*control", "experiment_group")]:
        if re.search(pattern, q):
            groups.append(col)
    if len(cities) > 1 and "city" not in groups:
        groups.append("city")
    clause = " AND ".join(where) or "TRUE"
    low, high = re.search(r"lowest|worst|least|fewest|most negative", q), re.search(r"highest|best|most|top|busiest|peak", q)
    order = f"{column} {'ASC' if low else 'DESC'}" if low or high else ", ".join(groups) or column
    select = ", ".join(groups + [""]) if groups else ""
    group = f" GROUP BY {', '.join(groups)}" if groups else ""
    if column == "repeat_rate_pct":
        clause = clause.replace("is_night", "TRUE").replace("NOT TRUE", "TRUE") + " AND is_night"
        inner = f"SELECT {select}customer_id, COUNT(*) n FROM orders WHERE {clause} GROUP BY {', '.join(groups + ['customer_id'])}"
        sql = f"SELECT {select}ROUND(100.0*AVG(CAST(n>=2 AS INT)),2) AS {column} FROM ({inner}) t{group} ORDER BY {order}"
    else:
        sql = f"SELECT {select}ROUND({expr},2) AS {column} FROM orders WHERE {clause}{group} ORDER BY {order}"
    data = guard.execute(sql)
    if data.empty or data[column].isna().all():
        return dict(ok=False, data=None, sql=sql, sources=None, explanation="No delivered orders match that question.")
    show = lambda v: f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}"
    name = lambda r: ", ".join(f"{g} {r[g]}" for g in groups)
    rows = data.to_dict("records")
    if not groups:
        answer = show(rows[0][column])
    elif (low or high) and len(rows) > 2:
        answer = f"{'lowest' if low else 'highest'} is {name(rows[0])} at {show(rows[0][column])}"
    else:
        answer = "; ".join(f"{name(r)}: {show(r[column])}" for r in rows[:24]) + ("; see table" if len(rows) > 24 else "")
    text = f"{label} ({', '.join(notes)}): {answer}."
    ignored = sorted(set(re.findall(r"[a-z]{3,}", q)) - STOP)
    if ignored:
        text += f" Note: I did not apply these words: {', '.join(ignored)}. Check that the SQL matches what you meant."
    return result(data, text, sql, "orders (cleaned, delivered)")


def route(question):
    """Return an answer dict, or None if the question is not recognised."""
    q = question.lower().strip()
    if re.search(rf"\b({NO_DATA})", q):
        return dict(ok=False, data=None, sql=None, sources=None,
                    explanation="The analysed data cannot answer this (it has no such information or filter).")
    if re.search(r"\b(delete|drop|update|insert|alter)\b", q):
        return None
    return topics(q) or metric_query(q)
