"""Question -> SQL (predefined intent or LLM) -> validation -> DuckDB -> explanation grounded in the rows."""
import re
from src.ai_assistant import guard, official
from src.ai_assistant.providers import get_llm
from src.ai_assistant.router import route

def grounded(text: str, data) -> bool:
    """Reject LLM prose containing a number that is not in the result rows."""
    have = [float(v) for v in data.select_dtypes("number").to_numpy().ravel()]
    for n in re.findall(r"\d[\d,]*\.?\d*", text):
        x = float(n.replace(",", "").rstrip("."))
        if not any(abs(x - v) <= max(0.5, abs(v) * 0.005) or abs(x - abs(v)) <= 0.5 for v in have):
            return False
    return True


def ask(question: str, llm="env") -> dict:
    """Answer a question. Returns ok, sql, data, explanation and sources."""
    q = question.lower().strip()
    fail = lambda why, sql=None: dict(ok=False, sql=sql, data=None, explanation=why, sources=None)
    answer = official.answer(q) or route(q)
    if answer:
        return answer
    llm = get_llm() if llm == "env" else llm
    if llm is None:
        return fail("I could not match this to the analysed data. Name a measure (orders, GMV, margin, AOV, refunds, "
                    "on time, repeat rate) or a topic (free delivery, forecast, break-even, recommendation, data quality).")
    system = (f"Write one DuckDB SELECT. Tables and columns: {guard.schema()}. Night = is_night; launch = since_launch. "
              "orders holds cleaned delivered orders. Store cost totals come from store_nights. "
              "Reply with SQL only, or CANNOT_ANSWER if the data cannot answer.")
    sql = None
    try:
        sql = re.sub(r"```(sql)?", "", llm(system, question)).strip().rstrip(";")
        if "CANNOT_ANSWER" in sql:
            return fail("The model judged that the dataset cannot answer this.")
        data = guard.execute(sql)
        if data.empty:
            return fail("The query ran but returned no rows.", sql)
        text = llm("Explain these results in two sentences. Use only numbers present in them.",
                   f"{question}\n{data.head(30).to_csv(index=False)}")
        if not grounded(text, data):
            text = "The model's explanation contained unverified numbers and was discarded. See the table."
        return dict(ok=True, sql=sql, data=data, explanation=text, sources="tables named in the SQL", mode="LLM")
    except Exception as err:  # network, parsing, safety and execution errors are all shown to the user
        return fail(f"Could not answer safely: {err}", sql)
