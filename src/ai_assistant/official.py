"""The 12 official questions answer from their own SQL files (sql/qNN.sql), never from the generic router."""
import re
from src.analytics import questions as Q

PATTERNS = {
    1: r"delivered orders.*(after cleaning|16 weeks)",
    2: r"net gmv.*(cit(y|ies))",
    3: r"(share|percentage|%).*night orders|night (order )?share",
    4: r"(average order value|\baov\b).*(night.*day|day.*night)",
    5: r"on.?time.*(night.*day|day.*night)",
    6: r"(contribution margin|\bcm\b).*(night.*day|day.*night)",
    7: r"which city.*(most negative|worst|lowest).*(contribution|margin)",
    8: r"night repeat rate|customers with at least one night order",
    9: r"refund rate.*(night.*day|day.*night)",
    10: r"duplicate.*remov|remov.*duplicate",
    11: r"\butc\b.*(rows|timestamp)|(rows|timestamp).*\butc\b",
    12: r"night orders per (assigned )?user|free.?delivery.*control.*lift",
}
# An extra filter makes it a different question, so leave it to the router.
EXTRA = (r"bengaluru|bangalore|\bblr\b|mumbai|bombay|gurugram|gurgaon|hyderabad|\bhyd\b|chennai|delhi|pune|"
         r"\bweek \d|\bhour \d|\bstore \w*\d|before (the )?launch|last (week|month)|today|yesterday")


def match(question: str):
    """Return the official question number, or None."""
    q = re.sub(r"[*`]", "", question.lower())
    if re.search(EXTRA, q):
        return None
    return next((n for n, pattern in PATTERNS.items() if re.search(pattern, q)), None)


def answer(question: str):
    number = match(question)
    if not number:
        return None
    data = Q.run_sql(number)
    text = f"Q{number}. {Q.QUESTIONS[number - 1]}: {Q.answer_text(number, data)}. {Q.MEANING[number - 1]}"
    return dict(ok=True, data=data, explanation=text, sql=Q.sql_text(number),
                sources=f"sql/q{number:02d}.sql", mode="official question")
