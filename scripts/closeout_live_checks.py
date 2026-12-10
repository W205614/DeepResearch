"""Check the factual source constraints of the two public PostgreSQL cases."""
import re
from urllib.parse import urlsplit


def citation_checks(case_id, result):
    validation = result["validation"]
    source_by_id = {source["id"]: source for source in result["sources"] if source.get("access") == "fulltext"}
    official = {key for key, source in source_by_id.items()
                if urlsplit(source["url"]).hostname in {"www.postgresql.org", "postgresql.org"}}
    other = set(source_by_id) - official
    verified = {check["claim_id"] for check in validation.get("checks", [])
                if check.get("supported") is True and check.get("verification_complete") is True}
    claims = [claim for claim in validation.get("claim_links", []) if claim["id"] in verified]
    directions = [set(claim["source_ids"]) for claim in claims
                  if re.search(r"\bASC\b|升序", claim["text"], re.I)]
    scope_satisfied = (any(ids & official and ids & other and ids <= set(source_by_id) for ids in directions)
                       if case_id == "cross-source" else
                       bool(directions) and all(claim["source_ids"] and set(claim["source_ids"]) <= official
                                                for claim in claims))
    checks = {"completed": result["status"] == "completed", "answered": validation.get("original_request_answered") is True,
              "no_unanswered_questions": not validation.get("unanswered_questions"), "source_scope": scope_satisfied}
    return {"passed": all(checks.values()), "checks": checks, "official_source_ids": sorted(official),
            "other_source_ids": sorted(other), "reported_quality": validation.get("quality")}


def supplement_names_function(validation, target_id, source_ids):
    answered = next((item for item in validation.get("requirements", [])
                     if item["id"] == target_id and item["status"] == "answered"), None)
    if answered is None:
        return False
    target_claims = set(answered["claim_ids"])
    verified = {check["claim_id"] for check in validation.get("checks", [])
                if check.get("supported") is True and check.get("verification_complete") is True}
    return any(claim["id"] in target_claims & verified and set(claim["source_ids"]) & source_ids
               and re.search(r"\blength\s*\(", claim["text"], re.I)
               for claim in validation.get("claim_links", []))
