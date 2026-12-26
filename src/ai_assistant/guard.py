"""SQL safety: one read-only SELECT over approved tables and columns."""
import duckdb, sqlglot
from sqlglot import exp
from src import common

APPROVED_TABLES = ("orders", "customers", "stores", "store_nights", "experiment")


class UnsafeSQL(ValueError):
    pass


def schema() -> dict:
    d = common.query("SELECT table_name, column_name FROM information_schema.columns")
    return {t: sorted(d[d.table_name == t].column_name) for t in APPROVED_TABLES}


def validate(sql: str) -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.SqlglotError as err:
        raise UnsafeSQL(f"Could not parse SQL: {err}") from err
    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
        raise UnsafeSQL("Only a single SELECT statement is allowed.")
    tree = statements[0]
    banned = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command, exp.Into)
    if any(tree.find_all(*banned)):
        raise UnsafeSQL("Data-changing statements are blocked.")
    cols = schema()
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier) or t.db or t.name.lower() not in {*APPROVED_TABLES, *ctes}:
            raise UnsafeSQL(f"Table not approved: {t.sql()}")
    for f in tree.find_all(exp.Anonymous):
        if f.name.lower().startswith(("read_", "glob", "getenv", "parquet_", "duckdb_", "pragma_", "sniff_", "query")):
            raise UnsafeSQL(f"Function not allowed: {f.name}")
    if any(tree.find_all(exp.ReadCSV)) or any(tree.find_all(exp.ReadParquet)):
        raise UnsafeSQL("File access is not allowed.")
    known = {c.lower() for v in cols.values() for c in v}
    known |= {a.alias.lower() for a in tree.find_all(exp.Alias)}
    for c in tree.find_all(exp.Column):
        if not isinstance(c.this, exp.Star) and c.name.lower() not in known:
            raise UnsafeSQL(f"Unknown or unapproved column: {c.name}")
    return tree.sql(dialect="duckdb")


def execute(sql: str, limit: int = 500):
    safe = validate(sql)
    with duckdb.connect(str(common.DB), read_only=True, config={"enable_external_access": "false"}) as con:
        return con.execute(f"SELECT * FROM ({safe}) AS q LIMIT {int(limit)}").df()
