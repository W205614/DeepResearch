"""Provider credentials needed by both the stdlib-only launcher and the Agent."""


def required_provider_keys(search_provider: str, reranker_enabled: bool) -> list[str]:
    keys = ["LLM_API_KEY", "EMBEDDING_API_KEY"]
    if search_provider == "bocha":
        keys.append("BOCHA_API_KEY")
    if reranker_enabled:
        keys.append("RERANKER_API_KEY")
    return keys
