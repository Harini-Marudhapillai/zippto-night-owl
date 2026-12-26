# AI judgment log

## Where AI helped
An AI assistant (Claude) profiled the data and wrote the pipeline, the SQL in `sql/`, the statistics,
the dashboard, the reports and these documents.

## How outputs were verified
- Each of the 12 SQL answers is recomputed independently in pandas and compared in `tests/test_all.py`.
  Both versions were written by the same AI, so this catches coding errors, not a shared wrong definition.
- Small hand-checkable fixtures cover timezones, duplicates, refunds, margin and empty store-nights.
- Store cost allocated to orders is reconciled with the store-night table.

## Real mistakes observed during development
1. **Refund linking.** A first join matched refunds to orders on `order_id` and matched 0 of 10,086 rows.
   Refund IDs end in `-R`. Detected from the join indicator; fixed by stripping the suffix.
2. **City mapping.** A first mapping omitted `Hyd`, which showed 9,029 orders whose city differed from
   their store's city. Adding the alias brought the mismatch to 0.
3. **Wrong primary test.** Mann-Whitney U was first used for orders per user. It compares ranks, and its
   adjusted p-value disagreed with the confidence interval for the mean difference, which is what the
   economics depend on. Welch's t-test is now primary; Mann-Whitney is still reported beside it.
   This changed which results are significant, so judges should see both.

## Judgement calls that a person on the team should review and own
- Duplicates are defined by order ID; the app row (native IST) is kept.
- Headline margin excludes refunds (the cost sheet does not define them). Including them changes
  whether Bengaluru passes break-even.
- Night and day are judged on different delivery promises (15 and 10 minutes), as the data records them.
- Scenarios assume closing a city's night service saves the full store cost.
- How to treat Mumbai, which is close to break-even, and whether to pilot Bengaluru at all.
