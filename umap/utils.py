import gzip
import ipaddress
import json
import logging
import os
import socket
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.serializers.json import DjangoJSONEncoder
from django.core.validators import URLValidator, ValidationError
from django.urls import URLPattern, URLResolver, get_resolver, reverse

logger = logging.getLogger(__name__)


def _get_url_names(module):
    def _get_names(resolver):
        names = []
        for pattern in resolver.url_patterns:
            if getattr(pattern, "url_patterns", None):
                # Do not add "admin" and other third party apps urls.
                if not pattern.namespace:
                    names.extend(_get_names(pattern))
            elif getattr(pattern, "name", None):
                names.append(pattern.name)
        return names

    return _get_names(get_resolver(module))


def _urls_for_js():
    """
    Return templated URLs prepared for javascript.
    """
    urls = {
        "agnocomplete": f"{reverse('agnocomplete:agnocomplete', kwargs={'klass': 'AutocompleteUser'})}?q={{q}}"
    }
    modules = ["umap.urls"]
    if settings.REALTIME_ENABLED:
        modules.append("umap.sync.app")
    for module in modules:
        names = _get_url_names(module)
        prefix = settings.FORCE_SCRIPT_NAME or ""
        urls.update(
            zip(
                names,
                [get_uri_template(url, prefix=prefix, module=module) for url in names],
            )
        )
    urls["login"] = get_login_url()
    urls.update(getattr(settings, "UMAP_EXTRA_URLS", {}))
    return urls


def get_uri_template(urlname, args=None, prefix="", module=None):
    """
    Utility function to return an URI Template from a named URL in django
    Copied from django-digitalpaper.

    Restrictions:
    - Only supports named urls! i.e. url(... name="toto")
    - Only support one namespace level
    - Only returns the first URL possibility.
    - Supports multiple pattern possibilities (i.e., patterns with
      non-capturing parenthesis in them) by trying to find a pattern
      whose optional parameters match those you specified (a parameter
      is considered optional if it doesn't appear in every pattern possibility)
    """

    def _convert(template, args=None):
        """URI template converter"""
        if not args:
            args = []
        paths = template % dict([p, "{%s}" % p] for p in args)
        return "%s/%s" % (prefix, paths)

    resolver = get_resolver(module)
    parts = urlname.split(":")
    if len(parts) > 1 and parts[0] in resolver.namespace_dict:
        namespace = parts[0]
        urlname = parts[1]
        nprefix, resolver = resolver.namespace_dict[namespace]
        prefix = prefix + "/" + nprefix.rstrip("/")
    possibilities = resolver.reverse_dict.getlist(urlname)
    for tmp in possibilities:
        possibility, pattern = tmp[:2]
        if not args:
            # If not args are specified, we only consider the first pattern
            # django gives us
            result, params = possibility[0]
            return _convert(result, params)
        else:
            # If there are optional arguments passed, use them to try to find
            # the correct pattern.
            # First, we need to build a list with all the arguments
            seen_params = []
            for result, params in possibility:
                seen_params.append(params)
            # Then build a set to find the common ones, and use it to build the
            # list of all the expected params
            common_params = reduce(lambda x, y: set(x) & set(y), seen_params)
            expected_params = sorted(common_params.union(args))
            # Then loop again over the pattern possibilities and return
            # the first one that strictly match expected params
            for result, params in possibility:
                if sorted(params) == expected_params:
                    return _convert(result, params)
    return None


class DecoratedURLPattern(URLPattern):
    def resolve(self, *args, **kwargs):
        result = URLPattern.resolve(self, *args, **kwargs)
        if result:
            for func in self._decorate_with:
                result.func = func(result.func)
        return result


def decorated_patterns(func, *urls):
    """
    Utility function to decorate a group of url in urls.py

    Taken from http://djangosnippets.org/snippets/532/ + comments
    See also http://friendpaste.com/6afByRiBB9CMwPft3a6lym

    Example:
    urlpatterns = [
        url(r'^language/(?P<lang_code>[a-z]+)$', views.MyView, name='name'),
    ] + decorated_patterns(login_required, url(r'^', include('cms.urls')),
    """

    def decorate(urls, func):
        for url in urls:
            if isinstance(url, URLPattern):
                url.__class__ = DecoratedURLPattern
                if not hasattr(url, "_decorate_with"):
                    setattr(url, "_decorate_with", [])
                url._decorate_with.append(func)
            elif isinstance(url, URLResolver):
                for pp in url.url_patterns:
                    if isinstance(pp, URLPattern):
                        pp.__class__ = DecoratedURLPattern
                        if not hasattr(pp, "_decorate_with"):
                            setattr(pp, "_decorate_with", [])
                        pp._decorate_with.append(func)

    if func:
        if not isinstance(func, (list, tuple)):
            func = [func]
        for f in func:
            decorate(urls, f)

    return urls


def gzip_file(from_path, to_path):
    stat = os.stat(from_path)
    with open(from_path, "rb") as f_in:
        with gzip.open(to_path, "wb") as f_out:
            f_out.writelines(f_in)
    os.utime(to_path, ns=(stat.st_mtime_ns, stat.st_mtime_ns))
    os.chmod(to_path, settings.FILE_UPLOAD_PERMISSIONS)


def is_ajax(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


class ConflictError(ValueError):
    pass


def merge_features(reference: list, latest: list, incoming: list):
    """Finds the changes between reference and incoming, and reapplies them on top of latest."""
    if latest == incoming:
        return latest

    removed = [item for item in reference if item not in incoming]
    added = [item for item in incoming if item not in reference]

    # Ensure that items changed in the reference weren't also changed in the latest.
    for item in removed:
        if item not in latest:
            raise ConflictError()

    merged = latest[:]

    # Reapply the changes on top of the latest.
    for item in removed:
        merged.remove(item)

    for item in added:
        merged.append(item)

    return merged


def json_dumps(obj, **kwargs):
    """Utility using the Django JSON Encoder when dumping objects"""
    return json.dumps(obj, cls=DjangoJSONEncoder, **kwargs)


def collect_pictograms():
    pictograms = {}

    for name, definition in settings.UMAP_PICTOGRAMS_COLLECTIONS.items():
        root = Path(definition["path"])
        subfolder = "pictograms"
        if not root.is_absolute():
            found_path = finders.find(root)
            if not found_path:
                print(f"Cannot find {root} in STATIFILES_DIRS")
                continue
            root = Path(found_path.removesuffix(definition["path"].rstrip("/")))
            subfolder = definition["path"]
        categories = {}
        for path in (root / subfolder).iterdir():
            if path.is_dir():
                categories[path.name] = []
                for subpath in path.iterdir():
                    if subpath.is_dir() or subpath.name.startswith("."):
                        continue
                    src = subpath.relative_to(root)
                    categories[path.name].append(
                        {
                            "name": subpath.stem,
                            "src": f"{settings.STATIC_URL}{src}",
                        }
                    )
        pictograms[name] = {
            "attribution": definition.get("attribution"),
            "categories": categories,
        }

    return pictograms


def normalize_string(s):
    n = unicodedata.normalize("NFKD", str(s))
    return "".join([c for c in n if not unicodedata.combining(c)]).lower()


def get_login_url():
    if "/" in settings.LOGIN_URL:
        return settings.LOGIN_URL
    return reverse(settings.LOGIN_URL)


def validate_url(request):
    if not request.method == "GET":
        raise ValueError("Wrong HTTP method")
    url = request.GET.get("url")
    if not url:
        raise ValueError("Missing URL")
    # Tolerate raw spaces (typically Overpass queries) — URLValidator would
    # otherwise reject them.
    url = url.replace(" ", "+")
    try:
        URLValidator()(url)
    except ValidationError as err:
        raise ValueError(err)
    if not (http_referer := request.META.get("HTTP_REFERER")):
        raise ValueError("Missing HTTP_REFERER")
    referer = urlparse(http_referer)
    target = urlparse(url)
    site_url = urlparse(settings.SITE_URL)
    if not target.hostname:
        raise ValueError("No hostname")
    if referer.hostname != site_url.hostname:
        raise ValueError(f"{referer.hostname} != {site_url.hostname}")
    if target.hostname == "localhost":
        raise ValueError("Invalid localhost target")
    if target.netloc == site_url.netloc:
        raise ValueError("Invalid netloc")
    assert_public_ip(target.hostname)
    return url


def is_public_ip(ip_str):
    """Return True if `ip_str` is a public, globally-routable address.

    Rejects loopback, private (10/8, 172.16/12, 192.168/16, fc00::/7),
    link-local, CGNAT (100.64/10 — Tailscale defaults, EKS pods, Alibaba
    Cloud metadata), multicast, reserved and unspecified ranges, unwrapping
    IPv4-mapped IPv6 addresses first. Note that `is_private` alone is not
    enough: it misses CGNAT and multicast.
    """
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return not (
        not addr.is_global
        or addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def pin_public_ip(hostname):
    """Validate `hostname` and return an IP address safe to connect to.

    Every resolved address must be public: an attacker controlling DNS can
    answer with a public address for one lookup and a private one for the
    next (DNS rebinding), so a single public answer does not make the name
    safe. Returns the first resolved address.
    """
    try:
        addr = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            results = socket.getaddrinfo(hostname, None)
        except socket.gaierror as err:
            raise ValueError(err)
        if not results:
            raise ValueError(f"No address for {hostname}")
        for ip in {r[4][0] for r in results}:
            if not is_public_ip(ip):
                raise ValueError(f"Non-public IP {ip} for {hostname}")
        return results[0][4][0]
    if not is_public_ip(str(addr)):
        raise ValueError(f"Non-public IP: {hostname}")
    return str(addr)


def assert_public_ip(hostname):
    """Resolve `hostname` and reject it if any address is not public.

    Used both to validate the initial proxied URL and to re-check every hop
    while following redirects, so an open redirect to an internal address
    (loopback, cloud metadata...) cannot be reached.
    """
    pin_public_ip(hostname)


def layers_tree(layers, keep_ids=True):
    root = {str(layer["id"]): {"layers": [], **layer} for layer in layers}
    for branch in root.values():
        if branch["parent"]:
            parent_id = str(branch["parent"])
            if parent_id not in root:
                logger.error(
                    "layers_tree: layer %s references missing parent %s",
                    branch["id"],
                    branch["parent"],
                )
                continue
            root[parent_id]["layers"].append(branch)
    for [id, branch] in root.copy().items():
        if not keep_ids:
            del branch["id"]
        if branch["parent"]:
            del root[id]
        del branch["parent"]
        if not branch["layers"]:
            del branch["layers"]
    return list(root.values())
