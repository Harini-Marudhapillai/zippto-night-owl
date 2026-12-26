"""Unit tests on small fixtures, plus reconciliation tests on the built database (skipped without data)."""
import numpy as np, pandas as pd, pytest
from pandas.testing import assert_frame_equal
from src import common
from src.cleaning.clean import clean_orders, to_ist, is_night, normalise_city
from src.economics.margin import add_order_economics, store_nights, allocate_store_cost
from src.forecasting.forecast import score, seasonal_naive

needs_db = pytest.mark.skipif(not common.DB.exists(), reason="database not built")


def row(oid, ts, status="DELIVERED", gmv="100", city="Mumbai", cust="C1", test="False", src="app"):
    return dict(order_id=oid, customer_id=cust, store_id="S1", rider_id="R1", city=city, created_at=ts,
                source_system=src, status=status, gmv=gmv, discount="0", delivery_fee="0", promo_code="",
                promised_minutes="15", delivered_minutes="12", is_test=test)


def run_clean(rows):
    return clean_orders(pd.DataFrame(rows), pd.DataFrame({"customer_id": ["C1"]}),
                        pd.DataFrame({"store_id": ["S1"], "city": ["Mumbai"]}), pd.DataFrame({"rider_id": ["R1"]}))


def test_timezone_and_night_boundaries():
    ts = to_ist(pd.Series(["2026-09-27T18:30:00Z", "2026-09-28 03:59:59", "2026-09-28 04:00:00", "bad"]))
    assert ts[0] == pd.Timestamp("2026-09-28 00:00:00")
    assert list(is_night(ts[:3])) == [True, True, False]
    assert pd.isna(ts[3])


def test_city_aliases():
    assert list(normalise_city(pd.Series(["BLR", " bombay ", "Gurgaon", "Hyd"]))) == \
        ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]


def test_duplicates_refunds_and_exclusions():
    base = row("O1", "2026-10-01 23:00:00")
    orders, audit, _ = run_clean([
        base, dict(base), row("O1", "2026-10-01T17:30:00Z", city="bombay", src="legacy_pos"),
        row("O1-R", "2026-10-02 05:00:00", "REFUNDED", "-40"), row("O2", "2026-10-01 10:00:00", "CANCELLED"),
        row("T1", "2026-10-01 10:00:00", test="True")])
    assert list(orders.order_id) == ["O1"]
    assert orders.gmv.sum() == 100 and orders.refund_amount.sum() == 40
    assert audit.set_index("issue").rows_affected["Cross-system duplicate order IDs"] == 1


def test_conflicting_duplicate_is_not_silently_dropped():
    with pytest.raises(ValueError):
        run_clean([row("O1", "2026-10-01 10:00:00"), row("O1", "2026-10-01 10:00:00", gmv="999")])


def test_margin_and_zero_order_store_nights():
    o = pd.DataFrame({"gmv": [500.0, 300.0], "discount": [100.0, 0.0], "delivery_fee": [25.0, 0.0], "hour": [1, 2],
                      "store_id": ["S1", "S1"], "created_ist": pd.to_datetime(["2026-09-28 01:00", "2026-09-28 02:00"]),
                      "is_night": [True, True], "since_launch": [True, True]})
    o = pd.concat([o, o.tail(1).assign(created_ist=pd.Timestamp("2026-09-30 12:00"), is_night=False, hour=12)])
    rider = pd.DataFrame({"hour": [1, 2, 12], "rider_cost_per_order": [58, 58, 34]})
    o = add_order_economics(o, rider, {"gross_margin_on_goods": 0.22, "packaging_cost_per_order": 7})
    assert o.variable_margin.iloc[0] == pytest.approx(0.22 * 400 + 25 - 58 - 7)
    stores = pd.DataFrame({"store_id": ["S1"], "city": ["Mumbai"], "night_enabled": [True]})
    nights = store_nights(o, stores, pd.Timestamp("2026-09-28"), 2300)
    assert len(nights) == 3 and nights.night_store_cost.sum() == 6900 and (nights.orders == 0).sum() == 2
    assert list(allocate_store_cost(o, nights).night_store_cost) == [1150, 1150, 0]


def test_forecast_scoring_and_baseline():
    s = score([10, 0, 20], [8, 1, 20])
    assert s["MAE"] == pytest.approx(1) and s["MAPE"] == pytest.approx(10)
    assert list(seasonal_naive(pd.Series(range(14)), 9)) == [7, 8, 9, 10, 11, 12, 13, 7, 8]


@needs_db
@pytest.mark.parametrize("sql", ["DELETE FROM orders", "DROP TABLE orders", "SELECT 1; DROP TABLE orders",
    "UPDATE orders SET gmv=0", "INSERT INTO orders VALUES (1)", "SELECT * FROM raw_orders",
    "SELECT * FROM read_csv('/etc/passwd')", "SELECT * FROM '/etc/passwd'", "COPY orders TO 'x.csv'",
    "SELECT nonexistent FROM orders", "ATTACH 'x.db'", "SELECT * FROM information_schema.tables"])
def test_sql_guard_blocks(sql):
    from src.ai_assistant.guard import validate, UnsafeSQL
    with pytest.raises(UnsafeSQL):
        validate(sql)


@needs_db
@pytest.mark.parametrize("n", range(1, 13))
def test_sql_matches_pandas(n):
    from src.analytics.questions import run_sql, run_python
    assert_frame_equal(run_sql(n), run_python(n), check_dtype=False, atol=0.011, rtol=1e-6)


@needs_db
def test_repeat_and_experiment_denominators():
    from src.analytics.questions import run_sql
    r = run_sql(8).iloc[0]
    assert 0 < r.repeaters <= r.night_customers
    assert run_sql(12).assigned.sum() == common.query("SELECT COUNT(*) n FROM customers").n[0]


@needs_db
def test_allocated_margin_reconciles_with_store_nights():
    a = common.query("SELECT SUM(night_store_cost) x FROM orders").x[0]
    b = common.query("SELECT SUM(night_store_cost) x FROM store_nights").x[0]
    assert a == pytest.approx(b)


@needs_db
def test_assistant_and_llm_guardrails():
    from src.ai_assistant.assistant import ask
    for q in ["Why did night delivery lose money?", "Which city has the worst night margin?",
              "Did free delivery increase night orders?", "Which hour has the highest order volume?",
              "Are night customers ordering during the day?", "What should the CFO do?"]:
        assert ask(q, llm=None)["ok"], q
    assert not ask("What is our marketing spend?", llm=None)["ok"]
    assert not ask("delete everything", llm=lambda s, u: "DELETE FROM orders")["ok"]
    fake = lambda s, u: "SELECT COUNT(*) AS n FROM stores" if "DuckDB" in s else "There are 999999 stores."
    assert "discarded" in ask("How many outlets?", llm=fake)["explanation"]


@needs_db
def test_dashboard_pages_render():
    from streamlit.testing.v1 import AppTest
    script = """
from dashboard import views as v
d = v.orders()
for f in (v.overview, v.quality, v.order_analytics, v.night_day, v.unit_economics, v.city_page, v.store_page,
          v.customer_page, v.experiment_page, v.forecast_page, v.ask_page, v.reports_page):
    v.st.header(f.__name__)
    import streamlit as st
    with st.container():
        f(d)
"""
    at = AppTest.from_string(script, default_timeout=240).run()
    assert not at.exception, at.exception
    overview = AppTest.from_file(str(common.ROOT / "app.py"), default_timeout=240).run()
    assert not overview.exception
    assert overview.metric[0].value == f"{common.query('SELECT COUNT(*) n FROM orders').n[0]:,}"


@needs_db
def test_router_applies_filters():
    from src.ai_assistant.assistant import ask
    r = ask("How many night orders in Bangalore?", llm=None)
    want = common.query("SELECT COUNT(*) n FROM orders WHERE since_launch AND is_night AND city='Bengaluru'").n[0]
    assert r["data"].orders[0] == want
    assert not ask("orders in Chennai", llm=None)["ok"]
    assert "promo" in ask("orders with promo", llm=None)["explanation"]


@needs_db
@pytest.mark.parametrize("question,expected", [
    ("How many night orders were placed in Bengaluru?", "Bengaluru"), ("AOV in Mumbai at night", "Mumbai"),
    ("refund rate night vs day", "night"), ("which store has the worst night margin", "lowest"),
    ("orders by hour in Gurgaon", "Gurugram"), ("on time percentage by city", "Hyderabad"),
    ("GMV by week", "week 16"), ("night repeat rate in Hyderabad", "Hyderabad"), ("why is Hyderabad losing money", "Hyderabad"),
    ("is night delivery profitable", "No"), ("how many duplicate rows were removed", "uplicate"),
    ("forecast night orders for Mumbai", "Mumbai"), ("what is a night order", "00:00"),
    ("what is the break even for each city", "needs"), ("how many customers ordered at night", "Customers"),
    ("delivered orders across all 16 weeks", "316,981")])
def test_natural_questions(question, expected):
    from src.ai_assistant.assistant import ask
    r = ask(question, llm=None)
    assert r["ok"] and expected in r["explanation"], r["explanation"]


@needs_db
@pytest.mark.parametrize("question", ["orders in Chennai", "GMV last month", "what is the CEO's name"])
def test_unanswerable_questions_are_refused(question):
    from src.ai_assistant.assistant import ask
    assert not ask(question, llm=None)["ok"]


@needs_db
def test_chat_page_answers_a_clicked_question():
    from streamlit.testing.v1 import AppTest
    script = "from dashboard import views as v\nv.style()\nv.ask_page(None)"
    at = AppTest.from_string(script, default_timeout=120).run()
    at.button(key="s0").click().run()
    assert not at.exception and len(at.chat_message) == 2


@needs_db
def test_official_questions_verbatim():
    import re
    from src.ai_assistant.assistant import ask
    from src.analytics.questions import run_sql
    text = (common.RAW / "questions.md").read_text(encoding="utf-8")
    questions = re.findall(r"^\d+\. (.+)$", text, re.M)
    assert len(questions) == 12
    for number, question in enumerate(questions, 1):
        assert_frame_equal(ask(question, llm=None)["data"], run_sql(number))
