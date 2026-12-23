"""Discoverable setup form and a review bound to the validated selection."""

import json
from html import escape
from pathlib import Path
from urllib.parse import quote

from quant_studio import QuantStudioError
from quant_studio.setup import (
    SERVER_CONFIG_KEYS,
    empty_profile,
    inherited_profile,
    input_sources,
    repositories,
)
from quant_studio.templates import load_template, template_ids


def _field(name, label, value, hint):
    return (
        f'<label><span>{escape(label)}</span><input type="text" name="{escape(name)}" '
        f'value="{escape(value)}" autocomplete="off" spellcheck="false">'
        f"<small>{escape(hint)}</small></label>"
    )


def setup_body(store, csrf_token, *, profile=None, error="", reviewed=None):
    restored = store.snapshot()
    if profile is None:
        try:
            profile = restored if restored is not None else inherited_profile()
        except QuantStudioError as exc:
            profile, error = empty_profile(), str(exc)
    values, pythons = profile["environment"], profile["python_by_repo"]
    status = (
        "已恢复保存的配置" if restored is not None else "尚未保存；当前沿用启动配置"
    )
    head = (
        '<header class="page-head"><p class="kicker">首次配置</p>'
        "<h1>连接你的研究工作区</h1>"
        '<p class="lede">填写已有仓库、Python和输入来源，先校验并预览，再保存。'
        "保存后继续选择模板，执行原生数据预检；填写路径本身不代表数据已通过核验。</p>"
        f'<p class="setup-state">{status}</p></header>'
    )
    head += """<section class="panel"><h2>显示设置</h2>
<label>涨跌颜色<select id="return-colors">
<option value="red-up">红涨绿跌</option><option value="green-up">绿涨红跌</option>
</select></label><p>只影响收益数字的颜色，正负号始终显示。保存在当前浏览器。</p>
<p><span class="return-positive">+1.00%</span> ·
<span class="return-negative">−1.00%</span></p>
</section>"""
    if error:
        head += f'<p class="banner">{escape(error)}</p>'
    destination = (
        "<details><summary>技术详情：配置保存位置</summary>"
        '<p class="note setup-path">配置仅保存到本次服务的本地文件：'
        f"{escape(str(store.path))}。重启使用相同保存位置即可恢复；"
        "留空字段沿用启动配置，填写的选择优先用于新请求。</p></details>"
    )
    managed = {k: v for k, v in values.items() if k in SERVER_CONFIG_KEYS}
    if managed:
        destination += (
            "<details><summary>已连接的日常运行、登记与运维配置</summary>"
            "<p>以下绑定由本机部署维护；保存本页其他设置会继续保留。</p><pre>"
            + escape(json.dumps(managed, ensure_ascii=False, indent=2))
            + "</pre></details>"
        )
    if reviewed is not None:
        token, checks = reviewed
        document = escape(json.dumps(profile, ensure_ascii=False, indent=2))
        ready = [check for check in checks if check.ready]
        pending = [check for check in checks if not check.ready]

        def rows(items):
            return "".join(
                f"<li><b>{escape(item.title)}</b> · {escape(item.message)}</li>"
                for item in items
            )

        return (
            head
            + destination
            + (
                '<section class="panel"><h2>校验结果与保存预览</h2>'
                "<p>本次只检查工具和输入路径，尚未验证数据内容或运行策略。保存后请在策略页执行数据预检。</p>"
                f"<h3>环境已就绪（{len(ready)}）</h3><p>未配置的应用可以稍后补充。</p>"
                f"<ul>{rows(ready)}</ul><details><summary>"
                f"其他入口与待处理项（{len(pending)}）</summary>"
                f"<ul>{rows(pending)}</ul></details>"
                f"<details><summary>配置文件详情</summary><pre>{document}</pre></details>"
                '<form method="post" action="/setup">'
                '<input type="hidden" name="_csrf_token" '
                f'value="{escape(csrf_token)}">'
                f'<input type="hidden" name="review_token" value="{escape(token)}">'
                '<div class="actions"><button class="btn primary" '
                'name="action" value="save">'
                "保存这份配置</button>"
                f'<a class="chip" href="/setup?review={quote(token)}">返回修改</a>'
                "</div></form></section>"
            )
        )
    tool_names = {
        "quant-agent": "研究助手",
        "quant-workspace": "工作区工具",
        "quant-pipeline": "模拟跟踪工具",
        "quant-pipeline-frozen": "固定方案运行工具",
        "quant-pipeline-operations": "日常运行工具",
        "quant-pipeline-registration": "候选登记工具",
        "quant-data-kit": "数据检查与导入工具",
    }
    for key in template_ids():
        template = load_template(key)
        repo = template.metadata.get("runtime_key") or template.metadata.get(
            "workspace_repo"
        )
        if repo:
            tool_names.setdefault(repo, template.title + "工具")
    python_fields = ""
    for repo in dict.fromkeys(repositories()):
        selected = pythons.get(repo, "")
        state = (
            "已找到路径，待校验"
            if selected and Path(selected).is_file()
            else "尚未连接"
        )
        python_fields += f"""<details>
<summary>{escape(tool_names.get(repo, "其他研究工具"))} · {state}</summary>"""
        python_fields += _field(
            f"python:{repo}",
            "高级：Python 可执行文件",
            selected,
            "已有独立环境的绝对路径",
        )
        python_fields += f"<small>工具标识：{escape(repo)}</small></details>"
    data_fields = "".join(
        _field(
            f"input:{name}",
            source["label"],
            values.get(name, ""),
            "已有研究配置文件的绝对路径"
            if source.get("kind") == "file"
            else "已有完整数据目录的绝对路径",
        )
        for name, source in input_sources().items()
    )
    return (
        head
        + destination
        + (
            '<form method="post" action="/setup" class="setup-form">'
            f'<input type="hidden" name="_csrf_token" value="{escape(csrf_token)}">'
            '<section class="panel"><h2>1.工作区</h2>'
            + _field(
                "workspace",
                "工作区目录",
                values.get("QUANT_WORKSPACE_ROOT", ""),
                "包含量化应用仓库的已有目录；合成样例无需工作区",
            )
            + '<button class="btn" name="action" value="scan">'
            "连接研究工具：扫描已有环境</button>"
            "<p>只在所选工作区内查找现有环境，找到后校验并预览。</p></section>"
            '<section class="panel"><h2>2.研究工具</h2>'
            "<p>只填写此次使用的应用。各应用保留自己的依赖，服务不会安装或升级环境。</p>"
            f'<div class="fields">{python_fields}</div></section>'
            '<details class="panel"><summary>3.默认数据与研究配置（可选）</summary>'
            "<p>选择此次使用的已有输入；之后在模板中执行完整原生预检。</p>"
            f'<div class="fields">{data_fields}</div></details>'
            '<details class="panel"><summary>4.已有模拟账户（可选）</summary>'
            + _field(
                "accounts",
                "已有账户来源配置文件",
                values.get("QUANT_STUDIO_ACCOUNTS", ""),
                "quant-studio.accounts/v1格式的已有JSON；账户详情使用quant-pipeline环境只读核验",
            )
            + '</details><div class="actions"><button class="btn primary" '
            'name="action" value="review">校验并预览配置</button>'
            '<a class="chip" href="/templates/synthetic-demo">先体验合成样例</a>'
            "</div></form>"
        )
    )
