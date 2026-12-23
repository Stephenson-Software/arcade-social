# @author Daniel McCoy Stephenson
"""The operator's page of play numbers, drawn by arcade.

arcade counts the plays and has no sign-in; this service has the sign-in and
counts the scores. So it sends arcade its half (`activity`, totals only) over
the containers' own network and shows the finished page to an operator.
"""

import http.client
import json
import urllib.error
import urllib.request

DAYS = 28
TIMEOUT_SECONDS = 10
MAX_PAGE_BYTES = 4 * 1024 * 1024


class NumbersUnavailable(Exception):
    """arcade gave no page."""


def fetch(url, activity):
    """arcade's page as bytes; NumbersUnavailable when there is none."""
    request = urllib.request.Request(
        url, data=json.dumps(activity).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            page = response.read(MAX_PAGE_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:
        raise NumbersUnavailable(type(e).__name__)
    if len(page) > MAX_PAGE_BYTES:
        raise NumbersUnavailable("the page is too large")
    return page
