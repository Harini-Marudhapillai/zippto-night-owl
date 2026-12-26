"""Contribution margin, following cost_sheet.json exactly.

net_revenue     = gross_margin_on_goods * (gmv - discount) + delivery_fee
variable_margin = net_revenue - rider_cost(hour) - packaging
margin          = variable_margin - night store cost (night orders only)

Refunds are NOT deducted in the headline margin: the cost sheet does not define it.
They are reported separately as a sensitivity.
"""
import pandas as pd


def add_order_economics(orders: pd.DataFrame, rider: pd.DataFrame, costs: dict) -> pd.DataFrame:
    """Attach per-order revenue and variable costs."""
    out = orders.copy()
    hourly = dict(zip(rider.hour.astype(int), rider.rider_cost_per_order.astype(float)))
    out["net_revenue"] = costs["gross_margin_on_goods"] * (out.gmv - out.discount) + out.delivery_fee
    out["rider_cost"] = out.hour.map(hourly)
    out["packaging_cost"] = costs["packaging_cost_per_order"]
    out["variable_margin"] = out.net_revenue - out.rider_cost - out.packaging_cost
    return out


def store_nights(orders: pd.DataFrame, stores: pd.DataFrame, launch: pd.Timestamp, cost: float) -> pd.DataFrame:
    """Every night-enabled store x every night since launch, including nights with zero orders."""
    nights = pd.DataFrame({"night_date": pd.date_range(launch.normalize(), orders.created_ist.max().normalize())})
    grid = stores[stores.night_enabled][["store_id", "city"]].merge(nights, how="cross")
    night = orders[orders.is_night & orders.since_launch]
    if stray := set(night.store_id) - set(grid.store_id):
        raise ValueError(f"Night orders at stores that are not night-enabled: {stray}")
    counts = night.groupby(["store_id", night.created_ist.dt.normalize().rename("night_date")]).size()
    grid = grid.join(counts.rename("orders"), on=["store_id", "night_date"]).fillna({"orders": 0})
    grid["night_store_cost"] = cost
    return grid


def allocate_store_cost(orders: pd.DataFrame, nights: pd.DataFrame) -> pd.DataFrame:
    """Spread each store-night's cost over its orders. Zero-order nights stay only in store_nights."""
    out = orders.copy()
    per_order = nights[nights.orders > 0].set_index(["store_id", "night_date"])
    per_order = per_order.night_store_cost / per_order.orders
    keys = pd.MultiIndex.from_arrays([out.store_id, out.created_ist.dt.normalize()])
    out["night_store_cost"] = per_order.reindex(keys).to_numpy()
    out.loc[~(out.is_night & out.since_launch), "night_store_cost"] = 0.0
    out["night_store_cost"] = out.night_store_cost.fillna(0.0)
    out["margin"] = out.variable_margin - out.night_store_cost
    return out
