from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views import defaults as default_views
from django.views.generic import TemplateView
from documents import views as doc_views

urlpatterns = [
    path("", doc_views.login_view, name="login_view"),
    
    path(
        "about/",
        TemplateView.as_view(template_name="pages/about.html"),
        name="about",
    ),
    # Django Admin, use {% url 'admin:index' %}
    path(settings.ADMIN_URL, admin.site.urls),
    # User management
    path("users/", include("fyp.users.urls", namespace="users")),
    path("accounts/", include("allauth.urls")),
    
    # Authentication (Logout explicitly handled by our app)
    path("logout/", doc_views.logout_view, name="logout_view"),

    path("student/", doc_views.student_dashboard, name="student_dashboard"),
    path("student/submissions/", doc_views.student_submissions, name="student_submissions"),
    path("student/upload/<int:template_id>/", doc_views.upload_document, name="upload_document"),

    path("leader/", doc_views.programme_leader_dashboard, name="programme_leader_dashboard"),

    path("admin-dashboard/", doc_views.admin_dashboard, name="admin_dashboard"),
    path("admin-dashboard/anomalies/", doc_views.pl_anomalies, name="pl_anomalies"),
    path("admin-dashboard/locks/", doc_views.admin_locks, name="admin_locks"),
    path("admin-dashboard/toggle-lock/<int:template_id>/", doc_views.toggle_document_lock, name="toggle_document_lock"),

    path("search/", doc_views.semantic_search, name="semantic_search"),
    
    # Media files
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),

    path('submission/<int:submission_id>/', doc_views.view_submission, name='view_submission'),

    path('submission/<int:submission_id>/process/', doc_views.process_submission, name='process_submission'),

    path('locks/bulk/<str:action>/', doc_views.bulk_toggle_locks, name='bulk_toggle_locks'),

    path('submission/edit/<int:submission_id>/', doc_views.edit_submission, name='edit_submission'),

    path('api/live-status/', doc_views.live_status_check, name='live_status_check'),
]


if settings.DEBUG:
    # This allows the error pages to be debugged during development, just visit
    # these url in browser to see how these error pages look like.
    urlpatterns += [
        path(
            "400/",
            default_views.bad_request,
            kwargs={"exception": Exception("Bad Request!")},
        ),
        path(
            "403/",
            default_views.permission_denied,
            kwargs={"exception": Exception("Permission Denied")},
        ),
        path(
            "404/",
            default_views.page_not_found,
            kwargs={"exception": Exception("Page not Found")},
        ),
        path("500/", default_views.server_error),
    ]
    if "debug_toolbar" in settings.INSTALLED_APPS:
        import debug_toolbar

        urlpatterns = [
            path("__debug__/", include(debug_toolbar.urls)),
            *urlpatterns,
        ]