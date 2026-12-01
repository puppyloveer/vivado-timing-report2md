"""Renderer and CLI tests."""

from __future__ import annotations

import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from vivado_tim2md import cli, parser, render  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MET = os.path.join(HERE, "fixtures", "timing_met_25mhz.rpt")
VIOLATED = os.path.join(HERE, "fixtures", "timing_violated_50mhz.rpt")
UNCONSTRAINED = os.path.join(HERE, "fixtures", "timing_unconstrained.rpt")


@pytest.fixture(scope="module")
def met():
    return parser.parse_file(MET)


@pytest.fixture(scope="module")
def violated():
    return parser.parse_file(VIOLATED)


def test_render_contains_key_numbers(met):
    text = render.render(met)
    assert "fpga_top" in text
    assert "+9.777" in text
    assert "clk_core" in text
    assert "u_soc/u_core/u_csr/minstret_reg[50]/CE" in text
    assert "no_input_delay" in text


def test_render_violated_marks_failure(violated):
    text = render.render(violated)
    assert "NOT met" in text
    assert "-1.560" in text
    assert "1346 / 110407" in text


def test_render_zh(violated):
    text = render.render(violated, lang="zh")
    assert "时序不满足" in text
    assert "总体汇总" in text
    assert "最差裕量" in text
    assert "约束检查" in text


def test_render_only_violating_hold_paths(met):
    """A MET design should not get a hold-path table just because it has paths."""
    text = render.render(met)
    assert "Worst hold paths" not in text


def test_render_document_merges_two_reports(met, violated):
    text = render.render_document([met, violated], top=2)
    assert text.startswith("# Vivado timing reports")
    assert text.count("fpga_top") >= 2
    assert text.count("## ") >= 2


def test_render_document_disambiguates_same_design(met, violated):
    text = render.render_document([met, violated], top=1)
    assert "fpga_top (`timing_met_25mhz`)" in text
    assert "fpga_top (`timing_violated_50mhz`)" in text


def test_cli_writes_file(tmp_path):
    out = tmp_path / "nested" / "timing.md"
    code = cli.main([VIOLATED, "-o", str(out), "--top", "2", "-q"])
    assert code == 0
    assert out.exists()
    assert "-1.560" in out.read_text(encoding="utf-8")


def test_cli_fail_on_violation(violated):
    assert cli.main([VIOLATED, "--fail-on", "violation", "-q", "-o", os.devnull]) == 1
    assert cli.main([MET, "--fail-on", "violation", "-q", "-o", os.devnull]) == 0


def test_cli_fail_on_unconstrained():
    # a MET design that still has unclocked registers must trip the gate
    assert cli.main([UNCONSTRAINED, "--fail-on", "unconstrained", "-q", "-o", os.devnull]) == 1
    assert cli.main([UNCONSTRAINED, "--fail-on", "violation", "-q", "-o", os.devnull]) == 0
    assert cli.main([UNCONSTRAINED, "--fail-on", "any", "-q", "-o", os.devnull]) == 1


def test_cli_fail_on_any_clean_design(met):
    assert cli.main([MET, "--fail-on", "any", "-q", "-o", os.devnull]) == 0
    assert cli.main([VIOLATED, "--fail-on", "any", "-q", "-o", os.devnull]) == 1


def test_cli_ascii_mode_has_no_emoji(tmp_path):
    out = tmp_path / "timing.md"
    assert cli.main([VIOLATED, "-o", str(out), "--ascii", "-q"]) == 0
    text = out.read_text(encoding="utf-8")
    assert "[FAIL]" in text
    assert "\u274c" not in text
    assert "\u2014" not in text


def test_cli_missing_report_returns_2(capsys):
    assert cli.main(["does/not/exist.rpt", "-q"]) == 2


def test_cli_stdout_survives_gbk_console(monkeypatch):
    """Windows consoles default to GBK; emoji must not raise UnicodeEncodeError."""

    class GbkStream(io.StringIO):
        def write(self, text):  # type: ignore[override]
            text.encode("gbk")
            return super().write(text)

    stream = GbkStream()
    monkeypatch.setattr(sys, "stdout", stream)
    code = cli.main([VIOLATED, "--top", "1", "-q"])
    assert code == 0
    assert "fpga_top" in stream.getvalue()
