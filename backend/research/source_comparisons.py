import re

from .coverage import text_id


QUOTED_PASSAGE = re.compile(r'“([^”\n]+)”|"([^"\n]+)"|「([^」\n]+)」')
SUPERSESSION = re.compile(r'替代|取代|废止|替换|supersed|replac|repeal', re.I)


def comparison_key(row):
    return row['requirement_id'], tuple(sorted(item['source_id'] for item in row['evidence']))


def preserve_comparisons(comparisons, sources):
    result = []
    for row in comparisons:
        if not all(_is_original(passage, sources) for passage in row['evidence']):
            continue
        replacement = row['replacement']
        if replacement and not _is_original(replacement, sources):
            replacement = None
        result.append({**row, 'replacement': replacement})
    return result


def bind_comparisons(comparisons, questions, sources):
    """Bind a proposed conflict to the plan and to literal passages in distinct sources."""
    result = {}
    for comparison in comparisons:
        if not 0 <= comparison.question_index < len(questions):
            continue
        passages = [passage.model_dump() for passage in comparison.evidence]
        ids = {passage['source_id'] for passage in passages}
        if len(ids) != 2 or not all(_is_original(passage, sources) for passage in passages):
            continue
        if len({sources[key]['text'] for key in ids}) != 2:
            continue
        question = questions[comparison.question_index]
        replacement = comparison.replacement.model_dump() if comparison.replacement else None
        if replacement and not _is_original(replacement, sources):
            replacement = None
        key = text_id('\n'.join([question, *sorted(ids)]))
        result[key] = {'id': key, 'requirement_id': text_id(question), 'question': question,
                       'evidence': passages, 'replacement': replacement}
    return list(result.values())


def _is_original(passage, sources):
    source = sources.get(passage['source_id'])
    return (source and source['access'] in {'fulltext', 'document'}
            and bool(passage['quote'].strip()) and passage['quote'] in source['text'])


def _confirmed_basis(comparison, claim, source_ids, sources):
    if not source_ids <= set(claim['source_ids']):
        return None
    given = comparison['replacement']
    if given and given['source_id'] in claim['source_ids'] and given['quote'] in claim['text']:
        return given
    # Judge and validator run independently. Recover an omitted candidate only from an
    # exact quote in the independently confirmed claim and a single compared source.
    candidates = {}
    for groups in QUOTED_PASSAGE.findall(claim['text']):
        quote = next(part for part in groups if part)
        if not SUPERSESSION.search(quote):
            continue
        for source_id in source_ids:
            passage = {'source_id': source_id, 'quote': quote}
            if _is_original(passage, sources):
                candidates[(source_id, quote)] = passage
    return next(iter(candidates.values())) if len(candidates) == 1 else None


def comparison_results(comparisons, requirements, claims, sources, verified_replacements):
    result = []
    for comparison in comparisons:
        passages = comparison['evidence']
        ids = {passage['source_id'] for passage in passages}
        if not ids <= sources.keys():
            continue
        related = [claim for claim in claims if ids.intersection(claim['source_ids'])
                   and any(passage['quote'] in claim['text'] for passage in passages)]
        basis = replacement = None
        for claim in claims:
            if comparison['id'] in verified_replacements.get(text_id(claim['text']), ()):
                replacement = _confirmed_basis(comparison, claim, ids, sources)
                if replacement:
                    basis = claim
                    break
        claim_ids = [text_id(claim['text']) for claim in ([basis] if basis else related)]
        requirement = next((row for row in requirements if row['id'] == comparison['requirement_id']), None)
        if requirement is None and claim_ids:
            matches = [row for row in requirements if set(claim_ids).intersection(row['claim_ids'])]
            if len(matches) == 1:
                requirement = matches[0]
        if requirement is None:
            requirement = {'id': comparison['requirement_id'], 'text': comparison['question'],
                           'status': 'partial' if basis or related else 'insufficient', 'claim_ids': [], 'gap': ''}
            requirements.append(requirement)
        if basis is None:
            requirement['status'] = 'partial' if claim_ids or requirement['claim_ids'] else 'insufficient'
            requirement['gap'] = '来源陈述冲突，仍缺能确认适用版本或范围的原文。'
        requirement['claim_ids'] = list(dict.fromkeys([*requirement['claim_ids'], *claim_ids]))
        result.append({**comparison, 'requirement_id': requirement['id'],
                       'status': 'superseded' if basis else 'unresolved',
                       'claim_ids': claim_ids, 'replacement': replacement if basis else None})
    return result
