# @author Daniel McCoy Stephenson
"""The page for an address there is nothing at."""

from arcade_social import pages


def pageMissing(request):
    request.drain()
    request.html(404, pages.message("Not found", "There is nothing here.", "/account", "Your account"))
