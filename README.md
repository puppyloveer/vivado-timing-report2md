# vivado-timing-report2md

[![ci](https://github.com/puppyloveer/vivado-timing-report2md/actions/workflows/ci.yml/badge.svg)](https://github.com/puppyloveer/vivado-timing-report2md/actions/workflows/ci.yml)
[![python](https://img.shields.io/badge/python-3.8%2B-blue)](https://www.python.org)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Turn a Vivado timing report into a Markdown table you can actually paste into a pull request,
a CI job summary, or a README.

```
vivado → report_timing_summary → timing_impl.rpt (56 KB of fixed-width text)
                                          ↓  vt2md
                        summary + worst paths + constraint findings (2 KB of Markdown)
```

![how it works](docs/how-it-works.png)

<sub>Chinese labels; the same figure lives in [README.zh-CN.md](README.zh-CN.md).</sub>

**Status: ❌ timing NOT met** — worst slack -1.560 ns, 1346 failing endpoints

## Why

After `write_bitstream` you get a 50 KB text report. Nobody reads it in a PR, and a screenshot of
the Vivado GUI cannot be diffed or grepped. This tool pulls out the only four things that matter —
worst slack, total violation, failing endpoints, and *which path* fails — and writes them as a
Markdown table that lives next to your RTL.

It also gives you a CI gate: `--fail-on violation` returns exit code 1, so a timing regression
breaks the build instead of silently shipping.

## Install

```bash
pip install vivado-timing-report2md
# or, from a checkout:
pip install -e .
```

No runtime dependencies. Python 3.8+.

## Usage

```bash
vt2md timing_impl.rpt                     # Markdown to stdout
vt2md timing_impl.rpt -o TIMING.md        # write a file
vt2md a.rpt b.rpt --title "50 vs 25 MHz"  # merge several reports into one table set
vt2md timing_impl.rpt --top 10            # show 10 worst paths instead of 5
vt2md timing_impl.rpt --lang zh           # Chinese output
vt2md timing_impl.rpt --ascii             # no emoji (GBK consoles, plain-text logs)
vt2md timing_impl.rpt --fail-on violation # exit 1 when the design does not meet timing
```

`python -m vivado_tim2md` works the same way.

### What you get

```markdown
# fpga_top

**Status: ✅ timing MET** — worst slack +9.777 ns

### Summary

| Metric | Setup (max) | Hold (min) | Pulse width |
|---|---|---|---|
| Worst slack (ns) | +9.777 | +0.078 | +9.500 |
| Total violation (ns) | 0.000 | 0.000 | 0.000 |
| Failing / total endpoints | 0 / 110406 | 0 / 110406 | 0 / 13985 |

### Worst setup paths

| # | Slack (ns) | Startpoint | Endpoint | Path group | Levels |
|---|---|---|---|---|---|
| 1 | +9.777 | u_soc/u_core/em_alu_reg[1]/C | u_soc/u_core/u_csr/minstret_reg[50]/CE | clk_core | 19 |
```

Full files: [`docs/example_met.md`](docs/example_met.md),
[`docs/example_violated.md`](docs/example_violated.md).

Sections are emitted only when the report actually contains them:

| Section | Source |
|---|---|
| Summary | `Design Timing Summary` |
| Clocks | `Clock Summary` |
| Worst setup / hold paths | `Timing Details` |
| Intra-clock / Inter-clock | clock tables (rows without slack are dropped) |
| Constraint checks | `check_timing` findings with severity and sample pins |

## CI gate

```yaml
- name: Timing report
  run: |
    pip install vivado-timing-report2md
    vt2md build/timing_impl.rpt -o TIMING.md --fail-on violation

- name: Publish to job summary
  if: always()
  run: cat TIMING.md >> "$GITHUB_STEP_SUMMARY"
```

`--fail-on` accepts:

| value | fails when |
|---|---|
| `none` (default) | never |
| `violation` | WNS < 0, WHS < 0, or any detailed path has negative slack |
| `unconstrained` | `check_timing` reports unclocked registers or unconstrained endpoints |
| `any` | either of the above |

## Notes and limits

- Parses the **text** `report_timing_summary` / `report_timing` output. It does not read `.rpx`,
  `.dcp` or the binary reports.
- Device, clock and pin names containing spaces are not supported (Vivado does not emit them).
- Pulse-width checks are reported in the summary but individual pulse-width paths are not itemized.
- Verified against Vivado 2019.2 reports (Windows). Later versions share the same table layout —
  if your report renders wrong, please attach it as a fixture in an issue.

## Contributing

Fixtures are the most useful contribution: a report where the parser gets something wrong.
Add it under `tests/fixtures/`, a test in `tests/`, then:

```bash
pip install -e ".[dev]"
pytest -q
```

## License

MIT. The reports under `tests/fixtures/` come from a real RV32I SoC build on an
xc7a200tfbg676-1 and were sanitised (hostname and build path only).
