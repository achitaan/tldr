from django.urls import include, path
from rest_framework.routers import DefaultRouter
from . import views
from . import content_views, live_views, evidence_views
from .live_export import queue_export
router=DefaultRouter()
for name,view in [('courses',views.CourseViewSet),('sources',views.SourceViewSet),('pages',views.PageViewSet),('regions',views.RegionViewSet),('conversations',views.ConversationViewSet),('lessons',views.LessonViewSet),('jobs',views.JobViewSet),('study-items',views.StudyItemViewSet)]:
    router.register(name,view,basename=name)
urlpatterns=[path('status/',views.status),path('status/resume/',views.resume),path('data/',views.delete_data),path('',include(router.urls))]
urlpatterns = [
    path('', include('study.shorts_urls')),
    path('courses/<int:course_id>/live-lessons/', live_views.create_lesson),
    path('sources/<int:source_id>/content/', content_views.source_content),
    path('sources/<int:source_id>/content/extract/', content_views.extract_content),
    path('content/<int:revision_id>/tex/', content_views.export_content_tex),
    path('lessons/<int:lesson_id>/live-evidence/', evidence_views.evidence),
    path('lessons/<int:lesson_id>/live-evidence/review/', evidence_views.review),
    path('lessons/<int:lesson_id>/live-evidence/semantic-review/', evidence_views.semantic_review),
    path('lessons/<int:lesson_id>/live-draft/', live_views.draft),
    path('lessons/<int:lesson_id>/live-validate/', live_views.validate),
    path('lessons/<int:lesson_id>/live-compile/', live_views.compile),
    path('lessons/<int:lesson_id>/live-generate/', live_views.generate),
    path('live-revisions/<int:revision_id>/', live_views.revision),
    path('live-revisions/<int:revision_id>/session/', live_views.session),
    path('live-revisions/<int:revision_id>/attempts/', live_views.attempts),
    path('live-revisions/<int:revision_id>/export/', queue_export),
] + urlpatterns

urlpatterns += [path('', include('study.youtube_urls'))]
