"""Command line interface: ``vt2md``."""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional, Sequence

from . import __version__
from .parser import Report, parse_file
from .render import render_document

_FAIL_MODES = ("none", "violation", "unconstrained", "any")

_ASCII_MAP = {
    "\u2705": "[MET]",
    "\u274c": "[FAIL]",
    "\u26a0\ufe0f": "[NO SUMMARY]",
    "\u26a0": "[NO SUMMARY]",
    "\u2014": "-",
}


def _ascii_fy(text: str) -> str:
    for source, target in _ASCII_MAP.items():
        text = text.replace(source, target)
    return text


def _emit(text: str, stream) -> None:
    """Write ``text`` even when the console codec cannot represent it."""
    try:
        stream.write(text)
        return
    except UnicodeEncodeError:
        pass
    reconfigure = getattr(stream, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(encoding="utf-8", errors="replace")
            stream.write(text)
            return
        except (ValueError, OSError):  # pragma: no cover - exotic streams
            pass
    stream.write(text.encode("ascii", "replace").decode("ascii"))


def _violated(report: Report) -> bool:
    if report.met is False:
        return True
    return report.slack() is not None and (report.slack() or 0) < 0


def _unconstrained(report: Report) -> bool:
    return report.unconstrained_count() > 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vt2md",
        description="Convert Xilinx Vivado timing reports (report_timing_summary / report_timing) to Markdown.",
    )
    parser.add_argument("reports", nargs="+", metavar="REPORT", help="timing report (.rpt) files")
    parser.add_argument("-o", "--output", help="write Markdown here instead of stdout")
    parser.add_argument("--top", type=int, default=5, help="worst paths / clock rows to show (default: 5)")
    parser.add_argument("--lang", choices=("en", "zh"), default="en", help="output language (default: en)")
    parser.add_argument("--title", help="document title used when several reports are merged")
    parser.add_argument(
        "--fail-on",
        choices=_FAIL_MODES,
        default="none",
        metavar="{" + ",".join(_FAIL_MODES) + "}",
        help="return exit code 1 when the selected condition is found (default: none)",
    )
    parser.add_argument(
        "--ascii",
        action="store_true",
        help="use ASCII markers instead of emoji (useful on GBK consoles and plain-text logs)",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="do not print the one-line summary")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _exit_code(mode: str, reports: Sequence[Report]) -> int:
    if mode == "none":
        return 0
    hits = []
    for report in reports:
        if mode in ("violation", "any") and _violated(report):
            hits.append(report.path)
        if mode in ("unconstrained", "any") and _unconstrained(report):
            hits.append(report.path)
    return 1 if hits else 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    reports: List[Report] = []
    for path in args.reports:
        if not os.path.isfile(path):
            print(f"vt2md: error: no such report: {path}", file=sys.stderr)
            return 2
        try:
            reports.append(parse_file(path))
        except Exception as error:  # pragma: no cover - defensive
            print(f"vt2md: error: failed to parse {path}: {error}", file=sys.stderr)
            return 2

    markdown = render_document(reports, top=max(args.top, 1), lang=args.lang, title=args.title)
    if args.ascii:
        markdown = _ascii_fy(markdown)

    if args.output:
        directory = os.path.dirname(os.path.abspath(args.output))
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(markdown)
    else:
        _emit(markdown, sys.stdout)

    code = _exit_code(args.fail_on, reports)
    if not args.quiet:
        violated = sum(1 for report in reports if _violated(report))
        state = "FAIL" if code else "OK"
        target = args.output if args.output else "stdout"
        extra = f", {violated} violated" if violated else ""
        _emit(f"vt2md: {len(reports)} report(s){extra} -> {target} [{state}]\n", sys.stderr)
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
