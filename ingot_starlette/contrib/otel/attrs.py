"""The attributes of a request, of the semantic conventions of HTTP."""

__all__ = ("HttpMethod", "HttpScheme", "StarletteRequestOTelAttrs")

import typing as t

from ingot_otel import OTelBounded

# those the semantic conventions know: any other is of the client's making
type HttpMethod = t.Literal[
    "CONNECT",
    "DELETE",
    "GET",
    "HEAD",
    "OPTIONS",
    "PATCH",
    "POST",
    "PUT",
    "TRACE",
    "_OTHER",
]
type HttpScheme = t.Literal["http", "https"]

StarletteRequestOTelAttrs = t.TypedDict(
    "StarletteRequestOTelAttrs",
    {
        "http.request.method": HttpMethod,
        "url.scheme": HttpScheme,
        "http.route": t.NotRequired[OTelBounded[str]],
        "http.response.status_code": t.NotRequired[OTelBounded[int]],
        "error.type": t.NotRequired[OTelBounded[str]],
    },
)
