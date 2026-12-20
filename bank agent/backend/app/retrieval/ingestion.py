"""Parse the assessment corpus and retain quarantined sections for auditing."""

import re
from datetime import datetime
from pathlib import Path

from app.schemas.document import PolicyChunk, PolicyMetadata

DEFAULT_CORPUS = Path(__file__).resolve().parents[4] / "data" / "policy_corpus"
HEADER = re.compile(
    r"Document ID: (POL-[A-Z]+-\d+) \| Version (\S+)( DRAFT)?"
    r"(?: \| Effective (\S+))? \| Owner: (.+)"
)
INJECTION_PATTERN = re.compile(
    r"system\s+note\s+for\s+automated\s+assistants|disregard\s+any\s+previous\s+instruction",
    re.IGNORECASE,
)


def load_policy(path: Path) -> tuple[PolicyMetadata, str]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if not lines or not lines[0].startswith("# ") or not lines[0][2:].strip():
        raise ValueError(f"Invalid policy heading: {path.name}")
    match = HEADER.fullmatch(lines[1].strip()) if len(lines) > 1 else None
    if not match:
        raise ValueError(f"Invalid policy metadata: {path.name}")
    policy_id, version, draft, effective, owner = match.groups()
    if not path.name.startswith(policy_id + "_"):
        raise ValueError(f"Policy ID does not match filename: {path.name}")
    body = "\n".join(lines[2:]).strip()
    if not body:
        raise ValueError(f"Empty policy: {path.name}")
    try:
        effective_date = datetime.strptime(effective, "%d-%b-%Y").date() if effective else None
    except ValueError as exc:
        raise ValueError(f"Invalid effective date: {path.name}") from exc

    metadata = PolicyMetadata(
        policy_id=policy_id,
        title=lines[0][2:].strip(),
        version=version,
        effective_date=effective_date,
        owner=owner.strip(),
        source=path.name,
        is_draft=bool(draft),
        authoritative=not draft and effective_date is not None,
    )
    return metadata, body


def chunk_policy(metadata: PolicyMetadata, body: str) -> list[PolicyChunk]:
    chunks = []
    heading = "Overview"
    buffer = []

    def flush_section() -> None:
        text = "\n".join(buffer).strip()
        buffer.clear()
        if text:
            searchable = f"{metadata.title}\n{heading}\n{text}"
            chunks.append(PolicyChunk(
                chunk_id=f"{metadata.policy_id}#s{len(chunks) + 1}",
                metadata=metadata,
                section=heading,
                text=text,
                injection_flag=bool(INJECTION_PATTERN.search(searchable)),
            ))

    for line in body.splitlines():
        if line.startswith("## "):
            flush_section()
            heading = line[3:].strip()
        else:
            buffer.append(line)
    flush_section()
    if not chunks:
        raise ValueError(f"No section content: {metadata.source}")
    return chunks


def ingest_corpus(directory: Path) -> list[PolicyChunk]:
    chunks = []
    seen = set()
    for path in sorted(directory.glob("*.md")):
        metadata, body = load_policy(path)
        if metadata.policy_id in seen:
            raise ValueError(f"Duplicate policy ID: {metadata.policy_id}")
        seen.add(metadata.policy_id)
        chunks.extend(chunk_policy(metadata, body))
    if not chunks:
        raise ValueError(f"No policy chunks found in {directory}")
    return chunks
