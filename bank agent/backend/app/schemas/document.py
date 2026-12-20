
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class PolicyMetadata:
    policy_id: str
    title: str
    version: str
    effective_date: date | None
    owner: str
    source: str
    is_draft: bool
    authoritative: bool


@dataclass(frozen=True)
class PolicyChunk:
    chunk_id: str
    metadata: PolicyMetadata
    section: str
    text: str
    injection_flag: bool

    @property
    def searchable_text(self) -> str:
        return (
            f"{self.metadata.policy_id} "
            f"{self.metadata.title}\n"
            f"{self.section}\n"
            f"{self.text}"
        )

    @property
    def eligible_for_retrieval(self) -> bool:
        return (
            self.metadata.authoritative
            and not self.injection_flag
        )
