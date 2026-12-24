"""SVGs drawn as PNGs by resvg in a process of its own (figures.to_pngs), so that a drawing that
takes minutes (shapes used within shapes, each multiplying the last; layer upon layer), or all
the memory, never stops the server: resvg holds Python's lock as it draws, a thread is no help.

Run as a script, `python -P svg_render.py <memory>`: on stdin, JSON {"svgs": […], "options": {…}}
(resvg_py.svg_to_bytes's); on stdout, a JSON list, each PNG in base64, null for one it can't
draw. Only the standard library and resvg_py: nothing of notosaurus_core."""

import base64
import json
import sys


def drawn(svg: str, options: dict) -> str | None:
    import resvg_py

    try:
        return base64.b64encode(bytes(resvg_py.svg_to_bytes(svg_string=svg, **options))).decode("ascii")
    except BaseException:  # resvg's own errors, a Rust panic among them (not an Exception): not drawn
        return None


def main(memory: int) -> int:
    asked = json.loads(sys.stdin.buffer.read())
    try:  # the memory it may take, where the system lets us say so (not on Windows: no resource)
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    except Exception:
        pass
    answer = [drawn(svg, asked["options"]) for svg in asked["svgs"]]
    sys.stdout.buffer.write(json.dumps(answer).encode("ascii"))
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1])))
