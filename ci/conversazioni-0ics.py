"""0ics: long conversations sent to a Splash server, to see what its persistent cache keeps.

conversazioni-0ics.py <port> <model> <cache folder> <step>... — each step is one /v1/messages request:
  A  a conversation of about 132 thousand tokens
  B  A "compacted": the same system, a summary and new material, about 56 thousand tokens
  C  another conversation, about 180 thousand tokens
Each prints one line: `<step>: <seconds> s, input <n>, read from the cache <n>, cache on disk <MiB> MiB`.
The texts are the larger Python sources of numpy in the tree's environment (.venv, made by `make install-development`),
as the measurement of 7/12 built them. The key is read from ~/local-ai/config/omlx-api-key, never from the command line.
"""

import json
import pathlib
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
KEY = pathlib.Path.home() / "local-ai" / "config" / "omlx-api-key"


def sources() -> list[pathlib.Path]:
    found = sorted(
        path
        for path in (ROOT / ".venv" / "lib").rglob("numpy/**/*.py")
        if path.stat().st_size > 20000
    )
    if not found:
        raise SystemExit(
            "conversazioni-0ics: no numpy sources in .venv (run make install-development first)"
        )
    return found


def text(files: list[pathlib.Path], start: int, characters: int) -> str:
    parts: list[str] = []
    count = 0
    for path in files[start:]:
        content = path.read_text(errors="ignore")
        parts.append(f"# FILE {path.name}\n{content}")
        count += len(content)
        if count >= characters:
            break
    return "\n".join(parts)[:characters]


def body(files: list[pathlib.Path], model: str, step: str) -> dict[str, object]:
    system = "Sei un assistente di programmazione. Rispondi in una riga.\n" + text(
        files, 0, 20000
    )
    if step == "A":
        content = (
            "Leggi questi file.\n"
            + text(files, 5, 440000)
            + "\nQuanti file hai letto? Solo il numero."
        )
    elif step == "B":
        content = (
            "Riassunto della conversazione precedente: abbiamo letto dei file di numpy.\n"
            + text(files, 60, 200000)
            + "\nQuanti file nuovi? Solo il numero."
        )
    elif step == "C":
        content = (
            "Altro lavoro.\n"
            + text(files, 100, 560000)
            + "\nQuanti file? Solo il numero."
        )
    else:
        raise SystemExit(f"conversazioni-0ics: unknown step {step} (A, B, C)")
    return {
        "model": model,
        "max_tokens": 30,
        "system": system,
        "messages": [{"role": "user", "content": content}],
    }


def megabytes(folder: str) -> str:
    return subprocess.run(
        ["du", "-sm", folder], capture_output=True, text=True, check=True
    ).stdout.split()[0]


def main() -> None:
    if len(sys.argv) < 5:
        raise SystemExit(
            "usage: conversazioni-0ics.py <port> <model> <cache folder> <step>..."
        )
    port, model, folder, steps = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    key = KEY.read_text().strip()
    files = sources()
    for step in steps:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/messages",
            data=json.dumps(body(files, model, step)).encode(),
            headers={
                "content-type": "application/json",
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
            },
        )
        start = time.time()
        with urllib.request.urlopen(request, timeout=3600) as response:
            usage = json.load(response)["usage"]
        seconds = time.time() - start
        print(
            f"{step}: {seconds:.1f} s, input {usage.get('input_tokens')}, read from the cache "
            f"{usage.get('cache_read_input_tokens') or 0}, cache on disk {megabytes(folder)} MiB",
            flush=True,
        )


if __name__ == "__main__":
    main()
