# vivado-timing-report2md

[🇬🇧 English](README.md) | 🇨🇳 中文

把 Vivado 的时序报告（`report_timing_summary` / `report_timing`）转成 Markdown，用于 PR、
CI 摘要和 README。

写完 `write_bitstream` 之后你会得到一个 50 KB 的定宽文本报告：PR 里没人看，截图又没法 diff。
这个工具只抽四件事——最差裕量、总违例、失败端点数、以及**到底哪条路径挂了**——写成一张能
跟着 RTL 一起提交的表。再配一条 `--fail-on violation`，时序回退会直接让 CI 变红。

![这个工程在做什么](docs/how-it-works.png)

## 安装

```bash
pip install vivado-timing-report2md
```

无运行时依赖，Python 3.9+。

## 用法

```bash
vt2md timing_impl.rpt                      # 输出到 stdout
vt2md timing_impl.rpt -o TIMING.md         # 写文件
vt2md a.rpt b.rpt --title "50 vs 25 MHz"   # 多份报告合并
vt2md timing_impl.rpt --top 10             # 显示 10 条最差路径
vt2md timing_impl.rpt --lang zh            # 中文输出
vt2md timing_impl.rpt --ascii              # 不用 emoji（GBK 控制台/纯文本日志）
vt2md timing_impl.rpt --fail-on violation  # 时序不满足时退出码 1
```

### 输出示例

```markdown
### 总体汇总

| 指标 | 建立时间（max） | 保持时间（min） | 脉宽 |
|---|---|---|---|
| 最差裕量（ns） | -1.560 | +0.024 | +8.750 |
| 总违例（ns） | -950.390 | 0.000 | 0.000 |
| 失败 / 总端点 | 1346 / 110407 | 0 / 110407 | 0 / 13984 |
```

完整示例：[`docs/example_met.md`](docs/example_met.md)、
[`docs/example_violated.md`](docs/example_violated.md)。

## CI 门禁

```yaml
- name: Timing report
  run: |
    pip install vivado-timing-report2md
    vt2md build/timing_impl.rpt -o TIMING.md --fail-on violation

- name: Publish to job summary
  if: always()
  run: cat TIMING.md >> "$GITHUB_STEP_SUMMARY"
```

`--fail-on` 取值：`none`（默认）、`violation`（WNS/WHS 为负或有负裕量路径）、
`unconstrained`（有未加时钟约束的寄存器/未约束端点）、`any`（任一）。

## 说明与限制

- 解析**文本**版报告，不读 `.rpx` / `.dcp`。
- 不含空格的器件、时钟、引脚名（Vivado 不会输出带空格的）。
- 脉宽检查只进汇总，不逐条列路径。
- 在 Vivado 2019.2（Windows）上验证；更新版本表格布局一致，若有问题请把报告脱敏后作为
  fixture 提 issue。

## 为什么做这个

写 RV32I SoC 时同一个设计跑 25 MHz 过、50 MHz 差 −1.56 ns。这个结论值得写进 README，
但每次都靠肉眼从报告里抄数字——于是写了这个小工具，顺手也给自己的仓库加了一条时序门禁。

## 许可证

MIT。`tests/fixtures/` 下的报告来自一次真实 RV32I SoC 构建（xc7a200tfbg676-1），
仅脱敏了主机名与构建路径。
