"""Four-week night demand forecast. Model chosen on earlier rolling folds, then scored on an untouched test set."""
import numpy as np, pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from sklearn.linear_model import Ridge
from src.common import CFG, query


def daily_series() -> pd.DataFrame:
    d = query("""SELECT order_date, city, COUNT(*) n FROM orders WHERE is_night AND since_launch GROUP BY ALL""")
    wide = d.pivot(index="order_date", columns="city", values="n").asfreq("D").fillna(0)
    wide["All cities"] = wide.sum(axis=1)
    return wide


def seasonal_naive(train, h):
    return np.resize(train.to_numpy()[-7:], h).astype(float)


def moving_average(train, h):
    return np.repeat(train.iloc[-7:].mean(), h)


def holt_winters(train, h):
    fit = ExponentialSmoothing(train.astype(float), trend="add", damped_trend=True, seasonal="add",
                               seasonal_periods=7, initialization_method="estimated").fit()
    return fit.forecast(h).to_numpy()


def ridge(train, h):
    """Regression on a linear trend and day of week."""
    def features(idx, offset):
        t = np.arange(offset, offset + len(idx))
        return np.column_stack([t, np.eye(7)[idx.dayofweek]])
    future = pd.date_range(train.index[-1] + pd.Timedelta(days=1), periods=h)
    model = Ridge(alpha=1.0).fit(features(train.index, 0), train)
    return model.predict(features(future, len(train)))


MODELS = {"Seasonal naive": seasonal_naive, "Moving average (7d)": moving_average,
          "Holt-Winters": holt_winters, "Ridge (trend + weekday)": ridge}


def score(actual, pred) -> dict:
    actual, pred = np.asarray(actual, float), np.asarray(pred, float)
    err, nz = actual - pred, actual != 0
    return dict(MAE=np.abs(err).mean(), RMSE=np.sqrt((err ** 2).mean()),
                MAPE=100 * np.abs(err[nz] / actual[nz]).mean() if nz.any() else np.nan)


def run(city="All cities"):
    """Return (accuracy table, test predictions, 28-day forecast, chosen model name)."""
    y = daily_series()[city]
    h, test_n = CFG["forecast_horizon_days"], CFG["test_days"]
    train, test = y.iloc[:-test_n], y.iloc[-test_n:]
    folds = [(train.iloc[:-k], train.iloc[-k:].iloc[:7]) for k in (14, 7)]
    rows, residuals = [], {}
    for name, fn in MODELS.items():
        res = np.concatenate([v.to_numpy() - fn(tr, len(v)) for tr, v in folds])
        residuals[name] = res
        rows.append(dict(model=name, validation_MAE=np.abs(res).mean(), **score(test, fn(train, test_n))))
    acc = pd.DataFrame(rows)
    best = acc.loc[acc.validation_MAE.idxmin(), "model"]
    band = np.quantile(np.abs(residuals[best]), 0.8)
    pred = MODELS[best](train, test_n)
    backtest = pd.DataFrame({"date": test.index, "actual": test.to_numpy(), "predicted": pred,
                             "low": np.maximum(pred - band, 0), "high": pred + band})
    fc = MODELS[best](y, h)
    widen = band * np.sqrt(1 + np.arange(h) / 7)  # wider further out
    future = pd.DataFrame({"date": pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=h),
                           "forecast": np.maximum(fc, 0), "low": np.maximum(fc - widen, 0), "high": fc + widen})
    return acc, backtest, future, best


def hourly(city="All cities") -> pd.DataFrame:
    """Split the daily forecast by each hour's historical share."""
    where = "" if city == "All cities" else "AND city = ?"
    share = query(f"SELECT hour, COUNT(*) n FROM orders WHERE is_night AND since_launch {where} GROUP BY 1 ORDER BY 1",
                  [city] if where else None)
    future = run(city)[2]
    out = future[["date"]].merge(share[["hour"]], how="cross")
    weights = dict(zip(share.hour, share.n / share.n.sum()))
    total = dict(zip(future.date, future.forecast))
    out["forecast"] = [total[d] * weights[h] for d, h in zip(out.date, out.hour)]
    return out
