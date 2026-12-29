from __future__ import annotations

import json
import math
import os
import secrets
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse, urlsplit

import yaml

from quant_studio import QuantStudioError
from quant_studio.access import (
    AccessHandler,
    AccessPolicy,
    tls_context,
    validate_binding,
)
from quant_studio.accounts import account_sources, inspect_source
from quant_studio.batch_web import BatchHandler
from quant_studio.counterfactual_panel import (
    counterfactual_panel,
    load_counterfactual_view,
)
from quant_studio.data_evidence import latest_availability
from quant_studio.desk import (
    FETCH_BY_REPO,
    FETCH_COMMANDS,
    list_runs,
    scan_datasets,
    workspace_root,
)
from quant_studio.durable_web import DurableHandler
from quant_studio.flow import compile_document, flow_steps
from quant_studio.fund_reconciliation import (
    BATCH_CONFIRMATION_COLUMNS,
    BATCH_RECEIPT_COLUMNS,
    CONFIRMATION_COLUMNS,
    RECEIPT_COLUMNS,
    FundReconciliationStore,
)
from quant_studio.intake_web import IntakeHandler
from quant_studio.jobs import JobManager
from quant_studio.maintenance_web import MaintenanceHandler
from quant_studio.nav import (
    chart_fragment,
    comparison_fragment,
    drawdown_fragment,
    parse_nav_csv,
    validate_comparison,
)
from quant_studio.navigation import (
    navigation,
    related_navigation,
    template_evidence_label,
)
from quant_studio.platform_status_web import (
    capture_process_identity,
    platform_status_body,
)
from quant_studio.presentation import (
    STATUS,
    display_time,
    metric_cards,
    progress_body,
    recovery_body,
    status_label,
    template_title,
)
from quant_studio.project_web import ProjectHandler
from quant_studio.recipes import RecipeStore, recipe_template
from quant_studio.research_batches import BatchStore, BatchSupervisor
from quant_studio.research_panel import load_timing_view, timing_panel
from quant_studio.research_web import ResearchHandler
from quant_studio.run_record import load_run_result
from quant_studio.runner import preflight, run, safe_run_file, template_readiness
from quant_studio.settings import configured_input, setting, use_settings
from quant_studio.setup import SettingsStore, profile_from_form
from quant_studio.setup_view import setup_body
from quant_studio.table_view import html_table
from quant_studio.templates import load_template, template_ids
from quant_studio.workbench_web import WorkbenchHandler


def validate_host(host: str) -> str:
    if host not in {"127.0.0.1", "localhost"}:
        raise QuantStudioError(f"host 必须是 127.0.0.1 或 localhost: {host}")
    return host


def render_home() -> str:
    cards = []
    for template_id in template_ids():
        template = load_template(template_id)
        card_kind = "synthetic" if template.kind == "synthetic" else "research"
        label = "合成样例" if card_kind == "synthetic" else "研究模板"
        ready = template_readiness(template)
        state = "ready" if ready.runnable else "preview-only"
        if not ready.runnable:
            guide = ready.message
        elif template.metadata.get("preflight_argv"):
            guide = "请先预检数据，确认日期和标的覆盖范围。"
        else:
            guide = "尚未执行策略，运行后请核对报告。"
        trail = " · ".join(title for _, title in flow_steps(template))
        cards.append(
            f"""<article class="template-card {card_kind}">
<span class="eyebrow">{label}</span>
<h2>{escape(template.title)}</h2>
<p class="badge evidence">{escape(template_evidence_label(template))}</p>
<p>{escape(template.summary)}</p>
<p class="trail">{escape(trail)}</p>
<p class="badge {state}">{"工具已就绪" if ready.runnable else "需补充配置"}</p>
<p>{escape(guide)}</p>
<a class="btn primary"
href="/projects/new?template={escape(template.id)}">用这个模板新建研究</a>

<details>
<summary>模板与工具详情</summary>
<a
href="/templates/{escape(template.id)}">查看模板</a>

<p>{escape(ready.message)}</p>
</details>
</article>"""
        )
    body = f"""<header class="page-head">
<p class="kicker">模板库</p>
<h1>选择一个研究模板</h1>
<p class="lede">选择模板后创建项目、调整方案并运行。
合成样例仅用于熟悉操作，不代表市场收益。</p>
</header>
<main class="card-grid">{"".join(cards)}</main>"""
    return _layout("模板库", body, "strategy")


def render_overview(runs_root: Path) -> str:
    from quant_studio.projects import ProjectStore

    records = list_runs(runs_root)
    projects = (
        ProjectStore(runs_root).list() if (runs_root / ".projects").is_dir() else []
    )
    unavailable = sum(
        not template_readiness(load_template(key)).runnable for key in template_ids()
    )
    setup = (
        (
            f'<section class="panel notice notice-attention"><h2>连接研究工具</h2>'
            f"<p>{unavailable} 个模板尚未就绪。可在设置中统一检查工具连接；"
            "合成样例可先体验。</p>"
            '<a class="btn" href="/setup">检查设置</a></section>'
        )
        if unavailable
        else ""
    )
    continued = "".join(
        f"""<article class="panel">
<h2>
<a
href="/projects/{p["id"]}">{escape(p["name"])}</a>
</h2>
<p>{escape(p["question"])}</p>
<a
href="/projects/{p["id"]}?tab=plan">继续研究</a>
</article>"""
        for p in projects[:4]
    )
    if not continued:
        continued = """<section class="panel">
<h2>开始第一项研究</h2>
<p>选择模板，连接数据，保存方案后运行。</p>
<a class="btn primary"
href="/projects/new">新建研究</a> <a
href="/projects/new?template=synthetic-demo">先体验合成样例</a>
</section>"""
    atlas = (
        '<a class="btn primary" href="/research-map">研究首页与成果库</a>'
        if os.getenv("QUANT_STUDIO_MAP")
        else ""
    )
    body = f"""<header class="page-head">
<h1>研究工作台</h1>
<p>继续研究，查看运行和结果。</p>
{atlas}
</header>
{setup}<h2>继续研究</h2><div class="card-grid">{continued}</div>
<section class="panel"><h2>最近运行</h2><div class="table-scroll"><table>
<tr><th>研究</th><th>状态</th><th>记录时间</th><th>净值</th></tr>
{_run_rows(records[:6], "/runs/") or '<tr><td colspan="4">还没有运行记录。</td></tr>'}
</table>
</div>
<a
href="/experiments">查看全部运行记录</a>
{_FILE_TIME_NOTE}</section>"""
    return _layout("首页", body, "overview")


def render_accounts(account_id: str | None = None) -> str:
    body = (
        '<header class="page-head"><p class="kicker">账户</p>'
        "<h1>前向观察账户</h1></header>"
    )
    try:
        sources = account_sources()
        if account_id is None:
            rows = "".join(
                f'<tr><td><a href="/accounts/{escape(source.id)}">'
                f"{escape(source.label)}</a></td><td>{escape(str(source.path))}</td>"
                "<td>打开后核验</td></tr>"
                for source in sources
            )
            body += (
                '<section class="panel"><p>打开账户时重新核验登记及已完成观测的产物。'
                "未连接账户不会自动扫描或创建。</p><table>"
                "<tr><th>账户</th><th>目录</th><th>状态</th></tr>"
                + (rows or '<tr><td colspan="3">尚未配置账户</td></tr>')
                + "</table></section>"
                '<section class="panel"><h2>连接已有账户</h2>'
                "<p>将QUANT_STUDIO_ACCOUNTS指向本地JSON配置。路径须为已有账户的绝对目录。</p>"
                '<pre>{"schema_version":"quant-studio.accounts/v1", "accounts":['
                '{"id":"etf-forward", "label":"ETF前向观察", '
                '"path":"账户绝对目录"}]}</pre>'
                "<p>核验使用QUANT_STUDIO_RUNTIMES中quant-pipeline对应的维护Python；"
                "未指定时使用Studio的Python。该环境须支持paper inspect命令。</p>"
                "<p>账户原执行环境保持冻结，核验不会改变其版本或登记。</p></section>"
            )
        else:
            source = next((s for s in sources if s.id == account_id), None)
            if source is None:
                raise QuantStudioError("账户未配置；请从账户列表选择已连接的账户。")
            result = inspect_source(source)
            body += _account_view(source.label, result)
    except (QuantStudioError, KeyError, TypeError, ValueError) as exc:
        body += (
            '<section class="panel"><h2>账户核验未完成</h2>'
            f"<pre>{escape(str(exc))}</pre>"
            '<a href="/accounts">返回账户配置</a></section>'
        )
    return _layout("账户", body, "accounts")


def _account_view(label: str, result: dict) -> str:
    states = {
        "pending": "尚未到观察起点",
        "awaiting_observation": "观察窗口内，尚无已完成观测",
        "observing": "观察中",
        "ended_unsealed": "观察窗口已结束，尚未封存",
        "sealed": "已有封存评价",
    }
    window = result["window"]
    latest = result.get("latest")
    metrics = '<p class="banner">尚无已完成观测，收益与回撤不可用。</p>'
    if latest is not None:
        values = latest["metrics"]
        cells = []
        for key, title, percentage in (
            ("total_return", "累计净收益", True),
            ("max_drawdown", "最大回撤", True),
            ("sessions", "交易日数", False),
        ):
            value = values.get(key)
            shown = "不可用"
            if isinstance(value, (int, float)) and math.isfinite(value):
                shown = f"{value:.2%}" if percentage else str(value)
            cells.append(
                f'<div class="overview-card"><span>{title}</span>'
                f"<strong>{shown}</strong></div>"
            )
        metrics = (
            f"<h3>最近观测：{escape(latest['as_of'])}</h3>"
            f'<div class="overview-grid">{"".join(cells)}</div>'
            '<p class="note">日常指标用于运行检查，不是终期评价。</p>'
            "<details><summary>原始指标与诊断</summary><pre>"
            + escape(json.dumps(latest, ensure_ascii=False, indent=2))
            + "</pre></details>"
        )
    attempts = "".join(
        f"<tr><td>{escape(str(row.get('as_of') or '未记录'))}</td>"
        f"<td>{escape(str(row['status']))}</td>"
        f"<td>{escape(str(row.get('error') or '—'))}</td></tr>"
        for row in result["attempts"]
    )
    evidence = {
        key: result.get(key)
        for key in (
            "definition_sha256",
            "created_at",
            "source_scope",
            "code_identity",
            "evaluation",
        )
    }
    return f"""<section class="panel"><h2>{escape(label)}</h2>
<p class="badge ready">已核验保存的登记与观测产物</p>
<p>
<b>{states[result["state"]]}</b> · {len(result["observations"])}次已完成观测</p>
<p>账户：{escape(result["account_id"])} ·
候选：{escape(str(result.get("candidate", "")))}</p>
<p>登记窗口：{escape(window["start"])}至{escape(window["end"])}</p>
<p class="note">核验时刻：{escape(str(result.get("checked_at", "")))}</p>
{metrics}</section>
<section class="panel"><h2>全部尝试</h2><table>
<tr><th>观测日期</th><th>状态</th><th>失败或中断原因</th></tr>
{attempts or '<tr><td colspan="3">没有运行尝试</td></tr>'}</table></section>
<details class="panel"><summary>冻结身份与核验证据</summary>
<pre>{escape(json.dumps(evidence, ensure_ascii=False, indent=2))}</pre>
<p>核验环境：{escape(result["inspection_python"])}</p></details>
<p class="note">此页不刷新输入或运行策略；
一致性核验不替代真实数据、观察完整性或投资有效性评价。</p>"""


def render_data(runs_root: str | Path = "runs") -> str:
    root = workspace_root()
    datasets = scan_datasets(root)
    cards = []
    for item in datasets:
        cards.append(
            f"""<article class="template-card research">
<span class="eyebrow">{escape(item.market)}</span>
<h2>{item.files} 个数据文件</h2>
<p>最近文件修改 {escape(item.newest)}（不代表行情截止日）</p>
<p>{escape(str(item.path))}</p>
</article>"""
        )
    if not cards:
        cards.append(
            """<article class="template-card research">
<span class="eyebrow">空状态</span>
<h2>还没有本地快照</h2>
<p>设置 QUANT_WORKSPACE_ROOT 后，数据页只读取已有目录，不会自动下载。</p>
</article>"""
        )
    commands = "".join(
        f"<li><b>{escape(name)}</b><pre>{escape(command)}</pre></li>"
        for name, command in FETCH_COMMANDS
    )
    checks = "".join(
        f'<li><a href="/templates/{escape(key)}">'
        f"{escape(load_template(key).title)}</a>："
        + (
            "可按所选参数运行上游数据预检"
            if load_template(key).metadata.get("preflight_argv")
            else "独立数据预检尚未接入；运行条件仍由上游校验"
        )
        + "</li>"
        for key in template_ids()
        if load_template(key).kind != "synthetic"
    )
    root_text = str(root) if root else "未设置"
    evidence_rows = []
    for item in latest_availability(runs_root):
        missing = "、".join(item.missing) or "无已声明缺失项"
        blockers = "；".join(item.blockers) or "无已声明阻断"
        source = escape(item.source)
        link = (
            f'<a href="/runs/{escape(item.run_id)}">原生证据</a>'
            if item.run_id
            else "尚无原生证据"
        )
        evidence_rows.append(
            "<tr>"
            f"<td>{escape(item.title)}</td><td>{source}</td>"
            f"<td>{escape(item.observed_through)}</td>"
            f"<td>{escape(item.available_at)}</td>"
            f"<td>{escape(missing)}</td><td>{escape(blockers)}</td>"
            f"<td>{link}</td></tr>"
        )
    market_link = (
        '<a href="/research-map#markets">六市场数据覆盖与回测归因</a>'
        if os.getenv("QUANT_STUDIO_MAP")
        else ""
    )
    body = f"""<header class="page-head">
<p class="kicker">数据</p>
<h1>数据证据与可用性</h1>
{market_link}
<p class="lede">工作区：{escape(root_text)}</p>
</header>
<section class="panel"><h2>原生预检证据</h2>
<div class="table-scroll" tabindex="0" role="region" aria-label="数据预检证据表">
<table><tr><th>模板</th><th>来源</th><th>数据观测截止</th><th>可用时点</th>
<th>缺失</th><th>阻断原因</th><th>证据</th></tr>{"".join(evidence_rows)}</table>
</div>
<p class="note">unknown表示原生预检没有声明该字段。这里不使用文件修改时间冒充行情截止，
也不推测发布时间、来源真实性或自动下载状态。</p></section>
<section class="panel"><h2>本机文件目录</h2>
<main class="card-grid">{"".join(cards)}</main>
</section>
<section class="panel"><h2>数据与配置预检</h2><ul>{checks}</ul>
<p class="note">进入模板设置参数后预检。
文件存在、环境就绪与业务数据通过分别展示。</p></section>
<section class="panel"><h2>拉取命令</h2>
<ul class="commands">{commands}</ul>
<p class="note"><a href="/environment">查看各模板是否可运行</a></p>
</section>"""
    return _layout("数据", body, "data")


def render_backtest(runs_root: Path) -> str:
    rows = _run_rows(list_runs(runs_root), "/runs/")
    body = f"""<header class="page-head">
<p class="kicker">回测</p>
<h1>运行任务</h1>
<p class="lede">从策略页提交。打开一条记录可看命令；失败时能看到输出。</p>
</header>
<section class="panel"><table>
<tr><th>模板</th><th>状态</th><th>文件更新</th><th>净值</th></tr>
{rows or "<tr><td colspan='4'>还没有运行</td></tr>"}
</table>{_FILE_TIME_NOTE}</section>"""
    return _layout("回测", body, "backtest")


def render_jobs(manager: JobManager) -> str:
    rows = []
    for job in manager.list():
        status = _STATUS.get(str(job.get("status")), str(job.get("status")))
        rows.append(
            "<tr>"
            f'<td><a href="/jobs/{escape(job["job_id"])}">'
            f"{escape(str(job.get('template_id', '')))}</a></td>"
            f"<td>{escape(str(job.get('action', '')))}</td>"
            f"<td>{escape(status)}</td>"
            f"<td>{escape(str(job.get('stage', '')))}</td>"
            f"<td>{escape(str(job.get('updated_at', '')))}</td></tr>"
        )
    body = f"""<header class="page-head"><p class="kicker">任务</p>
<h1>任务中心</h1><p class="lede">显式排队执行；
每条任务保留阶段、日志和真实取消结果。</p>
</header><section class="panel">
<div class="table-scroll" tabindex="0" role="region" aria-label="任务列表">
<table>
<tr><th>模板</th><th>动作</th><th>状态</th><th>阶段</th><th>更新时间</th></tr>
{"".join(rows) or '<tr><td colspan="5">还没有排队任务</td></tr>'}
</table></div><p class="note">服务重启后，旧的排队或运行任务会标记为中断，
不会自动重放。</p>
</section>"""
    return _layout("任务中心", body, "jobs")


def render_job(
    manager: JobManager, job_id: str, *, csrf_token: str = "", auto_open=True
) -> str:
    job = manager.get(job_id)
    active = job["status"] in {"queued", "running", "cancelling"}
    refresh = ""
    if active:
        refresh = """<script>
async function updateJob() {
 try {
  const response = await fetch(location.href, {cache: "no-store"});
  if (!response.ok) throw new Error("refresh failed");
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  for (const id of ["job-progress", "job-state", "job-log"]) {
   const next = page.getElementById(id), current = document.getElementById(id);
   if (next && current) current.replaceWith(next);
  }
  const progress = document.getElementById("job-progress");
  if (progress.dataset.result) { location.assign(progress.dataset.result); return; }
  if (progress.dataset.active !== "true") return;
 } catch (_) { /* Keep the last observed state and retry. */ }
 setTimeout(updateJob, 3000);
}
setTimeout(updateJob, 3000);
</script>"""
    try:
        metadata = load_template(job["template_id"]).metadata
    except QuantStudioError:
        metadata = {}
    title = (job.get("recipe") or {}).get("name") or template_title(
        job.get("template_id", "")
    )
    result_target = (
        f"/runs/{job['run_id']}"
        if job["status"] == "succeeded" and job.get("run_id")
        else ""
    )

    cancel = ""
    if job["status"] in {"queued", "running"}:
        cancel = f"""<form method="post" action="/jobs/{escape(job_id)}/cancel">
<input type="hidden" name="_csrf_token" value="{escape(csrf_token)}">
<button class="btn">取消本任务</button></form>"""
    run_link = (
        f'<p><a class="chip on" href="/runs/{escape(str(job["run_id"]))}">'
        "打开运行记录</a></p>"
        if job.get("run_id")
        else ""
    )
    log = manager.read_log(job_id)
    for key, route in (("notebook", "notebook"), ("assistant", "advice")):
        if job.get(key):
            item = job[key]
            if job["status"] == "succeeded":
                result_target = f"/projects/{item['project_id']}/{route}/{item['id']}"
            run_link += (
                f'<p><a href="/projects/{escape(item["project_id"])}/{route}/'
                f'{escape(item["id"])}">打开项目实验记录</a></p>'
            )
    if job.get("intake"):
        identifier = job["intake"]["request_id"]
        if job["status"] == "succeeded":
            result_target = f"/intake/requests/{identifier}"
        run_link += (
            f'<p><a href="/intake/requests/{escape(identifier)}">查看导入报告</a></p>'
        )
    resource_body = ""
    if job.get("batch"):
        from quant_studio.research_resources import ResourceStore

        batch_id = escape(job["batch"]["batch_id"])
        run_link += f'<p><a href="/batches/{batch_id}">返回批量实验</a></p>'
        try:
            usage = ResourceStore(manager.runs_root).get(job_id)
            labels = {
                "queue_wait_seconds": "排队等待（秒）",
                "running_seconds": "运行耗时（秒）",
                "peak_rss_bytes": "观测内存峰值（字节）",
                "output_bytes": "输出体积（字节）",
                "termination_reason": "触发终止的限额",
            }
            rows = "".join(
                f"<tr><th>{label}</th><td>"
                + (escape(str(usage[key])) if usage[key] is not None else "未观测")
                + "</td></tr>"
                for key, label in labels.items()
            )
            resource_body = (
                '<section class="panel"><h2>资源使用</h2><table>' + rows + "</table>"
                "<p>资源限额按间隔采样执行，可能短暂超限；未观测不代表用量为零。</p></section>"
            )
        except QuantStudioError:
            resource_body = '<section class="panel"><p>尚无可用资源记录。</p></section>'
    recovery = (
        recovery_body(str(job.get("message") or status_label(job["status"])))
        if job["status"] in {"failed", "interrupted", "cancelled", "cancel_failed"}
        else ""
    )
    if not auto_open:
        result_target = ""
    if result_target and not active:
        refresh = f"<script>location.assign({json.dumps(result_target)});</script>"
    body = f"""{refresh}<header class="page-head"><p class="kicker">任务</p>
<h1>{escape(title)}</h1>
<p class="lede" id="job-state">{escape(_STATUS.get(job["status"], job["status"]))}</p>
</header>
<section class="panel" id="job-progress" data-active="{str(active).lower()}"
data-result="{escape(result_target)}">
<h2>运行进度</h2>{progress_body(job, metadata)}
{run_link}{cancel}{recovery}</section>
<details class="panel">
<summary>技术日志</summary>
<p>{escape(str(job.get("message") or ""))}</p>
<pre id="job-log">{escape(log) if log else "尚无日志"}</pre>
<p class="note">取消只作用于当前服务实例持有的本任务进程句柄；
取消失败不会显示为成功。</p>
</details>{resource_body}"""
    return _layout("任务详情", body, "jobs")


def render_fund_reconcile(
    runs_root: str | Path, *, csrf_token: str = "", run_id: str | None = None
) -> str:
    options = []
    for record in list_runs(Path(runs_root)):
        if record["template_id"] == "fund-fof" and record["status"] == "succeeded":
            selected = " selected" if record["run_id"] == run_id else ""
            options.append(
                f'<option value="{escape(record["run_id"])}"{selected}>'
                f"{escape(record['run_id'])} · {escape(record['when'])}</option>"
            )
    allowed = setting("QUANT_FUND_RECONCILE_ROOT") or str(Path(runs_root).resolve())
    batch_confirm = ",".join(BATCH_CONFIRMATION_COLUMNS)
    batch_receipt = ",".join(BATCH_RECEIPT_COLUMNS)
    observation_confirm = ",".join(CONFIRMATION_COLUMNS)
    observation_receipt = ",".join(RECEIPT_COLUMNS)
    body = f"""<header class="page-head"><p class="kicker">基金</p>
<h1>外部凭证只读对账</h1><p class="lede">预览路径、表头和摘要后，
再显式调用quant-fund原生命令。</p></header>
<section class="panel"><form method="post" action="/fund-reconcile">
<input type="hidden" name="_csrf_token" value="{escape(csrf_token)}">
<label>基金运行<select name="run_id" required>
{"".join(options) or '<option value="">尚无成功基金运行</option>'}</select>
</label>
<label>对账模式<select name="mode"><option value="batches">分批确认与分次实收</option>
<option value="observations">一单一确认与实收</option></select></label>
<label>确认CSV绝对路径<input name="confirmations" required></label>
<label>实收CSV绝对路径<input name="receipts" required></label>
<button class="btn primary">预览对账</button></form>
<p>允许目录：{escape(allowed)}</p>
<details>
<summary>CSV列说明</summary>
<p>批次确认：</p>
<pre>{escape(batch_confirm)}</pre>
<p>批次实收：</p><pre>{escape(batch_receipt)}</pre>
<p>单笔确认：</p><pre>{escape(observation_confirm)}</pre>
<p>单笔实收：</p><pre>{escape(observation_receipt)}</pre></details>
<p class="note">输入须为UTF-8 CSV。source_ref只定位本地脱敏凭证；Studio和quant-fund
都不认证凭证真伪。对账只读，不把实收或差异记入账户现金。</p></section>"""
    return _layout("基金对账", body, "fund-reconcile")


def render_reconciliation(record: dict, *, csrf_token: str = "") -> str:
    execute = ""
    if record["status"] == "previewed":
        identifier = escape(record["reconciliation_id"])
        execute = f"""<form method="post"
 action="/reconciliations/{identifier}/execute">
<input type="hidden" name="_csrf_token" value="{escape(csrf_token)}">
<button class="btn primary">显式执行原生只读对账</button></form>"""
    report = record.get("report")
    report_html = ""
    if isinstance(report, dict):
        cash_labels = {"paid": "已实收", "unpaid": "未收", "overpaid": "超收"}

        def cash_status(row):
            value = str(row.get("status", "—"))
            return cash_labels.get(value, value)

        cash = "".join(
            "<tr>"
            f"<td>{escape(str(row.get('confirmation_id', '—')))}</td>"
            f"<td>{escape(str(row.get('confirmed_net', '—')))}</td>"
            f"<td>{escape(str(row.get('received', '—')))}</td>"
            f"<td>{escape(str(row.get('outstanding', '—')))}</td>"
            f"<td>{escape(cash_status(row))}</td></tr>"
            for row in report.get("cash_by_confirmation", [])
            if isinstance(row, dict)
        )
        status = escape(str(report.get("status")))
        as_of = escape(str(report.get("as_of", "unknown")))
        confirmations = report.get(
            "confirmation_batches", report.get("confirmations", "—")
        )
        receipts = report.get("cash_receipts", report.get("redemption_receipts", "—"))
        differences = escape(
            json.dumps(report.get("differences", []), ensure_ascii=False, indent=2)
        )
        report_html = f"""<section class="panel"><h2>对账结果</h2>
<p>状态：{status} · 截止：{as_of}</p>
<p>批次确认：{escape(str(confirmations))} ·
实收：{escape(str(receipts))}</p>
<div class="table-scroll" tabindex="0" role="region" aria-label="逐批次到账核对">
<table>
<tr>
<th>确认批次</th>
<th>确认净额</th>
<th>实收</th>
<th>未收/超收差额</th>
<th>状态</th>
</tr>
{cash or '<tr><td colspan="5">没有逐批次实收记录</td></tr>'}</table>
</div>
<h3>差异</h3><pre>{differences}</pre>
<p class="banner">read_only={escape(str(report.get("read_only")))} ·
real_business_certified={escape(str(report.get("real_business_certified")))} ·
classification={escape(str(report.get("classification")))}</p>
</section>"""
    record_status = escape(str(record["status"]))
    record_message = escape(str(record.get("message") or ""))
    run_id = escape(record["run_id"])
    body = f"""<header class="page-head"><p class="kicker">基金对账</p>
<h1>{record_status}</h1><p class="lede">{record_message}</p></header>
<section class="panel"><h2>锁定的预览</h2>
<p>基金运行：<a href="/runs/{run_id}">{run_id}</a></p>
<p>模式：{escape(record["mode"])} · 数据性质：{escape(record["classification"])}</p>
<p>确认：{escape(record["confirmations"])}<br>SHA-256：{escape(record["confirmation_sha256"])}</p>
<p>实收：{escape(record["receipts"])}<br>SHA-256：{escape(record["receipt_sha256"])}</p>
<pre>{escape(" ".join(record["argv"]))}</pre>{execute}</section>{report_html}"""
    return _layout("基金对账记录", body, "fund-reconcile")


def render_results(runs_root: Path) -> str:
    finished = [
        record
        for record in list_runs(runs_root)
        if record["has_nav"] == "1" or record["has_report"] == "1"
    ]
    rows = _run_rows(finished, "/runs/")
    body = f"""<header class="page-head">
<p class="kicker">结果</p>
<h1>研究记录</h1>
<p class="lede">这里只保留已经交出净值或报告的运行。
打开后可看曲线、回撤和持仓成交表。</p>
</header>
<section class="panel"><table>
<tr><th>模板</th><th>状态</th><th>文件更新</th><th>净值</th></tr>
{rows or "<tr><td colspan='4'>还没有带净值或报告的结果</td></tr>"}
</table>{_FILE_TIME_NOTE}</section>"""
    return _layout("结果", body, "results")


def _run_rows(records: list[dict[str, str]], prefix: str) -> str:
    lines = []
    for record in records:
        nav = "有" if record["has_nav"] == "1" else "无"
        status = _STATUS.get(record["status"], record["status"])
        lines.append(
            "<tr>"
            f'<td><a href="{prefix}{escape(record["run_id"])}">'
            f"{escape(template_title(record['template_id']))}</a></td>"
            f"<td>{escape(status)}</td>"
            f"<td>{escape(record['when'])}</td>"
            f"<td>{nav}</td></tr>"
        )
    return "".join(lines)


def render_template_page(
    template_id: str, preset_id: str | None = None, *, csrf_token: str = ""
) -> str:
    template = load_template(template_id)
    selected = _preset_values(template, preset_id)
    catalog = list(template.metadata.get("factor_catalog") or [])
    factors = [item["name"] for item in catalog] or None
    snapshot = (
        configured_input(template)
        if template.metadata.get("requires_snapshot")
        else None
    )
    document = compile_document(template, selected, factors, snapshot=snapshot)
    steps = []
    index = 1
    bodies = {
        "data": _data_step(template),
        "factors": _factor_fields(template),
        "trade": (
            f'<div class="fields">{"".join(_knob_fields(template, selected))}</div>'
        ),
        "run": _run_step(template),
    }
    summaries = {
        "data": "只读取已有输入，不在这里下载。",
        "factors": "股票池和因子实现都来自上游模板，页面不能新增因子。",
        "trade": "这些字段写入上游配置，或成为命令参数。",
        "run": "先生成配置和参数列表。确认后才执行。",
    }
    for key, title in flow_steps(template):
        if key == "code":
            continue
        steps.append(_step(index, key, title, summaries[key], bodies[key]))
        index += 1
    kind = "合成样例" if template.kind == "synthetic" else "研究模板"
    template_ref = escape(template.id)
    paired_recipe = ""
    if os.getenv("QUANT_STUDIO_MAP") and not preset_id:
        try:
            info = json.loads(Path(os.environ["QUANT_STUDIO_MAP"]).read_text("utf8"))
            match = info.get("checks", {}).get(template.id, {}).get("plan")
            if match and len(match) == 32 and match.isalnum():
                paired_recipe = (
                    f'<p><a class="btn primary" href="/research/{escape(match)}">'
                    "打开与本机输入配套的方案</a>　下方为通用参数，使用前请核对数"
                    "据。</p>"
                )
        except (ValueError, OSError):
            pass
    body = f"""<header class="page-head">
<p class="kicker">{kind}</p>
<h1>{escape(template.title)}</h1>
<p class="badge evidence">{escape(template_evidence_label(template))}</p>
<p class="lede">{escape(template.summary)}</p>
{paired_recipe}
<p><a class="btn primary" href="/projects/new?template={template_ref}">
用此模板新建研究</a></p>
<p class="note">下方直接运行会保存参数，并归入新的“快速试跑”项目。</p>
<div class="presets">{_preset_links(template, preset_id)}</div>
</header>
<div class="studio-grid">
<form class="flow" method="post" action="/templates/{template_ref}"
 data-code="/templates/{template_ref}/code">
<input type="hidden" name="_csrf_token" value="{escape(csrf_token)}">
<ol class="steps">{"".join(steps)}</ol>
<input type="hidden" name="_display_units" value="bp">
</form>
<details class="code-card" id="code"><summary>技术详情：生成的配置与命令</summary>
<p class="eyebrow">代码</p>
<h2>生成结果</h2>
<p class="step-copy">改参数后这里跟着更新。页面不执行手写代码。</p>
<pre id="compiled">{escape(document)}</pre>
</details>
</div>
<script>{_CODE_SCRIPT}</script>"""
    return _layout(template.title, body, "strategy")


def render_run(run_dir: str | Path, *, csrf_token: str = "") -> str:
    from quant_studio.ashare_risk import risk_panel

    directory = Path(run_dir)
    result = load_run_result(directory)
    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    template = load_template(request["template_id"])
    recipe = request.get("recipe")
    if recipe:
        template.metadata["title"] = recipe["name"]
    if result.get("verification_status") == "failed":
        result = {**result, "status": "verification_failed"}
    if result["status"] in {
        "running",
        "checking",
        "incomplete",
        "verification_failed",
        "interrupted",
        "cancelled",
        "cancel_failed",
    }:
        return _render_unfinished_run(directory, request, result, template, csrf_token)
    family_view = (
        load_counterfactual_view(directory, result)
        if template.metadata.get("counterfactual_view")
        else None
    )
    timing_view = (
        load_timing_view(directory, result)
        if template.metadata.get("timing_view")
        else None
    )
    verified_evidence = None
    if (
        result.get("verification_status") == "pass"
        or result["status"] == "succeeded"
        or family_view
    ):
        try:
            from quant_studio.result_integrity import verify_result

            verified_evidence = verify_result(directory, result)
        except (OSError, ValueError, QuantStudioError) as exc:
            return _render_unfinished_run(
                directory,
                request,
                {**result, "status": "verification_failed", "message": str(exc)},
                template,
                csrf_token,
            )
    argv = " ".join(escape(str(item)) for item in result.get("argv", []))
    report_html = ""
    if result["status"] == "succeeded" and result.get("report") and not family_view:
        report_name = result["report"]
        declared = (template.metadata.get("result_files") or {}).get("report.html")
        if report_name == "report.html" and declared:
            original = safe_run_file(
                directory, f"strategy-output/{declared}", {".html"}
            )
            if original.is_file():
                report_name = f"strategy-output/{declared}"
        report = safe_run_file(directory, report_name, {".html"})
        if report.is_file():
            report_url = f"/runs/{escape(directory.name)}/files/{escape(report_name)}"
            report_html = (
                f'<p><a href="{report_url}" target="_blank" rel="noopener">'
                "独立打开完整报告</a></p>"
                f'<iframe title="运行报告" src="{report_url}"></iframe>'
            )
    status = escape(str(result["status"]))
    chart = ""
    nav_path = directory / "nav.csv"
    series = None
    if result["status"] == "succeeded" and nav_path.is_file():
        opening_key = template.metadata.get("nav_initial_value_key")
        opening = template.metadata.get("nav_initial_value")
        if opening_key:
            config = yaml.safe_load(
                (directory / f"config.{template.config_format}").read_text(
                    encoding="utf-8"
                )
            )
            opening = config[opening_key]
        # Older runs lack the initial_nav CSV column; their frozen config still
        # establishes the basis. Reading it never rewrites historical evidence.
        series = parse_nav_csv(nav_path, initial_nav=opening)
        if series is not None:
            chart = chart_fragment(
                series,
                currency=template.metadata.get("nav_currency"),
                return_decimals=template.metadata.get("return_decimals", 2),
                title="策略净值 · 描述性全区间" if timing_view else "净值曲线",
            )
    notices = []
    if template.id == "fund-fof" and result["status"] == "succeeded":
        notices.append(
            '<p><a class="chip on" href="/fund-reconcile?run='
            + escape(directory.name)
            + '">对外部确认与实收做只读对账</a></p>'
        )
    if verified_evidence is not None:
        notices.append(
            '<section class="panel"><h2>账本重放校验通过</h2>'
            "<p>已从原始账本重新回放并核对保存结果。</p>"
            "<details><summary>核验明细</summary><pre>"
            + escape(json.dumps(verified_evidence, ensure_ascii=False, indent=2))
            + "</pre></details></section>"
        )
    if template.metadata.get("result_notice"):
        notices.append(
            f'<p class="note">{escape(template.metadata["result_notice"])}</p>'
        )
    if series is not None and template.metadata.get("standard_view"):
        notices.append(
            '<p class="note">事件级原生账本净值，时间为UTC；横轴按事件顺序等距排列。'
            f"共{len(series.rows)}次观测，期初资金{series.initial_nav}"
            f"{escape(template.metadata['nav_currency'])}。没有按日重采样。"
            "保证金、费用和成交均直接来自同一账本；以下表格预览前12行，"
            "可下载完整CSV。</p>"
        )
    if template.kind == "synthetic":
        notices.append('<p class="badge evidence">合成样例，不是市场收益</p>')
    elif result.get("evidence_kind"):
        kind = str(result["evidence_kind"])
        label = {
            "synthetic": "合成数据，仅验证软件，不是市场收益",
            "retrospective": "回顾性历史数据，未获得历史PIT认证",
            "historical_pit": "上游声明历史时点数据，策略有效性仍需独立验证",
            "public_source": "公开来源数据，完整业务适用性尚未认证",
            "user_provided": "用户提供数据，来源与业务规则仍须核验",
            "unspecified": "来源性质未声明，不能据此判断为真实或合成数据",
        }.get(kind, kind)
        notices.append(f'<p class="badge evidence">数据性质：{escape(label)}</p>')
    if result["status"] in {"failed", "blocked", "check_failed"}:
        detail = str(result.get("message") or "")
        stderr_path = directory / "stderr.txt"
        if not detail and stderr_path.is_file():
            detail = stderr_path.read_text(encoding="utf-8")[-800:]
        notices.append(recovery_body(detail or status_label(result["status"])))
    elif result.get("message"):
        notices.append(f'<p class="note">{escape(str(result["message"]))}</p>')
    elif (
        result["status"] == "succeeded"
        and not chart
        and not report_html
        and not family_view
    ):
        notices.append(
            '<p class="banner">命令已结束，但没有找到净值序列或 report.html</p>'
        )
    table_labels = dict(template.metadata.get("result_column_labels") or {})
    if timing_view and timing_view.get("return_attribution"):
        table_labels.update(slippage="模型基础成本", market_impact="模型冲击成本")
    tables = ""
    if result["status"] == "succeeded":
        tables = _artifact_tables(
            directory,
            native=bool(template.metadata.get("standard_view")),
            table_titles=template.metadata.get("result_table_titles"),
            column_labels=table_labels,
        )
    benchmark = '<p class="note">未提供基准净值。</p>' if chart else ""
    drawdown = ""
    if series is not None:
        drawdown = drawdown_fragment(
            series, return_decimals=template.metadata.get("return_decimals", 2)
        )
        if _has_benchmark(nav_path):
            benchmark = '<p class="note">净值文件包含基准列，可在原始数据中查看。</p>'
    baseline = None
    benchmark_path = directory / "benchmark_nav.csv"
    if series is not None and benchmark_path.is_file():
        baseline = parse_nav_csv(benchmark_path, initial_nav=series.initial_nav)
        if baseline is None:
            raise QuantStudioError("基准文件没有可识别的净值")
        validate_comparison(series, baseline)
        if baseline.period_return is not None:
            benchmark = (
                '<p class="note">同区间基准：区间涨跌'
                f"{baseline.period_return * 100:+.2f}%，"
                f"最大回撤{-baseline.max_drawdown * 100:.2f}%。"
                "完整比较见下方原始报告。</p>"
            )
            if timing_view:
                benchmark = (
                    '<p class="note">基准与策略使用相同日期和期初净值1，'
                    "不作为独立样本外结论。</p>"
                    + chart_fragment(baseline, title="基准净值 · 描述性全区间")
                )
            elif template.metadata.get("benchmark_label"):
                benchmark = comparison_fragment(
                    series,
                    baseline,
                    benchmark_label=template.metadata["benchmark_label"],
                    currency=template.metadata["nav_currency"],
                )
                benchmark += (
                    f'<p><a href="/runs/{escape(directory.name)}/files/nav.csv">'
                    "下载策略净值CSV</a> · "
                    f'<a href="/runs/{escape(directory.name)}/files/benchmark_nav.csv">'
                    "下载基准净值CSV</a></p>"
                )
    curves = (
        chart + benchmark
        if timing_view or template.metadata.get("benchmark_label")
        else benchmark + chart
    )
    if series is not None:
        from quant_studio.nav_explorer import explorer

        curves = explorer(
            series,
            baseline=baseline,
            currency=template.metadata.get("nav_currency", ""),
            source="合成数据 · 仅用于熟悉流程"
            if template.kind == "synthetic"
            else template.title,
            static=curves + drawdown,
        )
        drawdown = ""
    evidence_open = ""
    preflight_view = ""
    if result["status"] == "checked":
        checked = json.loads((directory / "preflight.json").read_text(encoding="utf-8"))
        fields = [("_csrf_token", csrf_token), ("action", "execute")]
        fields.extend(
            (str(key), str(value)) for key, value in request.get("knobs", {}).items()
        )
        if request.get("snapshot"):
            fields.append(("snapshot", request["snapshot"]))
        if request.get("factors") is not None:
            fields.append(("factor_form", "1"))
            fields.extend(("factor", factor) for factor in request["factors"])
        action_url = f"/templates/{escape(template.id)}"
        if recipe:
            action_url = f"/research/{recipe['id']}"
            fields = [
                ("_csrf_token", csrf_token),
                ("action", "execute_saved"),
                ("revision", recipe["revision"]),
            ]
            if project := request.get("research_project"):
                fields.extend(
                    [
                        ("project_id", project["id"]),
                        ("project_revision", project["revision"]),
                    ]
                )
        inputs = "".join(
            f'<input type="hidden" name="{escape(key)}" value="{escape(value)}">'
            for key, value in fields
        )
        corporate_actions = ""
        if "corporate_actions_complete" in checked:
            corporate_actions = (
                "公司行动证据："
                + (
                    "上游声明完整"
                    if checked["corporate_actions_complete"] is True
                    else "未确认完整"
                )
                + "；"
            )
        summary = template.metadata.get(
            "preflight_summary", "校验所选配置与已有快照的完整性。"
        )
        symbol_count = checked.get("symbols", "未提供")
        row_count = checked.get("rows", "未提供")
        if template.metadata.get("preflight_contract", {}).get(
            "instrument_ids_required"
        ):
            symbol_count = len(checked["instrument_ids"])
            row_count = checked.get("event_count", row_count)
        preflight_view = (
            '<section class="panel"><h2>数据预检证据</h2>'
            f"<p>{escape(summary)}</p>"
            f"<p>标的数：{escape(str(symbol_count))} · "
            f"数据行数：{escape(str(row_count))}</p>"
            f"<p>{corporate_actions}投资适用性："
            + ("以上游证据为准" if checked.get("investable") is True else "尚未认证")
            + "</p><details><summary>上游原始证据</summary><pre>"
            + escape(json.dumps(checked, ensure_ascii=False, indent=2))
            + "</pre></details>"
            + f'<form method="post" action="{action_url}">'
            + inputs
            + '<button class="btn primary">使用相同参数运行</button></form>'
            '<p class="note">运行时上游会重新校验数据；预检不锁定输入。</p></section>'
        )
    elif result["status"] in {"check_failed", "blocked"}:
        next_step = (
            "核对初始资金等参数与上游样例版本；修正后返回模板重新预检。"
            "完整错误保留在运行记录。"
            if template.metadata.get("standard_view")
            else "核对输入路径、源文件及对应环境；保留失败记录，修正输入后重新检查。"
        )
        back_url = (
            f"/research/{recipe['id']}"
            if recipe
            else f"/templates/{escape(template.id)}"
        )
        preflight_view = (
            '<section class="panel"><h2>下一步</h2>'
            f"<p>{next_step}</p>"
            f'<a href="{back_url}">返回配置</a></section>'
        )
    metrics = (
        metric_cards(
            series,
            template.metadata,
            synthetic=template.kind == "synthetic"
            or result.get("evidence_kind") == "synthetic",
        )
        if series
        else ""
    )
    body = f"""<header class="page-head">
<p class="kicker">结果</p>
<h1>{escape(template.title)}</h1>
<p class="lede"><span class="status {status}">
{_STATUS.get(result["status"], status)}</span>
{_request_summary(request)}</p>
</header>
{"".join(notices)}
{preflight_view}
{counterfactual_panel(directory, family_view)}
{timing_panel(directory, timing_view)}
{risk_panel(directory, result) if template.id == "a-share-four-factor" else ""}
{metrics}
{curves}
{drawdown}
{tables}
<details class="panel">
<summary>完整原生报告</summary>{report_html or "本次没有生成报告。"}</details>
<details class="panel"{evidence_open}>
<summary>配置与执行命令</summary>
{_saved_config(directory)}
<section class="panel command">
<h2>参数列表</h2>
<pre>{argv or "进程内合成样例，无外部命令"}</pre>
</section>
</details>"""
    return _layout("运行结果", body, "results")


def _render_unfinished_run(directory, request, result, template, csrf_token):
    has_preflight = bool(template.metadata.get("preflight_argv"))
    retry_label = "按相同参数重新预检" if has_preflight else "按相同参数创建新记录"
    fields = [
        ("_csrf_token", csrf_token),
        ("action", "check" if has_preflight else "execute"),
    ]
    fields.extend(
        (str(key), str(value)) for key, value in request.get("knobs", {}).items()
    )
    if request.get("snapshot"):
        fields.append(("snapshot", request["snapshot"]))
    if request.get("factors") is not None:
        fields.append(("factor_form", "1"))
        fields.extend(("factor", factor) for factor in request["factors"])
    action_url = f"/templates/{escape(template.id)}"
    if recipe := request.get("recipe"):
        action_url = f"/research/{recipe['id']}"
        fields = [
            ("_csrf_token", csrf_token),
            ("revision", recipe["revision"]),
            ("action", "check_saved" if has_preflight else "execute_saved"),
        ]
        if project := request.get("research_project"):
            fields.extend(
                [
                    ("project_id", project["id"]),
                    ("project_revision", project["revision"]),
                ]
            )
    inputs = "".join(
        f'<input type="hidden" name="{escape(key)}" value="{escape(value)}">'
        for key, value in fields
    )
    logs = "".join(
        f"<h3>{title}</h3><pre>{escape(path.read_text(encoding='utf-8')[-8000:])}</pre>"
        for name, title in (
            ("stdout.txt", "标准输出"),
            ("stderr.txt", "错误输出"),
            ("verification-stderr.txt", "账本核验错误"),
        )
        if (path := directory / name).is_file()
    )
    argv = " ".join(escape(str(item)) for item in result.get("argv", []))
    message = recovery_body(
        result.get("message") or "进程可能仍在运行，也可能已中断；尚无完成证据。"
    )
    label = (
        "账本核验未通过"
        if result["status"] == "verification_failed"
        else _STATUS.get(result["status"], "尚未完成，状态待确认")
    )
    body = f"""<header class="page-head"><h1>{escape(template.title)}</h1>
<p class="lede">
<span class="status incomplete">{label}</span>
</p>
</header>
<section class="panel"><h2>检查与恢复</h2>
{message}
<p>请先确认原进程已结束。保留当前记录与账本；已有账户先核验并恢复投影，
不要用初始化覆盖账户。部分产物不能作为完整结果。</p>
<form method="post" action="{action_url}">{inputs}
<label class="check"><input type="checkbox" required>
我已确认原任务结束，允许按相同参数创建新的运行记录。</label>
<button class="btn primary">{retry_label}</button></form>
<p class="note">新记录重新读取输入；本次配置、结果与账本继续保留。</p></section>
<details class="panel"><summary>配置与执行命令</summary>
{_saved_config(directory)}<pre>{argv}</pre>{logs}</details>"""
    return _layout("未完成运行", body, "results")


def render_environment() -> str:
    root = setting("QUANT_WORKSPACE_ROOT") or "未设置"
    rows = []
    for template_id in template_ids():
        template = load_template(template_id)
        ready = template_readiness(template)
        executable = ready.executable or ("内置样例" if ready.runnable else "未就绪")
        rows.append(
            "<tr>"
            f"<td>{escape(template.title)}</td>"
            f"<td>{escape(ready.message)}</td>"
            f"<td>{escape(executable)}</td>"
            "</tr>"
        )
    body = f"""<header class="page-head">
<p class="kicker">环境</p>
<h1>工作区检查</h1>
<a class="chip" href="/setup">填写或修改首次配置</a>
<p class="lede">QUANT_WORKSPACE_ROOT：{escape(root)}</p>
</header>
<section class="panel">
<table class="environment-table">
<colgroup><col style="width:22%"><col style="width:28%">
<col style="width:50%"></colgroup>
<tr><th>模板</th><th>状态</th><th>执行环境</th></tr>
{"".join(rows)}
</table>
<p>可为不同研究仓指定独立Python环境。设置QUANT_STUDIO_RUNTIMES指向本地运行环境配置；
环境配置只影响新运行，已保存的命令和结果保留原样。</p>
<p>“可运行”表示工具与已声明的输入路径就绪。请先执行模板的数据预检，
确认文件内容、日期和业务条件；它不代表真实数据或投资适用性已验收。</p>
</section>"""
    return _layout("环境", body, "environment")


def resolve_run_asset(runs_root: str | Path, run_id: str, relative_path: str) -> Path:
    root = Path(runs_root).resolve()
    run_dir = (root / run_id).resolve()
    try:
        run_dir.relative_to(root)
    except ValueError as exc:
        raise QuantStudioError(f"非法运行 id: {run_id}") from exc
    path = safe_run_file(run_dir, relative_path, {".html", ".csv", ".json"})
    if path.suffix.lower() == ".json" and not path.is_relative_to(
        run_dir / "strategy-output"
    ):
        raise QuantStudioError("仅允许读取上游结果包内的 JSON 证据")
    if not path.is_file():
        raise QuantStudioError(f"运行文件不存在: {relative_path}")
    result_path = safe_run_file(run_dir, "result.json")
    if result_path.is_file():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        from quant_studio.result_integrity import verify_result

        request_path = safe_run_file(run_dir, "request.json")
        family = False
        if request_path.is_file():
            request = json.loads(request_path.read_text(encoding="utf-8"))
            family = load_template(request["template_id"]).metadata.get(
                "counterfactual_view"
            )
        if family:
            view = load_counterfactual_view(run_dir, result)
            allowed = (
                {"strategy-output/" + name for name in view["source_files"]}
                if view
                else set()
            )
            if path.relative_to(run_dir).as_posix() not in allowed:
                raise QuantStudioError("反事实下载文件未通过候选族核验")
        elif result.get("research_view_sha256"):
            load_timing_view(run_dir, result)
        try:
            verify_result(run_dir, result, asset=path.relative_to(run_dir).as_posix())
        except (OSError, ValueError) as exc:
            raise QuantStudioError(f"结果核验未通过：{exc}") from exc
    else:
        raise QuantStudioError("运行结果记录不存在，无法核验下载文件")
    return path


def _job_executor(runs_root: Path):
    def execute(job, control):
        if job["action"] == "delivery":
            from quant_studio.environment_delivery import DeliveryStore

            return DeliveryStore(runs_root).execute(job["delivery"]["id"], control)
        if job["action"] == "intake":
            from quant_studio.intake_tools import IntakeWorkspace

            return IntakeWorkspace(runs_root).execute(
                job["intake"]["request_id"], control
            )
        if job["action"] == "assistant":
            from quant_studio.project_assistant import AssistantStore

            return AssistantStore(runs_root).execute(job["assistant"], control)
        if job["action"] == "notebook":
            from quant_studio.notebooks import NotebookStore

            return NotebookStore(runs_root).execute(job["notebook"], control)
        if job["action"] == "collect":
            from quant_studio.datasets import collect_dataset

            return collect_dataset(runs_root, job, control)
        if (job.get("recipe") or {}).get("dataset_id"):
            from quant_studio.datasets import DatasetStore

            DatasetStore(runs_root).select(
                job["recipe"]["dataset_id"], job["template_id"]
            )
        template = (
            recipe_template(job["recipe"]) if job.get("recipe") else job["template_id"]
        )
        if job.get("research_project"):
            template.metadata["research_project"] = job["research_project"]
        options = dict(
            factors=job.get("factors"),
            runs_root=runs_root,
            snapshot=job.get("snapshot"),
            control=control,
        )
        if job["action"] == "check":
            return preflight(template, job["knobs"], **options)
        if (
            job["action"] == "workflow"
            and load_template(job["template_id"]).kind != "synthetic"
        ):
            checked = preflight(template, job["knobs"], **options)
            if checked.status != "checked":
                return checked
            control.stage("executing", "预检通过，开始运行已保存方案")
        if job["template_id"] in {"etf-weekly-research", "fund-fof"}:
            # A full walk-forward family executes training/test windows for
            # every candidate. The ordinary single-run limit is too short.
            options["timeout"] = 1800
        return run(template, job["knobs"], execute=True, **options)

    def monitored(job, control):
        if not job.get("batch"):
            return execute(job, control)
        from quant_studio.research_resources import (
            MonitoredControl,
            ResourceBudget,
            ResourceMonitor,
            ResourceStore,
        )

        monitor = ResourceMonitor(
            job["job_id"],
            ResourceBudget(**job["batch"]["budget"]),
            store=ResourceStore(runs_root),
            queued_at=job["created_at"],
        )
        with MonitoredControl(control, monitor) as monitored_control:
            return execute(job, monitored_control)

    return monitored


def _batch_profile(settings_store):
    from quant_studio.setup import inherited_profile

    profile = settings_store.snapshot() if settings_store else None
    with use_settings(profile):
        inherited = inherited_profile()
    if profile:
        inherited["environment"].update(profile["environment"])
        inherited["python_by_repo"].update(profile["python_by_repo"])
    return inherited


def serve(
    host: str = "127.0.0.1",
    port: int = 8770,
    *,
    runs_root: str | Path | None = None,
    settings_path: str | Path | None = None,
    access_path: str | Path | None = None,
    tls_cert: str | Path | None = None,
    tls_key: str | Path | None = None,
    stop_file: str | Path | None = None,
) -> None:
    if stop_file and Path(stop_file).exists():
        raise QuantStudioError("停止标记已经存在；确认旧服务停止后再清除标记")
    access = None
    context = None
    if any(value is not None for value in (access_path, tls_cert, tls_key)):
        if not all(value is not None for value in (access_path, tls_cert, tls_key)):
            raise QuantStudioError("HTTPS 必须同时配置访问凭据、证书和私钥")
        access = AccessPolicy(access_path)
        validate_binding(host, access)
        context = tls_context(tls_cert, tls_key)
    else:
        validate_host(host)
    root = (
        Path(runs_root)
        if runs_root is not None
        else Path(__file__).resolve().parents[2] / "runs"
    )
    root.mkdir(parents=True, exist_ok=True)

    class Handler(_Handler):
        pass

    Handler.runs_root = root
    Handler.access_policy = access
    Handler.job_manager = None
    Handler.batch_store = BatchStore(root)
    Handler.batch_supervisor = None
    Handler.recipe_store = RecipeStore(root)
    Handler.reconciliation_store = FundReconciliationStore(root)
    Handler.settings_store = SettingsStore(
        Path(settings_path)
        if settings_path is not None
        else root / "studio-settings.json"
    )
    Handler.csrf_token = secrets.token_urlsafe(32)
    Handler.process_identity = capture_process_identity()
    server = ThreadingHTTPServer((host, port), Handler)
    try:
        if context is not None:
            server.socket = context.wrap_socket(
                server.socket, server_side=True, do_handshake_on_connect=False
            )
        Handler.job_manager = JobManager(root, execute=_job_executor(root))
        Handler.batch_supervisor = BatchSupervisor(
            Handler.job_manager,
            store=Handler.batch_store,
            profile=lambda: _batch_profile(Handler.settings_store),
        )
    except Exception:
        server.server_close()
        raise
    stopped = threading.Event()
    watcher = None
    if stop_file:

        def watch_stop():
            while not stopped.wait(1):
                if Path(stop_file).exists():
                    server.shutdown()
                    return

        watcher = threading.Thread(target=watch_stop, daemon=True)
        watcher.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stopped.set()
        if Handler.batch_supervisor is not None:
            Handler.batch_supervisor.close()
        if Handler.job_manager is not None:
            Handler.job_manager.close()
        server.server_close()
        if watcher is not None:
            watcher.join(timeout=2)


class _Handler(
    AccessHandler,
    ResearchHandler,
    WorkbenchHandler,
    ProjectHandler,
    IntakeHandler,
    BatchHandler,
    MaintenanceHandler,
    DurableHandler,
    BaseHTTPRequestHandler,
):
    runs_root = Path("runs")
    csrf_token = ""
    settings_store = None
    job_manager = None
    reconciliation_store = None
    process_identity = None
    _services_lock = threading.RLock()

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def do_GET(self) -> None:
        profile = (
            self.settings_store.snapshot() if self.settings_store is not None else None
        )
        self._request_profile = profile
        with use_settings(profile):
            self._get()

    def _get(self) -> None:
        self._frame_policy = "DENY"
        if not self._allow_request() or not self._auth_gate():
            return
        path = unquote(urlparse(self.path).path)
        try:
            if path == "/portfolio" or path.startswith("/portfolio/"):
                from quant_studio.combination import get_page

                get_page(self, path)
                return
            if path == "/selection" and os.getenv("QUANT_STUDIO_SELECTION"):
                from quant_studio.selection import render_selection

                try:
                    html = render_selection(Path(os.environ["QUANT_STUDIO_SELECTION"]))
                except (ValueError, OSError):
                    self._send_text("选股研究快照不可用", status=503)
                    return
                self._send_html(html)
                return
            if os.getenv("QUANT_STUDIO_MAP") and (
                path == "/research-map"
                or (
                    path == "/"
                    and "workbench" not in parse_qs(urlparse(self.path).query)
                )
            ):
                from quant_studio.research_map import render

                self._send_html(
                    render(Path(os.environ["QUANT_STUDIO_MAP"]), self.runs_root)
                )
            elif path == "/today":
                from quant_studio.etf_daily_web import today_body

                self._send_html(
                    _layout(
                        "今日运行",
                        today_body(
                            self.csrf_token,
                            self.runs_root,
                            parse_qs(urlparse(self.path).query),
                        ),
                        "today",
                    )
                )
            elif path == "/durable-research" or path.startswith("/durable-research/"):
                self._durable_get(path)
            elif path == "/history":
                self._redirect("/experiments?" + urlparse(self.path).query)
            elif path in {"/data-center", "/delivery"}:
                self._maintenance_get(path)
            elif path == "/onboarding":
                from quant_studio.onboarding import onboarding_body

                self._send_html(
                    _layout(
                        "开始研究",
                        onboarding_body(
                            self.runs_root,
                            self.csrf_token,
                            settings_store=self.settings_store,
                        ),
                        "onboarding",
                    )
                )
            elif path == "/batches" or path.startswith("/batches/"):
                self._ensure_batch_services()
                self._batch_get(path)
            elif path == "/intake" or path.startswith("/intake/"):
                self._intake_get(path)
            elif path in {"/projects", "/catalog"} or path.startswith("/projects/"):
                self._project_get(path)
            elif path in {
                "/datasets",
                "/experiments",
                "/operations",
            } or path.startswith("/experiments/"):
                self._workbench_get(path)
            elif path == "/research" or path.startswith("/research/"):
                self._research_get(path)
            elif path == "/":
                self._send_html(render_overview(self.runs_root))
            elif path == "/strategy":
                self._send_html(render_home())
            elif path == "/accounts":
                self._send_html(render_accounts())
            elif path.startswith("/accounts/"):
                self._send_html(render_accounts(path.removeprefix("/accounts/")))
            elif path == "/data":
                self._send_html(render_data(self.runs_root))
            elif path == "/jobs":
                self._redirect("/experiments")
            elif path.startswith("/jobs/"):
                self._send_html(
                    render_job(
                        self._jobs(),
                        path.removeprefix("/jobs/"),
                        csrf_token=self.csrf_token,
                        auto_open=parse_qs(urlparse(self.path).query).get("inspect")
                        != ["1"],
                    )
                )
            elif path == "/fund-reconcile":
                selected = parse_qs(urlparse(self.path).query).get("run", [None])[0]
                self._send_html(
                    render_fund_reconcile(
                        self.runs_root,
                        csrf_token=self.csrf_token,
                        run_id=selected,
                    )
                )
            elif path.startswith("/reconciliations/"):
                record = self._reconciliations().get(
                    path.removeprefix("/reconciliations/")
                )
                self._send_html(
                    render_reconciliation(record, csrf_token=self.csrf_token)
                )
            elif path in {"/backtest", "/results"}:
                self._redirect("/experiments")
            elif path == "/platform-status":
                self._send_html(
                    _layout(
                        "平台版本与验收",
                        platform_status_body(self.runs_root, self.process_identity),
                        "platform-status",
                    )
                )
            elif path == "/environment":
                self._send_html(render_environment())
            elif path == "/setup" and self.settings_store is not None:
                token = parse_qs(urlparse(self.path).query).get("review", [None])[0]
                profile, error = None, ""
                if token:
                    try:
                        profile = self.settings_store.reviewed(token)
                    except QuantStudioError as exc:
                        error = str(exc)
                self._send_html(
                    _layout(
                        "首次配置",
                        setup_body(
                            self.settings_store,
                            self.csrf_token,
                            profile=profile,
                            error=error,
                        ),
                        "setup",
                    )
                )
            elif path.startswith("/templates/"):
                preset = parse_qs(urlparse(self.path).query).get("preset", [None])[0]
                template_id = path.removeprefix("/templates/")
                self._send_html(
                    render_template_page(
                        template_id, preset, csrf_token=self.csrf_token
                    )
                )
            elif path.startswith("/risk-study/"):
                from quant_studio.risk_study import study_page

                self._send_html(
                    study_page(self.runs_root, path.removeprefix("/risk-study/"))
                )
            elif path.startswith("/runs/") and "/files/" in path:
                remainder = path.removeprefix("/runs/")
                run_id, relative = remainder.split("/files/", 1)
                self._send_asset(resolve_run_asset(self.runs_root, run_id, relative))
            elif path.startswith("/runs/"):
                run_id = path.removeprefix("/runs/")
                run_dir = safe_run_file(self.runs_root, run_id)
                self._send_html(render_run(run_dir, csrf_token=self.csrf_token))
            else:
                self.send_error(404)
        except (QuantStudioError, FileNotFoundError, KeyError, ValueError) as exc:
            if path.startswith(("/intake", "/batches", "/onboarding")):
                body = (
                    '<header class="page-head"><h1>此操作尚未完成</h1></header>'
                    + recovery_body(str(exc))
                    + '<section class="panel">'
                    '<p><a href="/intake">查看保留的导入记录</a> · '
                    '<a href="/onboarding">查看下一步</a></p></section>'
                )
                self._send_text(
                    _layout("请检查输入", body),
                    status=400,
                    content_type="text/html; charset=utf-8",
                )
            else:
                self.send_error(404)

    def do_POST(self) -> None:
        profile = (
            self.settings_store.snapshot() if self.settings_store is not None else None
        )
        self._request_profile = profile
        with use_settings(profile):
            self._post()

    def _post(self) -> None:
        self._frame_policy = "DENY"
        if not self._allow_request(require_origin=True) or not self._auth_gate():
            return
        path = unquote(urlparse(self.path).path)
        code_view = False
        accepted = (
            path in ("/today/run", "/portfolio")
            or path.startswith(("/data-center/", "/delivery/", "/durable-research/"))
            or path.startswith("/templates/")
            or path.startswith("/research/")
            or path.startswith("/datasets/")
            or path.startswith("/intake/")
            or path.startswith("/batches/")
            or path.startswith("/projects/")
            or (path.startswith("/experiments/") and path.endswith("/note"))
            or path == "/setup"
            or (path.startswith("/jobs/") and path.endswith("/cancel"))
            or path == "/fund-reconcile"
            or (path.startswith("/reconciliations/") and path.endswith("/execute"))
        )
        if not accepted:
            self.send_error(404)
            return
        try:
            content_types = self.headers.get_all("Content-Type") or []
            lengths = self.headers.get_all("Content-Length") or []
            if (
                len(content_types) != 1
                or len(lengths) != 1
                or self.headers.get_all("Transfer-Encoding")
            ):
                raise QuantStudioError("请求编码不明确")
            content_type = content_types[0].partition(";")[0].strip()
            if content_type.lower() != "application/x-www-form-urlencoded":
                raise QuantStudioError("请求类型不受支持")
            length = int(lengths[0])
            limit = (
                40 * 1024 * 1024
                if path == "/intake/upload"
                else 262_144
                if path.startswith(("/research/", "/projects/", "/intake/"))
                else 64_000
            )
            if length < 0 or length > limit:
                raise QuantStudioError("请求过大")
            data = parse_qs(
                self.rfile.read(length).decode("utf-8"),
                keep_blank_values=path.startswith(
                    (
                        "/research/",
                        "/datasets/",
                        "/experiments/",
                        "/projects/",
                        "/intake/",
                        "/batches/",
                    )
                ),
            )
            submitted_token = data.pop("_csrf_token", [])
            if not self._valid_csrf_token(submitted_token):
                self.send_error(403)
                return
            if path == "/portfolio":
                from quant_studio.combination import submit

                submit(self, data)
                return
            if path == "/today/run":
                from quant_studio.etf_daily_web import today_post

                today_post(self, data)
                return
            if path.startswith("/durable-research/"):
                self._durable_post(path, data)
                return
            if path.startswith(("/data-center/", "/delivery/")):
                self._maintenance_post(path, data)
                return
            if path.startswith("/intake/"):
                self._intake_post(path, data)
                return
            if path.startswith("/batches/"):
                self._ensure_batch_services()
                self._batch_post(path, data)
                return
            if path.startswith("/research/"):
                self._research_post(path, data)
                return
            if path.startswith("/projects/"):
                self._project_post(path, data)
                return
            if path.startswith(("/datasets/", "/experiments/")):
                self._workbench_post(path, data)
                return
            if path == "/setup":
                self._setup_post(data)
                return
            if path.startswith("/jobs/") and path.endswith("/cancel"):
                if data:
                    raise QuantStudioError("取消请求不接受额外字段")
                job_id = path.removeprefix("/jobs/").removesuffix("/cancel")
                self._jobs().cancel(job_id)
                self._redirect(f"/jobs/{job_id}")
                return
            if path == "/fund-reconcile":
                if set(data) != {"run_id", "mode", "confirmations", "receipts"}:
                    raise QuantStudioError("基金对账预览字段不完整")
                fields = {key: _single_form(data, key) for key in data}
                record = self._reconciliations().preview(
                    fields["run_id"],
                    fields["mode"],
                    fields["confirmations"],
                    fields["receipts"],
                )
                self._redirect(f"/reconciliations/{record['reconciliation_id']}")
                return
            if path.startswith("/reconciliations/") and path.endswith("/execute"):
                if data:
                    raise QuantStudioError("对账执行请求不接受额外字段")
                identifier = path.removeprefix("/reconciliations/").removesuffix(
                    "/execute"
                )
                self._reconciliations().execute(identifier)
                self._redirect(f"/reconciliations/{identifier}")
                return
            code_view = path.endswith("/code")
            template_id = path.removeprefix("/templates/")
            if code_view:
                template_id = template_id.removesuffix("/code")
                self._send_text(compiled_from_form(template_id, data))
                return
            action = data.pop("action", ["preview"])[0]
            if action not in {"preview", "check", "execute"}:
                raise QuantStudioError("未知模板操作")
            factor_form = data.pop("factor_form", [None])[0]
            chosen = data.pop("factor", None)
            snapshot = data.pop("snapshot", [None])[0] or None
            factors = list(chosen) if factor_form else None
            knobs = _parse_form_knobs(template_id, data)
            options = dict(factors=factors, runs_root=self.runs_root, snapshot=snapshot)
            if action == "preview":
                result = run(template_id, knobs, execute=False, **options)
                self._redirect(f"/runs/{result.run_id}")
            else:
                from quant_studio.quick_trial import create_trial

                recipe, project = create_trial(
                    self.runs_root,
                    template_id,
                    knobs,
                    factors=factors,
                    snapshot=snapshot,
                )
                job = self._jobs().submit(
                    action,
                    template_id,
                    knobs,
                    factors=factors,
                    snapshot=snapshot,
                    profile=self._request_profile,
                    recipe=recipe,
                    research_project={
                        "id": project["id"],
                        "revision": project["revision"],
                    },
                )
                self._redirect(f"/jobs/{job['job_id']}")
        except (QuantStudioError, UnicodeDecodeError, ValueError) as exc:
            if code_view:
                self._send_text(f"错误: {exc}", status=400)
                return
            self._send_text(
                _layout("请求未执行", recovery_body(str(exc)), "projects"),
                status=400,
                content_type="text/html; charset=utf-8",
            )

    def _setup_post(self, data) -> None:
        if self.settings_store is None:
            self.send_error(404)
            return
        profile = None
        try:
            actions = data.pop("action", [])
            if len(actions) != 1:
                raise QuantStudioError("请选择唯一的配置操作")
            if actions == ["scan"]:
                from quant_studio.setup import discover_profile

                profile = discover_profile(profile_from_form(data))
                body = (
                    '<p class="notice-info">扫描完成。找到的路径仍需校验；'
                    "本次尚未保存配置。</p>"
                )
                body += setup_body(
                    self.settings_store, self.csrf_token, profile=profile
                )
                self._send_html(_layout("发现研究工具", body, "setup"))
            elif actions == ["review"]:
                profile = profile_from_form(data)
                token, checks = self.settings_store.review(profile)
                body = setup_body(
                    self.settings_store,
                    self.csrf_token,
                    profile=profile,
                    reviewed=(token, checks),
                )
                self._send_html(_layout("配置预览", body, "setup"))
            elif (
                actions == ["save"]
                and set(data) == {"review_token"}
                and len(data["review_token"]) == 1
            ):
                self.settings_store.save(data["review_token"][0])
                self.send_response(303)
                self.send_header("Location", "/setup?saved=1")
                self.end_headers()
            else:
                raise QuantStudioError("配置操作无效；请重新校验并预览")
        except QuantStudioError as exc:
            body = setup_body(
                self.settings_store, self.csrf_token, profile=profile, error=str(exc)
            )
            self._send_text(
                _layout("配置未保存", body, "setup"),
                status=400,
                content_type="text/html; charset=utf-8",
            )

    def _jobs(self) -> JobManager:
        with self._services_lock:
            manager = self.__class__.job_manager
            if manager is None:
                manager = JobManager(
                    self.runs_root, execute=_job_executor(self.runs_root)
                )
                self.__class__.job_manager = manager
            return manager

    def _ensure_batch_services(self):
        with self._services_lock:
            if self.__class__.batch_supervisor is None:

                def profile():
                    return _batch_profile(self.settings_store)

                self.__class__.batch_supervisor = BatchSupervisor(
                    self._jobs(),
                    store=self._batches(),
                    profile=profile,
                )

    def _reconciliations(self) -> FundReconciliationStore:
        store = self.__class__.reconciliation_store
        if store is None:
            store = FundReconciliationStore(self.runs_root)
            self.__class__.reconciliation_store = store
        return store

    def _redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.end_headers()

    def _allow_request(self, *, require_origin: bool = False) -> bool:
        try:
            hostname, port = self._loopback_authority()
            if require_origin:
                origins = self.headers.get_all("Origin") or []
                if len(origins) != 1:
                    raise QuantStudioError("需要唯一 Origin")
                origin = origins[0]
                parsed = urlsplit(origin)
                try:
                    origin_port = parsed.port
                except ValueError as exc:
                    raise QuantStudioError("非法 Origin") from exc
                if origin_port is None:
                    origin_port = {"http": 80, "https": 443}.get(parsed.scheme, -1)
                if (
                    parsed.scheme != ("https" if self.access_policy else "http")
                    or parsed.hostname is None
                    or parsed.hostname.lower() != hostname
                    or origin_port != port
                    or parsed.username is not None
                    or parsed.password is not None
                    or parsed.path
                    or parsed.query
                    or parsed.fragment
                ):
                    raise QuantStudioError("Origin 与本机服务不匹配")
        except (QuantStudioError, ValueError):
            self._discard_request_body()
            self.send_error(403)
            return False
        return True

    def _discard_request_body(self):
        """Avoid a Windows TCP reset hiding an early rejection response."""
        if self.command != "POST" or self.headers.get_all("Transfer-Encoding"):
            return
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1:
            return
        try:
            length = int(lengths[0])
        except ValueError:
            return
        if not 0 < length <= 262_144:
            return
        previous = self.connection.gettimeout()
        try:
            self.connection.settimeout(0.2)
            self.rfile.read(length)
        except OSError:
            pass
        finally:
            self.connection.settimeout(previous)

    def _valid_csrf_token(self, submitted: list[str]) -> bool:
        if len(submitted) != 1 or not self.csrf_token:
            return False
        try:
            supplied = submitted[0].encode("ascii")
            expected = self.csrf_token.encode("ascii")
        except UnicodeEncodeError:
            return False
        return secrets.compare_digest(supplied, expected)

    def _loopback_authority(self) -> tuple[str, int]:
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1:
            raise QuantStudioError("需要唯一 Host")
        raw = hosts[0]
        if not raw or any(ord(char) < 33 or ord(char) == 127 for char in raw):
            raise QuantStudioError("缺少合法 Host")
        parsed = urlsplit(f"//{raw}")
        try:
            port = parsed.port
        except ValueError as exc:
            raise QuantStudioError("非法 Host") from exc
        hostname = parsed.hostname.lower() if parsed.hostname else ""
        if (
            hostname
            not in (
                self.access_policy.hosts
                if self.access_policy
                else {"127.0.0.1", "localhost"}
            )
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise QuantStudioError("Host 不是本机回环地址")
        port = (443 if self.access_policy else 80) if port is None else port
        if port != self.server.server_port:
            raise QuantStudioError("Host 端口与服务不匹配")
        return hostname, port

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        if self.access_policy:
            self.send_header("Strict-Transport-Security", "max-age=86400")
        if getattr(self, "_pending_cookie", None):
            self.send_header("Set-Cookie", self._pending_cookie)
            self._pending_cookie = None
        policy = getattr(self, "_frame_policy", "DENY")
        ancestors = "'self'" if policy == "SAMEORIGIN" else "'none'"
        csp = f"frame-ancestors {ancestors}"
        if getattr(self, "_report_sandbox", False):
            csp += (
                "; sandbox allow-scripts allow-downloads; "
                "form-action 'none'; base-uri 'none'"
            )
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Frame-Options", policy)
        super().end_headers()

    def _send_html(self, content: str) -> None:
        self._send_text(content, content_type="text/html; charset=utf-8")

    def _send_text(
        self,
        content: str,
        *,
        status: int = 200,
        content_type: str = "text/plain; charset=utf-8",
    ) -> None:
        self._frame_policy = "DENY"
        self._report_sandbox = False
        body = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_asset(self, path: Path) -> None:
        body = path.read_bytes()
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".csv": "text/csv; charset=utf-8",
            ".json": "application/json; charset=utf-8",
        }[path.suffix.lower()]
        self._report_sandbox = path.suffix.lower() == ".html"
        self._frame_policy = "SAMEORIGIN" if self._report_sandbox else "DENY"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)


def _parse_form_knobs(
    template_id: str, form: dict[str, list[str]]
) -> dict[str, object]:
    from decimal import Decimal, InvalidOperation

    from quant_studio.presentation import RATE_FIELDS

    template = load_template(template_id)
    knobs = {}
    form = dict(form)
    display_units = form.pop("_display_units", ["native"])
    if display_units not in (["native"], ["bp"]):
        raise QuantStudioError("显示单位无效")
    declarations = {item["name"]: item for item in template.knobs}
    for name, values in form.items():
        if name not in declarations:
            raise QuantStudioError(f"未知参数 {name}")
        if len(values) != 1:
            raise QuantStudioError("参数不能重复提交")
        raw = values[0]
        if display_units == ["bp"] and name in RATE_FIELDS:
            try:
                raw = str(Decimal(raw) / 10000)
            except InvalidOperation as exc:
                raise QuantStudioError("费用须为有效的基点数值") from exc
        kind = declarations[name]["type"]
        if kind == "int":
            knobs[name] = int(raw)
        elif kind == "number":
            knobs[name] = float(raw)
        else:
            knobs[name] = raw
    return knobs


def _single_form(data: dict[str, list[str]], name: str) -> str:
    values = data.get(name, [])
    if len(values) != 1 or not values[0]:
        raise QuantStudioError(f"字段{name}必须且只能提交一次")
    return values[0]


_LABELS = {
    "rebalance_freq": "调仓频率",
    "initial_capital": "初始资金",
    "symbols_limit": "股票数量",
    "commission": "佣金率",
    "slippage": "滑点",
    "initial_cash": "初始资金（港币）",
    "rebalance_sessions": "调仓间隔",
}

_CHOICES = {
    "rebalance_freq": {"daily": "每个交易日", "weekly": "每周", "monthly": "每月"},
    "rebalance_sessions": {"1": "1 个交易日", "5": "5 个交易日"},
}

_STATUS = STATUS

_CODE_SCRIPT = """
const form = document.querySelector("form.flow");
const compiled = document.querySelector("#compiled");
let pending = 0;
async function refreshCode() {
  const ticket = ++pending;
  const body = new URLSearchParams(new FormData(form));
  const response = await fetch(form.dataset.code, {
    method: "POST",
    headers: {"Content-Type": "application/x-www-form-urlencoded"},
    body
  });
  const text = await response.text();
  if (ticket === pending) compiled.textContent = text;
}
form.addEventListener("input", refreshCode);
form.addEventListener("change", refreshCode);
// History navigation can restore form values after the initial HTML is rendered.
window.addEventListener("pageshow", refreshCode);
"""


def _request_summary(request: dict[str, object]) -> str:
    project_link = ""
    if project := request.get("research_project"):
        project_link = (
            f'<a href="/projects/{escape(project["id"])}?tab=results">'
            "返回项目结果</a> · "
        )
    if recipe := request.get("recipe"):
        label = escape(
            f"方案：{recipe['name']} · 保存于 {display_time(recipe.get('created_at'))}"
        )
        return (
            project_link + f'<span class="meta">{label}</span> '
            f'<a href="/research/{escape(recipe["id"])}'
            f'?revision={escape(recipe["revision"])}">'
            "查看本次配置</a>"
        )
    knobs = request.get("knobs")
    factors = request.get("factors")
    parts = []
    if isinstance(knobs, dict) and knobs:
        text = "，".join(f"{key}={value}" for key, value in knobs.items())
        parts.append(f"参数：{text}")
    else:
        parts.append("参数：模板默认")
    if isinstance(factors, list) and factors:
        names = "、".join(str(name) for name in factors)
        parts.append(f"因子：{names}")
    return project_link + f'<span class="meta">{escape(" · ".join(parts))}</span>'


def compiled_from_form(template_id: str, form: dict[str, list[str]]) -> str:
    data = dict(form)
    data.pop("_csrf_token", None)
    factor_form = data.pop("factor_form", [None])[0]
    chosen = data.pop("factor", None)
    data.pop("action", None)
    snapshot = data.pop("snapshot", [None])[0] or None
    factors = list(chosen) if factor_form else None
    knobs = _parse_form_knobs(template_id, data)
    return compile_document(
        load_template(template_id), knobs, factors, snapshot=snapshot
    )


def _knob_fields(template: object, selected: dict[str, object]) -> list[str]:
    from decimal import Decimal

    from quant_studio.form_presentation import numeric, rate_echo, unit_for
    from quant_studio.presentation import RATE_FIELDS

    fields = []
    for knob in template.knobs:
        name = escape(knob["name"])
        current = selected.get(knob["name"], knob["default"])
        rate = knob["name"] in RATE_FIELDS and numeric(current)
        shown = escape(str(Decimal(str(current)) * 10000 if rate else current))
        label = escape(knob.get("label", _LABELS.get(knob["name"], "研究参数")))
        if numeric(current):
            unit = unit_for(
                knob["name"], currency=template.metadata.get("nav_currency"), rate=rate
            )
            label += f"（{unit}）"
        if knob["type"] == "enum" or "choices" in knob:
            labels = {
                str(choice): knob.get("choice_labels", {}).get(
                    str(choice), _choice_label(knob["name"], choice)
                )
                for choice in knob["choices"]
            }
            options = "".join(
                f'<option value="{escape(str(choice))}"'
                + (" selected" if choice == current else "")
                + f">{escape(labels[str(choice)])}</option>"
                for choice in knob["choices"]
            )
            control = f'<select name="{name}">{options}</select>'
        else:
            input_type = (
                "date"
                if knob["type"] == "date"
                else "text"
                if knob["type"] in {"decimal-string", "text"}
                else "number"
            )
            step = ' step="any"' if knob["type"] == "number" else ""
            bounds = ""
            if rate:
                bounds += ' data-rate-bp="true"'
            for attr, key in (("min", "minimum"), ("max", "maximum")):
                if key in knob:
                    bound = Decimal(str(knob[key])) * (10000 if rate else 1)
                    bounds += f' {attr}="{bound}"'
            control = (
                f'<input type="{input_type}" name="{name}" '
                f'value="{shown}"{step}{bounds}>'
            )
        hint = f"= {rate_echo(current)}；1 bp = 0.01%" if rate else ""
        fields.append(
            f"<label><span>{label}</span>{control}"
            f'<small class="field-help">{hint}</small></label>'
        )
    return fields


def _data_step(template: object) -> str:
    if template.kind == "synthetic":
        return "<p>使用仓库内固定收益率，不读取行情。</p>"
    repo = str(template.workspace_repo)
    dataset = next(
        (item for item in scan_datasets() if repo in item.path.parts),
        None,
    )
    parts = [f"<p>{escape(template_readiness(template).message)}</p>"]
    if template.metadata.get("standard_view"):
        parts.append(f"<p>{escape(template.metadata['data_help'])}</p>")
        return "".join(parts)
    if template.metadata.get("requires_snapshot"):
        source = template.metadata["input_source"]
        selected = escape(configured_input(template) or "")
        parts.append(
            f"<label><span>已有{escape(source['label'])}</span>"
            f'<input type="text" name="snapshot" value="{selected}"'
            ' placeholder="填写已有输入路径或使用已配置来源"></label>'
        )
        if template.metadata.get("data_help"):
            parts.append(f"<p>{escape(template.metadata['data_help'])}</p>")
        if source.get("kind") == "file":
            parts.append("<p>原生预检会按所选配置检查其引用的输入文件。</p>")
            return "".join(parts)
    if dataset:
        parts.append(
            f"<p>仓库默认目录参考（并非当前输入）：{dataset.files}个数据文件，"
            f"最近文件修改{escape(dataset.newest)}</p>"
            f'<p class="path">{escape(str(dataset.path))}</p>'
        )
    else:
        parts.append(
            "<p>默认数据目录未发现数据；已指定的外部快照由研究工具单独验证。</p>"
        )
    command = FETCH_BY_REPO.get(repo)
    if command:
        parts.append(f"<pre>{escape(command)}</pre>")
    data = template.base_config.get("data")
    if isinstance(data, dict):
        rows = "".join(
            f"<li><b>{escape(str(key))}</b> {escape(str(value))}</li>"
            for key, value in data.items()
        )
        parts.append(f'<ul class="data-keys">{rows}</ul>')
    return "".join(parts)


def _run_step(template: object) -> str:
    ready = template_readiness(template)
    disabled = "" if ready.runnable or ready.needs_input else " disabled"
    hint = "" if ready.runnable else recovery_body(ready.message)
    check = (
        '<button class="btn" name="action" value="check">数据预检</button>'
        if template.metadata.get("preflight_argv")
        else ""
    )
    return (
        f"{hint}"
        '<div class="actions">'
        '<button class="btn" name="action" value="preview">仅预览</button>'
        f"{check}"
        '<button class="btn primary" name="action" value="execute"'
        f"{disabled}>运行</button>"
        "</div>"
        f'<p class="note">{escape(template.disclaimer)}</p>'
    )


def _step(index: int, key: str, title: str, summary: str, body: str) -> str:
    return (
        f'<li class="step" id="{key}">'
        f'<div class="step-index">{index}</div>'
        '<section class="step-card">'
        f"<h2>{escape(title)}</h2>"
        f'<p class="step-copy">{escape(summary)}</p>'
        f"{body}</section></li>"
    )


def _factor_fields(template: object) -> str:
    catalog = list(template.metadata.get("factor_catalog") or [])
    if not catalog:
        return ""
    boxes = ['<input type="hidden" name="factor_form" value="1">']
    if template.id == "a-share-four-factor":
        boxes.append(
            '<p class="note">股票池固定为沪深300。'
            "因子只能勾选这个模板已经实现的项。</p>"
        )
    group = None
    for item in catalog:
        if item["group"] != group:
            if group is not None:
                boxes.append("</div>")
            group = item["group"]
            boxes.append(
                f'<p class="eyebrow">{escape(str(group))}</p><div class="factor-grid">'
            )
        boxes.append(
            '<label class="check"><input type="checkbox" name="factor" '
            f'value="{escape(item["name"])}" checked>'
            f"<span>{escape(item['label'])}</span></label>"
        )
    boxes.append("</div>")
    return "".join(boxes)


def _saved_config(directory: Path) -> str:
    for name in ("config.yaml", "config.json"):
        path = directory / name
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            return (
                '<section class="panel command"><h2>生成的配置</h2>'
                f"<pre>{escape(text)}</pre></section>"
            )
    return ""


def _artifact_tables(
    directory: Path,
    *,
    native: bool = False,
    table_titles: dict | None = None,
    column_labels: dict | None = None,
) -> str:
    titles = {
        "account.csv": "账户快照",
        "positions.csv": "持仓",
        "holdings.csv": "持仓",
        "orders.csv": "委托",
        "fills.csv": "成交",
        "trades.csv": "成交",
        "margin.csv": "保证金",
        "costs.csv": "费用与资金费",
        "cash_ledger.csv": "现金账本",
        "chain.csv": "期权链与 Greeks",
        "surface.csv": "波动率观察值",
        "portfolio_greeks.csv": "组合敏感度",
        "scenarios.csv": "组合风险情景",
        "valuations.csv": "债券价格、利差与久期",
        "cashflows.csv": "现金流与费用",
        "fixed_cashflows.csv": "固定端现金流",
        "floating_cashflows.csv": "浮动端现金流",
        "quote_repricing.csv": "曲线报价重定价",
        "exposure.csv": "对手方与抵押品敞口",
        "rate_futures.csv": "国债与短端利率期货风险",
        "etfs.csv": "债券 ETF 篮子估值",
        "components.csv": "债券 ETF 成分券",
        "settlements.csv": "逐币种结算",
        "signals.csv": "历史信号与篮子溢价",
        "reference.csv": "公开参考数据与风险",
        "coverage.csv": "数据覆盖区间",
        "curve.csv": "期货期限结构",
        "spreads.csv": "跨月价差",
        "rolls.csv": "换月决策",
        "ledger.csv": "账户分录",
        "lifecycle.csv": "结算与到期事件",
        "basis.csv": "股指期货基差与持有成本",
        "reference_prices.csv": "公开参考价格（非逐合约）",
    }
    labels = {
        "event_time": "事件时间（UTC）" if native else "事件时间（原时区）",
        "date": "日期",
        "timestamp": "时间（原时区）",
        "strategy": "策略",
        "symbol": "标的",
        "weight": "持仓权重（比例）",
        "target_weight": "目标权重（比例）",
        "requested_quantity": "申请数量",
        "account_id": "账户",
        "base_currency": "基础币种",
        "currency": "币种",
        "nav": "账户净值",
        "cash_value": "现金",
        "market_value": "市值",
        "unrealized_pnl": "未实现损益",
        "realized_pnl": "已实现损益",
        "margin_used": "已用保证金",
        "instrument_id": "标的",
        "strategy_id": "策略",
        "quantity": "数量",
        "shares": "数量",
        "mark_price": "估值价格",
        "price": "成交价",
        "initial_margin": "初始保证金",
        "maintenance_margin": "维持保证金",
        "order_id": "委托ID",
        "fill_id": "成交ID",
        "side": "方向",
        "liquidity_role": "成交方式",
        "amount": "金额",
        "cost_type": "费用类型",
        "order_type": "委托类型",
        "limit_price": "限价",
        "stop_price": "触发价",
        "filled_quantity": "已成交数量",
        "status": "状态",
        "reduce_only": "仅减仓",
        "event_type": "事件类型",
        "ledger_account": "账本科目",
        "quantity_delta": "数量变动",
        "expiry": "到期时刻",
        "right": "看涨/看跌",
        "strike": "执行价",
        "underlying": "标的价格",
        "premium": "观察权利金",
        "iv": "隐含波动率（比例）",
        "iv_status": "IV 来源状态",
        "model": "定价模型",
        "greeks_vol_basis": "Greeks 波动率依据",
        "vega_1pct": "Vega（波动率变动1个百分点）",
        "rho_1pct": "Rho（利率变动1个百分点）",
        "theta_day": "Theta（每日）",
        "underlying_shock": "标的价格变动（比例）",
        "volatility_shock": "波动率变动（绝对值）",
        "days_forward": "向前天数",
        "portfolio_value": "组合理论价值",
        "model_pnl_vs_current": "相对当前理论损益",
        "days_to_expiry": "距到期天数",
        "close": "收盘价",
        "settlement": "结算价",
        "near_minus_far": "近月减远月价格",
        "spread_value_per_pair": "每组价差价值",
    }
    numeric_columns = {
        "nav",
        "cash_value",
        "market_value",
        "unrealized_pnl",
        "realized_pnl",
        "margin_used",
        "quantity",
        "shares",
        "mark_price",
        "price",
        "initial_margin",
        "maintenance_margin",
        "amount",
        "limit_price",
        "stop_price",
        "filled_quantity",
        "requested_quantity",
        "quantity_delta",
        "weight",
        "target_weight",
        "commission",
        "slippage",
        "market_impact",
        "cash",
        "notional",
        "reserved_shares",
        "mark",
        "value",
        "unit_nav",
        "gross",
        "fee",
        "stale_days",
        "lot_lock_days",
        "strike",
        "underlying",
        "premium",
        "iv",
        "delta",
        "gamma",
        "vega_1pct",
        "rho_1pct",
        "theta_day",
        "portfolio_value",
        "model_pnl_vs_current",
        "underlying_shock",
        "volatility_shock",
        "days_to_expiry",
        "close",
        "settlement",
        "near_minus_far",
        "spread_value_per_pair",
    }
    parts = []
    for name, title in titles.items():
        title = (table_titles or {}).get(name, title)
        path = directory / name
        if path.is_file():
            table_labels = (
                labels
                | (
                    {"price": "估值价格", "shares": "持仓数量"}
                    if name == "holdings.csv"
                    else {}
                )
                | (column_labels or {})
                | (
                    {"price": "理论价值（非成交价）"}
                    if name in {"chain.csv", "portfolio_greeks.csv"}
                    else {}
                )
            )
            parts.append(
                html_table(
                    path,
                    title,
                    column_labels=table_labels,
                    numeric_columns=numeric_columns,
                    fraction_digits={"weight": 4, "target_weight": 4},
                )
            )
            parts.append(
                f'<p><a href="/runs/{escape(directory.name)}/files/{name}" download>'
                f"下载完整{escape(title)}CSV</a></p>"
            )
    return "".join(parts)


def _has_benchmark(path: Path) -> bool:
    header = path.read_text(encoding="utf-8").splitlines()[:1]
    return bool(header) and "benchmark" in header[0]


def _preset_values(template: object, preset_id: str | None) -> dict[str, object]:
    if not preset_id:
        return {}
    for preset in getattr(template, "presets", []) or []:
        if preset.get("id") == preset_id:
            return dict(preset.get("values", {}))
    return {}


def _preset_links(template: object, preset_id: str | None) -> str:
    default_on = "" if preset_id else " on"
    links = [f'<a class="chip{default_on}" href="?">当前默认</a>']
    for preset in getattr(template, "presets", []) or []:
        active = " on" if preset.get("id") == preset_id else ""
        links.append(
            f'<a class="chip{active}" href="?preset={escape(str(preset["id"]))}">'
            f"{escape(str(preset['label']))}</a>"
        )
    return "".join(links)


def _choice_label(name: str, choice: object) -> str:
    return _CHOICES.get(name, {}).get(str(choice), str(choice))


def _layout(title: str, body: str, active: str = "strategy") -> str:
    from importlib.resources import files

    from quant_studio.display_html import display_html

    body = display_html(body)

    nav_html, active_label = navigation(active)
    usability_css = (
        files("quant_studio")
        .joinpath("assets/usability.css")
        .read_text(encoding="utf-8")
    )
    tokens = files("quant_studio").joinpath("assets/tokens.css").read_text("utf-8")
    display_script = (
        files("quant_studio").joinpath("assets/display.js").read_text("utf-8")
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · Quant Studio</title>
<style>{_CSS}{usability_css}{tokens}</style></head>
<body><div class="shell">
<aside class="side">
<a class="brand" href="/"><b>Quant Studio</b><span>本地研究台</span></a>
<nav aria-label="主导航">{nav_html}</nav>
<a class="btn primary mobile-create" href="/projects/new">新建研究</a>
<details class="mobile-nav">
<summary>页面导航<span> · 当前：{escape(active_label)}</span></summary>
<nav aria-label="页面导航">{nav_html}</nav>
</details>
<p class="side-note">数据研究 · 策略回测 · 模拟跟踪</p>
</aside>
<main class="stage">{related_navigation(active)}{body}</main>
</div><script>{display_script}</script></body></html>"""


_FILE_TIME_NOTE = (
    '<p class="note">文件更新时间按服务所在机器的本地时区显示，包含UTC偏移；'
    "不代表行情截止或策略成交时刻。</p>"
)

_CSS = """
.recipe-grid { display: grid; gap: 20px; margin: 20px 0;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); }
.recipe-field { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.recipe-field small { color: var(--tone-687789); overflow-wrap: anywhere; }
textarea { box-sizing: border-box; width: 100%; resize: vertical; min-height: 90px;
  padding: 12px; border: 1px solid var(--tone-cfd7df); border-radius: 8px;
  font: 13px/1.5 Consolas, monospace; }
.recipe-grid input, .recipe-grid select { box-sizing: border-box; width: 100%; }
.panel { margin-bottom: 20px; }
:root {
  --ink: var(--tone-101828);
  --muted: var(--tone-667085);
  --line: var(--tone-e6ebf2);
  --blue: var(--tone-1677ff);
  --bg: var(--tone-f3f6fb);
  --card: var(--tone-ffffff);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  color: var(--ink);
  background: var(--bg);
  font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
}
.shell { display: flex; min-height: 100vh; }
.overview-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 14px;
  min-width: 0;
}
.overview-card {
  display: flex; flex-direction: column; padding: 20px;
  min-width: 0;
  border: 1px solid var(--line); border-radius: 14px;
  background: white; color: var(--ink); text-decoration: none;
}
.overview-card strong { font-size: 32px; margin: 12px 0; }
.overview-card small { color: var(--muted); line-height: 1.6; }
.onboarding li { margin: 12px 0; }
.setup-form, .setup-path { max-width: 1080px; }
.setup-form label, .setup-state, .setup-path { overflow-wrap: anywhere; }
.setup-form .actions { flex-wrap: wrap; }
.side {
  width: 232px;
  flex: none;
  padding: 28px 20px;
  color: var(--tone-d7e0ee);
  background: var(--tone-0b1220);
}
.brand {
  display: block;
  color: inherit;
  text-decoration: none;
}
.brand b { display: block; font-size: 18px; letter-spacing: 0.02em; }
.brand span { color: var(--tone-8ea0b8); font-size: 12px; }
nav { margin-top: 32px; }
nav a {
  display: block;
  margin-top: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  color: white;
  background: var(--tone-172033);
  text-decoration: none;
}
nav a.on { background: var(--tone-24406e); }
nav a:focus-visible, .nav-group summary:focus-visible,
.mobile-nav > summary:focus-visible {
  outline: 3px solid var(--tone-8bb8ff);
  outline-offset: 2px;
}
.nav-group { margin-top: 8px; }
.nav-group > summary { color: var(--tone-cbd8eb); padding: 10px 12px; cursor: pointer; }
.nav-group a { margin-left: 10px; }
.mobile-nav .nav-group { grid-column: 1 / -1; }
.mobile-nav .nav-group a { margin-top: 6px; }
.badge.evidence { border: 1px solid var(--tone-b8c8de);
background: var(--tone-edf3fb);
color: var(--tone-243c5f);
}
.mobile-nav { display: none; }
.mobile-nav > summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 40px;
  padding: 9px 12px;
  border: 1px solid var(--tone-34445f);
  border-radius: 8px;
  color: white;
  background: var(--tone-172033);
  cursor: pointer;
  list-style: none;
}
.mobile-nav > summary::-webkit-details-marker { display: none; }
.mobile-nav > summary::after { content: "＋"; color: var(--tone-b7c8e2); }
.mobile-nav[open] > summary::after { content: "−"; }
.mobile-nav > summary span { color: var(--tone-b7c8e2); font-size: 12px; }
.mobile-nav nav {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  margin-top: 8px;
}
.mobile-nav nav a {
  margin-top: 0;
  min-width: 0;
  padding: 9px 10px;
  font-size: 13px;
  overflow-wrap: anywhere;
}
label.check { display: flex; align-items: center; gap: 8px; }
label.check input { width: auto; margin: 0; }
ul.commands { padding-left: 18px; }
.badge {
  margin: 12px 0 0;
  color: var(--muted);
  font-size: 13px;
}
.badge.ready { color: var(--tone-067647); }
.presets { margin-bottom: 16px; }
.chip {
  display: inline-block;
  margin: 0 8px 8px 0;
  padding: 6px 12px;
  border: 1px solid var(--tone-d0d7e2);
  border-radius: 999px;
  color: inherit;
  text-decoration: none;
}
.chip.on { border-color: var(--blue);
background: var(--tone-e8f1ff);
color: var(--tone-175cd3);
}
button:disabled { opacity: 0.45; cursor: not-allowed; }
table { width: 100%; border-collapse: collapse; }
.table-scroll { max-width: 100%; overflow-x: auto; }
.table-scroll td, .table-scroll th { padding-right: 16px; white-space: nowrap; }
.table-scroll thead { background: var(--tone-f8fafc); }
.table-scroll tbody tr:nth-child(even) { background: var(--tone-f8fafc); }
.table-scroll tbody tr:hover { background: var(--tone-edf4ff); }
.table-scroll td, .table-scroll th { padding-left: 12px; }
.table-scroll .numeric { text-align: right; font-variant-numeric: tabular-nums; }
.table-scroll:focus-visible { outline: 3px solid var(--tone-8bb8ff);
outline-offset: 2px;
}
.environment-table { table-layout: fixed; }
.environment-table td, .environment-table th {
  overflow-wrap: anywhere; padding: 12px 16px 12px 0; vertical-align: top;
}
.environment-table td:last-child { font: 12px/1.7 ui-monospace, monospace; }
summary { cursor: pointer; font-weight: 600; }
td, th {
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
  text-align: left;
}
.chart-card {
  max-width: 960px;
  margin-top: 16px;
  padding: 8px 8px 0;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: white;
}
.stats { display: flex; flex-wrap: wrap; gap: 12px; margin: 12px 0 4px; }
.stat {
  min-width: 140px;
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--tone-f5f8fc);
}
.stat b { display: block; font-size: 20px; }
.stat span { color: var(--muted); font-size: 12px; }
.chart-card svg { width: 100%; height: auto; }
.chart-card line { stroke: var(--tone-e6ebf2); }
.chart-card text { fill: var(--tone-98a2b3); font-size: 12px; }
.side-note { margin-top: 28px;
color: var(--tone-8ea0b8);
font-size: 12px;
line-height: 1.6;
}
.stage { flex: 1; min-width: 0; padding: 32px 28px 48px; }
.page-head { max-width: 880px; margin-bottom: 24px; }
.kicker {
  margin: 0 0 8px;
  color: var(--blue);
  font-size: 13px;
  font-weight: 650;
}
h1 { margin: 0; font-size: 32px; letter-spacing: -0.03em; }
.lede { max-width: 640px; color: var(--muted); line-height: 1.6; }
.meta { display: block; margin-top: 8px; }
.note a { color: inherit; }
.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 16px;
  max-width: 1080px;
}
.trail {
  margin-top: 12px;
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.02em;
}
.template-card {
  display: flex;
  flex-direction: column;
  min-height: 220px;
  padding: 20px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--card);
}
.template-card.synthetic { background: var(--tone-f7f3ff);
border-color: var(--tone-ddd0f5);
}
.eyebrow { color: var(--muted); font-size: 12px; }
.template-card h2 { margin: 10px 0 8px; font-size: 20px; }
.template-card p { margin: 0; color: var(--tone-475467); line-height: 1.55; }
.open { margin-top: auto; padding-top: 18px; color: var(--blue); font-weight: 650; }
.panel {
  max-width: 880px;
  padding: 24px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--card);
}
.studio-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: 20px;
  align-items: start;
  max-width: 1120px;
}
.code-card {
  position: sticky;
  top: 20px;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--card);
}
.code-card h2 { margin: 0 0 8px; font-size: 16px; }
.code-card pre { max-height: 70vh; }
.steps { list-style: none; margin: 0; padding: 0; }
.step {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr);
  gap: 12px;
  position: relative;
  margin-bottom: 14px;
}
.step:not(:last-child)::before {
  content: "";
  position: absolute;
  left: 13px;
  top: 28px;
  bottom: -14px;
  width: 1px;
  background: var(--line);
}
.fields {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 12px;
}
.factor-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 12px;
  margin-bottom: 12px;
}
.factor-grid .check { margin: 0; }
.step-index {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  background: var(--tone-0b1220);
  color: white;
  font-size: 13px;
  line-height: 28px;
  text-align: center;
}
.step-card {
  padding: 16px 18px 4px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: white;
}
.step-card h2 { margin: 0; font-size: 16px; }
.step-copy { margin: 6px 0 14px; color: var(--muted); font-size: 13px; }
.path, .data-keys { color: var(--muted); font-size: 13px; }
.data-keys { padding-left: 18px; }
label { display: block; margin: 0 0 16px; }
label span { display: block; font-weight: 650; }
label small { color: var(--muted); }
input, select {
  width: 100%;
  margin-top: 8px;
  padding: 11px 12px;
  border: 1px solid var(--tone-d0d7e2);
  border-radius: 10px;
  background: var(--tone-fff);
  color: var(--ink);
  font: inherit;
}
.actions { display: flex; gap: 10px; }
.btn {
  padding: 10px 16px;
  border: 1px solid var(--tone-d0d7e2);
  border-radius: 10px;
  background: white;
  font: inherit;
  cursor: pointer;
}
.btn.primary { border-color: var(--blue); background: var(--blue); color: white; }
.note, .banner {
  margin: 16px 0 0;
  padding: 12px 14px;
  border-radius: 10px;
  background: var(--tone-fff7e8);
  color: var(--tone-8a5a00);
}
.banner.quiet { background: var(--tone-f2f4f7); color: var(--muted); }
.status {
  display: inline-block;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--tone-e8f1ff);
  color: var(--tone-175cd3);
  font-size: 13px;
}
.status.failed, .status.blocked { background: var(--tone-fdecec);
color: var(--tone-b42318);
}
.status.incomplete, .status.running, .status.checking {
  background: var(--tone-fff2d5); color: var(--tone-835300);
}
.command { margin-bottom: 16px; }
.command h2 { margin: 0 0 10px; font-size: 16px; }
pre {
  margin: 0;
  padding: 14px;
  overflow: auto;
  border-radius: 10px;
  background: var(--tone-0f172a);
  color: var(--tone-e5eefc);
  white-space: pre-wrap;
}
iframe {
  width: min(960px, 100%);
  height: 560px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: white;
}
@media (max-width: 1100px) {
  .shell { flex-direction: column; }
  .side { width: auto; padding: 16px 20px 8px; }
  .side > nav { display: none; }
  .mobile-nav { display: block; margin-top: 12px; }
  .side-note { display: none; }
  .stage { padding: 24px 20px 40px; }
  .overview-grid { grid-template-columns: 1fr; }
  .studio-grid { grid-template-columns: 1fr; }
  .code-card { position: static; }
  .fields, .factor-grid { grid-template-columns: 1fr; }
  .actions { flex-wrap: wrap; }
  .actions > .btn { flex: 1 1 130px; white-space: normal; }
}
"""
