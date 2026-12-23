# @author Daniel McCoy Stephenson
"""Stored times (milliseconds since 1970) as text."""

from time import gmtime, strftime


def iso(millis):
    if millis is None:
        return None
    return strftime("%Y-%m-%dT%H:%M:%SZ", gmtime(millis / 1000.0))


def day(millis):
    return strftime("%d %B %Y", gmtime(millis / 1000.0)).lstrip("0")
