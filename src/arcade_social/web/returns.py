# @author Daniel McCoy Stephenson
"""Where a page sends the player back to."""

from urllib.parse import urlencode


def returnUrlOf(request, fields=None):
    raw = fields.get("return") if fields is not None else request.param("return")
    return request.social.safeReturn(raw)


def withReturn(path, returnUrl):
    return "%s?%s" % (path, urlencode({"return": returnUrl}))
