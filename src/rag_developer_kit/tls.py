"""One pinned public trust bundle for application HTTPS clients."""
from functools import lru_cache
import ssl
import urllib.request

import certifi


@lru_cache(maxsize=4)
def verified_context(additional_ca_file: str | None = None) -> ssl.SSLContext:
    # Passing cafile explicitly avoids reintroducing removed roots through a
    # different host trust store. Keep the published bundle byte-for-byte intact.
    context=ssl.create_default_context(cafile=certifi.where())
    if additional_ca_file:
        context.load_verify_locations(cafile=additional_ca_file)
    return context


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_service(request, *, timeout: float, ca_file: str | None = None):
    """Keep authorization headers and request bodies on the configured endpoint."""
    https = urllib.request.HTTPSHandler(context=verified_context(ca_file))
    return urllib.request.build_opener(_NoRedirects(), https).open(request, timeout=timeout)
