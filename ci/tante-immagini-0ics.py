"""0ics: many images in one request to a Splash server, with SPLASH_0ICS_NO_IMAGE_LIMITS on.

tante-immagini-0ics.py <port> <model> <engine pid> <n>... — for each n one /v1/messages request of n images 420x160,
image i showing `N <1000+i>`, asking for the number of the last one. Each prints one line:
`<n> immagini: <seconds> s, ingresso <tokens>, memoria del motore <GB>` (the engine's physical footprint after the
answer). Exit 0 when every answer holds the right number, 1 otherwise. The key is read from
~/local-ai/config/omlx-api-key, never from the command line.
"""

import base64
import ctypes
import io
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

from PIL import Image, ImageDraw, ImageFont

KEY = pathlib.Path.home() / "local-ai" / "config" / "omlx-api-key"


class _RusageInfo(ctypes.Structure):
    # Darwin's public rusage_info_v2 layout, up to the physical footprint.
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [
        (name, ctypes.c_uint64)
        for name in (
            "user_time",
            "system_time",
            "pkg_idle_wkups",
            "interrupt_wkups",
            "pageins",
            "wired_size",
            "resident_size",
            "phys_footprint",
            "proc_start_abstime",
            "proc_exit_abstime",
            "child_user_time",
            "child_system_time",
            "child_pkg_idle_wkups",
            "child_interrupt_wkups",
            "child_pageins",
            "child_elapsed_abstime",
            "diskio_bytesread",
            "diskio_byteswritten",
        )
    ]


def footprint_gb(pid: int) -> float:
    libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    usage = _RusageInfo()
    if libproc.proc_pid_rusage(pid, 2, ctypes.byref(usage)):
        raise SystemExit(
            f"tante-immagini-0ics: cannot read the memory of process {pid}"
        )
    return usage.phys_footprint / 1e9


def image(number: int) -> dict[str, object]:
    picture = Image.new("RGB", (420, 160), "white")
    ImageDraw.Draw(picture).text(
        (20, 40), f"N {number}", fill="black", font=ImageFont.load_default(size=72)
    )
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    data = base64.b64encode(buffer.getvalue()).decode()
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": data},
    }


def body(model: str, count: int) -> dict[str, object]:
    content: list[dict[str, object]] = [
        image(1000 + index) for index in range(1, count + 1)
    ]
    content.append(
        {
            "type": "text",
            "text": "Each image shows a number. Which number does the LAST image show? "
            "Answer with the number only.",
        }
    )
    return {
        "model": model,
        "max_tokens": 30,
        "messages": [{"role": "user", "content": content}],
    }


def main() -> None:
    if len(sys.argv) < 5:
        raise SystemExit(
            "usage: tante-immagini-0ics.py <port> <model> <engine pid> <n>..."
        )
    port, model, engine = sys.argv[1], sys.argv[2], int(sys.argv[3])
    key = KEY.read_text().strip()
    right = True
    for count in (int(value) for value in sys.argv[4:]):
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/messages",
            data=json.dumps(body(model, count)).encode(),
            headers={
                "content-type": "application/json",
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
            },
        )
        start = time.time()
        try:
            with urllib.request.urlopen(request, timeout=3600) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            print(
                f"{count} immagini: {error.code} {error.read().decode(errors='replace')[:300]}",
                flush=True,
            )
            right = False
            continue
        seconds = time.time() - start
        said = "".join(
            block.get("text", "")
            for block in answer["content"]
            if block.get("type") == "text"
        )
        print(
            f"{count} immagini: {seconds:.1f} s, ingresso {answer['usage'].get('input_tokens')}, "
            f"memoria del motore {footprint_gb(engine):.1f} GB",
            flush=True,
        )
        if str(1000 + count) not in said:
            print(
                f"  risposta sbagliata, attesa {1000 + count}: {said.strip()[:200]}",
                flush=True,
            )
            right = False
    sys.exit(0 if right else 1)


if __name__ == "__main__":
    main()
