# Winning Benchmark KPI dashboard

Run `python3 fetch_kpis.py` to refresh `marketing_kpis.csv` and embed it into
`index.html` (and `dashboard.html` when present). Run
`python3 -m unittest test_fetch_kpis.py` for the Hugging Face regression checks.

Hugging Face download totals use the API's explicitly requested
`downloadsAllTime` field. The default `downloads` field is a rolling 30-day count;
it is kept in the separate `*_downloads_30d` CSV columns and may decrease.
Missing all-time values stop the fetch instead of replacing totals with rolling
counts. Historical values before November 24, 2026 remain lower bounds, as noted
on the dashboard. PyPI Stats usually publishes with a one-day delay.

If the existing `generate_dashboard.py` Excel generator is present beside the
collector, it is also run. Publish the refreshed CSV and `index.html` together.
