"""Hosts an Apply link may point to (exact match, https only). Mirrored in docs/index.html (test keeps them equal).
Derived from hosts seen in real data on 2026-12-08: the three ATS hosts plus employer career sites that the
Greenhouse boards redirect to. Add a host here AND in index.html when a new employer domain shows up."""
TRUSTED_HOSTS = (
    "jobs.lever.co", "boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io",
    "jobs.ashbyhq.com", "jobs.smartrecruiters.com", "www.okta.com", "databricks.com", "jobs.elastic.co", "careers.airbnb.com",
    "www.coinbase.com", "careers.datadoghq.com",
)

# ATS-hosted apply pages (any board on that ATS; the PATH must still name the board and requisition: provenance.py).
ATS_HOSTS = {"lever": ("jobs.lever.co",), "ashby": ("jobs.ashbyhq.com",), "smartrecruiters": ("jobs.smartrecruiters.com",),
             "greenhouse": ("boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io")}
# Employer-hosted career sites, bound to ONE Greenhouse board each: another company's career site is never accepted for
# this board even when the gh_jid requisition parameter matches. Mirrored in docs/index.html (tests keep them equal).
EMPLOYER_HOSTS = {
    "databricks": ("databricks.com",), "okta": ("www.okta.com",), "elastic": ("jobs.elastic.co",),
    "airbnb": ("careers.airbnb.com",), "coinbase": ("www.coinbase.com",), "datadog": ("careers.datadoghq.com",),
}
