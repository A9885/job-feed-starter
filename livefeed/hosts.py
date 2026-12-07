"""Hosts an Apply link may point to (exact match, https only). Mirrored in docs/index.html (test keeps them equal).
Derived from hosts seen in real data on 2026-12-08: the three ATS hosts plus employer career sites that the
Greenhouse boards redirect to. Add a host here AND in index.html when a new employer domain shows up."""
TRUSTED_HOSTS = (
    "jobs.lever.co", "boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io",
    "jobs.ashbyhq.com", "www.okta.com", "databricks.com", "jobs.elastic.co", "careers.airbnb.com",
    "www.coinbase.com", "careers.datadoghq.com",
)
