#!/usr/bin/env python3
#
# Copyright 2026 The Ethos maintainers
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

"""Render the README demo asset from a real `ethos verify` run.

The asset under the README title is not a mock-up. This script runs the two commands the
README's own quick start publishes, asserts their documented exit codes, pipes real stdout
through the `jq` filter it displays, and draws the captured lines. Every character in the
terminal body is bytes the CLI actually emitted in this tree.

The output is deterministic: no timestamps, no generated ids, no measured values, geometry
derived only from the captured text. Regenerating it twice produces byte-identical SVG, which
is the same property `docs/determinism-contract.md` requires of product artifacts. CI
regenerates it and compares against the committed copy, so the picture cannot drift from the
behavior it claims to show.

Usage:
    python3 scripts/render-readme-demo.py              # write the committed asset
    python3 scripts/render-readme-demo.py --check      # fail if the committed asset is stale
    python3 scripts/render-readme-demo.py --out PATH   # write elsewhere (double-run checks)
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT / "docs/assets/readme-demo.svg"

SOURCE = "schemas/examples/document.example.json"

# The two cases the README quick start publishes, with the exit codes it documents.
CASES = (
    {
        "citations": "examples/verify/native_ungrounded_citations.json",
        "jq": ".predicate.checks[] | {id, status, reason}",
        "exit": 1,
    },
    {
        "citations": "examples/verify/native_grounded_citations.json",
        "jq": ".predicate.checks[] | {id, status, evidence_tier}",
        "exit": 0,
    },
)

# Terminal geometry. CHAR_WIDTH is a deliberate over-estimate of the advance width of a
# 13px monospace glyph, so the panel still contains its text under whichever monospace
# face the viewer's platform resolves from the stack below.
FONT_STACK = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
FONT_SIZE = 13
CHAR_WIDTH = 8.0
LINE_HEIGHT = 19
PAD = 18
CHROME = 32
MIN_WIDTH = 720

# GitHub-dark-like palette. A dark panel carries its own background, so the asset reads the
# same against a light or a dark README.
BG = "#0d1117"
CHROME_BG = "#161b22"
BORDER = "#30363d"
TEXT = "#c9d1d9"
DIM = "#8b949e"
PROMPT = "#7ee787"
GOOD = "#7ee787"
BAD = "#ff7b72"
DOTS = ("#ff5f57", "#febc2e", "#28c840")

GOOD_STATUSES = frozenset({"grounded"})


def fail(message: str) -> None:
    raise SystemExit(f"README-DEMO {message}")


def resolve_binary(explicit: str | None) -> str:
    candidate = explicit or os.environ.get("ETHOS_BIN") or str(ROOT / "target/debug/ethos")
    # Resolved before returning: run_case executes with cwd=ROOT, so a relative candidate
    # would be validated against the caller's directory and then executed against ROOT.
    path = Path(candidate).resolve()
    if not path.is_file():
        fail(f"ethos binary not found at {candidate}; run: cargo build --locked -p ethos-cli")
    return str(path)


def run_case(binary: str, case: dict) -> list[str]:
    """Run one README command, assert its documented exit code, return the jq lines."""
    argv = [
        binary,
        "verify",
        SOURCE,
        "--citations",
        case["citations"],
        "--fail-on-ungrounded",
    ]
    proc = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != case["exit"]:
        fail(
            f"{case['citations']} exited {proc.returncode}, README documents {case['exit']}; "
            f"stderr: {proc.stderr.strip()[:200]}"
        )
    if not proc.stdout.strip():
        fail(f"{case['citations']} produced no report on stdout")

    filtered = subprocess.run(
        ["jq", "-c", case["jq"]],
        input=proc.stdout,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if filtered.returncode != 0:
        fail(f"jq failed on {case['citations']}: {filtered.stderr.strip()[:200]}")

    lines = filtered.stdout.splitlines()
    if not lines:
        fail(f"jq filter matched nothing for {case['citations']}")
    return lines


def transcript(binary: str) -> list[tuple[str, str]]:
    """Build the (kind, text) lines of the terminal body from real runs."""
    lines: list[tuple[str, str]] = []
    for index, case in enumerate(CASES):
        if index:
            lines.append(("blank", ""))
        lines.append(("prompt", f"ethos verify {SOURCE} \\"))
        lines.append(("cont", f"  --citations {case['citations']} \\"))
        lines.append(("cont", "  --fail-on-ungrounded \\"))
        lines.append(("cont", f"  | jq -c '{case['jq']}'"))
        for line in run_case(binary, case):
            lines.append(("out", line))
        lines.append(("comment", f"# ethos exit status: {case['exit']}"))
    return lines


def status_value(line: str) -> str | None:
    marker = '"status":"'
    start = line.find(marker)
    if start == -1:
        return None
    start += len(marker)
    end = line.find('"', start)
    return line[start:end] if end != -1 else None


def render_line(kind: str, text: str, y: int) -> str:
    """One <text> element. Tspans without x flow inline, so metrics stay the renderer's."""
    head = f'<text x="{PAD}" y="{y}" xml:space="preserve"'

    if kind == "prompt":
        return (
            f'{head} fill="{TEXT}"><tspan fill="{PROMPT}">$ </tspan>'
            f"{escape(text)}</text>"
        )
    if kind == "comment":
        return f'{head} fill="{DIM}">{escape(text)}</text>'
    if kind == "cont":
        return f'{head} fill="{TEXT}">{escape(text)}</text>'

    value = status_value(text)
    if value is None:
        return f'{head} fill="{TEXT}">{escape(text)}</text>'

    quoted = f'"{value}"'
    prefix, _, suffix = text.partition(quoted)
    colour = GOOD if value in GOOD_STATUSES else BAD
    return (
        f'{head} fill="{TEXT}">{escape(prefix)}'
        f'<tspan fill="{colour}">{escape(quoted)}</tspan>'
        f"{escape(suffix)}</text>"
    )


def render(binary: str) -> str:
    body = transcript(binary)

    widest = max(len(text) + (2 if kind == "prompt" else 0) for kind, text in body)
    width = max(MIN_WIDTH, int(widest * CHAR_WIDTH) + PAD * 2)
    height = CHROME + PAD + len(body) * LINE_HEIGHT + PAD - 12

    out: list[str] = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="ethos verify catching a fabricated citation, then passing a grounded one">'
    )
    out.append(
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="7.5" '
        f'fill="{BG}" stroke="{BORDER}"/>'
    )
    out.append(
        f'<path d="M0.5 8a7.5 7.5 0 0 1 7.5-7.5h{width - 16}a7.5 7.5 0 0 1 7.5 7.5v{CHROME - 8}'
        f'H0.5z" fill="{CHROME_BG}"/>'
    )
    out.append(f'<path d="M0.5 {CHROME}h{width - 1}" stroke="{BORDER}"/>')
    for index, dot in enumerate(DOTS):
        out.append(f'<circle cx="{PAD + index * 16}" cy="{CHROME / 2}" r="5" fill="{dot}"/>')
    out.append(
        f'<text x="{PAD + 56}" y="{CHROME / 2 + 4}" font-family="{FONT_STACK}" '
        f'font-size="11" fill="{DIM}">ethos verify</text>'
    )

    out.append(f'<g font-family="{FONT_STACK}" font-size="{FONT_SIZE}">')
    baseline = CHROME + PAD + 4
    for index, (kind, text) in enumerate(body):
        if kind == "blank":
            continue
        out.append(render_line(kind, text, baseline + index * LINE_HEIGHT))
    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", help="write the SVG here instead of the committed asset")
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare a fresh render against the committed asset and fail on drift",
    )
    parser.add_argument("--bin", help="ethos binary (default: $ETHOS_BIN or target/debug/ethos)")
    args = parser.parse_args()

    if shutil.which("jq") is None:
        fail("jq is required: the asset shows the output of the jq filter it displays")

    svg = render(resolve_binary(args.bin))

    if args.check:
        if not ASSET.is_file():
            fail(f"missing committed asset {ASSET.relative_to(ROOT)}")
        if ASSET.read_text(encoding="utf-8") != svg:
            fail(
                f"{ASSET.relative_to(ROOT)} is stale; "
                "regenerate with: python3 scripts/render-readme-demo.py"
            )
        print("readme demo asset green")
        return 0

    target = Path(args.out) if args.out else ASSET
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(svg, encoding="utf-8")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
