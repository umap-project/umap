import asyncio
import hashlib
import io
import json
import logging
import re
import tempfile
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from smtplib import SMTPException
from urllib.parse import quote_plus, urlparse

import httpcore
import httpx
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import BACKEND_SESSION_KEY, get_user_model
from django.contrib.auth import logout as do_logout
from django.contrib.gis.measure import D
from django.contrib.postgres.search import SearchQuery, SearchVector
from django.contrib.sessions.models import Session
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.core.mail import send_mail
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.core.signing import BadSignature, Signer, TimestampSigner
from django.db.models import QuerySet
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseForbidden,
    HttpResponsePermanentRedirect,
    HttpResponseRedirect,
    HttpResponseServerError,
)
from django.middleware.gzip import re_accepts_gzip
from django.shortcuts import get_object_or_404
from django.urls import resolve, reverse, reverse_lazy
from django.utils import translation
from django.utils.timezone import make_aware
from django.utils.translation import gettext as _
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET
from django.views.generic import DetailView, TemplateView, View
from django.views.generic.base import RedirectView
from django.views.generic.detail import BaseDetailView
from django.views.generic.edit import CreateView, DeleteView, FormView, UpdateView
from django.views.generic.list import ListView

from . import VERSION
from .forms import (
    DEFAULT_CENTER,
    DEFAULT_LATITUDE,
    DEFAULT_LONGITUDE,
    AnonymousDataLayerPermissionsForm,
    AnonymousMapPermissionsForm,
    DataLayerForm,
    DataLayerPermissionsForm,
    FlatErrorList,
    MapSettingsForm,
    SendLinkForm,
    TeamForm,
    UpdateMapPermissionsForm,
    UserProfileForm,
)
from .models import DataLayer, Licence, Map, Pictogram, Star, Team, TileLayer
from .utils import (
    ConflictError,
    _urls_for_js,
    collect_pictograms,
    gzip_file,
    is_ajax,
    json_dumps,
    layers_tree,
    merge_features,
    resolve_public_ips,
    validate_url,
)

User = get_user_model()

logger = logging.getLogger(__name__)


PRIVATE_IP = re.compile(
    r"((^127\.)|(^10\.)"
    r"|(^172\.1[6-9]\.)"
    r"|(^172\.2[0-9]\.)"
    r"|(^172\.3[0-1]\.)"
    r"|(^192\.168\.))"
)
ANONYMOUS_COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # One month


class PaginatorMixin:
    per_page = 5

    def paginate(self, qs, per_page=None):
        paginator = Paginator(qs, per_page or self.per_page)
        page = self.request.GET.get("p")
        try:
            qs = paginator.page(page)
        except PageNotAnInteger:
            # If page is not an integer, deliver first page.
            qs = paginator.page(1)
        except EmptyPage:
            # If page is out of range (e.g. 9999), deliver last page of
            # results.
            qs = paginator.page(paginator.num_pages)
        return qs

    def get_context_data(self, **kwargs):
        kwargs.update({"is_ajax": is_ajax(self.request)})
        return super().get_context_data(**kwargs)

    def get_template_names(self):
        """
        Dispatch template according to the kind of request: ajax or normal.
        """
        if is_ajax(self.request):
            return [self.list_template_name]
        return super().get_template_names()

    def get(self, *args, **kwargs):
        response = super().get(*args, **kwargs)
        if is_ajax(self.request):
            return simple_json_response(html=response.rendered_content)
        return response


class PublicMapsMixin:
    def get_public_maps(self):
        qs = Map.public
        if (
            settings.UMAP_EXCLUDE_DEFAULT_MAPS
            and "spatialite" not in settings.DATABASES["default"]["ENGINE"]
        ):
            # Unsupported query type for sqlite.
            qs = qs.filter(center__distance_gt=(DEFAULT_CENTER, D(km=1)))
        maps = qs.order_by("-modified_at")
        return maps

    def get_highlighted_maps(self):
        qs = Map.public.starred_by_staff()
        maps = qs.order_by("-modified_at")
        return maps


class Home(PaginatorMixin, TemplateView, PublicMapsMixin):
    template_name = "umap/home.html"
    list_template_name = "umap/map_list.html"

    def get_context_data(self, **kwargs):
        if settings.UMAP_HOME_FEED is None:
            maps = []
        elif settings.UMAP_HOME_FEED == "highlighted":
            maps = self.get_highlighted_maps()
        else:
            maps = self.get_public_maps()
        maps = self.paginate(maps, settings.UMAP_MAPS_PER_PAGE)

        demo_map = None
        if hasattr(settings, "UMAP_DEMO_PK"):
            try:
                demo_map = Map.public.get(pk=settings.UMAP_DEMO_PK)
            except Map.DoesNotExist:
                pass

        return {
            "maps": maps,
            "demo_map": demo_map,
        }


home = Home.as_view()


class About(Home):
    template_name = "umap/about.html"


about = About.as_view()


class TeamNew(CreateView):
    model = Team
    fields = ["name", "description"]
    success_url = reverse_lazy("user_teams")

    def form_valid(self, form):
        response = super().form_valid(form)
        self.request.user.teams.add(self.object)
        self.request.user.save()
        return response


class TeamUpdate(UpdateView):
    model = Team
    form_class = TeamForm
    success_url = reverse_lazy("user_teams")

    def get_initial(self):
        initial = super().get_initial()
        initial["members"] = self.object.users.all()
        return initial

    def form_valid(self, form):
        actual = self.object.users.all()
        wanted = form.cleaned_data["members"]
        for user in wanted:
            if user not in actual:
                user.teams.add(self.object)
                user.save()
        for user in actual:
            if user not in wanted:
                user.teams.remove(self.object)
                user.save()
        return super().form_valid(form)


class TeamDelete(DeleteView):
    model = Team
    success_url = reverse_lazy("user_teams")

    def form_valid(self, form):
        if self.object.users.count() > 1:
            return HttpResponseBadRequest(
                _("Cannot delete a team with more than one member")
            )
        messages.info(
            self.request,
            _("Team “%(name)s” has been deleted") % {"name": self.object.name},
        )
        return super().form_valid(form)


class UserTeams(DetailView):
    model = User
    template_name = "umap/user_teams.html"

    def get_object(self):
        return self.get_queryset().get(pk=self.request.user.pk)

    def get_context_data(self, **kwargs):
        kwargs.update({"teams": self.object.teams.all()})
        return super().get_context_data(**kwargs)


class UserProfile(UpdateView):
    model = User
    form_class = UserProfileForm
    success_url = reverse_lazy("user_profile")

    def get_object(self):
        return self.get_queryset().get(pk=self.request.user.pk)

    def get_context_data(self, **kwargs):
        kwargs.update(
            {"providers": self.object.social_auth.values_list("provider", flat=True)}
        )
        return super().get_context_data(**kwargs)


user_profile = UserProfile.as_view()


class UserMaps(PaginatorMixin, DetailView):
    model = User
    slug_url_kwarg = "identifier"
    slug_field = settings.USER_URL_FIELD
    list_template_name = "umap/map_list.html"
    context_object_name = "current_user"

    def is_owner(self):
        return self.request.user == self.object

    @property
    def per_page(self):
        if self.is_owner():
            return settings.UMAP_MAPS_PER_PAGE_OWNER
        return settings.UMAP_MAPS_PER_PAGE

    def get_maps(self):
        qs = Map.public
        qs = qs.filter(owner=self.object).union(qs.filter(editors=self.object))
        return qs.order_by("-modified_at")

    def get_context_data(self, **kwargs):
        kwargs.update({"maps": self.paginate(self.get_maps(), self.per_page)})
        return super().get_context_data(**kwargs)


user_maps = UserMaps.as_view()


class UserStars(UserMaps):
    template_name = "auth/user_stars.html"

    def get_maps(self):
        stars = Star.objects.filter(by=self.object).values("map")
        qs = Map.public.filter(pk__in=stars)
        return qs.order_by("-modified_at")


user_stars = UserStars.as_view()


class TeamMaps(PaginatorMixin, DetailView):
    model = Team
    list_template_name = "umap/map_list.html"
    context_object_name = "current_team"

    def get_maps(self):
        qs = Map.public
        user = self.request.user
        if user.is_authenticated and user in self.object.users.all():
            qs = Map.objects.exclude(share_status__in=[Map.DELETED, Map.BLOCKED])
        return qs.filter(team=self.object).order_by("-modified_at")

    def get_context_data(self, **kwargs):
        kwargs.update(
            {"maps": self.paginate(self.get_maps(), settings.UMAP_MAPS_PER_PAGE)}
        )
        return super().get_context_data(**kwargs)


class SearchMixin:
    def get_search_queryset(self, qs, **kwargs):
        q = self.request.GET.get("q")
        tags = [t for t in self.request.GET.getlist("tags") if t]
        if q:
            vector = SearchVector("name", config=settings.UMAP_SEARCH_CONFIGURATION)
            query = SearchQuery(
                q, config=settings.UMAP_SEARCH_CONFIGURATION, search_type="websearch"
            )
            qs = qs.annotate(search=vector).filter(search=query)
        if tags:
            qs = qs.filter(tags__contains=tags)
        if q or tags:
            return qs


class Search(PaginatorMixin, TemplateView, PublicMapsMixin, SearchMixin):
    template_name = "umap/search.html"
    list_template_name = "umap/map_list.html"

    def get_context_data(self, **kwargs):
        qs = self.get_search_queryset(Map.public.all())
        qs_count = 0
        results = []
        if isinstance(qs, QuerySet):
            qs = qs.filter(share_status=Map.PUBLIC).order_by("-modified_at")
            qs_count = qs.count()
            results = self.paginate(qs)
        else:
            results = self.get_public_maps()[: settings.UMAP_MAPS_PER_SEARCH]
        kwargs.update({"maps": results, "count": qs_count})
        return kwargs

    @property
    def per_page(self):
        return settings.UMAP_MAPS_PER_SEARCH


search = Search.as_view()


class UserDashboard(PaginatorMixin, DetailView, SearchMixin):
    model = User
    template_name = "umap/user_dashboard.html"
    list_template_name = "umap/map_table.html"

    def get_object(self):
        return self.get_queryset().get(pk=self.request.user.pk)

    def get_maps(self):
        qs = Map.private.filter(is_template=False)
        search_qs = self.get_search_queryset(qs)
        if isinstance(search_qs, QuerySet):
            qs = search_qs
        qs = qs.select_related("owner").for_user(self.object)
        return qs.order_by("-modified_at")

    def get_context_data(self, **kwargs):
        page = self.paginate(self.get_maps(), settings.UMAP_MAPS_PER_PAGE_OWNER)
        kwargs.update({"q": self.request.GET.get("q"), "maps": page})
        return super().get_context_data(**kwargs)


class UserTemplates(PaginatorMixin, DetailView, SearchMixin):
    model = User
    template_name = "umap/user_templates.html"
    list_template_name = "umap/map_table.html"

    def get_object(self):
        return self.get_queryset().get(pk=self.request.user.pk)

    def get_maps(self):
        qs = Map.private.filter(is_template=True)
        search_qs = self.get_search_queryset(qs)
        if isinstance(search_qs, QuerySet):
            qs = search_qs
        qs = qs.select_related("owner").for_user(self.object)
        return qs.order_by("-modified_at")

    def get_context_data(self, **kwargs):
        page = self.paginate(self.get_maps(), settings.UMAP_MAPS_PER_PAGE_OWNER)
        kwargs.update({"q": self.request.GET.get("q"), "maps": page})
        return super().get_context_data(**kwargs)


class UserDownload(DetailView, SearchMixin):
    model = User

    def get_object(self):
        return self.get_queryset().get(pk=self.request.user.pk)

    def get_maps(self):
        qs = Map.private.filter(id__in=self.request.GET.getlist("map_id"))
        qsu = qs.for_user(self.object)
        return qsu.order_by("-modified_at")

    def render_to_response(self, context, *args, **kwargs):
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "a", zipfile.ZIP_DEFLATED, False) as zip_file:
            for map_ in self.get_maps():
                umapjson = map_.generate_umapjson(self.request)
                geojson_file = io.StringIO(json_dumps(umapjson))
                file_name = f"umap_backup_{map_.slug}_{map_.pk}.umap"
                zip_file.writestr(file_name, geojson_file.getvalue())

        response = HttpResponse(zip_buffer.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = (
            'attachment; filename="umap_backup_complete.zip"'
        )
        return response


user_download = UserDownload.as_view()


class PinnedAsyncNetworkBackend(httpcore.AsyncNetworkBackend):
    """Connect only to addresses validated as public at connect time.

    The address validated is the one connected to, so DNS rebinding cannot
    slip an internal address in between. TLS still uses the original
    hostname for SNI and certificate verification.
    """

    def __init__(self, backend=None):
        self._backend = backend if backend is not None else httpcore.AnyIOBackend()

    async def connect_tcp(
        self, host, port, timeout=None, local_address=None, socket_options=None
    ):
        try:
            ips = await asyncio.to_thread(resolve_public_ips, host)
        except ValueError as err:
            raise httpcore.ConnectError(str(err)) from err
        for ip in ips:
            try:
                return await self._backend.connect_tcp(
                    ip,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except httpcore.ConnectError as err:
                error = err
        raise error

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        return await self._backend.connect_unix_socket(
            path, timeout=timeout, socket_options=socket_options
        )

    async def sleep(self, seconds):
        return await self._backend.sleep(seconds)


class PinnedAsyncHTTPTransport(httpx.AsyncHTTPTransport):
    """Async transport whose connections go through PinnedAsyncNetworkBackend.

    httpx does not expose the network backend: the pool built by
    AsyncHTTPTransport is replaced by an equivalent one using it.
    """

    def __init__(self):
        super().__init__()
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(),
            network_backend=PinnedAsyncNetworkBackend(),
        )


class AjaxProxy(View):
    HTTP_TIMEOUT = 10.0
    SEMAPHORE_TIMEOUT = 30  # Generous buffer over HTTP_TIMEOUT.
    USER_AGENT = "uMapProxy +https://umap-project.org"
    MAX_BYTES = 25 * 1024 * 1024  # Cap proxied responses to keep the cache sane.

    async def get(self, request, ttl, *args, **kwargs):
        try:
            url = validate_url(request)
        except ValueError as err:
            print(f"AjaxProxy: {err}")
            return HttpResponseBadRequest()

        cache_dir = Path(settings.AJAX_PROXY_CACHE_DIR)
        basename = f"umap_{hashlib.sha256(url.encode()).hexdigest()}"
        cache_file = cache_dir / f"{basename}.cache"
        semaphore = cache_dir / f"{basename}.tmp"

        # Fast path: serve directly if cache is fresh, no lock needed.
        try:
            age = time.time() - cache_file.stat().st_mtime
            fresh = age <= ttl
        except FileNotFoundError:
            fresh = False
        status = "HIT"

        if not fresh:
            # Acquire the semaphore atomically (O_CREAT|O_EXCL). If another worker
            # holds it, wait — but treat a long-held semaphore as stale (crashed
            # worker) to avoid getting wedged forever.
            for _ in range(10):
                try:
                    semaphore.touch(exist_ok=False)
                    break
                except FileExistsError:
                    try:
                        held_age = time.time() - semaphore.stat().st_mtime
                    except FileNotFoundError:
                        continue
                    if held_age > self.SEMAPHORE_TIMEOUT:
                        semaphore.unlink(missing_ok=True)
                        continue
                    await asyncio.sleep(1)
            else:
                return HttpResponseServerError()

            try:
                # Re-check freshness under lock: another worker may have just
                # refreshed the cache while we were waiting.
                try:
                    age = time.time() - cache_file.stat().st_mtime
                    fresh = age <= ttl
                except FileNotFoundError:
                    fresh = False
                if not fresh:
                    status = "MISS"
                    try:
                        await self._fetch(url, cache_file, cache_dir)
                    except ValueError as err:
                        return HttpResponseBadRequest(str(err))
            finally:
                semaphore.unlink(missing_ok=True)

        try:
            fileobj = cache_file.open("rb")
            fileobj.readline()  # Upstream content type, never forwarded.
        except OSError as err:
            return HttpResponseBadRequest(str(err))
        # Prevent SessionMiddleware from adding Vary: Cookie, which would defeat
        # any HTTP cache (CDN, reverse proxy) sitting in front of uMap.
        if hasattr(request, "session"):
            request.session.accessed = False
        # The body is attacker-controlled and served from uMap's own origin: a
        # browser must never render or execute it, only fetch() reads it.
        response = FileResponse(
            fileobj,
            as_attachment=True,
            filename="umap-proxy-download",
            content_type="text/plain",
        )
        response.headers["X-CACHE"] = status
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; sandbox; frame-ancestors 'none'"
        )
        return response

    async def _fetch(self, url, cache_file, cache_dir):
        # Cache file layout: first line is the content-type (ASCII, terminated
        # by \n), the rest is the raw response body. This keeps everything in
        # a single file while preserving the full content-type (with charset).
        tmp_path = None
        try:
            try:
                async with (
                    httpx.AsyncClient(
                        timeout=self.HTTP_TIMEOUT,
                        follow_redirects=True,
                        max_redirects=3,
                        headers={"User-Agent": self.USER_AGENT},
                        transport=PinnedAsyncHTTPTransport(),
                    ) as client,
                    client.stream("GET", url) as resp,
                ):
                    if resp.status_code >= 400:
                        raise ValueError(f"Upstream {resp.status_code}")
                    content_type = (
                        resp.headers.get("content-type") or "application/octet-stream"
                    )
                    # HTTP forbids CR/LF in headers, but a malformed
                    # upstream could still send them — strip defensively
                    # so the header line stays a single line.
                    content_type = (
                        content_type.replace("\n", " ").replace("\r", " ").strip()
                    )
                    with tempfile.NamedTemporaryFile(
                        delete=False, dir=cache_dir, prefix=f"{cache_file.name}."
                    ) as tmp:
                        tmp_path = Path(tmp.name)
                        tmp.write(f"{content_type}\n".encode("ascii", errors="replace"))
                        size = 0
                        async for chunk in resp.aiter_bytes():
                            size += len(chunk)
                            if size > self.MAX_BYTES:
                                raise ValueError("Response too large")
                            tmp.write(chunk)
            except httpx.TimeoutException:
                raise ValueError("Timeout")
            except httpx.InvalidURL:
                raise ValueError("Invalid URL")
            except httpx.TooManyRedirects:
                raise ValueError("Too many redirects")
            except httpx.RequestError:
                raise ValueError("URL error")
            tmp_path.replace(cache_file)
            tmp_path = None
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)


ajax_proxy = AjaxProxy.as_view()


# ############## #
#     Utils      #
# ############## #


def simple_json_response(**kwargs):
    return HttpResponse(json_dumps(kwargs), content_type="application/json")


# ############## #
#      Map       #
# ############## #


class SessionMixin:
    def get_user_data(self):
        data = {}
        user = self.request.user
        if hasattr(self, "object"):
            data["is_owner"] = self.object.is_owner(self.request)
        if user.is_anonymous:
            return data
        return {
            "id": user.pk,
            "name": str(self.request.user),
            "url": reverse("user_dashboard"),
            "teams": [team.get_metadata() for team in user.teams.all()],
            **data,
        }


class WhoAmI(SessionMixin, View):
    def get(self, request, *args, **kwargs):
        return simple_json_response(user=self.get_user_data())


class FormLessEditMixin:
    http_method_names = [
        "post",
    ]

    def form_invalid(self, form):
        return simple_json_response(errors=form.errors, error=str(form.errors))

    def get_form(self, form_class=None):
        kwargs = self.get_form_kwargs()
        kwargs["error_class"] = FlatErrorList
        return self.get_form_class()(**kwargs)


class DeprecatedAuthBackendMixin:
    def render_to_response(self, context, **response_kwargs):
        backend = self.request.session.get(BACKEND_SESSION_KEY)
        if backend in settings.DEPRECATED_AUTHENTICATION_BACKENDS:
            name = backend.split(".")[-1]
            messages.error(
                self.request,
                _(
                    "Using “%(name)s” to authenticate is deprecated and will be "
                    "removed soon. "
                    "Please configure another provider below before losing access "
                    "to your account and maps. Then, please logout and login "
                    "again with the new provider."
                )
                % {"name": name},
            )
            return HttpResponseRedirect(reverse("user_profile"))
        return super().render_to_response(context, **response_kwargs)


class MapDetailMixin(SessionMixin):
    model = Map
    pk_url_kwarg = "map_id"

    def set_preconnect(self, properties, context):
        # Try to extract the tilelayer domain, in order to but a preconnect meta.
        tilelayer = properties.get("tilelayer") or {}
        url_template = tilelayer.get("url_template")
        # Not explicit tilelayer set, take the first of the list, which will be
        # used by frontend too.
        if not url_template:
            tilelayers = properties.get("tilelayers")
            if tilelayers:
                url_template = tilelayers[0].get("url_template")
        if url_template:
            # url_template is user-controlled and may be malformed (e.g.
            # https://{s}[.basemaps.cartocdn.com/light_all/](https://.basemaps.cartocdn.com/light_all/){z}/{x}/{y}.png ).
            try:
                domain = urlparse(url_template).netloc
            except ValueError:
                domain = None
            # Do not try to preconnect on domains with variables
            if domain and "{" not in domain:
                context["preconnect_domains"] = [f"//{domain}"]

    def get_map_properties(self):
        user = self.request.user
        properties = {
            "urls": _urls_for_js(),
            "tilelayers": TileLayer.get_list(),
            "editMode": self.edit_mode,
            "schema": Map.extra_schema,
            "id": self.get_id(),
            "starred": self.is_starred(),
            "stars": self.stars(),
            "licences": dict((l.name, l.json) for l in Licence.objects.all()),
            "umap_version": VERSION,
            "featuresHaveOwner": settings.UMAP_DEFAULT_FEATURES_HAVE_OWNERS,
            "websocketEnabled": settings.REALTIME_ENABLED,
            "importers": settings.UMAP_IMPORTERS,
            "defaultLabelKeys": settings.UMAP_LABEL_KEYS,
            "help_links": settings.UMAP_HELP_LINKS,
            "ttl": settings.TTL,
            "default_ttl": settings.DEFAULT_TTL,
        }
        if settings.OPENROUTESERVICE_APIKEY:
            properties["ORSAPIKey"] = settings.OPENROUTESERVICE_APIKEY
        if settings.OPENROUTESERVICE_HOST:
            properties["ORSHost"] = settings.OPENROUTESERVICE_HOST
        created = bool(getattr(self, "object", None))
        if created:
            properties.update(
                {
                    "created_at": self.object.created_at,
                    "modified_at": self.object.modified_at,
                }
            )
        if (created and self.object.owner) or (not created and not user.is_anonymous):
            edit_statuses = Map.EDIT_STATUS
            datalayer_statuses = DataLayer.EDIT_STATUS
            share_statuses = Map.SHARE_STATUS
        else:
            edit_statuses = Map.ANONYMOUS_EDIT_STATUS
            datalayer_statuses = DataLayer.ANONYMOUS_EDIT_STATUS
            share_statuses = Map.ANONYMOUS_SHARE_STATUS
        properties["edit_statuses"] = [(i, str(label)) for i, label in edit_statuses]
        properties["datalayer_edit_statuses"] = [
            (i, str(label)) for i, label in datalayer_statuses
        ]
        properties["share_statuses"] = [
            (i, str(label))
            for i, label in share_statuses
            if i not in [Map.BLOCKED, Map.DELETED]
        ]
        if self.get_short_url():
            properties["shortUrl"] = self.get_short_url()

        properties["user"] = self.get_user_data()
        return properties

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        properties = self.get_map_properties()
        if settings.USE_I18N:
            lang = settings.LANGUAGE_CODE
            # Check attr in case the middleware is not active
            if hasattr(self.request, "LANGUAGE_CODE"):
                lang = self.request.LANGUAGE_CODE
            properties["lang"] = lang
            locale = translation.to_locale(lang)
            properties["locale"] = locale
            context["locale"] = locale
        geojson = self.get_geojson()
        if "properties" not in geojson:
            geojson["properties"] = {}
        geojson["properties"].update(properties)
        geojson["properties"]["datalayers"] = self.get_datalayers()
        context["map_settings"] = json_dumps(geojson, indent=settings.DEBUG or None)
        self.set_preconnect(geojson["properties"], context)
        return context

    def get_datalayers(self):
        return []

    @property
    def edit_mode(self):
        return "advanced"

    def get_id(self):
        return None

    def is_starred(self):
        return False

    def stars(self):
        return 0

    def get_geojson(self):
        return {
            "geometry": {
                "coordinates": [DEFAULT_LONGITUDE, DEFAULT_LATITUDE],
                "type": "Point",
            },
            "properties": {
                "zoom": getattr(settings, "LEAFLET_ZOOM", 6),
                "datalayers": [],
            },
        }

    def get_short_url(self):
        return None


class PermissionsMixin:
    def get_permissions(self):
        permissions = {}
        permissions["edit_status"] = self.object.edit_status
        permissions["share_status"] = self.object.share_status
        if self.object.owner:
            permissions["owner"] = self.object.owner.get_metadata()
            permissions["editors"] = [
                editor.get_metadata() for editor in self.object.editors.all()
            ]
        if self.object.team:
            permissions["team"] = self.object.team.get_metadata()
        if not self.object.owner and self.object.is_anonymous_owner(self.request):
            permissions["anonymous_edit_url"] = self.object.get_anonymous_edit_url()
        return permissions


class MapView(DeprecatedAuthBackendMixin, MapDetailMixin, PermissionsMixin, DetailView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["oembed_absolute_uri"] = self.request.build_absolute_uri(
            reverse("map_oembed")
        )
        context["quoted_absolute_uri"] = quote_plus(
            self.request.build_absolute_uri(self.object.get_absolute_url())
        )
        return context

    def get_object(self, queryset=None):
        return self.kwargs["map_inst"]

    def get(self, request, *args, **kwargs):
        # Keep at the top to be able to access self.object.
        response = super().get(request, *args, **kwargs)
        canonical = self.get_canonical_url()
        if not request.path == canonical:
            if request.META.get("QUERY_STRING"):
                canonical = "?".join([canonical, request.META["QUERY_STRING"]])
            return HttpResponsePermanentRedirect(canonical)
        response["Access-Control-Allow-Origin"] = "*"
        return response

    def get_canonical_url(self):
        return self.object.get_absolute_url()

    def get_datalayers(self):
        datalayers = self.object.datalayers.select_related(
            "map", "map__owner", "parent", "parent__map", "parent__map__owner"
        )
        layers = [layer.metadata(self.request) for layer in datalayers]
        return layers_tree(layers)

    @property
    def edit_mode(self):
        edit_mode = "disabled"
        if self.object.can_edit(self.request):
            edit_mode = "advanced"
        elif any(d.can_edit(self.request) for d in self.object.datalayers):
            edit_mode = "simple"
        return edit_mode

    def get_id(self):
        return self.object.pk

    def get_short_url(self):
        short_url = None
        if getattr(settings, "SHORT_SITE_URL", None):
            short_path = reverse_lazy("map_short_url", kwargs={"pk": self.object.pk})
            short_url = "%s%s" % (settings.SHORT_SITE_URL, short_path)
        return short_url

    def get_geojson(self):
        map_settings = self.object.settings
        if "properties" not in map_settings:
            map_settings["properties"] = {}
        map_settings["properties"]["name"] = self.object.name
        map_settings["properties"]["is_template"] = self.object.is_template
        map_settings["properties"]["permissions"] = self.get_permissions()
        author = self.object.get_author()
        if author:
            map_settings["properties"]["author"] = {
                "name": str(author),
                "url": author.get_url(),
            }
        return map_settings

    def is_starred(self):
        user = self.request.user
        if not user.is_authenticated:
            return False
        return Star.objects.filter(by=user, map=self.object).exists()

    def stars(self):
        return Star.objects.filter(map=self.object).count()


class MapDownload(DetailView):
    model = Map
    pk_url_kwarg = "map_id"

    def get_canonical_url(self):
        return reverse("map_download", args=(self.object.pk,))

    def render_to_response(self, context, *args, **kwargs):
        include_data = self.request.GET.get("include_data") != "0"
        umapjson = self.object.generate_umapjson(
            self.request, include_data=include_data
        )
        response = simple_json_response(**umapjson)
        response["Content-Disposition"] = (
            f'attachment; filename="umap_backup_{self.object.slug}.umap"'
        )
        response["Access-Control-Allow-Origin"] = "*"
        return response


class MapOEmbed(View):
    def get(self, request, *args, **kwargs):
        data = {"type": "rich", "version": "1.0"}
        format_ = request.GET.get("format", "json")
        if format_ != "json":
            response = HttpResponseServerError("Only `json` format is implemented.")
            response.status_code = 501
            return response

        url = request.GET.get("url")
        if not url:
            raise Http404("Missing `url` parameter.")

        parsed_url = urlparse(url)
        netloc = parsed_url.netloc
        allowed_hosts = settings.ALLOWED_HOSTS
        if parsed_url.hostname not in allowed_hosts and allowed_hosts != ["*"]:
            raise Http404("Host not allowed.")

        url_path = parsed_url.path
        lang = translation.get_language_from_path(url_path)
        translation.activate(lang)
        view, args, kwargs = resolve(url_path)
        if "slug" not in kwargs or "map_id" not in kwargs:
            raise Http404("Invalid URL path.")

        map_ = get_object_or_404(Map, id=kwargs["map_id"])

        if map_.share_status != Map.PUBLIC:
            raise PermissionDenied("This map is not public.")

        map_url = map_.get_absolute_url()
        label = _("See full screen")
        height = 300
        data["height"] = height
        width = 800
        data["width"] = width
        # TODISCUSS: do we keep width=100% by default for the iframe?
        html = (
            f'<iframe width="100%" height="{height}px" '
            f'frameborder="0" allowfullscreen allow="geolocation" '
            f'src="//{netloc}{map_url}"></iframe>'
            f'<p><a href="//{netloc}{map_url}">{label}</a></p>'
        )
        data["html"] = html
        response = simple_json_response(**data)
        response["Access-Control-Allow-Origin"] = "*"
        return response


class MapViewGeoJSON(MapView):
    def get_canonical_url(self):
        return reverse("map_geojson", args=(self.object.pk,))

    def render_to_response(self, context, *args, **kwargs):
        return HttpResponse(context["map_settings"], content_type="application/json")


def map_preview_settings(request, map_id, map_inst):
    return simple_json_response(**map_inst.preview_settings)


class MapNew(DeprecatedAuthBackendMixin, MapDetailMixin, TemplateView):
    template_name = "umap/map_detail.html"

    def get_map_properties(self):
        properties = super().get_map_properties()
        properties["permissions"] = {
            "edit_status": Map.edit_status.field.default(),
            "share_status": Map.share_status.field.default(),
        }
        if self.request.user.is_authenticated:
            user = self.request.user
            properties["permissions"]["owner"] = user.get_metadata()
        return properties


class MapPreview(MapDetailMixin, TemplateView):
    template_name = "umap/map_detail.html"

    def get_map_properties(self):
        properties = super().get_map_properties()
        properties["preview"] = True
        return properties


class MapCreate(FormLessEditMixin, PermissionsMixin, SessionMixin, CreateView):
    model = Map
    form_class = MapSettingsForm

    def form_valid(self, form):
        if self.request.user.is_authenticated:
            form.instance.owner = self.request.user
        self.object = form.save()
        permissions = self.get_permissions()
        user_data = self.get_user_data()
        # User does not have the cookie yet.
        if not self.object.owner:
            anonymous_url = self.object.get_anonymous_edit_url()
            permissions["anonymous_edit_url"] = anonymous_url
            user_data["is_owner"] = True
        response = simple_json_response(
            id=self.object.pk,
            url=self.object.get_absolute_url(),
            permissions=permissions,
            user=user_data,
        )
        if not self.request.user.is_authenticated:
            key, value = self.object.signed_cookie_elements
            response.set_signed_cookie(
                key=key, value=value, max_age=ANONYMOUS_COOKIE_MAX_AGE
            )
        return response


def get_websocket_auth_token(request, map_id, map_inst):
    """Return an signed authentication token for the currently
    connected user, allowing edits for this map over WebSocket.

    If the user is anonymous, return a signed token with the map id.

    The returned token is a signed object with the following keys:
    - user: user primary key OR "anonymous"
    - map_id: the map id
    - permissions: a list of allowed permissions for this user and this map
    """
    map_object: Map = Map.objects.get(pk=map_id)

    permissions = ["edit"]
    if map_object.is_owner(request):
        permissions.append("owner")

    if request.user.is_authenticated:
        user = request.user.pk
    else:
        user = "anonymous"
    signed_token = TimestampSigner().sign_object(
        {"user": user, "map_id": map_id, "permissions": permissions}
    )
    return simple_json_response(token=signed_token)


class MapUpdate(FormLessEditMixin, PermissionsMixin, SessionMixin, UpdateView):
    model = Map
    form_class = MapSettingsForm
    pk_url_kwarg = "map_id"

    def form_valid(self, form):
        self.object.settings = form.cleaned_data["settings"]
        self.object.save()
        return simple_json_response(
            id=self.object.pk,
            url=self.object.get_absolute_url(),
            permissions=self.get_permissions(),
            user=self.get_user_data(),
        )


class UpdateMapPermissions(FormLessEditMixin, UpdateView):
    model = Map
    pk_url_kwarg = "map_id"

    def dispatch(self, request, *args, **kwargs):
        if not kwargs["map_inst"].is_owner(request):
            return HttpResponseForbidden()
        return super().dispatch(request, *args, **kwargs)

    def get_form_class(self):
        if self.object.owner:
            return UpdateMapPermissionsForm
        else:
            return AnonymousMapPermissionsForm

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if "team" in form.fields:
            teams = self.request.user.teams.all()
            # Keep the current team valid even if the owner has left it.
            if self.object.team_id:
                teams = teams | Team.objects.filter(pk=self.object.team_id)
            form.fields["team"].queryset = teams.distinct()
        return form

    def form_valid(self, form):
        self.object = form.save()
        return simple_json_response(info=_("Map editors updated with success!"))


class AttachAnonymousMap(View):
    def post(self, *args, **kwargs):
        self.object = kwargs["map_inst"]
        if not self.request.user.is_authenticated:
            return HttpResponseForbidden()
        self.object.owner = self.request.user
        self.object.save()
        return simple_json_response()


class SendEditLink(FormLessEditMixin, FormView):
    form_class = SendLinkForm

    def post(self, form, **kwargs):
        self.object = kwargs["map_inst"]
        form = self.get_form()
        if form.is_valid():
            email = form.cleaned_data["email"]
        else:
            return HttpResponseBadRequest("Invalid")
        link = self.object.get_anonymous_edit_url()

        subject = _("The uMap edit link for your map: %(map_name)s") % {
            "map_name": self.object.name
        }
        body = _("Here is your secret edit link: %(link)s") % {"link": link}
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [email])
        except SMTPException:
            return simple_json_response(
                error=_("Can't send email to %(email)s" % {"email": email})
            )
        return simple_json_response(
            info=_("Email sent to %(email)s") % {"email": email}
        )


class MapDelete(DeleteView):
    model = Map
    pk_url_kwarg = "map_id"

    def form_valid(self, form):
        self.object = self.get_object()
        if not self.object.can_delete(self.request):
            return HttpResponseForbidden(_("Only its owner can delete the map."))
        self.object.move_to_trash()
        if self.request.user.is_authenticated:
            redirect_url = reverse("user_dashboard")
        else:
            redirect_url = reverse("home")
        messages.info(self.request, _("Map successfully deleted."))
        if is_ajax(self.request):
            return simple_json_response(redirect=redirect_url)
        else:
            return HttpResponseRedirect(redirect_url)


class MapClone(PermissionsMixin, View):
    def post(self, *args, **kwargs):
        if (
            not getattr(settings, "UMAP_ALLOW_ANONYMOUS", False)
            and not self.request.user.is_authenticated
        ):
            return HttpResponseForbidden()
        owner = self.request.user if self.request.user.is_authenticated else None
        self.object = kwargs["map_inst"].clone(owner=owner)
        if is_ajax(self.request):
            response = simple_json_response(redirect=self.object.get_absolute_url())
        else:
            response = HttpResponseRedirect(self.object.get_absolute_url())
        if not self.request.user.is_authenticated:
            key, value = self.object.signed_cookie_elements
            response.set_signed_cookie(
                key=key, value=value, max_age=ANONYMOUS_COOKIE_MAX_AGE
            )
            msg = _(
                "Your map has been cloned! If you want to edit this map from "
                "another computer, please use this link: %(anonymous_url)s"
                % {"anonymous_url": self.object.get_anonymous_edit_url()}
            )
        else:
            msg = _("Congratulations, your map has been cloned!")
        messages.info(self.request, msg)
        return response


class ToggleMapStarStatus(View):
    def post(self, *args, **kwargs):
        map_inst = get_object_or_404(Map, pk=kwargs["map_id"])
        qs = Star.objects.filter(map=map_inst, by=self.request.user)
        if qs.exists():
            qs.delete()
            status = False
        else:
            Star.objects.create(map=map_inst, by=self.request.user)
            status = True
        return simple_json_response(
            starred=status, stars=Star.objects.filter(map=map_inst).count()
        )


class MapShortUrl(RedirectView):
    query_string = True
    permanent = True

    def get_redirect_url(self, **kwargs):
        map_inst = get_object_or_404(Map, pk=kwargs["pk"])
        url = map_inst.get_absolute_url()
        if self.query_string:
            args = self.request.META.get("QUERY_STRING", "")
            if args:
                url = "%s?%s" % (url, args)
        return url


class MapAnonymousEditUrl(RedirectView):
    permanent = False

    def get(self, request, *args, **kwargs):
        signer = Signer()
        try:
            pk = signer.unsign(self.kwargs["signature"])
        except BadSignature:
            signer = Signer(algorithm="sha1")
            try:
                pk = signer.unsign(self.kwargs["signature"])
            except BadSignature:
                return HttpResponseForbidden()

        map_inst = get_object_or_404(Map, pk=pk)
        url = map_inst.get_absolute_url()
        response = HttpResponseRedirect(url)
        if not map_inst.owner:
            key, value = map_inst.signed_cookie_elements
            response.set_signed_cookie(
                key=key, value=value, max_age=ANONYMOUS_COOKIE_MAX_AGE
            )
        return response


# ############## #
#    DataLayer   #
# ############## #


class DataLayerView(BaseDetailView):
    model = DataLayer

    def get_queryset(self):
        # The URL carries the map id: only serve layers of this map, and
        # skip the ones in the trash.
        return (
            super()
            .get_queryset()
            .filter(
                map_id=self.kwargs["map_id"],
                share_status=DataLayer.INHERIT,
            )
        )

    @property
    def accepts_gzip(self):
        return settings.UMAP_GZIP and re_accepts_gzip.search(
            self.request.META.get("HTTP_ACCEPT_ENCODING", "")
        )

    @property
    def is_s3(self):
        return "S3" in settings.STORAGES["data"]["BACKEND"]

    @property
    def filepath(self):
        return Path(self.object.geojson.path)

    @property
    def fileurl(self):
        return self.object.geojson.url

    @property
    def filedata(self):
        with self.object.geojson.open("rb") as f:
            return f.read()

    @property
    def fileversion(self):
        return self.object.reference_version

    def render_to_response(self, context, **response_kwargs):
        response = None
        # Generate gzip if needed
        if not self.is_s3:
            if not self.filepath.exists():
                logger.warning(
                    "Missing datalayer file %s for layer %s",
                    self.filepath,
                    self.object.pk,
                )
                raise Http404("Missing data for layer")
            if self.accepts_gzip:
                gzip_path = Path(f"{self.filepath}.gz")
                if not gzip_path.exists():
                    gzip_file(self.filepath, gzip_path)

        if getattr(settings, "UMAP_XSENDFILE_HEADER", None):
            response = HttpResponse()
            if self.is_s3:
                internal_path = f"/s3/{self.fileurl}"
            else:
                internal_path = str(self.filepath).replace(
                    settings.MEDIA_ROOT, "/internal"
                )
            response[settings.UMAP_XSENDFILE_HEADER] = internal_path
        else:
            # Do not use in production
            # (no gzip/cache-control/If-Modified-Since/If-None-Match)
            data = self.filedata
            response = HttpResponse(data, content_type="application/geo+json")
        response["X-Datalayer-Version"] = self.fileversion
        return response


class DataLayerVersion(DataLayerView):
    @property
    def filepath(self):
        try:
            return Path(settings.MEDIA_ROOT) / self.object.get_version_path(
                self.kwargs["ref"]
            )
        except ValueError:
            raise Http404("Invalid version reference")

    @property
    def fileurl(self):
        return self.object.get_version_path(self.kwargs["ref"])

    @property
    def filedata(self):
        try:
            return self.object.get_version(self.kwargs["ref"])
        except ValueError:
            raise Http404("Invalid version reference.")

    @property
    def fileversion(self):
        return self.kwargs["ref"]


class DataLayerCreate(FormLessEditMixin, CreateView):
    model = DataLayer
    form_class = DataLayerForm

    def form_valid(self, form):
        form.instance.map = self.kwargs["map_inst"]

        uuid = self.kwargs["pk"]
        # Check if UUID already exists
        if DataLayer.objects.filter(uuid=uuid).exists():
            return HttpResponseBadRequest("UUID already exists")

        form.instance.uuid = uuid
        self.object = form.save()
        if uuid != self.object.uuid:
            raise HttpResponseBadRequest("UUID is not matching")

        # Simple response with only metadata
        data = self.object.metadata(self.request)
        response = simple_json_response(**data)
        response["X-Datalayer-Version"] = self.object.reference_version
        return response


class DataLayerUpdate(FormLessEditMixin, UpdateView):
    model = DataLayer
    form_class = DataLayerForm

    def has_changes_since(self, incoming_version):
        return incoming_version and self.object.reference_version != incoming_version

    def merge(self, reference_version):
        """
        Attempt to apply the incoming changes to the reference, and then merge it
        with the last document we have on storage.

        Returns either None (if the merge failed) or the merged python GeoJSON object.
        """

        # Use the provided info to find the correct version in our storage.
        for version in self.object.versions:
            ref = version["ref"]
            if reference_version == ref:
                reference = json.loads(self.object.get_version(ref))
                break
        else:
            # If the reference document is not found, we can't merge.
            return None
        # New data received in the request.
        incoming = json.loads(self.request.FILES["geojson"].read())

        # Latest known version of the data.
        with self.object.geojson.open() as f:
            latest = json.loads(f.read())

        try:
            merged_features = merge_features(
                reference.get("features", []),
                latest.get("features", []),
                incoming.get("features", []),
            )
            latest["features"] = merged_features
            return latest
        except ConflictError:
            return None

    def post(self, request, *args, **kwargs):
        self.object = kwargs["datalayer_inst"]

        reference_version = self.request.headers.get("X-Datalayer-Reference")
        if self.has_changes_since(reference_version):
            merged = self.merge(reference_version)
            if not merged:
                return HttpResponse(status=412)

            # Replace the uploaded file by the merged version.
            # The geojson here can be either a NamedTemporaryFile or an
            # InMemoryUploadedFile, depending on whether is bigger than the
            # FILE_UPLOAD_MAX_MEMORY_SIZE setting (2.5Mo by default).
            # Now that we loaded all in RAM, let's use an InMemoryUploadedFile.
            orig = self.request.FILES["geojson"]
            file = io.BytesIO(json_dumps(merged).encode("utf-8"))
            file_size = file.getbuffer().nbytes
            self.request.FILES["geojson"] = InMemoryUploadedFile(
                file=file,
                field_name="geojson",
                name=orig.name,
                content_type="application/geo+json",
                size=file_size,
                charset="utf-8",
            )

            # Mark the data to be reloaded by form_valid
            self.request.session["needs_reload"] = True
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        self.object = form.save()
        self.object.map.save(update_fields=["modified_at"])
        data = {**self.object.metadata(self.request)}
        if self.request.session.get("needs_reload"):
            data["geojson"] = json.loads(self.object.geojson.read().decode())
            self.request.session["needs_reload"] = False
        response = simple_json_response(**data)
        response["X-Datalayer-Version"] = self.object.reference_version
        return response


class DataLayerDelete(DeleteView):
    model = DataLayer

    def form_valid(self, form):
        self.object = self.kwargs["datalayer_inst"]
        self.object.move_to_trash()
        return simple_json_response(info=_("Layer successfully deleted."))


class DataLayerVersions(BaseDetailView):
    model = DataLayer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(
                map_id=self.kwargs["map_id"],
                share_status=DataLayer.INHERIT,
            )
        )

    def render_to_response(self, context, **response_kwargs):
        return simple_json_response(versions=self.object.versions)


class UpdateDataLayerPermissions(FormLessEditMixin, UpdateView):
    model = DataLayer
    pk_url_kwarg = "pk"

    def get_form_class(self):
        if self.object.map.owner:
            return DataLayerPermissionsForm
        else:
            return AnonymousDataLayerPermissionsForm

    def form_valid(self, form):
        self.object = form.save()
        return simple_json_response(info=_("Permissions updated with success!"))


# ############## #
#     Picto      #
# ############## #


class PictogramJSONList(ListView):
    model = Pictogram

    def render_to_response(self, context, **response_kwargs):
        if settings.UMAP_PICTOGRAMS_COLLECTIONS:
            content = collect_pictograms()
        else:
            categories = {}
            for picto in Pictogram.objects.all():
                category = picto.category or _("Generic")
                categories.setdefault(category, [])
                categories[category].append(picto.json)
            content = {
                settings.SITE_NAME: {
                    "attribution": settings.SITE_NAME,
                    "categories": categories,
                }
            }
        return simple_json_response(data=content)


# ############## #
#     Generic    #
# ############## #


def stats(request):
    last_week = make_aware(datetime.now()) - timedelta(days=7)
    users = User.objects.values_list("pk", flat=True)
    owners = set(
        Map.objects.filter(owner__isnull=False).values_list("owner", flat=True)
    )
    editors = set(Map.editors.through.objects.values_list("user_id", flat=True))
    members = set(Team.users.through.objects.values_list("user_id", flat=True))
    orphans = set(users) - owners - editors - members
    return simple_json_response(
        version=VERSION,
        realtime_enabled=settings.REALTIME_ENABLED,
        routing_enabled=bool(settings.OPENROUTESERVICE_APIKEY),
        anonymous_allowed=settings.UMAP_ALLOW_ANONYMOUS,
        importers=list(settings.UMAP_IMPORTERS.keys()),
        teams_count=Team.objects.count(),
        maps_count=Map.objects.count(),
        maps_active_last_week_count=Map.objects.filter(
            modified_at__gt=last_week
        ).count(),
        users_count=User.objects.count(),
        users_active_last_week_count=User.objects.filter(
            last_login__gt=last_week
        ).count(),
        active_sessions=Session.objects.filter(
            expire_date__gt=datetime.utcnow()
        ).count(),
        owners_count=len(owners),
        editors_count=len(editors),
        members_count=len(members),
        orphans_count=len(orphans),
    )


class DesignSystem(TemplateView):
    template_name = "umap/design_system.html"


design_system = DesignSystem.as_view()


@require_GET
@cache_control(max_age=60 * 60 * 24, immutable=True, public=True)  # One day.
def webmanifest(request):
    return simple_json_response(
        icons=[
            {
                "src": staticfiles_storage.url("umap/favicons/icon-192.png"),
                "type": "image/png",
                "sizes": "192x192",
            },
            {
                "src": staticfiles_storage.url("umap/favicons/icon-512.png"),
                "type": "image/png",
                "sizes": "512x512",
            },
        ]
    )


def logout(request):
    do_logout(request)
    return HttpResponseRedirect(settings.LOGOUT_REDIRECT_URL)


class LoginPopupEnd(DeprecatedAuthBackendMixin, TemplateView):
    """
    End of a login process in popup.
    Basically close the popup.
    """

    template_name = "umap/login_popup_end.html"


class TemplateList(ListView):
    model = Map

    def render_to_response(self, context, **response_kwargs):
        source = self.request.GET.get("source")
        if source == "mine":
            qs = Map.private.filter(is_template=True).for_user(self.request.user)
        elif source == "staff":
            qs = Map.public.starred_by_staff().filter(is_template=True)
        else:
            qs = Map.public.filter(is_template=True)
        templates = [
            {
                "id": m.id,
                "name": m.name,
                "description": m.description,
                "url": m.get_absolute_url(),
            }
            for m in qs.order_by("-modified_at")
        ]
        return simple_json_response(templates=templates)
