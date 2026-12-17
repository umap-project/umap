from django.contrib.gis.geos.prototypes import io as geos_io
from django.core.signals import request_finished
from django.dispatch import receiver


@receiver(request_finished)
def geos_thread_cleanup(**kwargs):
    """Work around Django #29878.

    Under ASGI, Django runs each sync request in a worker thread that is torn
    down afterwards. GEOS keeps thread-local WKB/WKT readers/writers; when the
    thread is destroyed, their destructors re-create a GEOSContextHandle while
    Python is clearing thread-local storage, and that handle is never freed —
    one leaked handle per request. Clearing the thread-local while the thread
    is still alive lets the handles be released normally.

    request_finished is sent from the thread that served the request, so this
    clears that thread's storage.
    """
    geos_io.thread_context.__dict__.clear()
