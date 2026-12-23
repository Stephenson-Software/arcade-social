# @author Daniel McCoy Stephenson
"""The shapes of what may appear in an address or a body."""

import re

SLUG = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
ID = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
RUN = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
STORE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
LAYOUT = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


def rejectConstant(name):
    """For json.loads: NaN and Infinity are not JSON."""
    raise ValueError("%s is not allowed" % name)
