"""Parse Xilinx Vivado timing reports into plain Python objects.

Supported inputs
----------------
* ``report_timing_summary`` (with or without ``-max_paths``)
* ``report_timing`` (single / few paths, no summary)

The parser is deliberately tolerant: Vivado has changed column widths and
wording between 2018.3 and 2024.x, so every table is located by its header
tokens and sliced with the dashes of the ruler line underneath it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------- #
# data model
# --------------------------------------------------------------------------- #


@dataclass
class Summary:
    """Design Timing Summary block (setup / hold / pulse-width)."""

    wns: Optional[float] = None
    tns: Optional[float] = None
    tns_failing: Optional[int] = None
    tns_total: Optional[int] = None
    whs: Optional[float] = None
    ths: Optional[float] = None
    ths_failing: Optional[int] = None
    ths_total: Optional[int] = None
    wpws: Optional[float] = None
    tpws: Optional[float] = None
    tpws_failing: Optional[int] = None
    tpws_total: Optional[int] = None

    @property
    def setup_ok(self) -> Optional[bool]:
        if self.wns is None:
            return None
        return self.wns >= 0

    @property
    def hold_ok(self) -> Optional[bool]:
        if self.whs is None:
            return None
        return self.whs >= 0

    @property
    def ok(self) -> Optional[bool]:
        """``True`` / ``False`` / ``None`` (nothing constrained)."""
        flags = [f for f in (self.setup_ok, self.hold_ok) if f is not None]
        if not flags:
            return None
        return all(flags)


@dataclass
class ClockRow:
    name: str
    period: Optional[float] = None
    frequency: Optional[float] = None
    waveform: str = ""


@dataclass
class ClockPairRow:
    """A row of the intra/inter clock tables."""

    from_clock: str
    to_clock: str
    wns: Optional[float] = None
    tns: Optional[float] = None
    failing: Optional[int] = None
    total: Optional[int] = None


@dataclass
class TimingPath:
    """One detailed path from the Timing Details section."""

    slack: Optional[float]
    violated: Optional[bool]
    kind: str = "setup"  # setup / hold / pulse width
    startpoint: str = ""
    endpoint: str = ""
    path_group: str = ""
    path_type: str = ""
    logic_levels: Optional[int] = None
    launch_clock: str = ""
    capture_clock: str = ""


@dataclass
class CheckIssue:
    """One ``check_timing`` finding."""

    check: str
    count: int
    description: str = ""
    severity: str = ""
    examples: List[str] = field(default_factory=list)


@dataclass
class Report:
    path: str = ""
    meta: Dict[str, str] = field(default_factory=dict)
    met: Optional[bool] = None
    summary: Optional[Summary] = None
    clocks: List[ClockRow] = field(default_factory=list)
    intra_clock: List[ClockPairRow] = field(default_factory=list)
    inter_clock: List[ClockPairRow] = field(default_factory=list)
    paths: List[TimingPath] = field(default_factory=list)
    checks: List[CheckIssue] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    # -- convenience --------------------------------------------------------
    @property
    def design(self) -> str:
        return self.meta.get("Design", "")

    @property
    def device(self) -> str:
        return self.meta.get("Device", "")

    @property
    def tool(self) -> str:
        return self.meta.get("Tool Version", "")

    def worst_paths(self, kind: str = "setup", limit: int = 5) -> List[TimingPath]:
        rows = [p for p in self.paths if p.kind == kind and p.slack is not None]
        rows.sort(key=lambda p: p.slack)  # type: ignore[arg-type,return-value]
        return rows[:limit]

    def slack(self) -> Optional[float]:
        """Worst negative slack across every detailed path, if any."""
        values = [p.slack for p in self.paths if p.slack is not None]
        return min(values) if values else None

    def unconstrained_count(self) -> int:
        total = 0
        for issue in self.checks:
            if issue.check in ("unconstrained_internal_endpoints", "no_clock"):
                total += issue.count
        return total


# --------------------------------------------------------------------------- #
# low level helpers
# --------------------------------------------------------------------------- #

_RULER = re.compile(r"^[\s-]+$")
_DASH_RUN = re.compile(r"-+")
_SECTION_BANNER = re.compile(r"^\|\s+(.+?)\s*$")


def read_text(path: str) -> str:
    """Read a report file, tolerating UTF-8 BOM and stray non-ASCII bytes."""
    with open(path, "rb") as handle:
        raw = handle.read()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace")


def _to_float(token: str) -> Optional[float]:
    token = token.strip()
    if not token:
        return None
    low = token.lower()
    if low in {"inf", "-inf", "+inf"}:
        return None  # nothing constrained -> treat as "not reported"
    if low in {"na", "n/a", "-", "--"}:
        return None
    try:
        return float(token)
    except ValueError:
        return None


def _to_int(token: str) -> Optional[int]:
    token = token.strip()
    if not token:
        return None
    try:
        return int(token)
    except ValueError:
        value = _to_float(token)
        return int(value) if value is not None else None


def _column_spans(ruler: str) -> List[Tuple[int, int]]:
    return [(m.start(), m.end()) for m in _DASH_RUN.finditer(ruler)]


def _find_ruler(lines: Sequence[str], header_idx: int) -> Optional[int]:
    for idx in range(header_idx + 1, min(header_idx + 4, len(lines))):
        line = lines[idx]
        if line.strip() and _RULER.match(line) and "-" in line:
            return idx
    return None


def _read_table(
    lines: Sequence[str],
    tokens: Sequence[str],
    start: int = 0,
    stop: Optional[int] = None,
) -> Tuple[List[str], List[List[str]], int]:
    """Locate a fixed-width table and return ``(headers, rows, next_index)``.

    ``tokens`` are substrings that must all appear in the header line.
    """
    stop = len(lines) if stop is None else stop
    for idx in range(start, stop):
        header = lines[idx]
        if not all(token in header for token in tokens):
            continue
        ruler_idx = _find_ruler(lines, idx)
        if ruler_idx is None:
            continue
        spans = _column_spans(lines[ruler_idx])
        if len(spans) < len(tokens):
            continue
        starts = [span[0] for span in spans]
        ends = [span[1] for span in spans]
        last = len(starts) - 1
        # Header labels are left-aligned to the ruler, numeric values are
        # right-aligned to it, so both directions can overflow. Column type is
        # taken from the header text, which decides which edge to trust.
        headers = [
            _norm_header(lines[ruler_idx - 1][starts[i] : (starts[i + 1] if i < last else None)])
            for i in range(len(starts))
        ]
        numeric = [_is_numeric_column(headers[i]) for i in range(len(starts))]
        rows: List[List[str]] = []
        cursor = ruler_idx + 1
        while cursor < stop:
            line = lines[cursor]
            if not line.strip():
                break
            if line.lstrip().startswith(("|", "---")):
                break
            rights = [
                (ends[i] if numeric[i] else starts[i + 1]) if i < last else len(line)
                for i in range(len(starts))
            ]
            bounds = [0] + rights[:-1]
            row = [line[bounds[i] : max(rights[i], bounds[i])].strip() for i in range(len(starts))]
            if any(row):
                rows.append(row)
            cursor += 1
        return headers, rows, cursor
    return [], [], start


def _is_numeric_column(header: str) -> bool:
    if header.startswith("waveform"):
        return False
    return any(
        token in header
        for token in ("(ns)", "(mhz)", "endpoints", "wns", "tns", "whs", "ths", "wpws", "tpws", "levels")
    )




def _norm_header(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def _pick(headers: Sequence[str], row: Sequence[str], *names: str):
    """Return the first cell whose header starts with one of ``names``."""
    for name in names:
        key = name.lower()
        for idx, head in enumerate(headers):
            if head.startswith(key) and idx < len(row):
                return row[idx]
    return ""


# --------------------------------------------------------------------------- #
# section parsers
# --------------------------------------------------------------------------- #

_MET_RE = re.compile(r"timing constraints are (not )?met", re.IGNORECASE)
_SLACK_RE = re.compile(
    r"^\s*Slack\s*(?:\((MET|VIOLATED)\))?\s*:\s*(-?\d+(?:\.\d+)?|inf)\s*ns",
    re.IGNORECASE,
)
_CHECK_HEAD = re.compile(r"^\s*(\d+)\.\s+checking\s+(.+?)\s*$")
_CHECK_BODY = re.compile(
    r"^\s*There\s+(?:is|are)\s+(\d+)\s+(.*?)(?:\s*\((HIGH|MEDIUM|LOW)\))?\s*$"
)
_FIELD = re.compile(r"^\s*(Source|Destination|Path Group|Path Type|Logic Levels)\s*:\s*(.+?)\s*$")
_CLOCK_HINT = re.compile(r"Clock:\s*(\S+)\s*$")


def _parse_meta(lines: Sequence[str]) -> Dict[str, str]:
    meta: Dict[str, str] = {}
    for line in lines[:20]:
        match = re.match(r"^\|\s*([A-Za-z][\w /]*?)\s*:\s*(.+?)\s*\|?\s*$", line)
        if match:
            meta[match.group(1).strip()] = match.group(2).strip()
    return meta


def _parse_summary(lines: Sequence[str]) -> Optional[Summary]:
    headers, rows, _ = _read_table(lines, ("WNS(ns)", "TNS(ns)", "WHS(ns)"))
    if not rows:
        return None
    row = rows[0]
    get = lambda *names: _pick(headers, row, *names)  # noqa: E731
    return Summary(
        wns=_to_float(get("wns")),
        tns=_to_float(get("tns(ns)", "tns")),
        tns_failing=_to_int(get("tnsfailing", "tnsfailingendpoints")),
        tns_total=_to_int(get("tnstotal", "tnstotalendpoints")),
        whs=_to_float(get("whs")),
        ths=_to_float(get("ths(ns)", "ths")),
        ths_failing=_to_int(get("thsfailing", "thsfailingendpoints")),
        ths_total=_to_int(get("thstotal", "thstotalendpoints")),
        wpws=_to_float(get("wpws")),
        tpws=_to_float(get("tpws(ns)", "tpws")),
        tpws_failing=_to_int(get("tpwsfailing", "tpwsfailingendpoints")),
        tpws_total=_to_int(get("tpwstotal", "tpwstotalendpoints")),
    )


def _parse_clocks(lines: Sequence[str]) -> List[ClockRow]:
    headers, rows, _ = _read_table(lines, ("Clock", "Period(ns)", "Frequency(MHz)"))
    clocks: List[ClockRow] = []
    for row in rows:
        name = _pick(headers, row, "clock")
        if not name or name.lower() == "clock":
            continue
        clocks.append(
            ClockRow(
                name=name,
                period=_to_float(_pick(headers, row, "period")),
                frequency=_to_float(_pick(headers, row, "frequency")),
                waveform=_pick(headers, row, "waveform"),
            )
        )
    return clocks


def _parse_clock_table(lines: Sequence[str], tokens: Sequence[str], inter: bool) -> List[ClockPairRow]:
    headers, rows, _ = _read_table(lines, tokens)
    joined = "".join(headers)
    result: List[ClockPairRow] = []
    for row in rows:
        if inter or "fromclock" in joined:
            from_clock = _pick(headers, row, "fromclock")
            to_clock = _pick(headers, row, "toclock")
        else:
            from_clock = _pick(headers, row, "clock")
            to_clock = from_clock
        if not from_clock and not to_clock:
            continue
        result.append(
            ClockPairRow(
                from_clock=from_clock,
                to_clock=to_clock,
                wns=_to_float(_pick(headers, row, "wns")),
                tns=_to_float(_pick(headers, row, "tns")),
                failing=_to_int(_pick(headers, row, "tnsfailing")),
                total=_to_int(_pick(headers, row, "tnstotal")),
            )
        )
    return result


def _parse_paths(lines: Sequence[str], limit: Optional[int] = None) -> List[TimingPath]:
    paths: List[TimingPath] = []
    kind = "setup"
    for idx, line in enumerate(lines):
        if "Max Delay Paths" in line:
            kind = "setup"
        elif "Min Delay Paths" in line:
            kind = "hold"
        elif "Pulse Width Checks" in line:
            kind = "pulse width"
        match = _SLACK_RE.match(line)
        if not match:
            continue
        raw_kind, raw_slack = match.group(1), match.group(2)
        violated: Optional[bool] = None
        if raw_kind:
            violated = raw_kind.upper() == "VIOLATED"
        path = TimingPath(slack=_to_float(raw_slack), violated=violated, kind=kind)
        for probe in lines[idx + 1 : idx + 30]:
            if _SLACK_RE.match(probe):
                break
            field_match = _FIELD.match(probe)
            if field_match:
                key, value = field_match.group(1).lower(), field_match.group(2)
                if key == "source":
                    path.startpoint = value
                elif key == "destination":
                    path.endpoint = value
                elif key == "path group":
                    path.path_group = value
                elif key == "path type":
                    path.path_type = value
                elif key == "logic levels":
                    # "Logic Levels: 21  (35 combinational logic + 0 IO + 0 other)"
                    parts = value.split()
                    path.logic_levels = _to_int(parts[0]) if parts else None
            elif "From Clock:" in probe:
                hint = _CLOCK_HINT.search(probe)
                if hint:
                    path.launch_clock = hint.group(1)
            elif "To Clock:" in probe:
                hint = _CLOCK_HINT.search(probe)
                if hint:
                    path.capture_clock = hint.group(1)
        paths.append(path)
        if limit and len(paths) >= limit:
            break
    return paths


def _parse_checks(lines: Sequence[str]) -> List[CheckIssue]:
    issues: List[CheckIssue] = []
    starts = [(idx, m.group(2).strip()) for idx, line in enumerate(lines) for m in [_CHECK_HEAD.match(line)] if m]
    for pos, (idx, check) in enumerate(starts):
        end = starts[pos + 1][0] if pos + 1 < len(starts) else len(lines)
        current: Optional[CheckIssue] = None
        for line in lines[idx + 1 : end]:
            body = _CHECK_BODY.match(line)
            if body:
                current = CheckIssue(
                    check=check,
                    count=int(body.group(1)),
                    description=body.group(2).strip(),
                    severity=(body.group(3) or "").upper(),
                )
                issues.append(current)
                continue
            if current is not None:
                stripped = line.strip()
                if not stripped or stripped.startswith(("|", "---", "Table of Contents")):
                    continue
                if len(current.examples) < 3:
                    current.examples.append(stripped)
    return [issue for issue in issues if issue.count > 0]


# --------------------------------------------------------------------------- #
# public API
# --------------------------------------------------------------------------- #


def parse(text: str, path: str = "<string>") -> Report:
    """Parse one timing report held in ``text``."""
    text = text.lstrip("\ufeff")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    report = Report(path=path, meta=_parse_meta(lines))

    met_flags = [m.group(0) for m in _MET_RE.finditer(text)]
    if met_flags:
        report.met = not _MET_RE.search(met_flags[-1]).group(1)  # type: ignore[union-attr]

    report.summary = _parse_summary(lines)
    if report.summary and report.met is None:
        report.met = report.summary.ok
    report.clocks = _parse_clocks(lines)
    report.intra_clock = _parse_clock_table(lines, ("Clock", "WNS(ns)", "TNS(ns)"), inter=False)
    report.inter_clock = _parse_clock_table(lines, ("From Clock", "To Clock", "WNS(ns)"), inter=True)
    report.paths = _parse_paths(lines)
    report.checks = _parse_checks(lines)

    if report.summary is None:
        report.warnings.append("no Design Timing Summary found (report_timing without summary?)")
    if not report.paths:
        report.warnings.append("no detailed timing paths found")
    return report


def parse_file(path: str) -> Report:
    """Parse a timing report from disk."""
    return parse(read_text(path), path=path)
