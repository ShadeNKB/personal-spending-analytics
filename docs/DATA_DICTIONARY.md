# Data dictionary

```mermaid
erDiagram
  dim_date ||--o{ fact_entries : day
  dim_category ||--o{ fact_entries : category
  fact_entries {
    text id PK
    date day FK
    text category FK
    text flow "spend, saving, refund, income"
    real amount
    text display_label "generic, never the item text"
    text log_timing "same day, next day, later, batch"
    text ticket_band
    int spend_decile "1 = biggest tenth of purchases"
  }
  dim_date {
    date day PK
    text month
    text dow_name
    int full_month "complete and inside the window"
    text logging_period "patchy or same-day logging"
  }
  dim_category {
    text category PK
    real budget_in_force "on 31 Oct 2026"
    int in_budget_total
  }
```

## Tables

- `fact_entries`: one row per entry: `day` (calendar day in Singapore time), `kind`, `flow`, `category`, `item` (free text, local only), `display_label` (the generic label the pages show), `amount`, `has_note`, logging-timing and size-band columns, plus `is_ride_hailing` and `is_fast_food`, computed locally so the report never filters on item text.
- `flow` = `spend` (consumption), `saving` (the Investment category: money put away, never counted as spending), `refund`, `income`.
- `dim_date`: every day in range with month, short month label (`month_short`, "Sep ’25", sorted by `month`), week start, weekday, weekend flag, `month_complete` (the data covers the whole month), `in_window` (the month is in the evidence window) and `full_month` (both).
- `dim_category`: category, `monthly_budget` (the app's current budget), `budget_in_force` (the budget in force on 31 Oct 2026, which every month is judged against), `in_budget_total` and `budget_updated_on`.
- The database also keeps a `meta` table (backup name and hash, export time, last full day, window) for the scripts; the model does not load it.
- `v_spend`: consumption with refunds netted (there are none so far). `v_full` (sql/00): the 14 full months, Sep 2025 to Oct 2026.

## Terms

- **Ride-hailing:** Transportation entries for Grab, Gojek and TADA, in every spelling. Grab food delivery is Food, not a ride.
- **Fast food:** Food & Dining entries for McDonald's and other burger and fried-chicken chains, from one brand list.
- **Big buy:** S$45 or more. **Discretionary:** Shopping, Gaming, Entertainment and Subscriptions.
- **Budget totals** leave out Investment (saving), Bills & Utilities and Education (no spending) and Entertainment (none since May 2026).
- **Investing** is shown as a share of money logged, never in S$.

## Questions the SQL answers

1. Typical month: spend and money invested. 2. Category mix vs budget. 3. Month over month with a 3-month rolling average.
4. Day of week. 5. Habits vs one-offs (5b: top habits). 6. Budget hit rate. 7. Concentration (deciles). 8. Mix shift before and after May 2026.
9. How much of the rise is more days logged, as a range.
