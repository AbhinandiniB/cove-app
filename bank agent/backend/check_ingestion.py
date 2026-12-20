from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus


if __name__ == "__main__":
    chunks = ingest_corpus(DEFAULT_CORPUS)
    print("Documents:", len({c.metadata.policy_id for c in chunks}))
    print("Chunks:", len(chunks))
    print("Eligible:", sum(c.eligible_for_retrieval for c in chunks))
    for chunk in chunks:
        print(chunk.chunk_id, chunk.section, "| eligible:", chunk.eligible_for_retrieval)
