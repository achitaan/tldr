from django.urls import path

from . import shorts_views

urlpatterns = [
    path('courses/<int:course_id>/short-series/', shorts_views.course_series),
    path('courses/<int:course_id>/short-series/propose/', shorts_views.propose),
    path('short-series/<int:series_id>/', shorts_views.series_detail),
    path('short-series/<int:series_id>/session/', shorts_views.session),
    path('shorts/<int:short_id>/', shorts_views.short_detail),
    path('shorts/<int:short_id>/review/', shorts_views.review),
    path('shorts/<int:short_id>/compile/', shorts_views.compile_short),
    path('shorts/<int:short_id>/shuffle/', shorts_views.shuffle),
    path('short-revisions/<int:revision_id>/', shorts_views.short_revision),
    path('short-revisions/<int:revision_id>/export/', shorts_views.queue_export),
    path('short-backgrounds/', shorts_views.backgrounds),
]
