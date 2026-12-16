"""Studio projection of A-share's native, post-fill risk review."""

import csv
import json
from html import escape
from math import isclose

from quant_studio import QuantStudioError

SUMMARY = "strategy-output/latest/layered-risk.json"


def check_summary(directory, config):
    mode = config.get("layered_risk", {}).get("mode", "off")
    if mode == "off":
        return
    from quant_studio.runner import safe_run_file

    path = safe_run_file(directory, SUMMARY)
    if not path.is_file():
        raise QuantStudioError("缺少四层风控记录，请更新 A 股多因子运行环境")
    risk = json.loads(path.read_text(encoding="utf-8"))
    with (directory / "nav.csv").open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    if (
        risk["schema"] != "asm.layered-risk/v1"
        or risk["mode"] != mode
        or not rows
        or risk["sessions"] != len(rows)
        or risk["as_of"] != rows[-1]["date"]
        or not isclose(
            risk["nav"],
            float(rows[-1]["nav"]) * config["costs"]["initial_capital"],
            abs_tol=0.01,
        )
    ):
        raise QuantStudioError("四层风控记录与模拟账户模式、日期或净值不一致")
    if config["layered_risk"].get("study") == "paired":
        from quant_studio.risk_study import STUDY

        data = json.loads(safe_run_file(directory, STUDY).read_text(encoding="utf-8"))
        selected = data["cases"]["selected"]
        if (
            data["schema"] != "asm.risk-study/v1"
            or data["sessions"] != len(rows)
            or selected["fills"] != risk["fills"]
            or not isclose(selected["full"]["ending_nav"], risk["nav"], abs_tol=0.01)
        ):
            raise QuantStudioError("配对研究与模拟账本不一致")


def risk_panel(directory, result):
    from quant_studio.risk_study import STATES, STUDY

    # render_run has already verified the hashes of every collected file.
    if result["status"] != "succeeded" or SUMMARY not in (
        result.get("output_hashes") or {}
    ):
        return ""
    risk = json.loads((directory / SUMMARY).read_text(encoding="utf-8"))
    scope = "多策略联合" if risk["mode"] == "joint" else "单策略"
    source = "合成数据模拟" if risk["evidence_kind"] == "synthetic" else "模拟回放"
    method = {
        "covariance": "协方差与边际风险",
        "inverse_volatility": "逆波动率",
        "fixed_warmup": "预热期固定比例",
        "fixed": "固定比例",
    }[risk["allocation"]]
    state = "正常"
    if risk["halted_since"]:
        state = f"自 {escape(risk['halted_since'])} 暂停交易，继续复核"
    elif risk.get("control"):
        state = STATES[risk["control"]["state"]]
    elif risk["blocked"]:
        state = "存在被拦截的调仓"
    elif risk["realized_breaches"]:
        state = "持仓复核超限"
    funds = "、".join(map(escape, risk["funds"])) or "无"
    weights = (
        " · ".join(
            f"{escape(symbol)} {value:.2%}"
            for symbol, value in risk["top_weights"].items()
        )
        or "空仓"
    )
    rows = []
    for alert in risk["alerts"][-10:][::-1]:
        detail = alert["details"]
        stage = "调仓前" if alert["stage"] == "target" else "收盘复核"
        value = (
            f"{detail['actual']:.2%} / {detail['limit']:.2%}"
            if "actual" in detail and "limit" in detail
            else escape(str(detail.get("mode", "—")))
        )
        rows.append(f"""<tr><td>{escape(alert["session"])}</td><td>{stage}</td>
<td>{escape(detail.get("layer", ""))} · {escape(alert["rule"])}</td>
<td>{escape(detail.get("symbol", "—"))}</td><td>{value}</td></tr>""")
    alerts = ""
    if rows:
        alerts = f"""<div class="table-scroll"><table>
<caption>最近 {len(rows)} 条告警</caption><thead><tr><th>日期</th><th>阶段</th>
<th>层级与规则</th><th>标的</th><th>实际 / 上限或状态</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>"""
    research = ""
    if STUDY in result["output_hashes"]:
        research = (
            f'<p><a href="/risk-study/{escape(directory.name)}">'
            "打开风控研究 · 配对回放与留出期归因</a></p>"
        )
    return f"""<section class="panel"><h2>四层风控 · {state}</h2>{research}
<p>{scope} · {source} · 截至 {escape(risk["as_of"])} ·
A 股账户权益 ¥{risk["nav"]:,.2f}</p>
<div class="table-scroll"><table><thead><tr><th>收盘复核</th><th>调仓检查</th>
<th>拦截</th><th>委托</th><th>成交</th><th>持仓超限天数</th></tr></thead>
<tbody><tr><td>{risk["sessions"]:d}</td><td>{risk["targets"]:d}</td>
<td>{risk["blocked"]:d}</td><td>{risk["orders"]:d}</td><td>{risk["fills"]:d}</td>
<td>{risk["realized_breaches"]:d}</td></tr></tbody></table></div>
<p>市场下跌 {risk["market_drop"]:.1%} 时，账户压力收益 {risk["stress_return"]:.2%}，
损失上限 {risk["stress_limit"]:.2%}。按{method}分配，A 股预算占账户净值
{risk["stress_budget"]:.2%}。</p>
<p>穿透基金 · {funds}</p><p>账户前五大底层持仓 · {weights}</p>{alerts}
{account_panel(risk)}
<a href="/runs/{escape(directory.name)}/files/{SUMMARY}">下载风控记录</a></section>"""


def account_panel(risk):
    from quant_studio.risk_study import STATES

    if "sleeves" not in risk:
        return ""
    info = risk["allocation_details"]
    rows = []
    for name, s in risk["sleeves"].items():
        contribution = info.get("risk_contribution", {}).get(name)
        rc = "—" if contribution is None else f"{contribution:.3%}"
        rows.append(f"""<tr><td>{escape(name)}</td><td>{s["capital_share"]:.2%}</td>
<td>{s["budget_share"]:.2%}</td><td>{s["budget"]:.2%}</td>
<td>{s["worst_loss"]:.2%}</td><td>{rc}</td></tr>""")
    scenarios = " · ".join(f"{escape(k)} {v:.2%}" for k, v in risk["scenarios"].items())
    capacity = []
    for symbol, row in risk["exit_capacity"].items():
        detail = (
            "不可退出"
            if row["days"] is None
            else f"{row['days']:.2f} 日 / ¥{row['estimated_cost']:.2f}"
        )
        capacity.append(f"{escape(symbol)} {detail}")
    history = " → ".join(
        escape(t["session"]) + " " + STATES[t["state"]] for t in risk["transitions"]
    )
    pending = " · ".join(
        f"{escape(o['symbol'])} {'卖' if o['side'] == 'sell' else '买'} "
        f"{o['remaining']:d} 股"
        for o in risk.get("pending_orders", [])
    )
    return f"""<details open><summary>账户风险分配与退出能力</summary>
<p>合并权益 ¥{risk["account_nav"]:,.2f} · 期末待成交委托　{pending or "无"}</p>
<div class="table-scroll"><table><thead><tr>
<th>组合</th><th>资金份额</th><th>预算份额</th>
<th>损失预算</th><th>最差损失</th><th>单期波动贡献</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div><p>压力收益 · {scenarios}</p>
<p>退出时间与估计费用 · {" · ".join(capacity) or "无估算"}</p>
<p>调整 {risk["adjustments"]:d} 次，求解失败 {risk["infeasible"]:d} 次</p>
<p>{history}</p></details>"""
