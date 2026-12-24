"""What draws a figure runs in a process of its own (typst_compile.py, svg_render.py), cut when it
takes too long: the memory it may take and the environment it starts with."""

import os

MEMORY = 1024 * 1024 * 1024  # bytes, where the system lets us say so
# The process's environment: what Python and the system need to start it, nothing else. The
# server's own (an AI service's key, the relay's secrets) never reaches the process that runs
# Typst on code the AI wrote (a flaw in Typst found one day could read it)
ENV_KEPT = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE")


def environment() -> dict[str, str]:
    """The process's environment (ENV_KEPT). Two malloc arenas at most (glibc): each thread of
    Typst's (an image drawn: an icon) reserves an arena of 64 MB of address space, counted by
    MEMORY's limit though unused; a heavy map with icons went past it ("memory allocation of
    144 bytes failed")."""
    kept = {name: value for name, value in os.environ.items() if name.upper() in ENV_KEPT}
    return {**kept, "MALLOC_ARENA_MAX": "2"}
