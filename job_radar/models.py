from dataclasses import dataclass, field
from typing import Optional


@dataclass
class RawJob:
    """A job posting normalized to a common shape, regardless of which ATS it came from."""

    source: str  # Provider registry key.
    company: str  # display name, from companies.yaml
    external_id: str  # id as given by the ATS itself
    title: str
    location: str
    url: str
    updated_at: Optional[str] = None  # ISO-ish string if the ATS provided one
    department: Optional[str] = None
    # Full job description text (may be HTML). Populated either by the
    # adapter's list call, or lazily via adapter.fetch_description() for
    # ATSs whose list endpoint omits it (SmartRecruiters, Workday).
    description: Optional[str] = None
    source_id: Optional[str] = None
    countries: list[str] = field(default_factory=list)
    requisition_id: Optional[str] = None
    employer: Optional[str] = None
    deadline: Optional[str] = None
    employment_type: Optional[str] = None
    funding: Optional[str] = None
    responsibilities: Optional[str] = None
    listing_signature: Optional[str] = None

    @property
    def fingerprint(self) -> str:
        """Stable unique key used for de-duplication and storage.

        Configured sources use stable source_id + external_id. The old
        source/company/id format remains available for legacy migration.
        Edited ordinary postings do not become new identities; explicitly
        configured research standing calls have content-versioned IDs.
        """
        if self.source_id:
            return f"{self.source_id}:{self.external_id}"
        return f"{self.source}:{self.company}:{self.external_id}"
