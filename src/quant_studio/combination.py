"""Studio UI for local, separately versioned strategy experiments."""

import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from html import escape as esc
from pathlib import Path

from quant_studio import QuantStudioError
from quant_studio.settings import current_settings

NAMES = {
    "cn": "A 股多因子",
    "cta": "九品种 CTA",
    "arb": "美股配对",
    "us": "美股选股",
    "carry": "期货期限结构",
    "crypto": "加密资金费",
}
METHODS = {
    "budget": "动态损失预算",
    "equal": "等权",
    "inverse": "逆波动率",
    "erc": "等风险贡献",
    "minvar": "最小方差",
    "hrp": "层次风险平价",
    "vol": "目标波动率 6%",
    "manual": "自定比例",
}
PERIODS = {
    "review": "2026 年复核段",
    "history": "2023–2025 年历史段",
    "crypto": "2025 年加密共同区间",
}
KINDS = {
    "portfolio": "组合回放",
    "cta": "CTA 对照",
    "crypto": "加密对照",
    "prediction": "指数方向预测",
}
CTA = {
    "vol9": "九品种波动率配置",
    "erc9": "九品种风险平价",
    "ex_precious": "剔除贵金属",
    "all_mom20": "20 日动量",
}
INDEX = {"hs300": "沪深 300", "csi500": "中证 500", "csi1000": "中证 1000"}
FILES = {
    "risk.csv": "风险贡献",
    "path.csv": "逐期明细",
    "request.json": "研究方案",
    "result.json": "结果与输入指纹",
    "targets.csv": "调仓目标",
    "budget.csv": "损失预算测算",
    "account/ledger.json": "资金账本",
    "account/holdings.csv": "期末持仓",
    "account/checkpoint.json": "恢复点",
}
CSS = """<style>
.mix{--ink:#123d4b;
--green:#087d70;
color:#163646;
line-height:1.65;
max-width:1150px;
margin:auto}
.mix .menubar,.mix .tools{display:flex;gap:14px;flex-wrap:wrap;align-items:center}
.mix .box{background:white;
border:1px solid #dbe5e9;
border-radius:14px;
padding:22px;
margin:16px 0;
min-width:0;
scroll-margin-top:76px}
.mix .cols{display:grid;
grid-template-columns:repeat(auto-fit,minmax(min(195px,100%),1fr));
gap:16px}
.mix .pill{background:#ecf5f5;padding:11px;border-radius:8px}
.mix label{font-size:14px;font-weight:600;display:block;min-width:0}
.mix input:not([type=checkbox]),.mix select{border:1px solid #c9d8dd;
display:block;
width:100%;
border-radius:7px;
color:var(--ink);
background:white;
padding:8px;
font:inherit;
min-height:38px}
.mix input[type=checkbox]{width:16px;
height:16px;
accent-color:var(--green);
vertical-align:middle}
.mix button{background:#106658;
border:0;
border-radius:8px;
color:white;
font-weight:650;
padding:11px 18px;
margin-top:14px;
cursor:pointer}
.mix .value{font-size:23px;display:block;font-variant-numeric:tabular-nums}
.mix small,.mix p{color:#4f6574}.mix a{color:#036e64;
text-decoration:underline;
text-underline-offset:3px}
.mix table{width:100%;
white-space:nowrap}.mix td,.mix th{text-align:right;
padding:9px}.mix td:first-child,.mix th:first-child{text-align:left}
.mix .scroll{overflow:auto}.mix svg{display:block;
width:100%;
background:#f8fbfc;
border-radius:8px}
.mix h2,.mix h3{color:var(--ink);
margin:0 0 12px}.mix .line{padding:9px 0;
border-bottom:1px solid #e7eef0}
.mix details{margin:12px 0}.mix summary{cursor:pointer}.mix .hint{font-size:13px}
@media(max-width:650px){.mix .box{padding:14px}
.mix .cols{gap:10px}.mix .value{font-size:19px}}
</style>"""


def read(p):
    return json.loads(p.read_text("utf8"))


def table(head, rows):
    return (
        '<div class="scroll"><table><thead><tr>'
        + "".join("<th>" + esc(x) + "</th>" for x in head.split("|"))
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>"
            + "".join("<td>" + esc(str(cell)) + "</td>" for cell in row)
            + "</tr>"
            for row in rows
        )
        + "</tbody></table></div>"
    )


def select(key, label, choices, req):
    opts = "".join(
        (
            f'<option value="{v}" '
            f"{'selected' if str(req.get(key)) == str(v) else ''}>{esc(x)}"
            "</option>"
        )
        for v, x in choices.items()
    )
    return f'<label>{label}<select name="{key}">{opts}</select></label>'


def number(k, label, value, lo, hi, req, step=1):
    return (
        f'<label>{label}<input type="number" required min="{lo}" max="{hi}" step="'
        f'{step}" name="{k}" value="{esc(str(req.get(k, value)))}">'
        "</label>"
    )


def forms(token, req):
    def start(kind):
        return (
            '<form method="post" action="/portfolio">'
            f'<input type="hidden" name="_csrf_token" value="{esc(token)}">'
            f'<input type="hidden" name="kind" value="{kind}">'
        )

    def end(title):
        return f'<button type="submit">{title}</button></form>'

    selected = req.get("keys", ["cn", "cta", "arb"])
    checks = "".join(
        (
            f'<label class="pill"><input type="checkbox" name="keys" value="{k}" '
            f"{'checked' if k in selected else ''}> {v}"
            "</label>"
        )
        for k, v in NAMES.items()
    )
    manual = "".join(
        number(
            "w_" + k,
            v,
            {"cn": 40, "cta": 30, "arb": 30}.get(k, 0),
            0,
            100,
            {
                "w_" + k: req.get("weights", {}).get(
                    k, {"cn": 40, "cta": 30, "arb": 30}.get(k, 0)
                )
            },
            0.01,
        )
        for k, v in NAMES.items()
    )
    coins = {"BTC": "BTC", "ETH": "ETH"}
    horizons = {i: f"{i} 个交易日" for i in [5, 1, 10, 20]}
    return (
        '<section class="box" id="portfolio"><h2>多策略共享资金回放'
        "</h2>\n"
        "    <p>勾选至少两种策略。按周回放人民币合成份额，先卖后买，保留 1% 现金"
        "缓冲。对照组使用相同起始资金、费用和调仓日期。"
        "</p>\n"
        f'    {start("portfolio")}<div class="cols">{checks}'
        "</div>\n"
        '    <p class="hint">加密策略请选择 2025 年共同区间。美股和加密收益按当期'
        "汇率换算。美股选股的复核段截至 9 月 11 日。"
        "</p>\n"
        f'    <div class="cols">{select("segment", "历史区间", PERIODS, req)}'
        f"{select('method', '配置方法', METHODS, req)}\n"
        "    "
        f"{number('capital', '初始资金（元）', 10000000, 10000, 1000000000, req)}\n"
        f"    {number('interval', '调仓间隔（周）', 4, 1, 13, req)}"
        f"{number('fee', '单边费用（基点）', 5, 0, 100, req, 0.01)}\n"
        f"    {number('budget', '动态预算损失上限（%）', 3, 0.1, 20, req, 0.1)}"
        "</div>\n"
        f"    <details {'open' if req.get('method') == 'manual' else ''}>"
        "<summary>自定比例（仅自定模式生效，已选项合计 100%）"
        f'</summary><div class="cols">{manual}</div>'
        "</details>\n"
        "    <small>使用此前 26 个已完成周估计风险。复核段重新开户，沿用历史段末 "
        "26 周作热身。损失上限只参与动态预算计算，不保证实际最大损失。"
        "</small><br>\n"
        f"    {end('运行并保存组合')}</section>\n"
        '    <div class="cols">\n'
        '    <section class="box" id="cta"><h3>期货趋势'
        "</h3><p>将所选策略与九品种波动率配置的五日调仓版本比较。"
        f"</p>{start('cta')}{select('cta', 'CTA 策略', CTA, req)}{end('对比 CTA')}"
        "</section>\n"
        '    <section class="box" id="crypto">'
        "<h3>加密资金费率</h3><p>比较净额调整与每 30 天全平重建，按固定本金累计损益。"
        f"</p>{start('crypto')}{select('asset', '现货与永续合约', coins, req)}"
        f"{end('对比资金费')}</section>\n"
        '    <section class="box" id="prediction">'
        "<h3>股票趋势预测</h3><p>用指数日收益训练逻辑回归，按时间分五段检验。"
        f"</p>{start('prediction')}{select('index', '指数', INDEX, req)}"
        f"{select('horizon', '预测跨度', horizons, req)}{end('运行滚动验证')}"
        "</section></div>"
    )


def chart(rows):
    values = [x for r in rows for x in r[1:]]
    lo, hi = min(values), max(values)

    def line(index, color):
        pts = " ".join(
            (
                f"{88 + 700 * i / (len(rows) - 1):.1f},"
                f"{16 + 196 * (hi - r[index]) / (hi - lo or 1):.1f}"
            )
            for i, r in enumerate(rows)
        )
        return (
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="'
            '2.8"/>'
        )

    grid = ""
    for i in range(5):
        y = 16 + i * 49
        val = hi - (hi - lo) * i / 4
        label = f"{val / 10000:,.2f}万" if hi >= 10000 else f"{val:.4f}"
        grid += (
            f'<path d="M88 {y}H788" stroke="#dce6e9"/>'
            f'<text x="80" y="{y + 5}" text-anchor="end" fill="#536976">{label}'
            "</text>"
        )
    return (
        f'<svg role="img" aria-label="策略和基准净值" viewBox="0 0 810 250">{grid}'
        f"{line(2, '#c77a22')}{line(1, '#007a70')}"
        f'<text x="88" y="237">{rows[0][0]}</text>'
        f'<text x="788" y="237" text-anchor="end">{rows[-1][0]}'
        "</text></svg>"
    )


def describe(r):
    if r["kind"] == "portfolio":
        return (
            METHODS[r["method"]]
            + " · "
            + "、".join(NAMES[k] for k in r["keys"])
            + " · "
            + PERIODS[r["segment"]]
        )
    if r["kind"] == "prediction":
        return INDEX[r["index"]] + " · " + str(r["horizon"]) + " 日方向"
    return CTA[r["cta"]] if r["kind"] == "cta" else r["asset"] + " 资金费"


def output(folder, req):
    r = read(folder / "result.json")
    title = esc(describe(req))
    body = f'<section class="box" id="result"><h2>{title}</h2>'
    if r["kind"] == "prediction":
        body += (
            f"<p>共 {r['count']} 个样本外预测，方向准确率 "
            f"<b>{r['accuracy']:.2%}</b>，同折训练集多数方向基准 "
            f"{r['baseline']:.2%}。特征为 1、5、20 日收益与 20 日波动率。已隔离未"
            "来标签。</p>"
        )
        body += table(
            "分段|训练标签截止|验证开始|验证结束|条数|准确率",
            [row[:-1] + [f"{row[-1]:.2%}"] for row in r["folds"]],
        )
    else:
        rows = r["chart"]
        stats = [
            ("策略累计收益", f"{rows[-1][1] / int(req.get('capital', 1)) - 1:.2%}"),
            ("对照累计收益", f"{rows[-1][2] / int(req.get('capital', 1)) - 1:.2%}"),
        ]
        if r["kind"] == "portfolio":
            m = r["metrics"]
            stats += [
                ("最大回撤", f"{m['drawdown']:.2%}"),
                ("费用（元）", f"{m['fee_cash']:,.2f}"),
            ]
        body += (
            '<div class="cols">'
            + "".join(
                f'<div class="pill">{k}<b class="value">{v}</b></div>' for k, v in stats
            )
            + "</div>"
        )
        caption = {
            "portfolio": "等权组合",
            "crypto": "每 30 天全平重建",
            "cta": "九品种五日调仓",
        }[r["kind"]]
        label = "研究策略"
        if r["kind"] == "crypto":
            label = "净额调整"
            basis = (
                "按固定本金累加每日损益"
                if r.get("pnl_basis") == "fixed_capital"
                else "历史结果按日复利计算"
            )
            body += f"<p>{basis}，含期初净值。</p>"
        body += (
            f'<p><b style="color:#007a70">━ {label}'
            f'</b>　<b style="color:#a45b0c">━ {caption}'
            f"</b>　{len(rows)} 个估值点</p>"
        ) + chart(rows)
        if r["kind"] == "portfolio":
            body += table(
                "策略|期末权重|风险贡献|费用前贡献（元）|初始资金占比",
                [
                    [
                        NAMES[k],
                        f"{m['last_weights'][k]:.2%}",
                        f"{m['risk'][k]:.2%}" if m.get("risk") else "—",
                        f"{v:,.2f}",
                        f"{v / int(req['capital']):.2%}",
                    ]
                    for k, v in m["attribution"].items()
                ],
            )
            b = r["book"]
            body += (
                f"<p>期末资产 {b['nav']:,.2f} 元，现金 {b['cash']:,.2f} 元。共 "
                f"{b['orders']} 笔模拟成交，最大账本差异 {b['error']:.6f} 元。"
                "</p>"
            )
            body += (
                "<small>风险贡献按期末权重和最近 26 周协方差计算。此账户交易策略"
                "份额。底层证券和期货未逐笔合并撮合。下载逐期明细可核对费用和每期"
                "贡献。</small>"
            )
    body += (
        '<p class="tools">'
        + "".join(
            f'<a href="/portfolio/{folder.name}/{k}">{v}</a>'
            for k, v in FILES.items()
            if (folder / k).is_file()
            and (k != "budget.csv" or req.get("method") == "budget")
        )
        + "</p>"
    )
    return body + '<a href="#portfolio">沿用参数，再做一次研究 ↓</a></section>'


def track_panel(folder, req, r, token):
    if not r.get("seed"):
        return "<p>当前为历史版本。沿用下方参数再次运行即可开启独立观察。</p>"
    lines = []
    for date in sorted((folder / "paper").glob("????-??-??")):
        item = read(date / "result.json")
        lines.append(
            [
                date.name,
                f"{item['nav']:,.2f}",
                f"{item['book']['cash']:,.2f}",
                f"{item['fee']:,.2f}",
                f"{item['nav'] / item['initial'] - 1:.2%}",
            ]
        )
    panel = '<section class="box" id="observe"><h2>独立模拟跟踪</h2>'
    panel += (
        "<p>每周六或周日录入刚结束一周的各策略人民币单位净值，使用同一口径。首次"
        "记录按原本金独立建账。预热使用历史末 26 周，随后逐周替换。每周只记一次，"
        "断档不回填。</p>"
    )
    panel += (
        '<p class="hint">此处跟踪所选组合，需要手工提供周净值。四 ETF 由独立的收'
        "盘任务更新。</p>"
    )
    if lines:
        panel += table("周末日期|净值（元）|现金（元）|本周费用（元）|累计收益", lines)
    panel += (
        '<form method="post" action="/portfolio">'
        f'<input type="hidden" name="_csrf_token" value="{esc(token)}">'
        '<input type="hidden" name="kind" value="observation">'
        f'<input type="hidden" name="source" value="{folder.name}">'
        '<div class="cols">'
    )
    for key in req["keys"]:
        panel += (
            f'<label>{NAMES[key]}<input type="number" min="0.0000000001" step="any'
            f'" required name="level_{key}"></label>'
        )
    return (
        panel
        + '</div><button type="submit">记录本周净值并对账</button></form></section>'
    )


def get_page(handler, path):
    from quant_studio.server import _layout

    base = Path(handler.runs_root) / ".portfolios"
    req = {}
    body = CSS + (
        '<div class="mix"><div class="menubar">'
        '<a href="/">研究首页</a><a href="/portfolio">新建组合'
        '</a><a href="#cta">期货与加密</a><a href="#prediction">指数预测'
        '</a><a href="#history">历史方案</a>'
        '<a href="/research-map#tracking">模拟跟踪'
        "</a></div>"
    )
    if path != "/portfolio":
        parts = path.split("/", 3)
        if not re.fullmatch("[0-9a-f]{32}", parts[2]):
            handler.send_error(404)
            return
        folder = base / parts[2]
        if not (folder / "result.json").is_file():
            handler.send_error(404)
            return
        if len(parts) == 4:
            if (
                parts[3] not in FILES
                or not (folder / parts[3]).is_file()
                or not (folder / parts[3]).resolve().is_relative_to(base.resolve())
            ):
                handler.send_error(404)
                return
            handler._send_asset(folder / parts[3])
            return
        req = read(folder / "request.json")
        body += output(folder, req)
        if req["kind"] == "portfolio":
            body += track_panel(
                folder, req, read(folder / "result.json"), handler.csrf_token
            )
    body += forms(handler.csrf_token, req)
    history = []
    for p in base.glob("*/request.json"):
        if (
            not re.fullmatch("[0-9a-f]{32}", p.parent.name)
            or not (p.parent / "result.json").exists()
        ):
            continue
        item = read(p)
        history.append((item["time"], p.parent.name, describe(item)))
    body += '<section class="box" id="history"><h2>已保存的研究</h2>'
    for at, key, title in sorted(history, reverse=True):
        body += (
            f'<div class="line"><small>{esc(at)}</small>　'
            f'<a href="/portfolio/{key}">{esc(title)}'
            "</a></div>"
        )
    if not history:
        body += "<p>完成一次回放或预测后，可在这里查看结果并复用参数。</p>"
    body += "</section></div>"
    handler._send_html(_layout("组合研究与预测", body, "portfolio"))


def submit(handler, data):
    def field(key):
        if len(data.get(key, [])) != 1:
            raise QuantStudioError("请填入有效的研究参数")
        return data[key][0]

    kind = field("kind")
    if kind not in KINDS and kind != "observation":
        raise QuantStudioError("未知研究类型")
    profile = current_settings() or {}
    env = profile.get("environment", {})
    if not os.getenv("QUANT_STUDIO_MAP") or not env.get("QUANT_WORKSPACE_ROOT"):
        raise QuantStudioError("请在集成工作台中配置研究地图与分仓路径")
    root = Path(env["QUANT_WORKSPACE_ROOT"])
    work = Path(os.environ["QUANT_STUDIO_MAP"]).resolve().parent
    script = root / "quant-portfolio/scripts/studio_replay.py"
    if not script.is_file():
        raise QuantStudioError("当前工作区缺少组合研究程序")
    now = datetime.now(timezone(timedelta(hours=8)))
    req = {"kind": kind, "time": now.isoformat(timespec="seconds")}
    fields = {
        "portfolio": ["segment", "method", "capital", "fee", "budget", "interval"],
        "cta": ["cta"],
        "crypto": ["asset"],
        "prediction": ["index", "horizon"],
    }
    for key in fields.get(kind, []):
        req[key] = field(key)
    if kind == "portfolio":
        keys = data.get("keys", [])
        if len(keys) < 2 or not set(keys) <= set(NAMES) or len(set(keys)) != len(keys):
            raise QuantStudioError("请至少选择两种不同的策略")
        req["keys"] = keys
        req["weights"] = {k: field("w_" + k) for k in keys}
    dest = Path(handler.runs_root) / ".portfolios" / uuid.uuid4().hex
    if kind == "observation":
        source = field("source")
        if not re.fullmatch("[0-9a-f]{32}", source):
            raise QuantStudioError("无效组合编号")
        parent = dest.parent / source
        if not (parent / "result.json").exists() or not read(
            parent / "result.json"
        ).get("seed"):
            raise QuantStudioError("请先完成组合回放")
        if now.weekday() < 5:
            raise QuantStudioError("请在上海时间周六或周日，核实周五收盘数据后录入")
        week = str(now.date() - timedelta(days=now.weekday() - 4))
        req.update(
            date=week,
            levels={
                k: field("level_" + k) for k in read(parent / "request.json")["keys"]
            },
        )
        dest = parent / "paper" / (".draft-" + uuid.uuid4().hex)
        final = dest.parent / week
        if final.exists():
            raise QuantStudioError("本周已登记，不重复记账")
    paths = [
        root / n / "src"
        for n in [
            "quant-studio",
            "quant-portfolio",
            "quant-data-kit",
            "quant-risk-monitor",
            "quant-execution",
            "quant-paper-sim",
            "sklearn-stock-trend",
            "quant-factors",
            "quant-lab",
        ]
    ]
    args = [sys.executable, "-B", "-X", "utf8", str(script), str(work), str(dest)]
    if kind == "portfolio":
        data_dir = Path(
            os.getenv("QUANT_STUDIO_PORTFOLIO_DATA") or work / "portfolio-study-1216"
        )
        if not (data_dir / "inputs.csv").is_file():
            raise QuantStudioError(
                "缺少组合输入 inputs.csv，请配置 QUANT_STUDIO_PORTFOLIO_DATA"
            )
        args.extend(["--data", str(data_dir.resolve())])
    dest.mkdir(parents=True)
    (dest / "request.json").write_text(
        json.dumps(req, ensure_ascii=False, indent=2), "utf8"
    )
    child = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(map(str, paths)),
        PYTHONUTF8="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
    )
    try:
        p = subprocess.run(
            args,
            cwd=script.parent,
            env=child,
            timeout=240,
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise QuantStudioError("研究进程未正常完成，请检查本地环境和超时设置") from exc
    if p.returncode or not (dest / "result.json").is_file():
        (dest / "error.log").write_text(p.stderr, "utf8")
        raise QuantStudioError(
            "本次研究未完成，"
            + (p.stderr.strip().splitlines() or ["没有生成结果"])[-1][:230]
        )
    if kind == "observation":
        try:
            dest.rename(final)
        except FileExistsError as exc:
            raise QuantStudioError("本周已登记，不重复记账") from exc
        handler._redirect("/portfolio/" + source + "#observe")
        return
    handler._redirect("/portfolio/" + dest.name)
