from django.conf import settings
from django.contrib.gis.geos.prototypes import io as geos_io
from django.core.exceptions import MiddlewareNotUsed
from django.http import HttpResponseForbidden
from django.utils.translation import gettext as _


def geos_thread_cleanup(get_response):
    """Work around Django #29878.

    Under ASGI, Django runs each sync request in a worker thread that is torn
    down afterwards. GEOS keeps thread-local WKB/WKT readers/writers; when the
    thread is destroyed, their destructors re-create a GEOSContextHandle while
    Python is clearing thread-local storage, and that handle is never freed —
    one leaked handle per request. Clearing the thread-local here, while the
    thread is still alive, lets the handles be released normally and stops the
    leak. Any geometry (e.g. Map.center) touched during the request is enough
    to trigger it, so this wraps every request.
    """

    def middleware(request):
        try:
            return get_response(request)
        finally:
            geos_io.thread_context.__dict__.clear()

    return middleware


def readonly_middleware(get_response):
    if not settings.UMAP_READONLY:
        raise MiddlewareNotUsed

    def middleware(request):
        if request.method not in ["GET", "OPTIONS", "HEAD"]:
            return HttpResponseForbidden(_("Site is readonly for maintenance"))

        return get_response(request)

    return middleware
