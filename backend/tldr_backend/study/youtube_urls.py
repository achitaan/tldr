from django.urls import path

from . import youtube_views


urlpatterns = [
    path("youtube/status/", youtube_views.status),
    path("youtube/connect/", youtube_views.connect),
    path("youtube/callback/", youtube_views.callback),
    path("youtube/disconnect/", youtube_views.disconnect),
    path("short-revisions/<int:revision_id>/youtube-preview/", youtube_views.preview),
    path("youtube/uploads/", youtube_views.create_upload),
    path("youtube/uploads/<int:upload_id>/", youtube_views.upload_status),
    path("youtube/uploads/<int:upload_id>/reconcile/", youtube_views.reconcile_upload),
]
