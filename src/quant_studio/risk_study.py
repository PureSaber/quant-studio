"""Render the collected A-share study with the same integrity gate as run downloads."""

import json
from html import escape

from quant_studio import QuantStudioError

STUDY = "strategy-output/latest/risk-study.json"
LABELS = {
    "baseline": "原始信号",
    "selected": "本次配置",
    "single_name": "仅单股",
    "industry": "仅行业",
    "factor": "仅因子",
    "liquidity": "仅退出容量",
    "fixed": "固定预算",
    "inverse_volatility": "逆波动率",
    "covariance": "协方差",
    "tight": "预算 × 0.8",
    "loose": "预算 × 1.2",
}
STATES = {
    "normal": "正常",
    "restricted": "限制加仓",
    "reduce_only": "只许减仓",
    "paused": "暂停",
    "recovering": "逐步恢复",
    "cooldown": "等待恢复",
    "review": "复核",
}


def study_page(root, run_id):
    from quant_studio.server import _layout, resolve_run_asset

    path = resolve_run_asset(root, run_id, STUDY)
    result = json.loads((path.parents[2] / "result.json").read_text(encoding="utf-8"))
    if result["status"] != "succeeded":
        raise QuantStudioError("研究运行未成功")
    data = json.loads(path.read_text(encoding="utf-8"))
    source = "合成数据" if data["evidence_kind"] == "synthetic" else "历史模拟"
    cases = data["cases"]
    selected = cases["selected"]["holdout"]
    url = f"/runs/{escape(run_id)}"
    body = f"""<header class="page-head"><a href="{url}">返回模拟账本</a>
<h1>风控效果研究</h1><p class="lede">{source} · {data["sessions"]:d} 个交易日 ·
留出期从 {escape(data["holdout_start"])} 开始 ·
相同因子信号、调仓日和费用规则</p></header>
<section class="panel"><h2>本次配置相对原始信号 · 留出期</h2>
<p>净收益差 <strong>{selected["net_effect"]:+.2%}</strong>　
最大回撤改善 <strong>{selected["drawdown_saved"]:+.2%}</strong>　
费用贡献 <strong>{selected["fee_effect"]:+.2%}</strong></p>
<p>净收益差等于扣除显式费用前的收益差加费用贡献。滑点已反映在成交价中。
负的回撤改善表示回撤扩大。短期样本的年化结果仅供核对。</p></section>"""
    for key, title in (
        ("holdout", "留出期"),
        ("train", "前段样本"),
        ("full", "完整区间"),
    ):
        rows = []
        for name, label in LABELS.items():
            v = cases[name][key]
            sharpe = "—" if v["sharpe"] is None else f"{v['sharpe']:.2f}"
            gap = (
                "—"
                if v["unfilled_fraction"] is None
                else f"{v['unfilled_fraction']:.1%}"
            )
            rows.append(f"""<tr><th>{label}</th><td>{v["return"]:+.2%}</td>
<td>{v["annualized"]:+.2%}</td><td>{sharpe}</td><td>{v["drawdown"]:.2%}</td>
<td>{v["turnover"]:.2f}×</td><td>{v["fees"]:,.2f}</td><td>{gap}</td>
<td>{v["benchmark_excess"]:+.2%}</td><td>{v["tracking_error"]:.2%}</td>
<td>{v["before_fee_effect"]:+.2%}</td><td>{v["fee_effect"]:+.2%}</td>
<td>{v["net_effect"]:+.2%}</td></tr>""")
        body += f"""<details class="panel" {"open" if key == "holdout" else ""}>
<summary>{title} · {cases["selected"][key]["sessions"]} 天</summary>
<div class="table-scroll" tabindex="0"><table><thead><tr>
<th>配置</th><th>净收益</th><th>年化</th><th>夏普</th><th>最大回撤</th>
<th>双边换手</th><th>费用 / 元</th><th>未成交占比</th><th>超额收益</th>
<th>跟踪误差</th><th>费前差</th><th>费用贡献</th><th>净收益差</th>
</tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>"""
    days = cases["selected"]["timeline"]
    peak = max(max(d["budget"], d["sleeve_loss"]) for d in days) or 1

    def line(field, color):
        points = " ".join(
            f"{i * 900 / (len(days) - 1):.2f},{145 - d[field] * 130 / peak:.2f}"
            for i, d in enumerate(days)
        )
        return (
            f'<polyline points="{points}" stroke="{color}" '
            'stroke-width="2.5" fill="none"/>'
        )

    rows = "".join(
        f"""<tr><td>{escape(d["date"])}</td><td>{STATES[d["state"]]}</td>
<td>{d["budget"]:.2%}</td><td>{d["sleeve_loss"]:.2%}</td>
<td>{d["worst_loss"]:.2%}</td><td>{d["account_nav"]:,.2f}</td>
<td>{"超限" if d["breach"] else "合规"}</td></tr>"""
        for d in days
    )
    body += f"""<section class="panel"><h2>每日压力与处置</h2>
<p>蓝线为 A 股损失预算，橙线为 A 股最差情景损失。两者均占账户总权益的比例。
纵轴从 0 到 {peak:.2%}。
交易日从 {escape(days[0]["date"])} 至 {escape(days[-1]["date"])}。</p>
<svg role="img" aria-label="逐日风险预算和压力损失" viewBox="0 0 900 160" width="100%">
{line("budget", "#2473be")}{line("sleeve_loss", "#d07129")}</svg>
<details><summary>逐日复核明细</summary><div class="table-scroll"><table>
<thead><tr><th>交易日</th><th>处置</th><th>A 股预算</th><th>A 股压力损失</th>
<th>账户压力损失</th><th>账户总权益</th>
<th>实际持仓</th></tr></thead><tbody>{rows}</tbody></table></div></details>
<p>原始组保留撮合和交易所约束。单项组只改变指定的组合限制。预算敏感性以本次设置为中心。
留出期连续沿用先前持仓，未按留出期表现挑选参数。</p>
<a href="{url}/files/{STUDY}">下载完整研究记录</a></section>"""
    return _layout("风控效果研究", body)
