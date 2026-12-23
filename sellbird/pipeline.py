"""The prospecting pipeline: DISCOVER → PROFILE → (people, verification).

Each stage is independently runnable and independently re-runnable. That is
the point of the design, not an accident of it: profiling can re-run without
re-buying discovery, and discovery can widen without re-profiling everyone.

What chains them is a *query*, not a hand-off. PROFILE asks the database
"which companies have I not looked at, or not looked at lately?" rather than
being handed a list by DISCOVER. So a profile run started for any reason
picks up whatever discovery left behind, a crashed run resumes by itself, and
re-observing on a schedule turns the same signal into a time series.

Segment before you enrich: enrichment cost scales with list size and
conversion does not, so profile the businesses you would actually contact,
not every row you hold.
"""

import asyncio
import logging
from dataclasses import dataclass, field

logger = logging.getLogger("sellbird.pipeline")

# How long a profile observation stays fresh. Re-reading a site every quarter
# is what makes "they dropped their agency" a visible event.
PROFILE_STALE_DAYS = 90
PEOPLE_SITE_LIMIT = 24
PEOPLE_PER_SITE = 10


@dataclass
class PipelineReport:
    """What a full pass did, stage by stage."""

    discover: dict | None = None
    profiled_companies: int = 0
    profile_observations: int = 0
    profile_run_id: str = ""
    skipped: str = ""
    errors: list[str] = field(default_factory=list)
    people: dict | None = None

    def as_dict(self) -> dict:
        return {
            "discover": self.discover,
            "profiled_companies": self.profiled_companies,
            "profile_observations": self.profile_observations,
            "profile_run_id": self.profile_run_id,
            "skipped": self.skipped,
            "errors": self.errors,
        }

    def summary_line(self) -> str:
        parts = []
        if self.discover:
            parts.append(f"{self.discover.get('new_companies', 0)} new companies")
        if self.profiled_companies:
            parts.append(f"{self.profiled_companies} profiled "
                         f"({self.profile_observations} observations)")
        return ", ".join(parts) or "nothing to do"


async def run_profile_stage(
    state,
    limit: int = 100,
    stale_days: int = PROFILE_STALE_DAYS,
    config=None,
) -> tuple[int, int, str]:
    """Profile whatever currently needs it.

    Returns (companies, observations, run_id). Free — three HTTP requests per
    business, no browser, no model call — so it is safe to run on every
    heartbeat without touching the Claude budget. ``config`` says which open
    roles count as hiring intent (``icp.hiring_signals``, else ``icp.titles``).
    """
    from sellbird.collectors.profile import profile_companies

    pending = await state.companies_needing_profile(limit=limit,
                                                    stale_days=stale_days)
    if not pending:
        return 0, 0, ""

    logger.info("profile: %d companies need a look", len(pending))
    observations, run_id = await profile_companies(state, pending, config=config)
    return len(pending), observations, run_id


async def run_prospecting(
    state,
    config,
    provider: str | None = None,
    queries=None,
    max_spend: float = 1.0,
    profile: bool = True,
    profile_limit: int = 200,
    dry_run: bool = False,
    *,
    contact_titles: list[str] | None = None,
) -> PipelineReport:
    """Discover businesses, then read what their websites say about them.

    The two stages are deliberately not coupled through a list: profiling
    queries the database for what needs attention, so it also sweeps up
    anything an earlier run left unfinished.

    With contact titles, return an unsaved preview from the businesses
    returned in this search instead of sweeping the profiling backlog.
    """
    from sellbird.collectors.discover import DEFAULT_PROVIDER, run_discovery

    report = PipelineReport()

    discovery = await run_discovery(
        state, config, provider or DEFAULT_PROVIDER, queries,
        max_spend=max_spend, dry_run=dry_run,
    )
    report.discover = discovery.as_dict()
    report.errors.extend(discovery.errors)

    if dry_run:
        report.skipped = "dry run"
        return report
    if contact_titles:
        report.people = await find_target_people(
            state, discovery.company_ids, contact_titles,
        )
        return report
    if not profile:
        report.skipped = "profiling skipped"
        return report

    # Profile runs even when discovery found nothing new: a previous run may
    # have been interrupted, and observations go stale on a schedule.
    try:
        companies, observations, run_id = await run_profile_stage(
            state, limit=profile_limit, config=config)
        report.profiled_companies = companies
        report.profile_observations = observations
        report.profile_run_id = run_id
    except Exception as e:
        logger.exception("profile stage failed")
        report.errors.append(f"profile: {e}")

    return report


async def find_target_people(state, company_ids: list[str], titles: list[str]) -> dict:
    from sellbird.collectors.people import title_matches
    from sellbird.collectors.profile import ProfileCollector

    companies = []
    domains = set()
    for company_id in dict.fromkeys(company_ids):
        company = await state.get_company(company_id)
        if company and company.domain:
            host = company.domain.removeprefix("www.")
            if host not in domains:
                companies.append(company)
                domains.add(host)

    candidates = []
    preview = {"titles": titles, "sites_available": len(companies),
               "sites_attempted": 0, "sites_read": 0, "limited_sites": 0,
               "candidates": candidates}
    if not companies:
        return preview

    async with ProfileCollector(state) as collector:
        batch_size = 4
        for offset in range(0, min(len(companies), PEOPLE_SITE_LIMIT), batch_size):
            if await state.get_setting("discovery_paused"):
                break
            batch = companies[offset:min(offset + batch_size, PEOPLE_SITE_LIMIT)]
            pages = await asyncio.gather(
                *(asyncio.wait_for(collector.public_people(company.domain), timeout=30)
                  for company in batch),
                return_exceptions=True,
            )
            preview["sites_attempted"] += len(batch)
            for company, result in zip(batch, pages):
                if isinstance(result, Exception):
                    logger.debug("Reading public people from %s failed: %s", company.domain, result)
                    continue
                readable, people = result
                preview["sites_read"] += int(readable)
                matches = [person for person in people
                           if title_matches(person["title"], titles)]
                preview["limited_sites"] += int(len(matches) > PEOPLE_PER_SITE)
                for person in matches[:PEOPLE_PER_SITE]:
                    candidates.append({
                        "first_name": person["first_name"], "last_name": person["last_name"],
                        "title": person["title"], "source_url": person["evidence_url"],
                        "company_id": company.id, "company": company.name,
                        "location": company.location, "industry": company.industry,
                    })
    return preview
