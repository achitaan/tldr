"""Shorts API, evidence and measured compilation regressions."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import wave

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from . import test_live as fixtures
from .models import Job
from .shorts import (background_data, compile_job, export_job, install_independent_reference_review,
                     resolve_short_export, revision_envelope, shuffle as shuffle_short,
                     verify_short_bundle)
from .shorts_models import BackgroundAsset, ShortDraft, ShortRevision, ShortSeries


class ShortsTests(TestCase):
    setUp = fixtures.LiveTests.setUp

    def setUp(self):
        fixtures.LiveTests.setUp(self)
        footage = b'locally registered test footage'
        self.background = BackgroundAsset(
            course=self.course, title='Fixture footage', creator='Fixture creator',
            source_url='https://example.invalid/source', license_name='Test fixture license',
            license_url='https://example.invalid/license', sha256=hashlib.sha256(footage).hexdigest(),
            width=1920, height=1080, duration_seconds=180,
        )
        self.background.file.save('fixture.mp4', ContentFile(footage), save=True)
        self.series = ShortSeries.objects.create(
            course=self.course, title='Timing series', source_revision_ids=[self.content.pk],
        )
        self.short = ShortDraft.objects.create(
            series=self.series, order=1, title='Stable around the edge',
            concept='Explain the stable interval.', definition=self.definition,
            background=self.background,
        )

    def test_text_cards_bind_equations_and_reject_numeric_overrides(self):
        from .live import evaluate_model, validate_definition
        definition = copy.deepcopy(self.definition)
        card = {'kind':'text_card', 'version':1, 'inputs':{'text':'The required interval.', 'latex':'[t_e-t_s,t_e+t_h]'}}
        definition['scenes'][0]['model'] = card
        definition['scenes'][0]['object_ids'] = ['card']
        for segment in definition['segments']:
            segment['visual'] = {'focus':'card','reveal':['card'],'transition_seconds':0}
        self.assertEqual(validate_definition(definition, self.course.pk)['scenes'][0]['model']['kind'], 'text_card')
        self.assertEqual(evaluate_model(card)['units'], 'text')
        with self.assertRaises(ValueError):
            evaluate_model(card, {'x':1})
        definition['scenes'][0]['model']['inputs']['latex'] = 'invented = equation'
        with self.assertRaisesRegex(ValueError, 'canonical'):
            validate_definition(definition, self.course.pk)

    def test_delayed_session_position_cannot_erase_watched_markers(self):
        revision = ShortRevision.objects.create(short=self.short, number=1, title='Short', definition=self.definition, manifest={'duration_seconds':60})
        endpoint = f'/api/short-series/{self.series.pk}/session/'
        first = self.client.put(endpoint, {'short_revision_id':revision.pk,'time_seconds':60,'watched_revision_ids':[revision.pk]}, content_type='application/json')
        self.assertEqual(first.status_code, 200)
        delayed = self.client.put(endpoint, {'short_revision_id':revision.pk,'time_seconds':20,'watched_revision_ids':[]}, content_type='application/json')
        self.assertEqual(delayed.status_code, 200)
        self.assertEqual(delayed.json()['watched_revision_ids'], [revision.pk])

    def test_plans_leave_out_blocks_that_approval_would_refuse(self):
        from .shorts import propose_job
        document = copy.deepcopy(self.content.document)
        good = document['blocks'][0]
        flagged = {**copy.deepcopy(good), 'id': 'flagged', 'issues': ['Compare every symbol with the source.']}
        job = Job.objects.create(course=self.course, kind='short_propose', status='running',
                                 payload={'goal': 'Explain it', 'content_revision_ids': [self.content.pk]})

        def store(*blocks):
            type(self.content).objects.filter(pk=self.content.pk).update(document={**document, 'blocks': list(blocks)})
        prompts = []

        def capture(prompt, **_):
            prompts.append(prompt)
            raise ValueError('stop')
        with patch('study.provider.generate_json', side_effect=capture), \
                patch('study.content.verify_source_provenance', return_value=[]):
            store(good, flagged)
            with self.assertRaisesRegex(ValueError, 'stop'):
                propose_job(job)
            sent = json.loads(prompts[0])['accepted_content'][0]['document']['blocks']
            self.assertEqual([block['id'] for block in sent], [good['id']])
            store(flagged)
            with self.assertRaisesRegex(ValueError, 'no accepted blocks'):
                propose_job(job)
        self.assertEqual(len(prompts), 1)

    def test_a_short_without_footage_gets_a_generated_background(self):
        from .shorts import ensure_background, pick_background
        BackgroundAsset.objects.all().delete()
        self.short.refresh_from_db()
        self.assertIsNone(self.short.background)
        self.approve()
        response = self.client.post(f'/api/shorts/{self.short.pk}/compile/', content_type='application/json')
        self.assertEqual(response.status_code, 202, response.content)
        ensure_background(self.short, lambda: False)
        self.short.refresh_from_db()
        chosen = self.short.background
        self.assertGreaterEqual(background_data(chosen, 60)['duration_seconds'], 5)
        self.assertEqual(chosen.creator, 'TLDR generated background')
        shuffled, _ = shuffle_short(self.short)
        self.assertNotEqual(shuffled.background_id, chosen.pk)
        # Registered footage wins as soon as there is some.
        footage = BackgroundAsset.objects.create(
            course=self.course, title='Clip', creator='Someone', source_url='https://example.invalid/a',
            license_name='CC BY', license_url='https://example.invalid/b', file='clip.mp4', sha256='0' * 64,
            width=1280, height=720, duration_seconds=30)
        self.assertEqual(pick_background(self.course.pk), footage)

    def test_long_narration_is_captioned_in_short_measured_phrases(self):
        from .shorts import caption_phrases
        first = 'Glycolysis splits glucose.'
        text = first + ' ' + 'It yields two molecules of ATP and two of NADH before the citric acid cycle begins in the matrix.'
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / 'narration.wav'
            (Path(folder) / 'speechmarks.json').write_text(json.dumps({'marks': [
                {'seconds': 0, 'character_position': 0, 'character_count': len(first), 'text': first},
                {'seconds': 2.5, 'character_position': len(first) + 1, 'character_count': 9, 'text': 'It'},
            ]}))
            phrases = caption_phrases(text, audio, 10, 20)
        self.assertEqual(phrases[0], {'text': first, 'start_seconds': 10, 'end_seconds': 12.5})
        self.assertEqual(' '.join(item['text'] for item in phrases), text)
        self.assertTrue(all(len(item['text']) <= 70 for item in phrases))
        self.assertEqual(phrases[-1]['end_seconds'], 20)
        for before, after in zip(phrases, phrases[1:]):
            self.assertEqual(before['end_seconds'], after['start_seconds'])

    def approve(self):
        response = self.client.post(f'/api/shorts/{self.short.pk}/review/', {
            'version': self.short.version, 'decision': 'approve',
            'note': 'Synthetic human fixture review against the preserved source.',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.short.refresh_from_db()
        return self.short

    def test_optimistic_write_invalidates_exact_human_review_snapshot(self):
        self.approve()
        snapshot = copy.deepcopy(self.short.review_snapshot)
        self.assertEqual(snapshot['definition_hash'], self.short.review_snapshot['definition_hash'])
        self.assertEqual(snapshot['reviewer_type'], 'human')
        changed = copy.deepcopy(self.definition)
        changed['title'] = 'A revised title'
        response = self.client.put(f'/api/shorts/{self.short.pk}/', {
            'version': 1, 'definition': changed, 'title': 'A revised title',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['version'], 2)
        self.assertEqual(response.json()['review']['decision'], '')
        conflict = self.client.put(f'/api/shorts/{self.short.pk}/', {
            'version': 1, 'definition': changed,
        }, content_type='application/json')
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()['current_version'], 2)
        compile_response = self.client.post(f'/api/shorts/{self.short.pk}/compile/', {}, content_type='application/json')
        self.assertEqual(compile_response.status_code, 400)

    def test_disabled_provider_rejects_proposal_without_job_or_network(self):
        # Synthetic fixture content only; no credentials or network access.
        import os
        before = Job.objects.filter(kind='short_propose').count()
        with patch.dict(os.environ, {}, clear=True), \
             patch('study.provider.requests.Session', side_effect=AssertionError('Network must not start')) as network:
            response = self.client.post(f'/api/courses/{self.course.pk}/short-series/propose/', {
                'content_revision_ids': [self.content.pk], 'goal': 'Explain the synthetic timing fixture.',
            }, content_type='application/json')
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()['configuration']['generation_enabled'])
        self.assertEqual(Job.objects.filter(kind='short_propose').count(), before)
        network.assert_not_called()

    def test_provider_cannot_self_approve_a_proposal(self):
        pending = copy.deepcopy(self.definition)
        pending['plan']['claims'][0]['review'] = 'accepted'
        pending['segments'][0]['review'] = 'accepted'
        job = Job.objects.create(
            course=self.course, kind='short_propose', status='running',
            payload={'content_revision_ids': [self.content.pk], 'parent_revision_id': None, 'goal': 'Explain timing'},
        )
        from .shorts import propose_job
        generated = {'title': 'Generated series', 'parts': [{
            'title': 'Generated part', 'concept': 'Timing concept', 'definition': pending,
        }]}
        with patch('study.provider.generate_json', return_value=generated) as provider:
            result, _ = propose_job(job)
        prompt = provider.call_args.args[0]
        self.assertIn('definition_template', prompt)
        self.assertIn('timing_interval', prompt)
        self.assertIn('quadratic_derivative', prompt)
        self.assertIn(f'"content_revision_id":{self.content.pk}', prompt)
        proposed = ShortDraft.objects.get(pk=result['pending_topics'][0]['short_id'])
        self.assertEqual(proposed.definition['plan']['claims'][0]['review'], 'pending')
        self.assertTrue(all(segment['review'] == 'pending' for segment in proposed.definition['segments']))
        self.assertEqual(proposed.review_decision, '')
        self.assertEqual(result['pending_topics'][0]['status'], 'pending_review')

    def test_review_fingerprint_detects_source_change_before_narration(self):
        self.approve()
        self.page.original_text = 'The original source bytes changed.'
        self.page.save(update_fields=['original_text'])
        job = Job.objects.create(
            course=self.course, kind='short_compile', status='running',
            payload={'short_id': self.short.pk, 'version': self.short.version},
        )
        with patch('study.shorts._narrate', side_effect=AssertionError('Narration must not start')):
            with self.assertRaisesRegex(ValueError, 'source digest|changed|integrity'):
                compile_job(job)
        self.assertFalse(self.short.revisions.exists())

    def test_measured_sixty_second_compile_is_immutable_and_caption_aligned(self):
        self.approve()
        voice = {'engine': 'mock', 'voice': 'Fixture', 'rate': 0, 'sample_rate': 16000, 'channels': 1, 'sample_width': 2, 'helper_sha256': 'fixture'}
        cache_files = []

        def narrate(segment, _voice, cache, cancelled):
            folder = cache / segment['id']
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / 'narration.wav'
            with wave.open(str(path), 'wb') as stream:
                stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(16000)
                stream.writeframes(b'\0\0' * (30 * 16000))
            cache_files.append(path)
            return path, 30 * 16000, segment['id'] + '-hash', False

        job = Job.objects.create(
            course=self.course, kind='short_compile', status='running',
            payload={'short_id': self.short.pk, 'version': self.short.version},
        )
        with patch('study.shorts.speech_settings', return_value=voice), patch('study.shorts._narrate', side_effect=narrate):
            result, _ = compile_job(job)
        revision = ShortRevision.objects.get(pk=result['short_revision_id'])
        self.assertEqual(revision.manifest['duration_seconds'], 60)
        self.assertEqual(
            [(item['start_seconds'], item['end_seconds']) for item in revision.manifest['caption_phrases']],
            [(0, 30), (30, 60)],
        )
        self.assertTrue(verify_short_bundle(revision))
        self.assertEqual(revision_envelope(revision)['video_url'], None)
        second_bytes = b'second registered gameplay clip'
        second = BackgroundAsset(
            course=self.course, title='Second fixture', creator='Fixture creator',
            source_url='https://example.invalid/source-2', license_name='Test fixture license',
            license_url='https://example.invalid/license', sha256=hashlib.sha256(second_bytes).hexdigest(),
            width=1920, height=1080, duration_seconds=60,
        )
        second.file.save('fixture-2.mp4', ContentFile(second_bytes), save=True)
        _, shuffled = shuffle_short(self.short)
        self.assertNotEqual(shuffled.pk, revision.pk)
        self.assertEqual(shuffled.manifest['audio_url'], revision.manifest['audio_url'])
        audio_relative = revision.manifest['audio_url'].removeprefix('/media/')
        self.assertEqual(shuffled.manifest['asset_hashes'][audio_relative], revision.manifest['asset_hashes'][audio_relative])
        self.assertTrue(verify_short_bundle(revision))
        self.assertTrue(verify_short_bundle(shuffled))
        audio_path = Path(self.temp.name) / 'media' / audio_relative
        original_audio = audio_path.read_bytes()
        audio_path.write_bytes(b'corrupt cached narration')
        self.assertFalse(verify_short_bundle(shuffled))
        audio_path.write_bytes(original_audio)
        self.assertTrue(verify_short_bundle(shuffled))
        self.background.enabled = False
        self.background.save(update_fields=['enabled'])
        self.assertFalse(verify_short_bundle(revision))
        self.background.enabled = True
        self.background.save(update_fields=['enabled'])
        self.assertTrue(verify_short_bundle(revision))

        export = Job.objects.create(course=self.course, kind='short_export', status='running', payload={'short_revision_id': shuffled.pk})
        def fake_run(command, **kwargs):
            if str(command[1]).endswith('export-short.mjs'):
                request = json.loads(Path(command[2]).read_text(encoding='utf-8'))
                Path(request['output']).write_bytes(b'mocked shuffled portrait mp4')
        metadata = {'duration_seconds': 60.0, 'fps': 30.0, 'frames': 1800, 'width': 1080, 'height': 1920}
        with patch('study.rendering.renderer._run', side_effect=fake_run), \
             patch('study.rendering.renderer.ffmpeg_path', return_value='ffmpeg'), \
             patch('study.shorts.shutil.which', return_value='node'), \
             patch('study.shorts.inspect_short_export', return_value=metadata):
            exported, _ = export_job(export)
        export.status = 'complete'; export.result = exported; export.save(update_fields=['status', 'result'])
        self.assertEqual(resolve_short_export(shuffled.pk)['sha256'], exported['sha256'])
        revision.title = 'Mutation'
        with self.assertRaisesRegex(ValueError, 'immutable'):
            revision.save()

    def test_compile_rejects_narration_outside_sixty_to_ninety_seconds(self):
        self.approve()
        voice = {'engine': 'mock', 'voice': 'Fixture', 'rate': 0, 'sample_rate': 16000, 'channels': 1, 'sample_width': 2, 'helper_sha256': 'fixture'}

        def too_short(segment, _voice, cache, cancelled):
            path = cache / (segment['id'] + '.wav')
            cache.mkdir(parents=True, exist_ok=True)
            with wave.open(str(path), 'wb') as stream:
                stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(16000)
                stream.writeframes(b'\0\0' * (10 * 16000))
            return path, 10 * 16000, segment['id'], False

        job = Job.objects.create(course=self.course, kind='short_compile', status='running', payload={'short_id': self.short.pk, 'version': 1})
        with patch('study.shorts.speech_settings', return_value=voice), patch('study.shorts._narrate', side_effect=too_short):
            with self.assertRaisesRegex(ValueError, '60 to 90'):
                compile_job(job)
        self.assertFalse(self.short.revisions.exists())

    def test_export_resolver_is_course_scoped_and_hash_verified(self):
        self.approve()
        manifest = {
            'format': 'short_v1', 'width': 1080, 'height': 1920, 'fps': 30,
            'duration_seconds': 60, 'definition_hash': 'x', 'segments': [],
            'caption_phrases': [], 'background': {'asset_id': self.background.pk}, 'export': None, 'asset_hashes': {},
            'evidence': self.short.review_snapshot,
        }
        revision = ShortRevision.objects.create(
            short=self.short, number=1, title=self.short.title,
            definition=self.definition, manifest=manifest,
        )
        export = Path(self.temp.name) / 'media' / 'short_exports' / 'fixture.mp4'
        export.parent.mkdir(parents=True, exist_ok=True)
        export.write_bytes(b'verified export')
        digest = hashlib.sha256(export.read_bytes()).hexdigest()
        Job.objects.create(
            course=self.course, kind='short_export', status='complete',
            payload={'short_revision_id': revision.pk},
            result={'video_url': '/media/short_exports/fixture.mp4', 'sha256': digest},
        )
        resolved = resolve_short_export(revision.pk)
        self.assertEqual((resolved['path'], resolved['sha256'], resolved['course_id']), (export, digest, self.course.pk))
        export.write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError, 'integrity'):
            resolve_short_export(revision.pk)

    def test_export_job_uses_local_runner_and_publishes_only_verified_output(self):
        self.approve()
        manifest = {
            'format': 'short_v1', 'width': 1080, 'height': 1920, 'fps': 30,
            'duration_seconds': 60, 'definition_hash': 'fixture',
            'segments': [{'id': 'explain', 'start_seconds': 0, 'end_seconds': 60}],
            'caption_phrases': [{'text': 'fixture', 'start_seconds': 0, 'end_seconds': 60}],
            'background': background_data(self.background, 60),
            'export': None, 'asset_hashes': {},
            'evidence': self.short.review_snapshot,
        }
        bundle = Path(self.temp.name) / 'media' / 'shorts' / 'fixture'
        bundle.mkdir(parents=True, exist_ok=True)
        for name, content in [('narration.wav', None), ('captions.vtt', b'WEBVTT\n'), ('transcript.txt', b'fixture\n')]:
            path = bundle / name
            if name == 'narration.wav':
                with wave.open(str(path), 'wb') as stream:
                    stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(16000)
                    stream.writeframes(b'\0\0' * (60 * 16000))
            else:
                path.write_bytes(content)
            relative = path.relative_to(Path(self.temp.name) / 'media').as_posix()
            manifest[{'narration.wav': 'audio_url', 'captions.vtt': 'captions_url', 'transcript.txt': 'transcript_url'}[name]] = '/media/' + relative
            manifest['asset_hashes'][relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        (bundle / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        revision = ShortRevision.objects.create(short=self.short, number=1, title=self.short.title, definition=self.definition, manifest=manifest)
        job = Job.objects.create(course=self.course, kind='short_export', status='running', payload={'short_revision_id': revision.pk})

        def fake_run(command, **kwargs):
            if str(command[1]).endswith('export-short.mjs'):
                request = json.loads(Path(command[2]).read_text(encoding='utf-8'))
                Path(request['output']).write_bytes(b'mocked fully decoded portrait mp4')

        metadata = {'duration_seconds': 60.0, 'fps': 30.0, 'frames': 1800, 'width': 1080, 'height': 1920}
        with patch('study.rendering.renderer._run', side_effect=fake_run) as runner, \
             patch('study.rendering.renderer.ffmpeg_path', return_value='ffmpeg'), \
             patch('study.shorts.shutil.which', return_value='node'), \
             patch('study.shorts.inspect_short_export', return_value=metadata):
            result, _ = export_job(job)
        self.assertEqual(runner.call_count, 2)
        self.assertFalse(result['cached'])
        with patch('study.rendering.renderer._run', side_effect=AssertionError('Valid cache must not render')), \
             patch('study.rendering.renderer.ffmpeg_path', return_value='ffmpeg'), \
             patch('study.shorts.shutil.which', return_value='node'), \
             patch('study.shorts.inspect_short_export', return_value=metadata):
            cached, _ = export_job(job)
        self.assertTrue(cached['cached'])
        from .shorts import _local_media
        _local_media(result['video_url']).write_bytes(b'corrupted export cache')
        with patch('study.rendering.renderer._run', side_effect=fake_run) as repair, \
             patch('study.rendering.renderer.ffmpeg_path', return_value='ffmpeg'), \
             patch('study.shorts.shutil.which', return_value='node'), \
             patch('study.shorts.inspect_short_export', return_value=metadata):
            result, _ = export_job(job)
        self.assertFalse(result['cached'])
        self.assertEqual(repair.call_count, 2)
        job.status = 'complete'; job.result = result; job.save(update_fields=['status', 'result'])
        self.assertEqual(resolve_short_export(revision.pk)['sha256'], result['sha256'])

    def test_independent_reference_review_is_truthful_and_cannot_publish_to_youtube(self):
        install_independent_reference_review(
            self.short, 1, 'Independent fixture review; no human listening claimed.',
            reviewer='fresh-review-agent', review_artifact_sha256='a' * 64,
        )
        self.short.refresh_from_db()
        self.assertEqual(self.short.review_snapshot['reviewer_type'], 'independent_reference')
        manifest = {
            'format': 'short_v1', 'width': 1080, 'height': 1920, 'fps': 30,
            'duration_seconds': 60, 'definition_hash': 'fixture', 'segments': [],
            'caption_phrases': [], 'background': {'asset_id': self.background.pk}, 'export': None, 'asset_hashes': {},
            'evidence': self.short.review_snapshot,
        }
        revision = ShortRevision.objects.create(short=self.short, number=1, title=self.short.title, definition=self.definition, manifest=manifest)
        movie = Path(self.temp.name) / 'media' / 'short_exports' / 'reference.mp4'
        movie.parent.mkdir(parents=True, exist_ok=True); movie.write_bytes(b'offline reference')
        digest = hashlib.sha256(movie.read_bytes()).hexdigest()
        Job.objects.create(course=self.course, kind='short_export', status='complete', payload={'short_revision_id': revision.pk},
                           result={'video_url': '/media/short_exports/reference.mp4', 'sha256': digest})
        with self.assertRaisesRegex(ValueError, 'explicit human review'):
            resolve_short_export(revision.pk)
