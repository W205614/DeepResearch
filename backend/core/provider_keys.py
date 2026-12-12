"""Provider credentials needed by both the stdlib-only launcher and the Agent."""


def required_provider_keys(search_provider: str, reranker_enabled: bool, reranker_provider: str) -> list[str]:
    keys = ["LLM_API_KEY", "EMBEDDING_API_KEY"]
    if search_provider == "bocha":
        keys.append("BOCHA_API_KEY")
    if reranker_enabled and reranker_provider == "http":
        keys.append("RERANKER_API_KEY")
    return keys
