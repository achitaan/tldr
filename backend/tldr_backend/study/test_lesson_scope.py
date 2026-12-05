"""Offline production boundary tests for immutable lesson selections."""
import copy
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from .jobs import lesson_job, run_job
from .lesson_scope import MAX_EVIDENCE_CHARACTERS, scope_evidence
from .models import Course, Job, Lesson, Page, Region, Revision, Source


class LessonScopeTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        override = override_settings(MEDIA_ROOT=Path(self.temp.name))
        override.enable()
        self.addCleanup(override.disable)
        config = patch('study.views.configuration', return_value={'generation_enabled': True})
        config.start()
        self.addCleanup(config.stop)
        self.client = APIClient()
        self.course = Course.objects.create(name='Physics')
        self.other = Course.objects.create(name='Other')
        self.source = Source.objects.create(course=self.course, title='Book', kind='pdf', status='ready')
        self.pages = [Page.objects.create(source=self.source, number=i+1, text=f'Chapter {i+1} selected evidence.') for i in range(2)]
        self.foreign_source = Source.objects.create(course=self.course, title='Foreign', kind='text', status='ready')
        self.foreign = Page.objects.create(source=self.foreign_source, number=1, text='FOREIGN EVIDENCE MUST NOT LEAK')
        self.cross_source = Source.objects.create(course=self.other, title='Cross', kind='text', status='ready')
        self.cross = Page.objects.create(source=self.cross_source, number=1, text='CROSS COURSE SECRET')
        self.scope = self.selection([self.pages[0].id])

    def selection(self, ids, **values):
        return {'source_id': self.source.id, 'page_ids': ids, 'label': 'Chapter one', 'kind': 'chapter', **values}

    def post(self, data=None, **overrides):
        return self.client.post('/api/lessons/', data or {'course': self.course.id, 'title': 'Selected', 'prompt': 'Explain', 'target_minutes': 10, 'study_scope': self.scope, **overrides}, format='json')

    def spec(self, page=None):
        page = page or self.pages[0]
        return {'id': 'scopedLesson', 'title': 'Scoped', 'target_minutes': 10, 'learning_objectives': ['Explain selected material.'], 'chapters': [{'id': 'chapter', 'title': 'Selected', 'objective': 'Explain', 'scenes': [{'id': 'scene', 'title': 'Selected', 'objective': 'Explain', 'narration': 'Explain only selected evidence.', 'source_refs': [f'p{page.id}'], 'objects': [{'id': 'label', 'kind': 'text', 'label': 'Selected', 'text': 'Selected'}], 'steps': [{'object_ids': ['label'], 'caption': 'Inspect'}]}]}]}

    def generated(self, page=None):
        page = page or self.pages[0]
        return {'spec': self.spec(page), 'citations': [{'page_id': page.id, 'quote': page.text}]}

    def job(self, scope=None, **payload):
        scope = self.scope if scope is None else scope
        lesson = Lesson.objects.create(course=self.course, title='Scoped', study_scope=scope)
        return Job.objects.create(course=self.course, lesson=lesson, kind='lesson', status='running', payload={'prompt': 'Explain', 'target_minutes': 10, 'study_scope': copy.deepcopy(scope), **payload})

    def test_strict_scope_shape_types_and_membership(self):
        invalid = [None, [], True, {'source_id': self.source.id}, self.scope | {'extra': 1}, self.scope | {'source_id': True}, self.scope | {'source_id': str(self.source.id)}, self.scope | {'page_ids': []}, self.scope | {'page_ids': [True]}, self.scope | {'page_ids': [0]}, self.scope | {'page_ids': [str(self.pages[0].id)]}, self.scope | {'page_ids': [self.pages[0].id]*2}, self.scope | {'label': None}, self.scope | {'label': ' '}, self.scope | {'label': 'x'*241}, self.scope | {'kind': None}, self.scope | {'kind': []}, self.scope | {'kind': 'course'}, self.scope | {'page_ids': list(range(1,202))}, self.selection([self.foreign.id]), self.selection([self.cross.id]), self.selection([self.cross.id], source_id=self.cross_source.id)]
        for scope in invalid:
            with self.subTest(scope=scope):
                response = self.post(study_scope=scope)
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(Lesson.objects.exists())
        self.assertFalse(Job.objects.exists())
        self.source.status = 'queued'; self.source.save()
        self.assertEqual(self.post().status_code, 400)

    def test_two_chapters_coexist_with_normalized_frozen_scope(self):
        first = self.post(study_scope=self.scope | {'label': ' Chapter one '})
        second = self.post(study_scope=self.selection([self.pages[1].id], label='Chapter two'))
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(first.data['study_scope'], self.scope)
        self.assertEqual(Lesson.objects.count(), 2)
        for lesson in Lesson.objects.all():
            self.assertEqual(lesson.jobs.get().payload['study_scope'], lesson.study_scope)

    def test_disabled_provider_creates_no_records(self):
        with patch('study.views.configuration', return_value={'generation_enabled': False}):
            self.assertEqual(self.post().status_code, 503)
        self.assertFalse(Lesson.objects.exists())
        self.assertFalse(Job.objects.exists())

    def test_lesson_job_creation_is_atomic(self):
        with patch('study.views.Job.objects.create', side_effect=ValueError('simulated failure')):
            with self.assertRaisesMessage(ValueError, 'simulated failure'):
                self.post()
        self.assertFalse(Lesson.objects.exists())

    def test_live_scoped_create_needs_no_provider(self):
        path = f'/api/courses/{self.course.id}/live-lessons/'
        with patch('study.provider.configuration', side_effect=AssertionError('no preflight')):
            response = self.client.post(path, {'title': 'Live', 'study_scope': self.scope}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Lesson.objects.get().study_scope, self.scope)
        self.assertEqual(response.data['study_scope'], self.scope)
        self.assertFalse(Job.objects.exists())
        self.assertEqual(self.client.post(path, {'title': 'Bad', 'study_scope': self.selection([self.foreign.id])}, format='json').status_code, 400)

    def test_scope_immutable_on_patch_and_revision_generation(self):
        job = self.job(); job.status = 'complete'; job.save()
        lesson = job.lesson
        path = f'/api/lessons/{lesson.id}/revisions/'
        for scope in [{}, self.selection([self.pages[1].id]), None]:
            self.assertEqual(self.client.patch(f'/api/lessons/{lesson.id}/', {'study_scope': scope}, format='json').status_code, 400)
            self.assertEqual(self.client.post(path, {'study_scope': scope, 'prompt': 'Revise'}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(f'/api/lessons/{lesson.id}/', {'title': 'Renamed'}, format='json').status_code, 200)
        with patch('study.views.configuration', return_value={'generation_enabled': False}):
            self.assertEqual(self.client.post(path, {'prompt': 'Revise'}, format='json').status_code, 503)
        self.assertEqual(Job.objects.count(), 1)
        response = self.client.post(path, {'prompt': 'Revise'}, format='json')
        self.assertEqual(response.status_code, 202, response.data)
        self.assertEqual(Job.objects.latest('id').payload['study_scope'], self.scope)

    def test_manual_revision_citations_and_selected_regions(self):
        job = self.job(); path = f'/api/lessons/{job.lesson_id}/revisions/'
        for page in [self.pages[1], self.foreign, self.cross]:
            self.assertEqual(self.client.post(path, self.generated(page), format='json').status_code, 400)
        valid = self.client.post(path, self.generated(), format='json')
        self.assertEqual(valid.status_code, 201, valid.data)
        region = Region.objects.create(page=self.pages[1], x=0, y=0, width=1, height=1, text='Other chapter')
        self.assertEqual(self.post(region_ids=[region.id]).status_code, 400)
        invalid = self.generated(); invalid['citations'][0]['region_id'] = region.id
        self.assertEqual(self.client.post(path, invalid, format='json').status_code, 400)
        selected = Region.objects.create(page=self.pages[0], x=0, y=0, width=1, height=1, text='Chapter 1')
        self.assertEqual(self.post(region_ids=[selected.id]).status_code, 201)
        valid = self.generated(); valid['citations'] = [{'page_id': self.pages[0].id, 'region_id': selected.id, 'quote': selected.text}]
        valid['spec']['chapters'][0]['scenes'][0]['source_refs'] = [f'r{selected.id}']
        self.assertEqual(self.client.post(path, valid, format='json').status_code, 201)

    def test_job_requires_exact_frozen_scope(self):
        for frozen in [None, {}, self.selection([self.pages[1].id]), self.scope | {'source_id': True}]:
            job = self.job(study_scope=frozen)
            with patch('study.jobs.generate_json') as generate, patch('study.jobs.retrieve') as retrieve:
                with self.assertRaises(ValueError): lesson_job(job)
                generate.assert_not_called(); retrieve.assert_not_called()

    def test_unready_deleted_or_foreign_region_job_fails_before_generation(self):
        jobs = []
        for delete in [False, True]:
            source = Source.objects.create(course=self.course, title='Ephemeral', kind='text', status='ready')
            page = Page.objects.create(source=source, number=1, text='Evidence')
            jobs.append(self.job(scope=self.selection([page.id], source_id=source.id)))
            if delete: source.delete()
            else: source.status = 'error'; source.save()
        region = Region.objects.create(page=self.pages[1], x=0, y=0, width=1, height=1)
        jobs.append(self.job(region_ids=[region.id]))
        for job in jobs:
            with patch('study.jobs.generate_json') as generate, patch('study.jobs.retrieve') as retrieve:
                run_job(job)
            job.refresh_from_db(); self.assertEqual(job.status, 'failed')
            generate.assert_not_called(); retrieve.assert_not_called()

    def test_prompt_images_evidence_only_selected_pages_and_no_retrieve(self):
        for page in [self.pages[0], self.pages[1], self.foreign]:
            output = io.BytesIO(); Image.new('RGB', (8,8), 'blue').save(output, format='PNG')
            page.image.save(f'page-{page.id}.png', ContentFile(output.getvalue()))
        with patch('study.jobs.generate_json', return_value=self.generated()) as generate, patch('study.jobs.retrieve') as retrieve:
            _, updates = lesson_job(self.job())
        retrieve.assert_not_called()
        prompt = generate.call_args.args[0]
        evidence = json.loads(prompt.split('EVIDENCE:\n')[1].split('\n')[0])
        self.assertEqual([e['page_id'] for e in evidence], [self.pages[0].id])
        self.assertEqual(evidence[0]['text'], self.pages[0].text)
        self.assertNotIn(self.foreign.text, prompt); self.assertNotIn(self.pages[1].text, prompt)
        labels = [i['text'] for i in generate.call_args.kwargs['images'] if 'text' in i]
        self.assertEqual(len(labels), 1); self.assertIn(f'page_id={self.pages[0].id};', labels[0])
        self.assertEqual(updates['citations'][0]['source_id'], self.source.id)
        self.assertLessEqual(len(prompt), 120000)

    def test_generated_foreign_citations_rejected(self):
        with patch('study.jobs.generate_json', return_value=self.generated(self.foreign)):
            with self.assertRaisesMessage(ValueError, 'exactly'): lesson_job(self.job())

    def test_incompatible_context_fails_before_scene_narration_is_loaded(self):
        for prior_scope, page in [({}, self.pages[0]), (self.selection([self.pages[1].id]), self.pages[1]), (self.scope, self.foreign)]:
            prior = Lesson.objects.create(course=self.course, title='Previous', study_scope=prior_scope)
            spec = self.spec(page); spec['chapters'][0]['scenes'][0]['narration'] = 'SECRET OUTSIDE NARRATION'
            revision = Revision.objects.create(lesson=prior, number=1, spec=spec, citations=[{'page_id': page.id, 'quote': page.text}])
            context = {'revision_id': revision.id, 'scene_id': 'scene', 'time_seconds': 0, 'object_ids': []}
            self.assertEqual(self.post(context=context).status_code, 400)
            with patch('study.jobs.generate_json') as generate, patch('study.jobs.contextual_material') as contextual:
                with self.assertRaises(ValueError): lesson_job(self.job(context=context))
                generate.assert_not_called(); contextual.assert_not_called()

    def test_compatible_context_uses_selected_scene(self):
        prior = self.job().lesson
        revision = Revision.objects.create(lesson=prior, number=1, spec=self.spec(), citations=self.generated()['citations'])
        context = {'revision_id': revision.id, 'scene_id': 'scene', 'time_seconds': 0, 'object_ids': []}
        with patch('study.jobs.generate_json', return_value=self.generated()) as generate, patch('study.jobs.retrieve') as retrieve:
            lesson_job(self.job(context=context))
        retrieve.assert_not_called(); self.assertIn('Explain only selected evidence.', generate.call_args.args[0])

    def test_52_slide_document_and_200_page_scope_retain_every_page(self):
        Page.objects.bulk_create([Page(source=self.source, number=i, text='Slide extracted text. '*40) for i in range(3,53)])
        document = self.selection(list(self.source.pages.values_list('id', flat=True)), kind='document', label='Slides')
        response = self.post(study_scope=document); self.assertEqual(response.status_code, 201, response.data)
        Page.objects.bulk_create([Page(source=self.source, number=i, text='Short selected text.') for i in range(53,201)])
        document['page_ids'] = list(self.source.pages.values_list('id', flat=True))
        evidence = scope_evidence(document, self.course.id)
        self.assertEqual(len(evidence), 200)
        self.assertEqual({item['page_id'] for item in evidence}, set(document['page_ids']))

    def test_evidence_and_final_prompt_budgets_fail_without_truncation(self):
        job = self.job()
        with patch('study.rendering.lesson_json_schema', return_value={'oversized': 'x'*120000}), patch('study.jobs.generate_json') as generate:
            with self.assertRaisesMessage(ValueError, 'chapter'): lesson_job(job)
            generate.assert_not_called()
        self.pages[0].text = 'x'*MAX_EVIDENCE_CHARACTERS; self.pages[0].save()
        before = Lesson.objects.count(), Job.objects.count()
        response = self.post(); self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('chapter', str(response.data)); self.assertEqual((Lesson.objects.count(), Job.objects.count()), before)
        with patch('study.jobs.generate_json') as generate:
            with self.assertRaisesMessage(ValueError, 'chapter'): lesson_job(job)
            generate.assert_not_called()

    def test_visual_only_pages_fail_before_a_provider_call_or_job(self):
        self.pages[0].text = ''
        self.pages[0].image = 'visual.png'
        self.pages[0].save()
        with patch('study.jobs.generate_json') as provider:
            response = self.post()
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn('citable extracted text', str(response.data))
            self.assertFalse(Lesson.objects.exists())
            self.assertFalse(Job.objects.exists())
            provider.assert_not_called()
        Page.objects.bulk_create([Page(source=self.source, number=i, text='') for i in range(3,5)])
        self.source.pages.update(text='', image='visual.png')
        response = self.post(study_scope=self.selection(list(self.source.pages.values_list('id', flat=True))))
        self.assertEqual(response.status_code, 400, response.data); self.assertIn('citable extracted text', str(response.data))

    def test_legacy_omitted_empty_scope_keeps_existing_retrieval_and_no_preflight(self):
        for explicit in [False, True]:
            data = {'course': self.course.id, 'title': 'Legacy', 'prompt': 'Explain', 'target_minutes': 10}
            if explicit: data['study_scope'] = {}
            with patch('study.views.configuration', side_effect=AssertionError('legacy changed')): response = self.post(data)
            self.assertEqual(response.status_code, 201, response.data); self.assertEqual(response.data['study_scope'], {})
            job = Job.objects.get(pk=response.data['job']['id']); self.assertNotIn('study_scope', job.payload)
            evidence = [{'id': f'p{self.pages[0].id}', 'page_id': self.pages[0].id, 'source_id': self.source.id, 'source_title': self.source.title, 'page_number': 1, 'text': self.pages[0].text}]
            with patch('study.jobs.retrieve', return_value=evidence) as retrieve, patch('study.jobs.generate_json', return_value=self.generated()): lesson_job(job)
            retrieve.assert_called_once()

    def test_render_job_tracks_revision_id_surfaces_render_error_and_retries_without_provider(self):
        from .rendering import RenderError
        job = self.job()
        revision = Revision.objects.create(lesson=job.lesson, number=1, spec=self.spec(), citations=self.generated()['citations'])
        queued = self.client.post(f'/api/lessons/{job.lesson_id}/render/', {'revision_id': revision.id}, format='json')
        self.assertEqual(queued.status_code, 202, queued.data)
        self.assertEqual(queued.data['job']['result'], {'revision_id': revision.id})
        render_job_row = Job.objects.get(pk=queued.data['job']['id'])
        render_job_row.status = 'running'
        render_job_row.save(update_fields=['status'])
        with patch('study.rendering.render_lesson', side_effect=RenderError('Local rendering is unavailable: missing FFmpeg. Install the renderer dependencies and retry.')):
            run_job(render_job_row)
        render_job_row.refresh_from_db()
        self.assertEqual(render_job_row.status, 'failed')
        self.assertIn('missing FFmpeg', render_job_row.error)
        self.assertEqual(render_job_row.result.get('revision_id'), revision.id)
        with patch('study.views.configuration', return_value={'generation_enabled': False}):
            retried = self.client.post(f'/api/jobs/{render_job_row.id}/retry/', format='json')
            self.assertEqual(retried.status_code, 200, retried.data)
            self.assertEqual(retried.data['status'], 'queued')
            for kind in ('lesson', 'live_generate', 'short_propose'):
                blocked = Job.objects.create(course=self.course, lesson=job.lesson, kind=kind, status='failed', error='Provider failed')
                denied = self.client.post(f'/api/jobs/{blocked.id}/retry/', format='json')
                self.assertEqual(denied.status_code, 409, kind)



class WorkerLaneTests(TestCase):
    def test_heavy_media_jobs_use_the_render_lane(self):
        from .jobs import RENDER_KINDS, claim
        course = Course.objects.create(name='Lanes')
        for kind in ('short_export', 'chat'):
            Job.objects.create(course=course, kind=kind, status='queued', payload={})
        self.assertIn('short_export', RENDER_KINDS)
        claimed_render = claim('render')
        self.assertEqual(claimed_render.kind, 'short_export')
        self.assertIsNone(claim('render'))
        claimed_generation = claim('generation')
        self.assertEqual(claimed_generation.kind, 'chat')
        self.assertIsNone(claim('generation'))
