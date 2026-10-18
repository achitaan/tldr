"""Bounded evidence maps and publication eligibility, separate from definition v1.

A successful arithmetic check proves only its typed assertion. All prose remains
subject to explicit human review against the preserved original source.
"""
import copy
import json
import math

from .evidence_models import EvidenceReview, EvidenceSnapshot
from .live import (_closed, _content_lookup, _identifier, _ids, _integer, _list,
                   _text, canonical_hash, evaluate_model, validate_definition)
from .live_models import LiveDraft


class EvidenceConflict(ValueError):
    pass


def finding(code, message, claim_id=None, severity='blocking', suffix=''):
    identity = ':'.join(str(x) for x in (code, claim_id or 'lesson', suffix) if x != '')
    return {'id': identity, 'code': code, 'message': message, 'claim_id': claim_id, 'severity': severity}


def equations_in(block):
    result = {block['id']: block['latex']} if block['kind'] == 'equation' else {}
    result.update({item['id']: item['latex'] for item in block.get('inline_math', [])})
    result.update({item['id']: item['latex'] for item in block.get('steps', []) if item.get('latex')})
    return result


def check_map(definition, evidence_map, course_id):
    """Resolve all supplied anchors on the server and return reproducible findings."""
    _closed(evidence_map, {'version', 'claims', 'relations', 'prerequisites', 'assertions', 'equations'}, 'evidence_map')
    if type(evidence_map['version']) is not int or evidence_map['version'] != 1:
        raise ValueError('Expected evidence map version 1.')
    if len(json.dumps(evidence_map, allow_nan=False)) > 180000:
        raise ValueError('Evidence map exceeds its bounded size.')
    claims = {item['id']: item for item in definition['plan']['claims']}
    scenes = {item['id']: item for item in definition['scenes']}
    findings, resolved, hashes, canonical = [], [], [], {}
    try:
        records, selected_equations, blocks = _content_lookup(definition['content_refs'], course_id, require_review=True, require_current=True)
    except ValueError as exc:
        records, selected_equations, blocks = {}, set(), set()
        findings.append(finding('source_integrity', str(exc)))
    for record in records.values():
        hashes.append({'content_revision_id': record.pk, 'document_hash': canonical_hash(record.document),
                       'source_digest': record.source_digest, 'provenance_hash': canonical_hash(record.source_provenance)})
        for block in record.document['blocks']:
            if (record.pk, block['id']) in blocks:
                canonical.update({key: value for key, value in equations_in(block).items() if key in selected_equations})
    mapped = {}
    for entry in _list(evidence_map['claims'], 'evidence claims', 80):
        _closed(entry, {'claim_id', 'anchors', 'assumptions', 'derivation'}, 'evidence claim')
        cid = _identifier(entry['claim_id'], 'claim_id')
        if cid not in claims or cid in mapped:
            raise ValueError('Evidence claims must identify each planned claim exactly once.')
        mapped[cid] = entry
        for assumption in _list(entry['assumptions'], 'claim assumptions', 24):
            _text(assumption, 'claim assumption', 1000)
        if not isinstance(entry['derivation'], str) or len(entry['derivation']) > 8000:
            raise ValueError('Derivation must be text of at most 8000 characters.')
        seen = set()
        for anchor in _list(entry['anchors'], 'claim anchors', 32):
            _closed(anchor, {'content_revision_id', 'block_id', 'equation_id'}, 'anchor')
            rid = _integer(anchor['content_revision_id'], 'content_revision_id')
            bid = _identifier(anchor['block_id'], 'block_id')
            eid = anchor['equation_id']
            if eid is not None:
                _identifier(eid, 'equation_id')
            if (rid, bid, eid) in seen:
                raise ValueError('Duplicate claim anchor.')
            seen.add((rid, bid, eid))
            if (rid, bid) not in blocks or rid not in claims[cid]['content_revision_ids']:
                findings.append(finding('invalid_anchor', 'Anchor is outside the claim and selected source blocks.', cid, suffix=len(seen)))
                continue
            record = records[rid]
            block = next(item for item in record.document['blocks'] if item['id'] == bid)
            latex = equations_in(block).get(eid) if eid else None
            if eid and (latex is None or eid not in selected_equations):
                findings.append(finding('invalid_equation_anchor', 'Equation is not selected within this anchored block.', cid, suffix=len(seen)))
                continue
            binding = next(item for item in record.source_provenance['bindings'] if item['block_id'] == bid)
            resolved.append(anchor | {'claim_id': cid, 'source_id': record.source_id, 'page_id': block['page_id'],
                'page_number': binding['page_number'], 'region_id': block.get('region_id'),
                'crop': binding.get('bbox', binding.get('region_bbox')), 'source_digest': record.source_digest,
                'block_hash': canonical_hash(block), 'equation_latex': latex,
                'equation_hash': canonical_hash(latex) if latex is not None else None})
        claim = claims[cid]
        if not entry['anchors']:
            findings.append(finding('missing_anchor', 'Every claim needs a specific source anchor, including the basis of derived or illustrative claims.', cid))
        if claim['kind'] == 'unresolved':
            findings.append(finding('unresolved_claim', 'Correct or explicitly rescope the unresolved claim before publication.', cid))
        if claim['kind'] == 'derived' and not entry['derivation'].strip():
            findings.append(finding('missing_derivation', 'Derived claims require an explicit derivation.', cid))
        findings.append(finding('semantic_review', 'Compare claim wording, narration, scope, assumptions and derivation against the original source; arithmetic alone does not validate prose.', cid, 'human'))
        if not entry['assumptions']:
            findings.append(finding('assumptions_review', 'Confirm and record why no additional claim assumptions are required.', cid, 'human'))
    for cid in sorted(claims.keys() - mapped.keys()):
        findings.append(finding('missing_claim', 'Evidence map is missing a planned claim.', cid))
    relations, dependencies = set(), {cid: set() for cid in claims}
    for item in _list(evidence_map['relations'], 'relations', 240):
        _closed(item, {'type', 'from_claim_id', 'to_claim_id'}, 'relation')
        a, b, kind = item['from_claim_id'], item['to_claim_id'], item['type']
        _identifier(a); _identifier(b)
        if kind not in ('defines', 'derived_from', 'requires', 'contradicts') or a not in claims or b not in claims or a == b:
            raise ValueError('Relation type or claim endpoints are invalid.')
        key = (kind, a, b)
        if key in relations:
            raise ValueError('Duplicate relation.')
        relations.add(key)
        if kind in ('derived_from', 'requires'):
            dependencies[a].add(b)
        if kind == 'contradicts':
            findings.append(finding('contradiction', f'Claim contradicts {b}; correct or rescope the evidence map and claims before publication.', a, suffix=b))
    visiting, complete = set(), set()
    def cyclic(cid):
        if cid in visiting:
            return True
        if cid in complete:
            return False
        visiting.add(cid)
        cycle = any(cyclic(other) for other in dependencies[cid])
        visiting.remove(cid)
        complete.add(cid)
        return cycle
    if any(cyclic(cid) for cid in claims):
        findings.append(finding('dependency_cycle', 'Claim dependency graph contains a cycle.'))
    covered = set()
    for item in _list(evidence_map['prerequisites'], 'prerequisite coverage', 24):
        _closed(item, {'prerequisite_index', 'claim_ids', 'rationale'}, 'prerequisite')
        index = _integer(item['prerequisite_index'], 'prerequisite_index', 0, 23)
        ids = _ids(item['claim_ids'], 'prerequisite claim IDs', 80)
        _text(item['rationale'], 'prerequisite rationale', 2000)
        if index >= len(definition['plan']['prerequisites']) or index in covered or not ids or not ids <= claims.keys():
            raise ValueError('Prerequisite coverage requires a distinct planned prerequisite and valid claims.')
        covered.add(index)
        findings.append(finding('prerequisite_review', 'Verify this prerequisite is taught or clearly stated as assumed knowledge; graph coverage does not prove learner understanding.', severity='human', suffix=index))
    if covered != set(range(len(definition['plan']['prerequisites']))):
        findings.append(finding('missing_prerequisite', 'Every planned prerequisite requires explicit coverage.'))
    for index, assertion in enumerate(_list(evidence_map['assertions'], 'assertions', 240)):
        _closed(assertion, {'claim_id', 'scene_id', 'kind', 'output', 'expected', 'unit'}, 'assertion')
        cid, sid = assertion['claim_id'], assertion['scene_id']
        _identifier(cid); _identifier(sid)
        if cid not in claims or sid not in scenes:
            raise ValueError('Assertion references unknown claim or scene.')
        if not any(seg['scene_id'] == sid and cid in seg['claim_ids'] for seg in definition['segments']):
            raise ValueError('Assertion claim must be narrated in its selected scene.')
        model = scenes[sid]['model']
        outputs = evaluate_model(model)
        allowed = {'required_start_ps', 'required_end_ps', 'setup_margin_ps', 'hold_margin_ps', 'passes'} if model['kind'] == 'timing_interval' else {'value', 'next_value', 'secant', 'derivative'} if model['kind'] == 'quadratic_derivative' else set()
        output = assertion['output']
        if not isinstance(output, str) or output not in allowed or assertion['kind'] != model['kind']:
            raise ValueError('Assertion kind and output must match the selected model.')
        expected, actual = assertion['expected'], outputs[output]
        unit = 'boolean' if output == 'passes' else outputs['units']
        correct = type(expected) is bool and expected == actual if output == 'passes' else (
            type(expected) in (int, float) and math.isfinite(expected) and
            (type(expected) is int and expected == actual if model['kind'] == 'timing_interval' else math.isclose(expected, actual, rel_tol=1e-12, abs_tol=1e-12)))
        if assertion['unit'] != unit or not correct:
            findings.append(finding('mathematical_assertion', f'Assertion {output} must equal {actual!r} {unit}; the submitted value or unit disagrees.', cid, suffix=index))
    covered_equations = set()
    for index, item in enumerate(_list(evidence_map['equations'], 'equation snapshots', 240)):
        _closed(item, {'claim_id', 'equation_id', 'latex'}, 'equation snapshot')
        cid, eid = item['claim_id'], item['equation_id']
        _identifier(cid); _identifier(eid)
        if cid not in claims or not isinstance(item['latex'], str) or len(item['latex']) > 12000:
            raise ValueError('Equation snapshot needs a valid claim and bounded LaTeX string.')
        if (cid, eid) in covered_equations:
            raise ValueError('Duplicate canonical equation snapshot.')
        covered_equations.add((cid, eid))
        if eid not in canonical or item['latex'] != canonical[eid]:
            findings.append(finding('equation_changed', 'Equation differs from the exact accepted canonical source; signs and inequalities must be preserved.', cid, suffix=eid))
        if not any(a['claim_id'] == cid and a['equation_id'] == eid for a in resolved):
            findings.append(finding('unanchored_equation', 'Equation snapshot must have a matching resolved claim anchor.', cid, suffix=eid))
    for segment in definition['segments']:
        for eid in segment['equation_ids']:
            if not any((cid, eid) in covered_equations for cid in segment['claim_ids']):
                findings.append(finding('missing_equation', 'Narrated equation needs an exact canonical snapshot anchored to at least one of its claims.', suffix=segment['id'] + ':' + eid))
    for scene in definition['scenes']:
        findings.append(finding('scene_assumptions_review', 'Verify scene assumptions and their consistency with source conditions and narration: ' + '; '.join(scene['assumptions']), severity='human', suffix=scene['id']))
    # Repeated segment references produce one stable finding per obligation.
    findings = list({item['id']: item for item in findings}.values())
    return {'anchors': resolved, 'content_hashes': hashes}, findings


def current_draft(lesson, version, definition_hash=None):
    draft = LiveDraft.objects.filter(lesson=lesson).first()
    if not draft or draft.version != version or (definition_hash and canonical_hash(draft.definition) != definition_hash):
        raise EvidenceConflict('The draft changed. Reload the draft and evidence before continuing.')
    return draft


def create_snapshot(lesson, draft, evidence_map):
    provenance, findings = check_map(draft.definition, evidence_map, lesson.course_id)
    return EvidenceSnapshot.objects.create(lesson=lesson, draft_version=draft.version,
        definition_hash=canonical_hash(draft.definition), map_hash=canonical_hash(evidence_map),
        evidence_map=copy.deepcopy(evidence_map), provenance=provenance, findings=findings,
        prompt_metadata={'checker_version': 1})


def latest_snapshot(lesson, draft):
    return EvidenceSnapshot.objects.filter(lesson=lesson, draft_version=draft.version,
        definition_hash=canonical_hash(draft.definition)).order_by('-id').first()


def verify_snapshot(lesson, draft, snapshot):
    if snapshot.lesson_id != lesson.pk or snapshot.draft_version != draft.version or snapshot.definition_hash != canonical_hash(draft.definition):
        raise EvidenceConflict('Evidence snapshot is foreign or stale.')
    if latest_snapshot(lesson, draft).pk != snapshot.pk:
        raise EvidenceConflict('Evidence map changed. Review the newest snapshot.')
    provenance, findings = check_map(draft.definition, snapshot.evidence_map, lesson.course_id)
    if canonical_hash(snapshot.evidence_map) != snapshot.map_hash or provenance != snapshot.provenance or findings != snapshot.findings:
        raise EvidenceConflict('Evidence source or checker results changed. Save a fresh evidence snapshot.')
    return findings


def human_review(lesson, draft, snapshot, decision, resolutions, note):
    findings = verify_snapshot(lesson, draft, snapshot)
    if decision not in ('approve', 'reject'):
        raise ValueError('Human decision must be approve or reject.')
    _text(note, 'review note', 4000)
    resolved = set()
    allowed = {item['id'] for item in findings if item['severity'] == 'human'}
    for item in _list(resolutions, 'resolutions', 240):
        _closed(item, {'finding_id', 'rationale'}, 'resolution')
        if not isinstance(item['finding_id'], str) or item['finding_id'] not in allowed or item['finding_id'] in resolved:
            raise ValueError('Resolve each known human finding at most once; blocking findings cannot be waived.')
        _text(item['rationale'], 'resolution rationale', 4000)
        resolved.add(item['finding_id'])
    if decision == 'approve':
        if any(item['severity'] == 'blocking' for item in findings):
            raise ValueError('Deterministic blocking findings must be corrected before approval.')
        if resolved != allowed:
            raise ValueError('Explicit rationales are required for every human review finding.')
        validate_definition(draft.definition, lesson.course_id)
    return EvidenceReview.objects.create(snapshot=snapshot, reviewer_type='human', decision=decision,
        resolutions=resolutions, note=note, prompt_metadata={'method': 'explicit_human_attestation', 'version': 1})


def publication_gate(lesson, definition, draft_version, snapshot_id=None, review_id=None):
    draft = current_draft(lesson, draft_version, canonical_hash(definition))
    validate_definition(definition, lesson.course_id)
    snapshot = latest_snapshot(lesson, draft)
    if not snapshot or (snapshot_id is not None and snapshot.pk != snapshot_id):
        raise ValueError('Publication requires the current evidence snapshot.')
    findings = verify_snapshot(lesson, draft, snapshot)
    if any(item['severity'] == 'blocking' for item in findings):
        raise ValueError('Publication is blocked by evidence findings.')
    review = snapshot.reviews.filter(reviewer_type='human').order_by('-id').first()
    if not review or review.decision != 'approve' or (review_id is not None and review.pk != review_id):
        raise ValueError('Publication requires an explicit current human evidence approval.')
    if {item['finding_id'] for item in review.resolutions} != {item['id'] for item in findings if item['severity'] == 'human'}:
        raise ValueError('Human review does not resolve every review finding.')
    return {'snapshot_id': snapshot.pk, 'review_id': review.pk, 'definition_hash': snapshot.definition_hash,
            'map_hash': snapshot.map_hash, 'status': 'human_reviewed', 'scientific_correctness_verified': False}


def review_data(review):
    if review is None:
        return None
    return {key: getattr(review, key) for key in ('id', 'reviewer_type', 'decision', 'resolutions', 'note', 'findings', 'prompt_metadata', 'created_at')}


def envelope(lesson, draft):
    snapshot = latest_snapshot(lesson, draft)
    findings = list(snapshot.findings) if snapshot else [finding('missing_evidence', 'Save and review an evidence map before publication.')]
    publication = {'allowed': False, 'reason': '', 'snapshot_id': snapshot.pk if snapshot else None, 'review_id': None}
    try:
        identity = publication_gate(lesson, draft.definition, draft.version)
        publication.update(allowed=True, reason='Current evidence has an explicit human approval.', review_id=identity['review_id'])
    except ValueError as exc:
        publication['reason'] = str(exc)
        if snapshot:
            try:
                verify_snapshot(lesson, draft, snapshot)
            except ValueError as stale:
                findings.append(finding('stale_evidence', str(stale)))
    data = None
    if snapshot:
        data = {key: getattr(snapshot, key) for key in ('id', 'draft_version', 'definition_hash', 'map_hash', 'evidence_map', 'provenance', 'findings', 'prompt_metadata', 'created_at')}
        data['latest_human_review'] = review_data(snapshot.reviews.filter(reviewer_type='human').order_by('-id').first())
        data['latest_semantic_review'] = review_data(snapshot.reviews.filter(reviewer_type='provider').order_by('-id').first())
    codes = {f['code'] for f in findings if f['severity'] == 'blocking'}
    count = len(snapshot.evidence_map['assertions']) if snapshot else 0
    checks = {'mathematical': {'status': ('failed' if 'mathematical_assertion' in codes else 'passed') if count else 'not_run', 'assertion_count': count},
              'provenance': {'status': ('failed' if codes & {'source_integrity', 'invalid_anchor', 'invalid_equation_anchor', 'stale_evidence'} else 'passed') if snapshot else 'not_run'},
              'structural': {'status': ('failed' if codes else 'passed') if snapshot else 'not_run'},
              'semantic': {'status': 'human_review_required'}}
    return {'draft_version': draft.version, 'definition_hash': canonical_hash(draft.definition), 'snapshot': data,
            'report': {'findings': findings, 'checks': checks, 'deterministic_passed': not any(f['severity'] == 'blocking' for f in findings),
                       'scientific_correctness_verified': False}, 'publication': publication}


def proposed_map(definition, course_id):
    """A pending editable mapping proposal, never an approval or inferred support."""
    records, _, selected = _content_lookup(definition['content_refs'], course_id, require_review=True, require_current=True)
    claims, snapshots = [], []
    for claim in definition['plan']['claims']:
        anchors = []
        for rid in claim['content_revision_ids']:
            for block in records[rid].document['blocks']:
                if (rid, block['id']) not in selected:
                    continue
                anchors.append({'content_revision_id': rid, 'block_id': block['id'], 'equation_id': None})
                for eid, latex in equations_in(block).items():
                    if not any(eid in ref['equation_ids'] for ref in definition['content_refs'] if ref['content_revision_id'] == rid):
                        continue
                    anchors.append({'content_revision_id': rid, 'block_id': block['id'], 'equation_id': eid})
                    snapshots.append({'claim_id': claim['id'], 'equation_id': eid, 'latex': latex})
        claims.append({'claim_id': claim['id'], 'anchors': anchors[:32], 'assumptions': [], 'derivation': ''})
    return {'version': 1, 'claims': claims, 'relations': [], 'prerequisites': [], 'assertions': [], 'equations': snapshots[:240]}


def local_review_package(lesson, draft, snapshot):
    """Prepare evidence locally. No network call and no approval record are made."""
    from .content_models import ContentRevision
    from .models import Page
    from .prompting import render_prompt, request_metadata
    verify_snapshot(lesson, draft, snapshot)
    evidence, omitted_blocks, seen_blocks, seen_pages = [], [], set(), set()
    used = 0
    for anchor in snapshot.provenance['anchors']:
        key = (anchor['content_revision_id'], anchor['block_id'])
        if key in seen_blocks:
            continue
        seen_blocks.add(key)
        record = ContentRevision.objects.get(pk=anchor['content_revision_id'])
        block = next(b for b in record.document['blocks'] if b['id'] == anchor['block_id'])
        page = Page.objects.get(pk=anchor['page_id'])
        include_page = page.pk not in seen_pages
        item = {'content_revision_id': record.pk, 'block_id': block['id'], 'accepted_block': block,
                'page_id': page.pk, 'original_page_excerpt': page.original_text[:6000] if include_page else '',
                'original_page_excerpt_included_elsewhere': not include_page,
                'original_page_excerpt_truncated': len(page.original_text) > 6000, 'image_included': False}
        size = len(json.dumps(item, ensure_ascii=False))
        if used + size > 30000:
            omitted_blocks.append({'content_revision_id': record.pk, 'block_id': block['id']})
            continue
        seen_pages.add(page.pk)
        used += size
        evidence.append(item)
    # Deliberately omit the author's reasoning and self-assessed acceptance flags.
    candidate = {'claims': [{k: c[k] for k in ('id', 'text', 'kind')} for c in draft.definition['plan']['claims']],
                 'prerequisites': draft.definition['plan']['prerequisites'],
                 'scenes': draft.definition['scenes'],
                 'segments': [{k: s[k] for k in ('id', 'scene_id', 'text', 'claim_ids', 'equation_ids', 'visual')} for s in draft.definition['segments']]}
    schema = {'findings': [{'claim_id': 'every exact candidate claim ID once',
              'verdict': 'supported|unsupported|uncertain|contradicted', 'rationale': 'specific source comparison and limitations'}],
              'note': 'review limitations, at most 4000 characters'}
    # The local download preserves the full candidate; the rendered review prompt
    # carries only a bounded subset and names every omission, never hidden truncation.
    prompt_candidate, omitted_candidate, used = {}, {}, 0
    for category, items in candidate.items():
        prompt_candidate[category], omitted_candidate[category] = [], []
        for index, item in enumerate(items):
            size = len(json.dumps(item, ensure_ascii=False))
            if used + size <= 30000:
                prompt_candidate[category].append(item)
                used += size
            else:
                omitted_candidate[category].append(item.get('id', index) if isinstance(item, dict) else index)
    coverage = {'omitted_blocks': omitted_blocks, 'omitted_candidate': omitted_candidate,
                'complete_source_coverage_claimed': False, 'images_included': False}
    # Anchor identities are essential even when a repeated block is deduplicated.
    anchors = snapshot.provenance['anchors']
    prompt_anchors, omitted_anchors, used = [], [], 0
    for index, anchor in enumerate(anchors):
        size = len(json.dumps(anchor, ensure_ascii=False))
        if used + size <= 10000:
            prompt_anchors.append(anchor)
            used += size
        else:
            omitted_anchors.append(index)
    coverage['omitted_anchor_indexes'] = omitted_anchors
    prompt_coverage = {'omitted_block_count': len(omitted_blocks), 'omitted_candidate': omitted_candidate,
                       'omitted_anchor_count': len(omitted_anchors), 'complete_source_coverage_claimed': False, 'images_included': False}
    payload = {'candidate': prompt_candidate, 'resolved_anchors': prompt_anchors,
               'resolved_evidence': evidence, 'coverage': prompt_coverage, 'output_schema': schema}
    prompt = render_prompt('review', payload)
    # Source bytes may have changed while the local excerpts were assembled.
    verify_snapshot(lesson, draft, snapshot)
    return {'version': 1, 'candidate': candidate, 'resolved_anchors': anchors,
            'resolved_evidence': evidence, 'output_schema': schema, 'coverage': coverage,
            'prompt_metadata': request_metadata('review', prompt), 'prompt': prompt}
