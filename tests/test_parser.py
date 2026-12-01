"""Parser tests against real Vivado 2019.2 reports."""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from vivado_tim2md import parser  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
MET = os.path.join(FIXTURES, "timing_met_25mhz.rpt")
VIOLATED = os.path.join(FIXTURES, "timing_violated_50mhz.rpt")


@pytest.fixture(scope="module")
def met():
    return parser.parse_file(MET)


@pytest.fixture(scope="module")
def violated():
    return parser.parse_file(VIOLATED)


def test_meta_block(met):
    assert met.design == "fpga_top"
    assert met.device == "7a200t-fbg676"
    assert "Vivado v.2019.2" in met.tool


def test_met_summary(met):
    summary = met.summary
    assert summary is not None
    assert summary.wns == pytest.approx(9.777)
    assert summary.tns == pytest.approx(0.0)
    assert summary.tns_failing == 0
    assert summary.tns_total == 110406
    assert summary.whs == pytest.approx(0.078)
    assert summary.wpws == pytest.approx(9.5)
    assert met.met is True
    assert summary.ok is True


def test_violated_summary_keeps_signs(violated):
    """Right-aligned values overflow their dash ruler; the minus sign must survive."""
    summary = violated.summary
    assert summary is not None
    assert summary.wns == pytest.approx(-1.56)
    assert summary.tns == pytest.approx(-950.39)
    assert summary.tns_failing == 1346
    assert violated.met is False


def test_clock_summary(met):
    names = [clock.name for clock in met.clocks]
    assert names == ["clk_50M", "clk_core"]
    assert met.clocks[0].period == pytest.approx(20.0)
    assert met.clocks[0].frequency == pytest.approx(50.0)
    assert met.clocks[1].period == pytest.approx(40.0)
    assert met.clocks[0].waveform == "{0.000 10.000}"


def test_worst_path(met):
    paths = met.worst_paths("setup", 2)
    assert paths, "expected setup paths"
    assert paths[0].slack == pytest.approx(9.777)
    assert paths[0].startpoint == "u_soc/u_core/em_alu_reg[1]/C"
    assert paths[0].endpoint == "u_soc/u_core/u_csr/minstret_reg[50]/CE"
    assert paths[0].path_group == "clk_core"
    assert paths[0].logic_levels == 19


def test_violated_paths_are_negative(violated):
    paths = violated.worst_paths("setup", 5)
    assert len(paths) == 5
    assert all(path.slack < 0 for path in paths)
    assert paths[0].slack == pytest.approx(-1.56)
    assert paths[0].path_group == "clk_50M"


def test_clock_tables(met):
    intra = {row.from_clock: row for row in met.intra_clock}
    assert intra["clk_core"].wns == pytest.approx(9.777)
    assert intra["clk_core"].total == 110405
    # the pulse-width-only clk_50M row keeps its data but carries no slack
    assert intra["clk_50M"].wns is None
    assert met.inter_clock and met.inter_clock[0].to_clock == "clk_50M"
    assert met.inter_clock[0].wns == pytest.approx(16.344)


def test_check_timing_with_verbose(met):
    issues = {(issue.check, issue.severity): issue for issue in met.checks}
    assert issues[("no_input_delay", "HIGH")].count == 1
    assert issues[("no_input_delay", "HIGH")].examples[:1] == ["reset_btn"]
    assert issues[("no_input_delay", "MEDIUM")].count == 9
    assert issues[("no_output_delay", "MEDIUM")].count == 9


def test_check_timing_without_verbose_has_no_examples(violated):
    """The 50 MHz run omitted -check_timing_verbose, so ports are not listed."""
    issues = {(issue.check, issue.severity): issue for issue in violated.checks}
    assert issues[("no_input_delay", "HIGH")].count == 1
    assert issues[("no_input_delay", "HIGH")].examples == []


def test_no_zero_count_checks(met):
    assert all(issue.count > 0 for issue in met.checks)


def test_parse_tolerates_crlf_and_bom():
    text = "\ufeff" + "Slack (VIOLATED) :        -0.250ns\r\n  Source: a/b\r\n  Destination: c/d\r\n"
    report = parser.parse(text)
    assert report.paths and report.paths[0].slack == pytest.approx(-0.25)
    assert report.paths[0].startpoint == "a/b"
    assert report.paths[0].endpoint == "c/d"


def test_report_timing_without_summary_degrades_gracefully():
    text = (
        "Copyright 1986-2019 Xilinx, Inc. All Rights Reserved.\n"
        "Slack (MET) :             0.500ns  (required time - arrival time)\n"
        "  Source:                 u_a/q_reg/C\n"
        "  Destination:            u_b/d_reg/D\n"
        "  Path Group:             clk\n"
        "  Path Type:              Setup (Max at Slow Process Corner)\n"
    )
    report = parser.parse(text)
    assert report.summary is None
    assert report.met is None
    assert report.paths[0].violated is False
    assert any("Design Timing Summary" in warning for warning in report.warnings)
