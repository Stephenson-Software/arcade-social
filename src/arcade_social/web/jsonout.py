# @author Daniel McCoy Stephenson
"""JSON written as it is read, so a long list is never all in memory."""

import json
import types

# An export larger than this is spooled to a temporary file, not kept in memory.
EXPORT_SPOOL_BYTES = 4 * 1024 * 1024


def writeJson(out, value, level=0):
    """Write value to the binary file out as json.dumps(value, indent=2,
    sort_keys=True) would, except that a generator is written as a list
    item by item, so a long list never has to be built in memory."""
    if isinstance(value, dict) and value:
        out.write(b"{")
        for index, key in enumerate(sorted(value)):
            out.write(b"," if index else b"")
            out.write(("\n" + "  " * (level + 1) + json.dumps(key) + ": ").encode("utf-8"))
            writeJson(out, value[key], level + 1)
        out.write(("\n" + "  " * level + "}").encode("utf-8"))
    elif isinstance(value, (list, tuple, types.GeneratorType)):
        empty = True
        for item in value:
            out.write(b"[" if empty else b",")
            out.write(("\n" + "  " * (level + 1)).encode("utf-8"))
            writeJson(out, item, level + 1)
            empty = False
        out.write(b"[]" if empty else ("\n" + "  " * level + "]").encode("utf-8"))
    else:
        out.write(json.dumps(value, sort_keys=True).encode("utf-8"))
