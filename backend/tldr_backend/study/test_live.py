"""Analytical model and API/compiler checks. Speech is explicitly mocked here."""
import copy
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import wave

from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory

from .content_models import ContentRevision
from .content import current_source_digest, source_provenance
from .live import (canonical_hash, compile_job, contextual_material, evaluate_model,
                   generate_job, segment_at, validate_definition, validate_live_context, verify_bundle)
from .live_models import LiveDraft, PracticeAttempt
from .models import Course, Job, Lesson, Page, Revision, Source
from . import live_views


def definition_for(content):
    return {'version': 1, 'title': 'Setup and hold', 'purpose': 'short_example', 'style_version': 1,
        'content_refs': [{'content_revision_id': content.pk, 'block_ids': ['equation1'], 'equation_ids': ['equation1']}],
        'plan': {'version': 2, 'goal': 'Explain the stable interval.', 'prerequisites': ['Read a timing diagram.'],
                 'glossary': [{'term': 'setup', 'meaning': 'Time before the sampling edge.'}],
                 'claims': [{'id': 'claim1', 'text': 'Chosen numerical values are illustrative.', 'kind': 'illustrative', 'content_revision_ids': [content.pk], 'review': 'accepted'}]},
        'scenes': [{'id': 'timing', 'title': 'Required interval',
                    'model': {'kind': 'timing_interval', 'version': 1, 'inputs': {'edge_ps': 1000, 'setup_ps': 200, 'hold_ps': 100, 'valid_from_ps': 800, 'valid_until_ps': 1100}},
                    'assumptions': ['Illustrative values; one sampling edge.'], 'object_ids': ['window', 'edge', 'margins', 'status'], 'equation_ids': ['equation1']}],
        'segments': [{'id': 'explain', 'scene_id': 'timing', 'text': 'Data stays stable across the sampling edge.',
                      'claim_ids': ['claim1'], 'equation_ids': ['equation1'],
                      'visual': {'focus': 'window', 'reveal': ['window'], 'transition_seconds': 0.25}, 'pronunciations': [], 'review': 'accepted'},
                     {'id': 'conclude', 'scene_id': 'timing', 'text': 'Equality satisfies this illustrative timing constraint.',
                      'claim_ids': ['claim1'], 'equation_ids': ['equation1'],
                      'visual': {'focus': 'status', 'reveal': ['window', 'edge', 'margins', 'status'], 'transition_seconds': 0.5}, 'pronunciations': [], 'review': 'accepted'}],
        'practice': [], 'bindings': [{'content_revision_id': content.pk, 'block_id': 'equation1', 'segment_id': 'explain'}]}


def mocked_speech(text, folder, cancelled):
    """Synthetic PCM test artifact, NOT a narration quality or provider test."""
    folder.mkdir(parents=True, exist_ok=True)
    frames = 16000 if text.startswith('Data') else 24000
    with wave.open(str(folder / 'narration.wav'), 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b'\0\0' * frames)
    (folder / 'speechmarks.json').write_text(json.dumps({'voice': 'Mocked voice', 'marks': []}), encoding='utf-8')
    return frames / 16000


class LiveTests(TestCase):
    def test_live_narration_uses_the_linux_voice(self):
        self.voice_patch.stop()
        from .live import speech_settings
        try:
            with patch('study.rendering.renderer.speech_engine', return_value='espeak-ng'):
                self.assertEqual(speech_settings()['voice'], 'espeak-ng en-us')
            with patch('study.rendering.renderer.speech_engine', return_value=None), \
                    self.assertRaisesRegex(ValueError, 'Install espeak-ng'):
                speech_settings()
        finally:
            self.voice_patch.start()

    def test_absent_draft_has_a_valid_json_null_body(self):
        lesson = Lesson.objects.create(course=Course.objects.create(name='No draft'), title='Legacy')
        response = self.client.get(f'/api/lessons/{lesson.id}/live-draft/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'null')
        self.assertIsNone(response.json())

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.override = override_settings(DATA_ROOT=root, MEDIA_ROOT=root / 'media')
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.course = Course.objects.create(name='Timing')
        self.source = Source.objects.create(course=self.course, title='Timing notes', kind='text', digest='a' * 64)
        self.page = Page.objects.create(source=self.source, number=1, text='Data must remain stable around the edge.', original_text='Data must remain stable around the edge.')
        document = {'version': 1, 'title': 'Notes', 'blocks': [{'id': 'equation1', 'kind': 'equation',
            'page_id': self.page.pk, 'raw': 'required interval', 'provenance': 'manual', 'review': 'accepted', 'issues': [],
            'latex': '[t_e-t_s,t_e+t_h]', 'label': 'Required interval'}]}
        self.content = ContentRevision.objects.create(source=self.source, number=1, source_digest=current_source_digest(self.source),
            source_provenance=source_provenance(self.source, document), accepted=True, document=document)
        self.lesson = Lesson.objects.create(course=self.course, title='Timing')
        self.definition = definition_for(self.content)
        self.factory = APIRequestFactory()
        voice = {'engine': 'mock', 'voice': 'Mocked voice', 'rate': 0, 'sample_rate': 16000, 'channels': 1, 'sample_width': 2, 'helper_sha256': 'test'}
        self.voice_patch = patch('study.live.speech_settings', return_value=voice)
        self.voice_patch.start()
        self.addCleanup(self.voice_patch.stop)
        self.speech_patch = patch('study.rendering.renderer._speak', side_effect=mocked_speech)
        self.speech = self.speech_patch.start()
        self.addCleanup(self.speech_patch.stop)

    def approve_fixture(self, definition=None):
        """Synthetic human decisions exercise the real gate; never used in production."""
        from .evidence import create_snapshot, human_review, latest_snapshot, proposed_map
        definition = definition or self.definition
        draft = LiveDraft.objects.filter(lesson=self.lesson).first()
        if draft is None:
            draft = LiveDraft.objects.create(lesson=self.lesson, definition=definition)
        elif draft.definition != definition:
            draft.definition = copy.deepcopy(definition)
            draft.version += 1
            draft.save()
        snapshot = latest_snapshot(self.lesson, draft)
        if snapshot is None:
            evidence_map = proposed_map(definition, self.course.pk)
            evidence_map['prerequisites'] = [{'prerequisite_index': i, 'claim_ids': [definition['plan']['claims'][0]['id']],
                'rationale': 'Synthetic fixture: this knowledge is explicitly assumed.'} for i in range(len(definition['plan']['prerequisites']))]
            for claim in evidence_map['claims']:
                claim['derivation'] = 'Synthetic fixture derivation for explicit review.'
            snapshot = create_snapshot(self.lesson, draft, evidence_map)
            human_review(self.lesson, draft, snapshot, 'approve',
                         [{'finding_id': f['id'], 'rationale': 'Synthetic human test decision; original comparison represented by fixture.'}
                          for f in snapshot.findings if f['severity'] == 'human'], 'Synthetic test review, not a real content endorsement.')
        return draft

    def job(self, definition=None):
        from .evidence import publication_gate
        draft = self.approve_fixture(definition)
        identity = publication_gate(self.lesson, draft.definition, draft.version)
        return Job.objects.create(course=self.course, lesson=self.lesson, kind='live_compile', status='running',
                                  payload={'draft_version': draft.version, 'definition': draft.definition, 'evidence': identity})

    def compiled(self, definition=None):
        result, _ = compile_job(self.job(definition))
        return Revision.objects.get(pk=result['revision_id'])

    def test_exact_setup_hold_equalities_and_one_ps_failures(self):
        model = self.definition['scenes'][0]['model']
        result = evaluate_model(model)
        # Analytical closed interval [1000-200,1000+100]=[800,1100].
        self.assertEqual((result['required_start_ps'], result['required_end_ps']), (800, 1100))
        self.assertEqual((result['setup_margin_ps'], result['hold_margin_ps']), (0, 0))
        self.assertTrue(result['passes'])
        self.assertFalse(evaluate_model(model, {'valid_from_ps': 801})['passes'])
        self.assertFalse(evaluate_model(model, {'valid_until_ps': 1099})['passes'])
        for overrides in ({'edge_ps': 1.5}, {'edge_ps': True}, {'setup_ps': 1001}, {'valid_until_ps': 799}, {'unknown': 2}, {'hold_ps': 1_000_000_001}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                evaluate_model(model, overrides)

    def test_quadratic_analytical_values_and_difference_convergence(self):
        model = {'kind': 'quadratic_derivative', 'version': 1, 'inputs': {'a': 2, 'b': 3, 'c': 4, 'x': 5, 'h': 0.5}}
        result = evaluate_model(model)
        # f(5)=2*25+15+4=69; f'(5)=4*5+3=23; secant=23+2*.5=24.
        self.assertEqual((result['value'], result['derivative'], result['secant']), (69, 23, 24))
        # Quadratic forward-difference error a*h halves when h halves (order one).
        smaller = evaluate_model(model, {'h': 0.25})
        self.assertEqual(result['secant'] - result['derivative'], 2 * (smaller['secant'] - smaller['derivative']))
        self.assertEqual(evaluate_model(model, {'h': -0.5})['secant'], 22)
        for bad in (0, float('nan'), float('inf'), 0.0000001, 1001, True):
            with self.subTest(h=bad), self.assertRaises(ValueError):
                evaluate_model(model, {'h': bad})

    def test_closed_definition_and_critical_review_requirements(self):
        self.assertEqual(validate_definition(self.definition, self.course.pk), self.definition)
        modifications = [lambda d: d.update(code='alert(1)'), lambda d: d['scenes'][0]['model']['inputs'].update(url='https://example.org'),
                         lambda d: d['segments'][0].update(equation_ids=['invented']), lambda d: d['segments'][0].update(review='pending'),
                         lambda d: d['plan']['claims'][0].update(kind='unresolved'), lambda d: d['plan']['claims'][0].update(kind='source_supported', content_revision_ids=[]),
                         lambda d: d['bindings'][0].update(block_id='invented'), lambda d: d['segments'][0].update(scene_id=[])]
        for mutation in modifications:
            definition = copy.deepcopy(self.definition)
            mutation(definition)
            with self.assertRaises(ValueError):
                validate_definition(definition, self.course.pk)
        self.definition['segments'][0]['review'] = 'pending'
        validate_definition(self.definition, self.course.pk, require_review=False)

    def test_foreign_stale_or_uncertain_evidence_rejected(self):
        other = Course.objects.create(name='Other')
        with self.assertRaises(ValueError):
            validate_definition(self.definition, other.pk)
        newer = ContentRevision.objects.create(source=self.source, number=2, source_digest=self.content.source_digest,
                                               source_provenance=self.content.source_provenance, document=self.content.document, accepted=True, parent=self.content)
        with self.assertRaisesRegex(ValueError, 'stale'):
            validate_definition(self.definition, self.course.pk)
        validate_definition(self.definition, self.course.pk, require_current=False)
        uncertain = copy.deepcopy(newer.document)
        uncertain['blocks'][0]['issues'] = ['Ambiguous sign']
        newest = ContentRevision.objects.create(source=self.source, number=3, source_digest=self.content.source_digest,
                                                source_provenance=self.content.source_provenance, document=uncertain, accepted=True, parent=newer)
        self.definition['content_refs'][0]['content_revision_id'] = newest.pk
        self.definition['plan']['claims'][0]['content_revision_ids'] = [newest.pk]
        self.definition['bindings'][0]['content_revision_id'] = newest.pk
        with self.assertRaisesRegex(ValueError, 'review issues'):
            validate_definition(self.definition, self.course.pk)

    def test_mocked_compilation_measures_audio_and_reuses_unchanged_work(self):
        revision = self.compiled()
        manifest = revision.live_manifest
        # Synthetic fixtures have exactly 16000+24000 frames at 16000 Hz = 2.5 s.
        self.assertEqual(manifest['duration_seconds'], 2.5)
        self.assertEqual([(item['start_seconds'], item['end_seconds']) for item in manifest['segments']], [(0, 1), (1, 2.5)])
        self.assertEqual(segment_at(manifest, 1)['id'], 'conclude')
        self.assertEqual(segment_at(manifest, 2.5)['id'], 'conclude')
        self.assertTrue(verify_bundle(manifest))
        self.assertIsNone(revision.spec)
        again = self.compiled()
        self.assertEqual(again.pk, revision.pk)
        self.assertEqual(self.speech.call_count, 2)
        styled = copy.deepcopy(self.definition)
        styled['style_version'] = 2
        new_revision = self.compiled(styled)
        self.assertNotEqual(new_revision.pk, revision.pk)
        self.assertEqual(self.speech.call_count, 2)
        edited = copy.deepcopy(styled)
        edited['segments'][1]['text'] += ' The hold interval follows the edge.'
        self.compiled(edited)
        self.assertEqual(self.speech.call_count, 3)

    def test_failed_and_cancelled_compilation_publish_nothing(self):
        with patch('study.rendering.renderer._speak', side_effect=ValueError('Speech unavailable')):
            with self.assertRaisesRegex(ValueError, 'Speech unavailable'):
                compile_job(self.job())
        self.assertEqual(self.lesson.revisions.count(), 0)
        job = self.job()
        job.status = 'cancelled'
        job.save()
        with self.assertRaises(InterruptedError):
            compile_job(job)
        self.assertEqual(self.lesson.revisions.count(), 0)

    def test_dependency_changed_during_speech_prevents_publication(self):
        def speech_and_change(text, folder, cancelled):
            result = mocked_speech(text, folder, cancelled)
            Page.objects.filter(pk=self.page.pk).update(original_text='Changed original bytes')
            return result
        with patch('study.rendering.renderer._speak', side_effect=speech_and_change):
            with self.assertRaisesRegex(ValueError, 'source digest'):
                compile_job(self.job())
        self.assertEqual(self.lesson.revisions.count(), 0)

    def test_corrupt_artifact_rebuild_preserves_old_revision(self):
        revision = self.compiled()
        from django.conf import settings
        audio = settings.MEDIA_ROOT / revision.live_manifest['audio_url'].removeprefix('/media/')
        audio.write_bytes(b'broken')
        self.assertFalse(verify_bundle(revision.live_manifest))
        fresh = self.compiled()
        self.assertNotEqual(fresh.pk, revision.pk)
        self.assertTrue(verify_bundle(fresh.live_manifest))
        self.assertEqual(self.speech.call_count, 2)

    def test_draft_optimistic_lock_compile_and_failure_api(self):
        request = self.factory.post('/', {'base_version': None, 'definition': self.definition}, format='json')
        response = live_views.draft(request, self.lesson.pk)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['version'], 1)
        conflict = live_views.draft(self.factory.post('/', {'base_version': None, 'definition': self.definition}, format='json'), self.lesson.pk)
        self.assertEqual(conflict.status_code, 409)
        self.approve_fixture()
        queued = live_views.compile(self.factory.post('/', {'draft_version': 1}, format='json'), self.lesson.pk)
        self.assertEqual(queued.status_code, 202)
        job = Job.objects.get(pk=queued.data['job']['id'])
        job.status = 'running'
        job.save()
        # API draft -> queued snapshot -> compiler -> serialized saved revision.
        result, _ = compile_job(job)
        loaded = live_views.revision(self.factory.get('/'), result['revision_id'])
        self.assertEqual(loaded.status_code, 200)
        self.assertEqual(loaded.data['live_manifest']['duration_seconds'], 2.5)
        bad = copy.deepcopy(self.definition)
        bad['segments'][0]['equation_ids'] = ['foreign']
        rejected = live_views.draft(self.factory.post('/', {'base_version': 1, 'definition': bad}, format='json'), self.lesson.pk)
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(LiveDraft.objects.get(lesson=self.lesson).version, 1)

    def test_tutor_context_reconstructs_actual_branch_and_rejects_forgery(self):
        revision = self.compiled()
        context = {'version': 1, 'revision_id': revision.pk, 'scene_id': 'timing', 'time_seconds': 0.5,
                   'object_ids': ['window'], 'overrides': {'valid_from_ps': 801}, 'exploration_segment_id': 'explain'}
        checked = validate_live_context({'context': context}, self.course)
        # Required start is 800; changed valid start 801 produces exact -1 ps margin.
        self.assertEqual(checked['model_results']['setup_margin_ps'], -1)
        self.assertFalse(checked['model_results']['passes'])
        evidence, enriched = contextual_material(self.course.pk, checked)
        self.assertEqual(evidence[0]['text'], self.page.text)
        self.assertEqual(enriched['accepted_content_blocks'][0]['block']['id'], 'equation1')
        from rest_framework.exceptions import ValidationError
        for changed in (context | {'model_results': {'passes': True}}, context | {'overrides': {'bad': 1}},
                        context | {'exploration_segment_id': 'conclude'}, context | {'scene_id': 'foreign'}, context | {'time_seconds': 3}):
            with self.assertRaises(ValidationError):
                validate_live_context({'context': changed}, self.course)

    def test_sessions_and_optional_practice_attempts(self):
        definition = copy.deepcopy(self.definition)
        definition['practice'] = [{'id': 'predict', 'segment_id': 'conclude', 'question': 'Does equality pass?', 'answer': 'Yes', 'hints': ['Consider closed intervals.'], 'hidden_objects': ['margins', 'status']}]
        revision = self.compiled(definition)
        saved = live_views.session(self.factory.put('/', {'time_seconds': 1.25, 'practice_enabled': True}, format='json'), revision.pk)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(live_views.session(self.factory.get('/'), revision.pk).data['time_seconds'], 1.25)
        invalid = live_views.session(self.factory.put('/', {'time_seconds': 999, 'practice_enabled': True}, format='json'), revision.pk)
        self.assertEqual(invalid.status_code, 400)
        for action in ('attempt', 'hint', 'reveal', 'skip'):
            response = live_views.attempts(self.factory.post('/', {'practice_id': 'predict', 'action': action, 'response': ''}, format='json'), revision.pk)
            self.assertEqual(response.status_code, 201)
            self.assertFalse(response.data['mastery_inferred'])
        self.assertEqual(PracticeAttempt.objects.filter(revision=revision).count(), 4)

    def test_generation_is_pending_proposal_with_mocked_provider(self):
        pending = copy.deepcopy(self.definition)
        pending['plan']['claims'][0]['review'] = 'pending'
        job = Job.objects.create(course=self.course, lesson=self.lesson, kind='live_generate', status='running',
                                 payload={'goal': pending['plan']['goal'], 'content_revision_ids': [self.content.pk], 'model_kind': 'timing_interval'})
        with patch('study.provider.generate_json', side_effect=[{'plan': pending['plan']}, {'definition': pending}]) as provider:
            result, _ = generate_job(job)
        self.assertEqual(provider.call_count, 2)
        import hashlib
        for index, metadata in enumerate(result['prompt_metadata']):
            self.assertEqual(metadata['request_sha256'], hashlib.sha256(provider.call_args_list[index].args[0].encode('utf-8')).hexdigest())
        self.assertEqual(result['evidence_map']['version'], 1)
        self.assertEqual(result['definition']['segments'][0]['review'], 'pending')
        self.assertFalse(result['coverage']['scientific_correctness_verified'])
        self.assertEqual(self.lesson.revisions.count(), 0)
        self.assertFalse(LiveDraft.objects.filter(lesson=self.lesson).exists())

    def test_malformed_plan_stops_before_second_mocked_provider_call(self):
        job = Job.objects.create(course=self.course, lesson=self.lesson, kind='live_generate', status='running',
                                 payload={'goal': 'Explain timing', 'content_revision_ids': [self.content.pk], 'model_kind': 'timing_interval'})
        with patch('study.provider.generate_json', return_value={'plan': {'goal': 'A different goal'}}) as provider:
            with self.assertRaisesRegex(ValueError, 'requested goal'):
                generate_job(job)
        self.assertEqual(provider.call_count, 1)
        self.assertFalse(LiveDraft.objects.filter(lesson=self.lesson).exists())

    def test_pronunciation_captions_and_transcript_match_actual_spoken_text(self):
        from django.conf import settings
        definition = copy.deepcopy(self.definition)
        definition['segments'][0]['text'] = 'Data meets the ECE setup interval.'
        definition['segments'][0]['pronunciations'] = [{'term': 'ECE', 'spoken': 'E C E'}]
        revision = self.compiled(definition)
        manifest = revision.live_manifest
        self.assertEqual(manifest['segments'][0]['text'], 'Data meets the E C E setup interval.')
        captions = (settings.MEDIA_ROOT / manifest['captions_url'].removeprefix('/media/')).read_text(encoding='utf-8')
        transcript = (settings.MEDIA_ROOT / manifest['transcript_url'].removeprefix('/media/')).read_text(encoding='utf-8')
        self.assertIn('Data meets the E C E setup interval.', captions)
        self.assertIn('Data meets the E C E setup interval.', transcript)

    def test_voice_setting_changes_invalidate_speech(self):
        first = self.compiled()
        self.voice_patch.stop()
        changed_voice = {'engine': 'mock', 'voice': 'Mocked voice', 'rate': 1, 'sample_rate': 16000, 'channels': 1, 'sample_width': 2, 'helper_sha256': 'test'}
        with patch('study.live.speech_settings', return_value=changed_voice):
            second = self.compiled()
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(self.speech.call_count, 4)

    def test_missing_source_cannot_reuse_cached_bundle(self):
        self.compiled()
        self.page.delete()
        with self.assertRaisesRegex(ValueError, 'source digest|source integrity'):
            self.compiled()
        self.assertEqual(self.lesson.revisions.count(), 1)

    def test_dependency_edits_invalidate_reviews_then_explicit_approval_succeeds(self):
        LiveDraft.objects.create(lesson=self.lesson, definition=self.definition)
        edited = copy.deepcopy(self.definition)
        edited['scenes'][0]['model']['inputs']['edge_ps'] = 1001
        saved = live_views.draft(self.factory.post('/', {'base_version': 1, 'definition': edited}, format='json'), self.lesson.pk)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.data['definition']['segments'][0]['review'], 'pending')
        self.assertEqual(saved.data['definition']['plan']['claims'][0]['review'], 'pending')
        rejected = live_views.compile(self.factory.post('/', {'draft_version': 2}, format='json'), self.lesson.pk)
        self.assertEqual(rejected.status_code, 400)
        # Same saved content with explicit accepted flags is a new review decision.
        approved = live_views.draft(self.factory.post('/', {'base_version': 2, 'definition': edited}, format='json'), self.lesson.pk)
        self.assertEqual(approved.data['definition']['segments'][0]['review'], 'accepted')
        self.approve_fixture(approved.data['definition'])
        queued = live_views.compile(self.factory.post('/', {'draft_version': 3}, format='json'), self.lesson.pk)
        self.assertEqual(queued.status_code, 202)

    def test_style_keeps_review_but_script_edits_reset_only_changed_segment(self):
        from .live import invalidate_changed_reviews
        styled = copy.deepcopy(self.definition)
        styled['style_version'] = 2
        self.assertEqual(invalidate_changed_reviews(self.definition, styled)['segments'][0]['review'], 'accepted')
        scripted = copy.deepcopy(self.definition)
        scripted['segments'][1]['text'] += ' Check both endpoints.'
        result = invalidate_changed_reviews(self.definition, scripted)
        self.assertEqual(result['segments'][0]['review'], 'accepted')
        self.assertEqual(result['segments'][1]['review'], 'pending')


    def _set_study_scope(self):
        self.source.status = 'ready'
        self.source.save(update_fields=['status'])
        self.lesson.study_scope = {'source_id': self.source.id, 'page_ids': [self.page.id], 'label': 'Selected page', 'kind': 'pages'}
        self.lesson.save(update_fields=['study_scope'])

    def test_scoped_live_generate_rejected_before_provider_or_job(self):
        self._set_study_scope()
        body = {'goal': 'Explain', 'content_revision_ids': [self.content.id], 'model_kind': 'timing_interval'}
        with patch('study.provider.generate_json') as provider:
            response = self.client.post(f'/api/lessons/{self.lesson.id}/live-generate/', body, content_type='application/json')
            self.assertEqual(response.status_code, 409)
            self.assertIn('block-level selection', response.json()['detail'])
            self.assertEqual(Job.objects.count(), 0)
            job = Job.objects.create(course=self.course, lesson=self.lesson, kind='live_generate', status='running', payload=body)
            with self.assertRaisesMessage(ValueError, 'block-level selection'):
                generate_job(job)
            provider.assert_not_called()

    def test_scoped_live_manual_draft_rejects_foreign_source_and_page_blocks(self):
        self._set_study_scope()
        path = f'/api/lessons/{self.lesson.id}/live-draft/'
        response = self.client.post(path, {'base_version': None, 'definition': self.definition}, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        foreign = Source.objects.create(course=self.course, title='Another lecture', kind='text', status='ready')
        foreign_page = Page.objects.create(source=foreign, number=1, text='Other lecture', original_text='Other lecture')
        document = copy.deepcopy(self.content.document)
        document['blocks'][0]['page_id'] = foreign_page.id
        record = ContentRevision.objects.create(source=foreign, number=1, source_digest=current_source_digest(foreign), source_provenance=source_provenance(foreign, document), accepted=True, document=document)
        response = self.client.post(path, {'base_version': 1, 'definition': definition_for(record)}, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(LiveDraft.objects.get(lesson=self.lesson).version, 1)
        other_page = Page.objects.create(source=self.source, number=2, text='Next chapter', original_text='Next chapter')
        document['blocks'][0]['page_id'] = other_page.id
        record = ContentRevision.objects.create(source=self.source, number=2, source_digest=current_source_digest(self.source), source_provenance=source_provenance(self.source, document), accepted=True, document=document)
        response = self.client.post(path, {'base_version': 1, 'definition': definition_for(record)}, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(LiveDraft.objects.get(lesson=self.lesson).version, 1)
