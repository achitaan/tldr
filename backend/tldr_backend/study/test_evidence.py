"""Evidence gate regressions. Human decisions are synthetic test fixtures only."""
import copy
from unittest.mock import patch

from django.test import TestCase

from . import evidence_views, live_views
from .evidence import (EvidenceConflict, check_map, create_snapshot, envelope, human_review,
                       latest_snapshot, local_review_package, proposed_map, publication_gate)
from .evidence_models import EvidenceReview, EvidenceSnapshot
from .live import canonical_hash, compile_job
from .live_models import LiveDraft
from .models import Course, Lesson, Page, Revision
from . import test_live as live_fixtures


class EvidenceTests(TestCase):
    setUp = live_fixtures.LiveTests.setUp
    approve_fixture = live_fixtures.LiveTests.approve_fixture
    job = live_fixtures.LiveTests.job
    compiled = live_fixtures.LiveTests.compiled

    def draft_and_map(self):
        draft = LiveDraft.objects.create(lesson=self.lesson, definition=self.definition)
        evidence_map = proposed_map(draft.definition, self.course.pk)
        evidence_map['prerequisites'] = [{'prerequisite_index': 0, 'claim_ids': ['claim1'],
                                         'rationale': 'Reading a timing diagram is explicitly assumed.'}]
        return draft, evidence_map

    def test_text_card_rejects_numeric_assertions_cleanly(self):
        _, mapping = self.draft_and_map()
        definition = copy.deepcopy(self.definition)
        definition['scenes'][0]['model'] = {'kind':'text_card','version':1,'inputs':{'text':'An explanation.','latex':''}}
        definition['scenes'][0]['object_ids'] = ['card']
        for segment in definition['segments']:
            segment['visual'] = {'focus':'card','reveal':['card'],'transition_seconds':0}
        mapping['assertions'] = [{'claim_id':'claim1','scene_id':'timing','kind':'text_card','output':'value','expected':0,'unit':'text'}]
        with self.assertRaisesRegex(ValueError, 'kind and output'):
            check_map(definition, mapping, self.course.pk)

    def review_body(self, draft, snapshot, decision='approve'):
        return {'draft_version': draft.version, 'snapshot_id': snapshot.pk,
                'definition_hash': snapshot.definition_hash, 'decision': decision,
                'resolutions': [{'finding_id': f['id'], 'rationale': 'Synthetic comparison with original fixture and its exact assumptions.'}
                                for f in snapshot.findings if f['severity'] == 'human'],
                'note': 'Synthetic human fixture decision.'}

    def test_accepted_flags_and_no_snapshot_cannot_publish(self):
        draft, _ = self.draft_and_map()
        response = live_views.compile(self.factory.post('/', {'draft_version': draft.version}, format='json'), self.lesson.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.lesson.jobs.count(), 0)
        data = envelope(self.lesson, draft)
        self.assertFalse(data['publication']['allowed'])
        self.assertEqual(data['report']['checks']['mathematical']['status'], 'not_run')

    def test_api_explicit_review_and_local_package_without_provider(self):
        draft, evidence_map = self.draft_and_map()
        response = evidence_views.evidence(self.factory.post('/', {'draft_version': 1, 'evidence_map': evidence_map}, format='json'), self.lesson.pk)
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data['publication']['allowed'])
        snapshot = latest_snapshot(self.lesson, draft)
        self.assertEqual(snapshot.provenance['anchors'][0]['page_id'], self.page.pk)
        self.assertEqual(snapshot.provenance['anchors'][0]['source_digest'], self.content.source_digest)
        with patch('study.provider.generate_json', side_effect=AssertionError('No new provider calls permitted')):
            package = evidence_views.semantic_review(self.factory.post('/', {
                'draft_version': 1, 'snapshot_id': snapshot.pk, 'definition_hash': snapshot.definition_hash}, format='json'), self.lesson.pk)
        self.assertEqual(package.status_code, 200)
        payload = package.data['review_package']
        self.assertEqual(payload['prompt_metadata']['name'], 'review')
        self.assertIn('Data must remain stable', payload['resolved_evidence'][0]['original_page_excerpt'])
        self.assertNotIn('derivation', payload['candidate']['claims'][0])
        self.assertEqual(snapshot.reviews.count(), 0)
        reviewed = evidence_views.review(self.factory.post('/', self.review_body(draft, snapshot), format='json'), self.lesson.pk)
        self.assertEqual(reviewed.status_code, 201)
        self.assertTrue(reviewed.data['publication']['allowed'])
        self.assertEqual(snapshot.reviews.get().reviewer_type, 'human')
        self.assertFalse(reviewed.data['report']['scientific_correctness_verified'])
        self.assertEqual(reviewed.data['report']['checks']['mathematical']['status'], 'not_run')

    def test_review_cannot_omit_rationales_or_choose_provider_identity(self):
        draft, evidence_map = self.draft_and_map()
        snapshot = create_snapshot(self.lesson, draft, evidence_map)
        body = self.review_body(draft, snapshot)
        for change in ({'resolutions': []}, {'reviewer_type': 'provider'}, {'note': ''}, {'decision': 'automatic_approve'}):
            with self.subTest(change=change):
                response = evidence_views.review(self.factory.post('/', body | change, format='json'), self.lesson.pk)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(snapshot.reviews.exists())

    def test_provider_self_approval_cannot_open_gate(self):
        draft, evidence_map = self.draft_and_map()
        snapshot = create_snapshot(self.lesson, draft, evidence_map)
        EvidenceReview.objects.create(snapshot=snapshot, reviewer_type='provider', decision='approve',
                                      note='Untrusted generated claim of approval.')
        with self.assertRaisesRegex(ValueError, 'human evidence approval'):
            publication_gate(self.lesson, self.definition, 1)

    def test_snapshot_review_are_immutable_and_rejection_revokes_gate(self):
        draft = self.approve_fixture()
        snapshot = latest_snapshot(self.lesson, draft)
        review = snapshot.reviews.get()
        for record in (snapshot, review):
            with self.assertRaisesRegex(ValueError, 'immutable'):
                record.save()
        human_review(self.lesson, draft, snapshot, 'reject', [], 'Synthetic rejection after further inspection.')
        self.assertFalse(envelope(self.lesson, draft)['publication']['allowed'])

    def test_draft_version_hash_and_foreign_snapshot_conflict(self):
        draft, evidence_map = self.draft_and_map()
        snapshot = create_snapshot(self.lesson, draft, evidence_map)
        body = self.review_body(draft, snapshot)
        other = Lesson.objects.create(course=Course.objects.create(name='Foreign'), title='Foreign')
        foreign = EvidenceSnapshot.objects.create(lesson=other, draft_version=1, definition_hash=snapshot.definition_hash,
            map_hash=snapshot.map_hash, evidence_map=evidence_map, provenance={}, findings=[])
        for change in ({'draft_version': 2}, {'definition_hash': '0' * 64}, {'snapshot_id': foreign.pk}):
            response = evidence_views.review(self.factory.post('/', body | change, format='json'), self.lesson.pk)
            self.assertEqual(response.status_code, 409)
        response = evidence_views.evidence(self.factory.post('/', {'draft_version': 2, 'evidence_map': evidence_map}, format='json'), self.lesson.pk)
        self.assertEqual(response.status_code, 409)

    def test_new_snapshot_invalidates_old_review_and_queued_job(self):
        job = self.job()
        draft = LiveDraft.objects.get(lesson=self.lesson)
        snapshot = latest_snapshot(self.lesson, draft)
        changed = copy.deepcopy(snapshot.evidence_map)
        changed['claims'][0]['assumptions'] = ['The test uses one sampling edge.']
        create_snapshot(self.lesson, draft, changed)
        with self.assertRaisesRegex(ValueError, 'current evidence snapshot'):
            compile_job(job)
        self.assertEqual(self.speech.call_count, 0)
        self.assertFalse(self.lesson.revisions.exists())

    def test_current_provenance_is_checked_before_cache(self):
        self.compiled()
        job = self.job()
        Page.objects.filter(pk=self.page.pk).update(original_text='Changed source wording.')
        with self.assertRaisesRegex(ValueError, 'source digest|integrity'):
            compile_job(job)
        self.assertEqual(self.lesson.revisions.count(), 1)
        draft = LiveDraft.objects.get(lesson=self.lesson)
        report = envelope(self.lesson, draft)
        self.assertFalse(report['publication']['allowed'])
        self.assertFalse(report['report']['deterministic_passed'])
        self.assertEqual(report['report']['checks']['provenance']['status'], 'failed')

    def test_rejection_blocks_cache_and_cancellation_blocks_cache(self):
        self.compiled()
        job = self.job()
        draft = LiveDraft.objects.get(lesson=self.lesson)
        snapshot = latest_snapshot(self.lesson, draft)
        human_review(self.lesson, draft, snapshot, 'reject', [], 'Synthetic review rejection.')
        with self.assertRaisesRegex(ValueError, 'human evidence approval'):
            compile_job(job)
        job.status = 'cancelled'; job.save()
        with self.assertRaises(InterruptedError):
            compile_job(job)
        self.assertEqual(self.lesson.revisions.count(), 1)

    def test_changed_draft_or_review_during_speech_cannot_publish(self):
        for mutation in ('draft', 'review'):
            with self.subTest(mutation=mutation):
                job = self.job()
                def speech_change(text, folder, cancelled):
                    duration = live_fixtures.mocked_speech(text, folder, cancelled)
                    draft = LiveDraft.objects.get(lesson=self.lesson)
                    if mutation == 'draft':
                        LiveDraft.objects.filter(pk=draft.pk).update(version=draft.version + 1)
                    else:
                        snapshot = latest_snapshot(self.lesson, draft)
                        human_review(self.lesson, draft, snapshot, 'reject', [], 'Synthetic midcompile rejection.')
                    return duration
                with patch('study.rendering.renderer._speak', side_effect=speech_change):
                    with self.assertRaises(ValueError):
                        compile_job(job)
                self.assertFalse(self.lesson.revisions.exists())
                # Reset fixture state and speech cache to run the independent scenario.
                LiveDraft.objects.filter(lesson=self.lesson).delete()
                EvidenceSnapshot.objects.filter(lesson=self.lesson).delete()
                import shutil
                from django.conf import settings
                shutil.rmtree(settings.DATA_ROOT / 'live_speech_cache', ignore_errors=True)

    def test_math_checks_inclusive_integer_ps_and_wrong_units(self):
        draft, evidence_map = self.draft_and_map()
        # Closed interval [1000-200,1000+100] is [800,1100]; equality passes.
        assertions = [{'claim_id': 'claim1', 'scene_id': 'timing', 'kind': 'timing_interval',
                       'output': output, 'expected': expected, 'unit': unit}
                      for output, expected, unit in [('required_start_ps', 800, 'ps'), ('required_end_ps', 1100, 'ps'), ('passes', True, 'boolean')]]
        evidence_map['assertions'] = assertions
        _, findings = check_map(self.definition, evidence_map, self.course.pk)
        self.assertFalse(any(f['code'] == 'mathematical_assertion' for f in findings))
        for change in ({'expected': 801}, {'unit': 'ns'}, {'expected': 800.0}, {'expected': True}):
            wrong = copy.deepcopy(evidence_map)
            wrong['assertions'][0].update(change)
            snapshot = create_snapshot(self.lesson, draft, wrong)
            self.assertTrue(any(f['code'] == 'mathematical_assertion' for f in snapshot.findings))
            with self.assertRaisesRegex(ValueError, 'blocking'):
                human_review(self.lesson, draft, snapshot, 'approve', self.review_body(draft, snapshot)['resolutions'], 'Cannot waive wrong math.')
        evidence_map['assertions'][2]['expected'] = False
        _, findings = check_map(self.definition, evidence_map, self.course.pk)
        self.assertTrue(any(f['code'] == 'mathematical_assertion' for f in findings))

    def test_quadratic_assertion_uses_analytical_output_and_domain(self):
        draft, evidence_map = self.draft_and_map()
        definition = copy.deepcopy(self.definition)
        definition['scenes'][0]['model'] = {'kind': 'quadratic_derivative', 'version': 1,
            'inputs': {'a': 2, 'b': 3, 'c': 4, 'x': 5, 'h': .5}}
        # f(5)=2*25+3*5+4=69; f'(5)=4*5+3=23; secant=23+2*.5=24.
        evidence_map['assertions'] = [{'claim_id': 'claim1', 'scene_id': 'timing', 'kind': 'quadratic_derivative',
            'output': output, 'expected': expected, 'unit': 'dimensionless'} for output, expected in [('value', 69), ('derivative', 23), ('secant', 24)]]
        _, findings = check_map(definition, evidence_map, self.course.pk)
        self.assertFalse(any(f['code'] == 'mathematical_assertion' for f in findings))
        evidence_map['assertions'][1]['expected'] = -23
        _, findings = check_map(definition, evidence_map, self.course.pk)
        self.assertTrue(any(f['code'] == 'mathematical_assertion' for f in findings))
        definition['scenes'][0]['model']['inputs']['h'] = 0
        with self.assertRaisesRegex(ValueError, 'h magnitude'):
            check_map(definition, evidence_map, self.course.pk)

    def test_exact_equation_snapshots_detect_sign_and_inequality_changes(self):
        _, evidence_map = self.draft_and_map()
        for latex in ('[t_e+t_s,t_e+t_h]', '[t_e-t_s,t_e-t_h]', 't_e \\leq t_s', 't_e \\geq t_s'):
            changed = copy.deepcopy(evidence_map)
            changed['equations'][0]['latex'] = latex
            _, findings = check_map(self.definition, changed, self.course.pk)
            self.assertTrue(any(f['code'] == 'equation_changed' for f in findings))
        evidence_map['equations'] = []
        _, findings = check_map(self.definition, evidence_map, self.course.pk)
        self.assertTrue(any(f['code'] == 'missing_equation' for f in findings))

    def test_foreign_anchor_unresolved_claim_and_prerequisite_coverage(self):
        _, evidence_map = self.draft_and_map()
        for mutation, code in ((lambda d, m: m['claims'][0]['anchors'][0].update(content_revision_id=9999), 'invalid_anchor'),
                               (lambda d, m: d['plan']['claims'][0].update(kind='unresolved'), 'unresolved_claim'),
                               (lambda d, m: m.update(prerequisites=[]), 'missing_prerequisite'),
                               (lambda d, m: m.update(claims=[]), 'missing_claim')):
            definition, mapping = copy.deepcopy(self.definition), copy.deepcopy(evidence_map)
            mutation(definition, mapping)
            _, findings = check_map(definition, mapping, self.course.pk)
            self.assertTrue(any(f['code'] == code for f in findings))

    def test_graph_endpoints_cycles_and_contradictions_require_correction(self):
        draft, evidence_map = self.draft_and_map()
        definition = copy.deepcopy(self.definition)
        definition['plan']['claims'].append(definition['plan']['claims'][0] | {'id': 'claim2'})
        definition['segments'][0]['claim_ids'].append('claim2')
        evidence_map['claims'].append(copy.deepcopy(evidence_map['claims'][0]) | {'claim_id': 'claim2'})
        evidence_map['relations'] = [{'type': 'contradicts', 'from_claim_id': 'claim1', 'to_claim_id': 'claim2'}]
        _, findings = check_map(definition, evidence_map, self.course.pk)
        self.assertTrue(any(f['code'] == 'contradiction' and f['severity'] == 'blocking' for f in findings))
        evidence_map['relations'] = [{'type': 'requires', 'from_claim_id': a, 'to_claim_id': b} for a, b in [('claim1', 'claim2'), ('claim2', 'claim1')]]
        _, findings = check_map(definition, evidence_map, self.course.pk)
        self.assertTrue(any(f['code'] == 'dependency_cycle' for f in findings))
        evidence_map['relations'][0]['to_claim_id'] = 'missing'
        with self.assertRaisesRegex(ValueError, 'endpoints'):
            check_map(definition, evidence_map, self.course.pk)

    def test_authored_installer_never_fabricates_human_review_or_queues(self):
        from .management.commands.install_live_examples import install_definition
        result = install_definition(self.course, self.definition)
        self.assertIsNone(result['job_id'])
        self.assertEqual(result['review_status'], 'needs_human_review')
        self.assertFalse(EvidenceReview.objects.exists())
        self.assertFalse(self.lesson.jobs.exists())

    def test_historical_revision_readable_without_evidence_backfill(self):
        revision = Revision.objects.create(lesson=self.lesson, number=13, format='live_scene_v1', spec=None,
            live_definition=self.definition, live_manifest={'version': 1, 'historical': True}, teaching_plan=self.definition['plan'])
        response = live_views.revision(self.factory.get('/'), revision.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['live_manifest'], {'version': 1, 'historical': True})
        self.assertFalse(EvidenceSnapshot.objects.exists())

    def test_large_local_package_deduplicates_sources_and_discloses_omissions(self):
        from .content import current_source_digest, source_provenance
        from .content_models import ContentRevision
        from .test_live import definition_for
        Page.objects.filter(pk=self.page.pk).update(original_text='Original page text. ' * 1000)
        self.source.refresh_from_db()
        content = ContentRevision.objects.create(source=self.source, number=2,
            source_digest=current_source_digest(self.source), source_provenance=source_provenance(self.source, self.content.document),
            document=self.content.document, accepted=True, parent=self.content)
        definition = definition_for(content)
        original = definition['plan']['claims'][0]
        definition['plan']['claims'] = [original | {'id': f'claim{i}', 'text': 'Bounded candidate wording for source comparison. ' * 30} for i in range(40)]
        for segment in definition['segments']:
            segment['claim_ids'] = [claim['id'] for claim in definition['plan']['claims']]
        draft = LiveDraft.objects.create(lesson=self.lesson, definition=definition)
        snapshot = create_snapshot(self.lesson, draft, proposed_map(definition, self.course.pk))
        package = local_review_package(self.lesson, draft, snapshot)
        self.assertEqual(len(package['resolved_evidence']), 1)
        self.assertEqual(len(package['resolved_anchors']), 80)
        self.assertEqual(len(package['candidate']['claims']), 40)
        self.assertTrue(package['resolved_evidence'][0]['original_page_excerpt_truncated'])
        self.assertTrue(package['coverage']['omitted_candidate']['claims'])
        self.assertTrue(package['coverage']['omitted_anchor_indexes'])
        self.assertLess(len(package['prompt']), 105000)
        self.assertEqual(len(package['prompt_metadata']['request_sha256']), 64)

    def test_new_human_decision_changes_cache_identity_and_manifest(self):
        first = self.compiled()
        draft = LiveDraft.objects.get(lesson=self.lesson)
        snapshot = latest_snapshot(self.lesson, draft)
        body = self.review_body(draft, snapshot)
        human_review(self.lesson, draft, snapshot, 'approve', body['resolutions'], 'A distinct synthetic human decision.')
        second = self.compiled()
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(first.live_manifest['evidence']['snapshot_id'], snapshot.pk)
        self.assertNotEqual(first.live_manifest['evidence']['review_id'], second.live_manifest['evidence']['review_id'])
        self.assertFalse(second.live_manifest['evidence']['scientific_correctness_verified'])
        self.assertEqual(self.speech.call_count, 2)
