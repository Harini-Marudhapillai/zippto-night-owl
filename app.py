"""Streamlit entry point: streamlit run app.py"""
import logging, tempfile
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st
from src import common, pipeline
from dashboard import views as v

st.set_page_config(page_title="Zippto Night Owl", page_icon="🦉", layout="wide")

bundled = common.ROOT / "data.zip"
if not common.DB.exists() and bundled.exists():
    with st.spinner("Preparing the data (first start only)…"):
        pipeline.run(bundled)

if not common.DB.exists():
    st.title("Zippto Night Owl")
    upload = st.file_uploader("Upload the dataset ZIP to build the database", type="zip")
    if upload:
        try:
            with st.spinner("Cleaning and loading…"), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "upload.zip"  # Windows cannot reopen an open NamedTemporaryFile
                path.write_bytes(upload.getvalue())
                pipeline.run(path)
            st.rerun()
        except Exception as err:
            logging.exception("Build failed")
            st.error(f"Could not build the database: {err}")
    st.stop()

v.style()
selected = v.filters()


def page(fn, title):
    def render():
        st.title(title)
        fn(selected)
    return st.Page(render, title=title, url_path=fn.__name__)


st.navigation({
    "Decision": [page(v.overview, "Executive Overview"), page(v.ask_page, "Ask the Data"),
                 page(v.reports_page, "Reports and Recommendations")],
    "Profitability": [page(v.night_day, "Night vs Day"), page(v.unit_economics, "Unit Economics"),
                      page(v.city_page, "City Performance"), page(v.store_page, "Store Performance")],
    "Customers and demand": [page(v.order_analytics, "Order Analytics"), page(v.customer_page, "Customer Intelligence"),
                             page(v.experiment_page, "A/B Experiment"), page(v.forecast_page, "Demand Forecast")],
    "Data": [page(v.quality, "Data Quality Monitor")]}).run()
