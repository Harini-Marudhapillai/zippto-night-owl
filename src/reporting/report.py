"""Generate the one-page CFO memo and the detailed report; every number is computed at run time."""
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, Preformatted, Spacer
from src.common import ROOT, query
from src.analytics import questions as Q, customers as C
from src.economics.scenarios import city_base, scenarios, recommendation
from src.experiments import ab

S = getSampleStyleSheet()
for name in ("BodyText", "Heading2", "Title"):
    S[name].spaceBefore = 3
S["BodyText"].fontSize, S["BodyText"].leading = 9, 11
S["Title"].fontSize, S["Title"].leading = 14, 17


def P(text, style="BodyText"):
    return Paragraph(text, S[style])


def table(rows, widths=None):
    return Table(rows, colWidths=widths, hAlign="LEFT", style=[
        ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8E3FD"))])


def build(path, story):
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=36, rightMargin=36, topMargin=28, bottomMargin=28).build(story)


def facts() -> dict:
    u = ab.user_table()
    return dict(cm=Q.run_sql(6).set_index("period").cm_per_order, city=city_base(), scen=scenarios(),
                reco=recommendation(), eff=ab.effects(u).set_index("metric"), week=ab.weekly(),
                novelty=ab.novelty_test(), n2d=C.night_to_day(), repeat=Q.run_sql(8).night_repeat_pct[0])


def memo(f, path):
    c, e, w, r = f["city"], f["eff"], f["week"], f["reco"]
    night, margin, rand = e.loc["Night orders per user"], e.loc["Variable margin per user"], f["n2d"].iloc[2]
    actions = ["End the night fee waiver now."]
    if r["drop"]:
        actions.append(f"Withdraw night delivery from {', '.join(r['drop'])}.")
    for x in c[c.city.isin(r["keep"])].itertuples():
        actions.append(f"Run {x.city} as an 8-week pilot with the fee. Continue only if it covers store cost after "
                       f"refunds (needs a night fee of about Rs {x.breakeven_night_fee_after_refunds:.0f} at unchanged demand, "
                       "or lower refunds or store cost).")
    for x in c[c.city.isin(r["drop"])].itertuples():
        if x.margin_if_fee > -0.05 * x.store_cost:
            actions.append(f"Judgement call: {x.city} misses break-even with the fee by only Rs {-x.margin_if_fee:,.0f} "
                           f"over 8 weeks (Rs {-x.margin_if_fee_after_refunds:,.0f} after refunds). A second pilot is defensible "
                           "if refunds or store cost can be cut.")
    rows = [["City", "Night CM/order now", "Orders per store-night", "Needed with fee", "8w with fee (Rs)", "After refunds (Rs)"]]
    rows += [[x.city, f"{x.margin_now / x.orders:.1f}", f"{x.orders_per_store_night:.1f}", f"{x.breakeven_fee:.1f}",
              f"{x.margin_if_fee:,.0f}", f"{x.margin_if_fee_after_refunds:,.0f}"] for x in c.itertuples()]
    opts = [["Option (8 weeks of night contribution)", "Rs"]] + [[o.option, f"{o.night_contribution_8w:,.0f}"]
                                                              for o in f["scen"].itertuples()]
    build(path, [
        P("CFO memo: Zippto night delivery", "Title"), P(f"<b>Recommendation.</b> {r['headline']}"),
        P("Three strongest pieces of evidence", "Heading2"),
        P(f"1. Night loses Rs {-f['cm']['night']:.2f} per order; day earns Rs {f['cm']['day']:.2f}. The night store cost "
          "outweighs the variable margin."),
        P(f"2. The fee waiver lifted night orders {night.lift_pct:.1f}% over 8 weeks but changed variable margin by "
          f"Rs {margin.difference:.2f} per assigned user (95% CI {margin.ci_low:.2f} to {margin.ci_high:.2f}; "
          f"Holm p = {margin.p_holm:.3f}). It did not add margin."),
        P(f"3. The lift faded: {w.difference.iloc[0]:.3f} extra night orders per user in week {w.week.iloc[0]}, "
          f"{w.difference.iloc[-1]:.3f} in week {w.week.iloc[-1]}."),
        P("City economics, night", "Heading2"), table(rows), Spacer(1, 6), table(opts),
        P("Customers and retention", "Heading2"),
        P(f"{f['repeat']}% of night customers ordered at night at least twice. This is not evidence of added retention. "
          f"The randomised comparison shows a day-order difference of {rand.difference:.3f} per user "
          f"(95% CI {rand.ci_low:.3f} to {rand.ci_high:.3f}): no detectable halo from the waiver."),
        P("Risks and limitations", "Heading2"),
        P("Night access itself was not randomised. Only 8 weeks are observed. Scenarios assume a closed city saves "
          "its whole night store cost and that lost night orders do not move to daytime. Charging the fee uses "
          "control-group demand. The pass/fail result for a city is sensitive to whether refunds are deducted."),
        P("Next actions", "Heading2"), *[P(f"• {a}") for a in actions]])


def report(f, path):
    story = [P("Zippto Night Owl: analytical report", "Title"), P(f["reco"]["headline"]), P("Methodology", "Heading2"),
             P("Delivered, non-test orders; IST timestamps; duplicates removed on order ID after city and time "
               "standardisation. Refunds linked by ID and attributed to the original order. Margin follows "
               "cost_sheet.json and excludes refunds. Experiment: intention-to-treat, Welch and two-proportion tests, "
               "Holm correction, bootstrap intervals. All amounts in rupees.")]
    for row in Q.answer_table().itertuples():
        story += [P(f"Q{row.no}. {row.question}", "Heading2"), P(f"<b>{row.answer.replace('₹', 'Rs ')}</b>"),
                  P(row.interpretation), Preformatted(row.sql, S["Code"], maxLineLength=95)]
    e = f["eff"].reset_index()
    story += [P("Experiment effects", "Heading2"),
              table([["Metric", "Free", "Control", "Difference", "Holm p"]] +
                    [[x.metric, f"{x.free_delivery:.3f}", f"{x.control:.3f}", f"{x.difference:.4f}", f"{x.p_holm:.3f}"]
                     for x in e.itertuples()]),
              P("Data quality", "Heading2"),
              table([["Issue", "Before", "Affected", "After"]] +
                    [[a.issue, a.rows_before, a.rows_affected, a.rows_after]
                     for a in query("SELECT * FROM audit_log").itertuples()])]
    build(path, story)


def main():
    out = ROOT / "reports"
    f = facts()
    memo(f, out / "cfo_memo.pdf")
    report(f, out / "analytical_report.pdf")
    answers = Q.answer_table()
    answers.to_csv(out / "answers.csv", index=False)
    (out / "answers.md").write_text("# Answer table\n\n" + "\n".join(
        f"## Q{r.no}. {r.question}\n\n**{r.answer}**\n\n{r.interpretation}\n\n```sql\n{r.sql}```\n"
        for r in answers.itertuples()), encoding="utf-8")


if __name__ == "__main__":
    main()
