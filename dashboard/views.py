"""The twelve dashboard pages."""
import pandas as pd, plotly.express as px, plotly.graph_objects as go, plotly.io as pio, streamlit as st
from src.common import ROOT, query
from src.analytics import questions as Q, customers as C
from src.experiments import ab
from src.economics import scenarios as S
from src.forecasting import forecast as F
from src.ai_assistant.assistant import ask

COLORS = {"night": "#B08442", "day": "#4A6785", "free_delivery": "#3F6F6A", "control": "#9AA3AD",
          "Bengaluru": "#4A6785", "Mumbai": "#B08442", "Gurugram": "#9E5A5F", "Hyderabad": "#776E8F"}
PALETTE = ["#4A6785", "#B08442", "#3F6F6A", "#9E5A5F", "#776E8F", "#64748B"]
pio.templates["owl"] = go.layout.Template(layout=dict(
    colorway=PALETTE, paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF", font=dict(color="#1F2937"),
    xaxis=dict(gridcolor="#E5E7EB", zerolinecolor="#9CA3AF"), yaxis=dict(gridcolor="#E5E7EB", zerolinecolor="#9CA3AF"),
    colorscale=dict(sequential=[[0, "#F1F5F9"], [0.5, "#8FAFAA"], [1, "#B08442"]]),
    title=dict(x=0.02, font=dict(size=16)), margin=dict(l=20, r=20, t=55, b=20)))
pio.templates.default = px.defaults.template = "owl"
px.defaults.color_discrete_sequence = PALETTE


CSS = """<style>
h1,h2,h3{font-family:'Bricolage Grotesque','Segoe UI',sans-serif;letter-spacing:-.01em}
[data-testid="stMetric"]{background:#FFFFFF;border:1px solid #E5E7EB;border-left:4px solid #3F6F6A;border-radius:6px;padding:.7rem .9rem}
.hero{background:#FFFFFF;border:1px solid #E5E7EB;border-left:6px solid #3F6F6A;color:#1F2937;padding:1.6rem 1.8rem;border-radius:14px;margin-bottom:1.2rem}
.hero h2{color:#111827;font-size:1.6rem;line-height:1.3;max-width:46rem;padding:0}
.hero .ask{color:#3F6F6A;margin:0 0 .3rem}
.hero .vs{display:flex;flex-wrap:wrap;gap:3rem;margin:1rem 0 .6rem}
.hero .vs b{display:block;font-size:2.2rem}
.hero small{color:#6B7280}
[data-testid="stMetricValue"]{font-size:1.5rem;white-space:normal;overflow:visible}
[data-testid="stMetricLabel"] p{white-space:normal;overflow:visible}
</style>"""


def style():
    """Fonts, KPI cards and headline styling."""
    st.markdown(CSS, unsafe_allow_html=True)


@st.cache_data(show_spinner="Loading orders…")
def orders():
    return query("SELECT * FROM orders")


@st.cache_data(show_spinner="Computing…")
def cached(name: str, *args):
    fns = {"users": ab.user_table, "effects": lambda: ab.effects(ab.user_table()), "weekly": ab.weekly,
           "balance": lambda: ab.balance(ab.user_table()), "novelty": ab.novelty_test, "cohorts": C.cohorts,
           "rfm": lambda: C.rfm(orders()), "n2d": C.night_to_day, "segments": C.segment_summary,
           "city": S.city_base, "scen": S.scenarios, "reco": S.recommendation, "forecast": F.run,
           "hourly": F.hourly, "answers": Q.answer_table}
    return fns[name](*args)


def filters() -> pd.DataFrame:
    d = orders()
    with st.sidebar:
        st.header("Filters")
        for label, col in [("City", "city"), ("Week", "week"), ("Hour", "hour"), ("Hour band", "hour_band"),
                           ("Experiment group", "experiment_group"), ("Customer segment", "segment")]:
            chosen = st.multiselect(label, sorted(orders()[col].dropna().unique()), placeholder="All")
            if chosen:
                d = d[d[col].isin(chosen)]
        lo, hi = orders().order_date.min().date(), orders().order_date.max().date()
        dates = st.date_input("Date range", (lo, hi), lo, hi)
        if len(dates) == 2:
            d = d[d.order_date.between(pd.Timestamp(dates[0]), pd.Timestamp(dates[1]))]
    return d


def need(d):
    if d.empty:
        st.info("No delivered orders match these filters. Widen the date range or clear a filter.")
        st.stop()


def show(df, name):
    st.dataframe(df, width="stretch", hide_index=True)
    st.download_button(f"Download {name} CSV", df.to_csv(index=False), f"{name}.csv", "text/csv", key=name)


LABELS = {"per_order": "Margin per order (₹)", "city": "City", "week": "Week", "hour": "Hour (IST)",
          "orders": "Orders", "margin": "Margin (₹)", "store_id": "Store", "cm_per_order": "Margin per order (₹)",
          "rfm_segment": "Customer segment", "order_date": "Date", "forecast": "Forecast orders",
          "difference": "Lift (orders per user)", "free_delivery": "Free delivery", "control": "Control",
          "period": "Period", "count": "Customers", "value": "Value", "variable": ""}


def nice(name):
    return LABELS.get(name, str(name).replace("_", " ").capitalize())


def tidy(fig):
    """One layout for every chart: room for all text, legend below, readable names."""
    kinds = {t.type for t in fig.data}
    height = fig.layout.height or 420
    title = fig.layout.title.text
    fig.update_layout(height=max(height, 420), autosize=True, margin=dict(l=90, r=40, t=80 if title else 30, b=90),
                      legend=dict(orientation="h", yanchor="top", y=-0.25, x=0, title_text=""),
                      title=dict(x=0, xref="paper", font=dict(size=15)), uniformtext=dict(minsize=11, mode="hide"))
    for axis in (fig.update_xaxes, fig.update_yaxes):
        axis(automargin=True, title_standoff=14, ticklabeloverflow="allow")
    fig.for_each_xaxis(lambda a: a.update(title_text=nice(a.title.text)) if a.title.text else None)
    fig.for_each_yaxis(lambda a: a.update(title_text=nice(a.title.text)) if a.title.text else None)
    for t in fig.data:
        if t.name in LABELS:
            t.name = LABELS[t.name]
    if kinds == {"heatmap"}:
        fig.update_layout(coloraxis_colorbar=dict(title_text="%", thickness=12))
    return fig


def chart(fig):
    st.plotly_chart(tidy(fig), width="stretch", theme=None)


def economics(d, by):
    """Economics by any grouping. Night store cost is allocated across each store-night's orders."""
    g = d.groupby(by, observed=True).agg(orders=("order_id", "size"), gmv=("gmv", "sum"), discounts=("discount", "sum"),
        net_revenue=("net_revenue", "sum"), rider=("rider_cost", "sum"), packaging=("packaging_cost", "sum"),
        night_store=("night_store_cost", "sum"), margin=("margin", "sum"), refunds=("refund_amount", "sum")).reset_index()
    g["cm_per_order"] = g.margin / g.orders
    return g


def kpis(d):
    night = d[d.is_night & d.since_launch]
    per_customer = night.customer_id.value_counts()
    values = [("Delivered orders", f"{len(d):,}"), ("GMV", f"₹{d.gmv.sum()/1e6:,.2f}M"),
              ("Net GMV", f"₹{(d.gmv.sum()-d.refund_amount.sum())/1e6:,.2f}M"), ("AOV", f"₹{d.gmv.mean():,.0f}"),
              ("Contribution margin", f"₹{d.margin.sum()/1e6:,.2f}M"), ("CM per order", f"₹{d.margin.mean():,.2f}"),
              ("Night share", f"{d.is_night.mean():.1%}"),
              ("Night repeat rate", f"{(per_customer >= 2).mean():.1%}" if len(per_customer) else "–"),
              ("On time", f"{d.on_time.mean():.1%}"), ("Refund rate", f"{d.refund_amount.sum()/d.gmv.sum():.2%}")]
    for row in (values[:5], values[5:]):
        for col, (label, value) in zip(st.columns(5), row):
            col.metric(label, value)


def order_clock(d):
    """Orders by hour of day, with the four night hours lit."""
    h = d.groupby("hour").size().reindex(range(24), fill_value=0)
    fig = go.Figure(go.Bar(x=[f"{i:02d}" for i in h.index], y=h.values,
                           marker_color=["#B08442" if i < 4 else "#CBD5E1" for i in h.index]))
    fig.update_layout(title="Orders by hour (night hours highlighted)")
    fig.update_xaxes(type="category", tickangle=0)
    chart(fig)


def overview(d):
    need(d)
    reco = cached("reco")
    margin = Q.run_sql(6).set_index("period").cm_per_order
    night = "#9E5A5F" if margin["night"] < 0 else "#3F6F6A"
    st.markdown(f"""<div class="hero"><p class="ask">Should Zippto keep delivering after midnight?</p>
<h2>{reco['headline']}</h2>
<div class="vs"><div><b style="color:{night}">₹{margin['night']:,.2f}</b><span>margin per night order</span></div>
<div><b>₹{margin['day']:,.2f}</b><span>margin per day order</span></div></div>
<small>All data since launch. Filters do not change this panel.</small></div>""", unsafe_allow_html=True)
    kpis(d)
    order_clock(d)
    left, right = st.columns(2)
    city = cached("city").assign(per_order=lambda x: x.margin_now / x.orders)
    fig = px.bar(city.sort_values("per_order"), x="per_order", y="city", orientation="h",
                 title="Night margin per order by city (₹)")
    fig.update_traces(marker_color="#9E5A5F")
    with left:
        chart(fig)
    with right:
        chart(px.line(cached("weekly"), x="week", y=["free_delivery", "control"], color_discrete_map=COLORS,
                      markers=True, title="Night orders per user by week"))
    chart(px.bar(economics(d, ["week", "period"]), x="week", y="margin", color="period",
                 color_discrete_map=COLORS, title="Weekly contribution margin (₹)"))


def quality(d):
    st.caption("Describes the full raw file; filters do not apply.")
    show(query("SELECT * FROM audit_log"), "data_quality")


def order_analytics(d):
    need(d)
    chart(px.bar(economics(d, ["hour", "period"]), x="hour", y="orders", color="period", color_discrete_map=COLORS))
    chart(px.line(d.groupby("order_date").size().rename("orders").reset_index(), x="order_date", y="orders"))
    level = st.selectbox("Drill down by", ["city", "store_id", "week", "hour_band", "segment"])
    show(economics(d, level), "drilldown")
    st.download_button("Download filtered orders", d.to_csv(index=False), "orders_filtered.csv", "text/csv")


def night_day(d):
    need(d)
    st.caption("Since launch. Night promise is 15 minutes; day promise is 10.")
    s = d[d.since_launch]
    need(s)
    g = s.groupby("period").agg(orders=("order_id", "size"), aov=("gmv", "mean"), on_time=("on_time", "mean"),
                                revenue=("net_revenue", "mean"), cm=("margin", "mean"),
                                refunds=("refund_amount", "sum"), gmv=("gmv", "sum")).reset_index()
    g["refund_rate_pct"] = 100 * g.refunds / g.gmv
    show(g.drop(columns=["refunds", "gmv"]), "night_vs_day")
    chart(px.bar(g, x="period", y="cm", color="period", color_discrete_map=COLORS, title="Margin per order (₹)"))


def unit_economics(d):
    need(d)
    s = d[d.since_launch]
    need(s)
    st.markdown("**Net revenue** = 22% × (GMV − discount) + delivery fee. **Margin** = net revenue − rider − "
                "packaging − night store cost (₹2,300 per store-night, split over that night's orders). "
                "Refunds are not deducted.")
    night = s[s.is_night]
    if len(night):
        parts = [night.net_revenue.mean(), -night.rider_cost.mean(), -night.packaging_cost.mean(),
                 -night.night_store_cost.mean()]
        chart(go.Figure(go.Waterfall(x=["Net revenue", "Rider", "Packaging", "Night store", "Margin"],
                                     y=parts + [0], measure=["relative"] * 4 + ["total"],
                               increasing_marker_color="#3F6F6A", decreasing_marker_color="#9E5A5F",
                               totals_marker_color="#776E8F"))
              .update_layout(title="Night order economics (₹ per order)"))
    show(economics(s, "period"), "economics_period")
    show(economics(s, ["hour_band", "period"]), "economics_hour_band")
    st.subheader("Break-even and scenarios (all data, 8 weeks)")
    show(cached("city"), "breakeven_by_city")
    show(cached("scen"), "scenarios")
    st.caption("Scenarios use control-group demand when the fee is charged, and assume night store cost "
               "disappears when a city closes and lost night orders do not move to daytime.")


def city_page(d):
    need(d)
    s = d[d.since_launch & d.is_night]
    need(s)
    g = economics(s, "city")
    chart(px.bar(g.sort_values("cm_per_order"), x="city", y="cm_per_order", title="Night margin per order (₹)"))
    show(g, "city_night")
    show(economics(d, ["city", "period"]), "city_all")


def store_page(d):
    need(d)
    s = d[d.since_launch & d.is_night]
    need(s)
    g = economics(s, ["store_id", "city"]).sort_values("margin")
    chart(px.bar(g, x="store_id", y="margin", color="city", title="Night margin by store (₹)", color_discrete_map=COLORS))
    show(g, "store_night")


def customer_page(d):
    need(d)
    st.caption("Segments, RFM and value proxy respect filters. Cohorts and comparisons use all data.")
    r = C.rfm(d).reset_index()
    a, b = st.columns(2)
    a.metric("Average orders per customer", f"{r.frequency.mean():.2f}")
    b.metric("Average value proxy (margin less refunds)", f"₹{r.value_proxy.mean():,.0f}")
    chart(px.histogram(r, x="rfm_segment", color="city", color_discrete_map=COLORS, title="RFM segments"))
    show(r.groupby("rfm_segment")[["recency_days", "frequency", "monetary", "value_proxy"]].mean().reset_index(), "rfm")
    show(cached("segments"), "segments_by_city")
    chart(px.imshow(cached("cohorts"), aspect="auto", title="% of signup cohort ordering each week",
                    color_continuous_scale=["#F1F5F9", "#8FAFAA", "#2F524E"]))
    st.subheader("Do night users order more during the day?")
    show(cached("n2d"), "night_to_day")


def experiment_page(d):
    st.caption("Intention-to-treat on all assigned users; global filters are deliberately not applied.")
    show(cached("balance"), "balance")
    show(cached("effects"), "effects")
    w = cached("weekly")
    chart(px.line(w, x="week", y=["free_delivery", "control"], color_discrete_map=COLORS, markers=True,
                  title="Night orders per assigned user"))
    chart(px.scatter(w, x="week", y="difference", error_y=w.ci_high - w.difference, title="Weekly lift with 95% CI")
          .add_hline(y=0, line_dash="dash"))
    n = cached("novelty")
    st.info(f"Treatment effect trend: {n['slope_difference_per_week']:.4f} night orders per user per week "
            f"(95% CI {n['ci_low']:.4f} to {n['ci_high']:.4f}). This supports a fading effect within the "
            "8 weeks observed; it does not say what happens later.")


def forecast_page(d):
    st.caption("Uses all night orders since launch (8 weeks). The city picker below replaces global filters.")
    city = st.selectbox("Forecast city", ["All cities", "Bengaluru", "Gurugram", "Hyderabad", "Mumbai"])
    acc, back, future, best = cached("forecast", city)
    st.write(f"Model chosen on validation folds: **{best}**")
    show(acc, "forecast_accuracy")
    hist = F.daily_series()[city]
    fig = go.Figure([go.Scatter(x=hist.index, y=hist, name="actual"),
                     go.Scatter(x=back.date, y=back.predicted, name="backtest"),
                     go.Scatter(x=future.date, y=future.high, line_width=0, showlegend=False),
                     go.Scatter(x=future.date, y=future.low, fill="tonexty", line_width=0, name="approx. 80% band"),
                     go.Scatter(x=future.date, y=future.forecast, name="forecast")])
    chart(fig)
    show(future, "forecast_28d")
    h = cached("hourly", city)
    chart(px.bar(h.groupby("hour").forecast.mean().reset_index(), x="hour", y="forecast", title="Average forecast per hour"))
    show(h, "forecast_hourly")
    st.warning("Only 8 weeks of history, part of it with free delivery. Treat weeks 3–4 as indicative.")


SUGGESTIONS = ["Why is night delivery losing money?", "Which city has the worst night margin?",
               "Did free delivery increase night orders?", "AOV in Mumbai at night",
               "Orders by hour in Bengaluru", "What is the break-even for each city?",
               "Forecast night orders for Hyderabad", "What should the CFO do?"]


def render_answer(i, question, r):
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant", avatar="🦉"):
        if not r["ok"]:
            st.warning(r["explanation"])
            return
        st.write(r["explanation"].replace("$", "\\$"))
        data = r["data"]
        nums = [c for c in data.columns[1:] if pd.api.types.is_numeric_dtype(data[c])]
        if 1 < len(data) <= 50 and nums:
            st.plotly_chart(tidy(px.bar(data, x=data.columns[0], y=nums[-1], height=300)), width="stretch", key=f"chart{i}", theme=None)
        with st.expander("Show the data and query behind this answer"):
            st.dataframe(data, width="stretch", hide_index=True)
            st.code(r["sql"], language="sql")
            st.caption(f"Sources: {r['sources']}. Answered by: {r['mode']}.")


def ask_page(d):
    st.caption("Answers come from the analysed database, so sidebar filters do not apply. "
               "Name a city, store, hour or week in your question to narrow it.")
    history = st.session_state.setdefault("chat", [])
    clicked = None
    cols = st.columns(4)
    for i, text in enumerate(SUGGESTIONS):
        if cols[i % 4].button(text, width="stretch", key=f"s{i}"):
            clicked = text
    question = st.chat_input("Ask about orders, margin, cities, hours or the experiment") or clicked
    if question:
        with st.spinner("Checking the data…"):
            history.append((question, ask(question)))
    if not history:
        st.info("Pick a question above or type your own below.")
    for i, (asked, answer) in enumerate(history):
        render_answer(i, asked, answer)
    if history and st.button("Clear conversation"):
        history.clear()
        st.rerun()


def question_chart(i, df):
    if i in (2, 4, 5, 6, 7, 9, 12):
        x = {2: "city", 7: "city", 12: "experiment_group"}.get(i, "period")
        y = {2: "net_gmv", 4: "aov", 5: "on_time_pct", 6: "cm_per_order", 7: "night_cm_per_order",
             9: "refund_rate_pct", 12: "night_orders_per_user"}[i]
        return px.bar(df, x=x, y=y)
    o = orders()
    if i == 1:
        return px.bar(o.groupby("week").size().rename("orders").reset_index(), x="week", y="orders")
    if i == 3:
        return px.pie(o[o.since_launch], names="period", color="period", color_discrete_map=COLORS)
    if i == 8:
        n = o[o.since_launch & o.is_night].customer_id.value_counts()
        return px.bar(x=["1 order", "2+ orders"], y=[(n == 1).sum(), (n >= 2).sum()])
    log = query("SELECT * FROM audit_log")
    pattern = "duplicate" if i == 10 else "IST|UTC"
    return px.bar(log[log.issue.str.contains(pattern, case=False if i == 10 else True)], x="issue", y="rows_affected")


def reports_page(d):
    st.success(cached("reco")["headline"])
    for name in ("cfo_memo.pdf", "analytical_report.pdf"):
        path = ROOT / "reports" / name
        if path.exists():
            st.download_button(f"Download {name}", path.read_bytes(), name, "application/pdf")
        else:
            st.info(f"{name} not generated yet. Run: python -m src.reporting.report")
    table = cached("answers")
    show(table, "answers")
    for row in table.itertuples():
        with st.expander(f"Q{row.no}. {row.question}: {row.answer}"):
            st.write(row.interpretation)
            st.code(row.sql, language="sql")
            chart(question_chart(row.no, Q.run_sql(row.no)))