# quant-studio

## A 股选股研究页

启动前可设置环境变量 `QUANT_STUDIO_SELECTION` 指向本机生成的 `selection-1` 格式 JSON。
在有研究地图的实例中从首页的「A 股选股研究」进入，也可直接访问 `/selection`。
页面展示组合回放、信号检验、分市场状态对照、股票池覆盖、逐期目标和独立模拟回执。
使用内置模板渲染，沿用实例访问控制，不启动任务。快照文件只应放在获准展示该研究的实例上。
不设置该变量时不显示入口。可用 `python -m pytest -q tests/test_selection.py tests/test_research_map.py` 检查页面数据与研究地图。

## A 股多因子模拟交易

### 研究风险处置与多账户预算

在模板指定的 A 股环境运行 `python scripts/layered_demo.py paired-cache --simulate-etf`。进入「A 股四类因子研究」，选择「风控研究 · 配对回放」及 paired-cache，先预检再执行。这个预设会多次撮合相同信号，耗时高于单次回放。留出期默认为最后约 30% 的交易日，之前的持仓和费用连续保留。

在结果页查看两个模拟账户的资金比例、损失预算、边际风险贡献、退出时间、减仓与恢复记录，以及样本末尾仍在等待成交的委托。ETF 有独立的预设交易日程，A 股目标会根据其可见持仓调整，ETF 不接受 A 股侧的反向调仓。合成数据中的基金代码只用于匹配交易规则。

打开「风控研究」比较基准与四种单项限制、三种预算算法和两档敏感性。表格展示 A 股策略收益和费用，图中 A 股压力损失与其预算均按合并权益折算，逐日明细同时给出合并账户权益和损失。相同配置在研究文件中引用同一次回放。回放结果只说明给定数据和设置下的差异。

### 单次回放

在工作区的 `a-share-multifactor` 仓库中，使用模板锁定版本的环境执行 `python scripts/layered_demo.py demo-cache`。示例生成合成行情和一份可按日读取的 ETF 组合。无需联网下载行情。

1. 在 `/strategy` 打开「A 股四类因子研究」，选择刚生成的 `demo-cache`，应用「周频 · ETF 联合风控」预设。单策略模式可使用普通 A 股缓存。
2. 先预检，再执行。结果页的「四层风控」展示调仓拦截、委托与成交、收盘超限、穿透持仓及动态压力预算。A 股权益来自 QExec 模拟账本，ETF 组合只参与风险计算。
3. 保持其他参数不变，将账户穿透后单股上限改为 `0.10`，复现调仓前拦截。恢复账户上限 `0.60`，再将策略单股上限改为 `0.50`，复现成交后持仓漂移触发暂停。每次运行使用独立的输出目录。

联合模式需要缓存根目录的 `layered_risk.json`。运行记录中的 `strategy-output/latest/layered-risk.json` 保存复核摘要。Studio 核对运行模式、复核天数、截止日和期末净值，记录缺失或与账本不符时不显示成功。示例参数和结果仅供软件验证。

## 从一次本地运行开始

用 Python ≥3.12 完成[安装](#安装)，再按[合成运行](#合成运行)生成一份示例报告。启动[本机页面](#本机页面)后，在 `/experiments` 查刚才的记录。命令行和网页需使用同一研究记录目录。合成运行只验证软件流程。

| 想做什么 | 入口 | 还需要什么 |
|---|---|---|
| 创建项目、导入数据 | `/onboarding`、`/projects` | 首次配置工作区和数据工具，见[研究操作流程](docs/RESEARCH_OPERATIONS.md) |
| 预览和执行策略 | `/strategy` | 模板对应的解释器及所需数据。先预检，再看运行记录中的报告或失败原因 |
| 复盘与检索 | [研究项目](RESEARCH_WORKSPACE.md) | 项目证据和 `quant-agent` 解释器，先离线核对引用 |
| 后台因子研究 | `/durable-research` | [独立 Worker、任务库及共享快照](DURABLE_RESEARCH.md) |
| 查看 ETF 模拟跟踪 | `/today` | [运维配置与独立环境](docs/etf-operations.md)，核对账户日期与行情日期 |

如果启动时配置了 `QUANT_STUDIO_MAP`，研究首页会显示本地快照。用 `/?workbench=1` 返回原工作台；快照内的历史报告可以独立于当前项目库存在。确认端口、`--runs-root` 和设置文件后再判断是否缺少实验记录。

后台 Notebook 现可选择真实 Linux Docker 隔离后端，见
[Notebook 隔离执行](docs/notebook-isolation.md)。Windows 明确拒绝隔离模式；
现有独立 Python/Jupyter 环境属于可信本地执行。

量化研究工作台：选择数据、编辑并保存研究方案、调用独立环境里的原生模块、查看结果和实验笔记。
日常操作见 [DAILY_WORKFLOW.md](DAILY_WORKFLOW.md)，部署与备份见 [DEPLOYMENT.md](DEPLOYMENT.md)。
期权与海外期货的配置、独立环境和真实数据要求见 [衍生品研究指南](DERIVATIVES.md)。
外汇、国债利率、公司债与债券 ETF 的五个专项入口见 [宏观资产研究指南](MACRO_RESEARCH.md)。
工作台只用于研究；工程流程通过不等于策略盈利、数据完整历史认证或真实交易验收。

新增“数据目录”和“研究项目”：按问题组织数据、固定方案、JupyterLab草稿、后台Notebook实验与证据建议。
可选环境、实际能力和验证步骤见[研究工作区指南](RESEARCH_WORKSPACE.md)。

“导入与质量”支持原件留存、显式映射、完整质量报告、按用途准入和固定版本读取；
“批量实验”支持参数网格、逐项预检、失败重试与资源软限额。
研究项目可从三个问题导向Notebook模板开始，实验比较支持全部曲线、区间选择和CSV导出。
使用顺序见[研究操作流程](docs/RESEARCH_OPERATIONS.md)，批次边界见[批量与资源说明](BATCH_RESOURCES.md)。

Notebook可保存为个人研究模板，再选择数据、填写参数并创建新研究；
支持2至4个Notebook实验的条件与指标并排比较、口径差异提示及CSV下载。
使用方法与模板作者约定见[可复用模板与指标比较](docs/PERSONAL_NOTEBOOK_TEMPLATES.md)。

同项目调参与后台批次、数据更新与质量中心、统一`research`接口、跨项目历史检索、
Notebook修改建议以及Workspace环境交付入口见[研究工作台五项推进指南](docs/NEXT_RESEARCH_WORKFLOW.md)。

基金与模拟盘的新运行在命令结束后调用原生只读账本核验。通过时结果页显示
“账本重放校验通过”与原始明细；核验失败时保留产物和错误，显示诊断页，不展示成功净值。
旧运行没有新核验记录时保持原有证据，不追认为本次核验通过。

新成功运行在收集结束时保存配置、来源说明与结果文件的 SHA-256 清单。
页面、实验比较、文件下载和研究助手使用同一检查；文件被改动或原生核验记录不匹配时，
保留诊断但不展示收益结论。历史运行缺少清单时仍可查阅记录，需要按原参数新建运行，
不会在读取历史文件时补签。损坏的实验备注会标注错误并保留实验，不能直接覆盖原备注。
普通实验的助手证据包含核验后的收益、回撤、观测区间、单位和配置；未提供的费用、
换手、毛收益与基准指标明确为不可用。

成功报告提供“独立打开完整报告”入口，直接读取同一份原生产物并保留相对链接。
嵌入报告的宿主兼容问题仍需调用栈和独立浏览器证据；入口可用不代表该问题已修复。

新运行在执行前原子写入未完成状态，结果JSON通过同目录临时文件、刷盘和原子替换更新。
执行/预检中断，以及旧结果缺失、JSON损坏时，记录仍能在列表与诊断页查看。
未完成状态也可能表示进程仍在运行；确认原进程结束后，可按保存参数创建新记录重新预检。
这不会续写旧记录或重置旧账本；账户恢复使用模拟盘原生`verify/status/backup/restore`命令。


quant-studio 默认在本机回环地址运行，也支持在指定私网地址上通过 HTTPS 和登录认证访问。用户可以编辑完整研究配置，保存不可变方案版本，先预检再运行上游工具。因子、撮合和账本由原生研究模块实现。工作台不自动安装外部研究仓库。

外部模板只会在设置 `QUANT_WORKSPACE_ROOT` 且对应上游仓库目录存在时执行。合成样例使用仓库内固定收益率，仅用于验证操作流程；合成样例不是市场收益。所有内容均为研究用途，不构成投资建议。

## 未来 UI 候选方案

[四版工作台候选模板库](docs/design-proposals/2026-10-ui-workbench/README.md)保留 Impeccable、UI UX Pro Max、Taste minimalist-ui 和 Anthropic frontend-design 的独立 HTML、对比页、提示词与采用说明。四版均为未来可选参考，尚未选定正式实现；演示使用合成数据，现有工作台行为不受影响。

## 安装

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --no-deps -r requirements.lock
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e .
.venv\Scripts\python -m pip check
```

## 预览

```powershell
.venv\Scripts\python -m quant_studio preview a-share-four-factor --set rebalance_freq=weekly --set symbols_limit=30
```

`run` 默认也只预览。只有显式添加 `--execute` 才执行：

```powershell
.venv\Scripts\python -m quant_studio run paper-sim --set initial_capital=200000 --execute
```

## 合成运行

合成模板不依赖外部仓库，会在 `runs/<id>/` 生成 `nav.csv` 和 `report.html`：

```powershell
.venv\Scripts\python -m quant_studio run synthetic-demo --set initial_capital=10000 --execute
```

## 本机页面

新增的“数据集”页可登记已有输入、检查文件身份，并明确选择新浪或东方财富接口采集港股日线；刷新创建新快照，不覆盖旧数据。“研究方案”页提供中文参数、股票名单编辑和高级原生配置入口。“实验笔记”页搜索全部历史记录、保存笔记并比较 2–4 次实验；“服务状态”页显示监护、证书和自动备份状态。具体支持范围与限制见日常指南。

```powershell
.venv\Scripts\python -m quant_studio serve --host 127.0.0.1 --port 8770
```

首页汇总环境、数据、最近研究、前向账户和结果入口，并列出环境阻断原因与首次使用步骤。侧栏可直接进入环境、数据、策略、任务、回测、结果、基金对账和账户。数据页从已保存的原生预检证据显示输入来源；只有模板明确声明了字段映射时，才显示数据观测截止和`available_at`。未声明显示`unknown`，不会把文件修改时间当作行情截止，也不会猜测发布时间或自动下载状态。策略页可修改允许的参数，A股可以勾选已实现因子。代码区展示配置与参数列表，不执行手写代码。回测页保留最近40条预览、预检、运行和失败记录；结果页展示其中带净值或报告的记录，包括存放在本次输出子目录内的报告。结果优先显示曲线、回撤、持仓成交和报告；原始配置与命令可展开查看。

网页中的数据预检和显式执行进入单一FIFO任务队列；普通预览仍同步生成运行记录，不启动上游命令。每个`runs_root`同时只允许一个任务服务持有操作系统锁，端口绑定或锁获取失败不会审计现有任务。任务中心显示排队、准备、原生执行、核验、收集和终态日志。排队任务可以直接取消；运行任务只终止当前服务实例持有的子进程句柄及其进程组。服务停止时未启动的排队任务标记为中断且不再执行，当前持有的进程先按本次进程范围终止，worker退出后才释放锁。服务重启后，旧的排队、运行或取消中任务标记为中断，不自动重放。取消请求若未能确认原进程终止，记录为“取消未成功”，不会伪装成取消成功。命令行`preview/check/run`继续保持同步行为和已有超时；网页任务超时会终止本次进程树并有界收集日志。

A股、港股和模拟盘模板均提供独立“数据预检”，分别调用所选环境的`a_share_multifactor.preflight`、`quant-hk preflight`和`quant-paper preflight`，校验同一配置及已有输入，不执行策略。预检记录保存配置、命令、原始输出与上游证据；通过后可“使用相同参数运行”，保留参数、因子和快照选择。实际运行仍重新校验输入，预检不是数据锁定或投资适用性认证。

结果表格使用中文列名、数值右对齐和交替底色。金额与数量显示千位分隔并省略小数尾零，保留所有非零小数；权重长小数以`…`缩写，极小非零权重仍保留首个有效数字。悬停可查看原值，完整CSV下载保持原始字节和精度。证券代码、订单ID、日期及事件时间不按数值格式化。每张表说明展示行数，更多记录通过完整CSV查看。

总览、回测及结果列表的“文件更新”是运行结果文件的修改时间，包含服务所在机器本地时区的UTC偏移，不代表行情截止、成交或账户观察时刻。排序保留文件时间的小数秒，避免同一秒内较新的记录被排到旧记录后面；事件时间及账本计算继续由上游契约决定。

A股只读加载缓存、检查历史时点、因子可计算性及全收益基准，不下载缺失数据或创建快照。模拟盘检查信号、证券身份、费用及保存状态前置条件，不回放成交或改写账户；Studio仍为每次运行使用独立状态。所选上游环境需要支持对应预检命令，旧版本不支持时保留失败日志，不回退到完整回测或可写的status命令。

A股页面和首次配置支持选择已有缓存根目录，也可设置`QUANT_ASHARE_DATA_ROOT`或使用
`--snapshot`。预检与正式回测均将该目录传给原生`--data-dir`，配置中的`data`路径仍相对于
缓存根目录解析。命令行未显式选择时继续使用上游仓库的`data`目录；网页显式保存工作区后
要求选择已有输入。目录存在只代表路径已连接，文件完整性、所选因子和历史PIT仍由原生预检判断。

```powershell
python -m quant_studio check a-share-four-factor --snapshot H:/Quant/ashare-cache
```

```powershell
python -m quant_studio check hk-equity-daily --snapshot H:/Quant/hk-snapshot
```

## 首次使用配置向导

从首页的“首次配置工作区”或侧栏的“首次配置”进入向导。填写已有工作区、此次使用的应用Python、数据或研究配置路径，以及可选的已有账户来源JSON。向导校验路径、环境和模板前置条件，展示此次选择；点击“保存这份配置”后才写入本地文件。无效路径与环境保留填写内容并说明修复方法。未配置的应用可稍后补充，合成样例无需外部配置。

默认配置保存在本次研究记录目录的`studio-settings.json`。也可以在服务启动时选择独立保存位置：

```powershell
python -m quant_studio serve --runs-root H:/Quant/studio-runs --settings H:/Quant/studio-local/settings.json
```

使用相同`--settings`路径或相同研究记录目录重新启动，即可恢复已保存选择。文件采用`quant-studio.settings/v1`，包含明确选择的工作区/输入/账户配置路径和各应用Python映射。未使用向导时继续沿用原环境变量；留空字段也沿用启动配置，非空选择优先。向导连接已有账户来源文件，不创建或修改账户配置、登记或观测。

配置检查不会回测、下载、安装依赖或认证数据质量。保存后进入模板执行原生“数据预检”，通过后再“使用相同参数运行”。合成模板保持原有预览与运行流程，没有业务数据预检。向导显式选择工作区时，未填写数据路径的模板会要求补充输入，不自动选取默认数据目录。

网页只能保存到服务启动时确定的位置，不能提交其他写入目标。保存绑定经过校验的预览与文件版本；文件被外部改动、预览过期或来源失效时拒绝保存，要求重新校验。保存位置不接受符号链接、目录联接、硬链接或非本配置格式的已有文件。新配置不改变正在处理的请求；后续请求使用新快照，进程环境变量和历史运行保持原样。网页要求配置中允许的 Host、同源 Origin 和 CSRF 令牌；非回环访问还需 HTTPS 登录。

配置文件含本机路径，请保存在源码仓库外，不提交到Git。可用模板及预检以当前安装版本的声明为准；完整首次安装与真实业务认证仍按各应用的要求完成。

## 基金与美股模板

基金/FOF与美股/ETF模板均调用上游原生只读预检，保持各自的数据与账户规则。
在工作台的「环境」页（`/environment`）查看各模板的运行状态和执行环境。需要预检时，从模板库（`/strategy`）选择模板，设置参数后点击「数据预检」。

择时模板`timing-research`读取已有YAML配置（页面路径或`QUANT_TIMING_CONFIG`），可修改原成本系数，
默认1保持原费率和冲击系数。原生预检不计算信号或回测；通过后可使用相同参数运行。
结果由所选上游Python核验标准产物，分别显示仓位发布状态、滚动测试折与描述性全样本曲线。
`hold_previous`明确显示未发布新系数，预热或其他发布阻断不生成成功曲线。滚动表可完整下载，
平均折超额不替代复合收益。打开页面会检查原生证据和展示文件，损坏时拒绝显示旧结果。

新版择时产物增加可核验的收益贡献：资产、现金、保证金、期货盈亏、模型基础成本及冲击成本分别显示，
合计等于描述性全区间或单个测试折的净收益。策略和匹配敞口对照按原生路径比较，贡献单位为百分点；
各折独立归因但不重新建仓、不拼接重叠日期。计算口径可展开，逐日CSV可完整下载。
页面和文件下载均复核已绑定的原生与展示文件；发布阻断不展示成功归因，旧运行缺少归因时明确提示。
模型成本不是真实成交滑点，账本贡献差不单独证明因果效应。

`timing-counterfactual`使用同一已有YAML配置，原生只读预检后执行固定候选族。
它不提供参数搜索或成本覆盖：保留原成本、预热和后续约束，比较原策略、仓位干预，
并在配置有风格模块时增加风格与联合干预。研究完成与仓位发布分别处理，所有候选禁止发布仓位。
结果页展示候选状态、描述性全区间及各测试折效应、联合交互和分量差；必需候选失败时
保留失败原因和原生报告，不生成家族效应。完整CSV、冻结协议和原生报告可直接打开。
所选上游Python从原生候选重算核验；页面和下载再次核对完整原生文件集合，新增仓位发布文件、
来源变化、文件缺失或篡改均被拒绝。各折不重新建仓、不拼接重叠日期，不增加独立前向证据。

|模板|已有输入|可修改参数|净值口径|
|---|---|---|---|
|`fund-fof`|基金数据集；网页路径或`QUANT_FUND_DATASET`|配置方法、起止日期、人民币资金、权重上限和现金缓冲|期初为1的单位净值|
|`us-equity-research`|美股bundle；网页路径或`QUANT_US_BUNDLE`|模型、股票池口径、基准ID、美元资金、训练/测试和调仓日数|以初始美元资金为基准的账户金额|

```powershell
python -m quant_studio check fund-fof --snapshot H:/Quant/fund-dataset
python -m quant_studio check us-equity-research --snapshot H:/Quant/us-bundle --set benchmark=US:YAHOO:SPY
```

基金需要`dataset.json`、`funds.json`、`nav.csv`、`calendar.csv`与`distributions.csv`；
非合成业务还需要原生应用要求的分用途日历。美股需要带文件哈希的`manifest.json`及其声明文件，
历史股票池、生命周期和质量模型分别需要对应证据。页面先检查必需文件存在，
完整数据结构、参数和业务前置条件由各自预检负责；不会自动下载、猜路径或借用港股输入。

基金预检不分配权重、不回放申赎，也不保证各决策日共同历史或优化可行。
美股预检不计算因子、不选择候选或回放账户。预检通过后可保留相同参数显式运行，
正式执行重新读取输入。基准ID必须属于美股bundle；合成`US:DEMO:SPY`需要明确填写。

在`QUANT_STUDIO_RUNTIMES`中分别配置`quant-fund`和`quant-us-equity`的Python，
可保留基金的Python3.12独立依赖。结果页根据原生产物显示合成、回顾性或历史PIT等数据性质；
缺失或未知声明会使收集失败。合成输入只验证软件。日期、币种及期初净值分别处理，保留首日损益。
美股策略与基准的观测日期必须完全一致，两者都以配置初始资金为分母；结果页显示同区间基准指标，完整比较保留在原始报告中。宽持仓和成交表在各自容器内横向滚动。

成功的基金运行可以进入“基金对账”。页面支持`reconcile-batches`和
`reconcile-observations`，先预览运行、CSV绝对路径、严格表头、SHA-256和原生命令，
再由用户显式执行。两份CSV在原生命令前后都重新核对摘要，执行期间变化会使本次对账失败。CSV只能位于`QUANT_FUND_RECONCILE_ROOT`指向的已有本地目录；
未设置时限制在Studio运行根目录。预览后输入或基金运行证据发生改变会拒绝执行。
分批结果显示确认批次、确认净额、实收、未收或超收及差异；单笔结果显示原生差异明细。
退出码2表示原生报告发现差异、待确认或无交易，不伪装成命令故障。
页面只接受`read_only=true`、`real_business_certified=false`且数据性质与原运行一致的报告。
该入口不改写基金运行、持仓或现金，也不认证外部凭证真伪。

## 已有前向账户

将`QUANT_STUDIO_ACCOUNTS`指向本地JSON配置，例如：

```json
{
  "schema_version": "quant-studio.accounts/v1",
  "accounts": [
    {"id": "etf-forward", "label": "ETF前向观察", "path": "H:/Quant/paper/account"}
  ]
}
```

只列出明确配置的账户，打开详情时调用`quant_pipeline.research_paper inspect`。核验环境由下文`QUANT_STUDIO_RUNTIMES`中的`quant-pipeline`项指定；不指定时使用Studio环境。该环境需要支持只读inspect命令，可使用独立维护环境，不更新账户自己的冻结环境。子进程使用隔离模式，不继承PYTHONPATH。

账户页显示登记窗口、已完成观测、失败尝试和保存证据的核验结果。无观测时绩效显示不可用；读取失败时显示原因，不回退到未核验缓存。此入口不登记、追加观测、封存、生成原账户报告或提供任意本地文件下载。

每次执行将配置中的 `outputs_dir`、`state_dir` 定向到本次运行的 `strategy-output` 目录，只从该运行内收集结果。共享工作区里的历史输出不会被导入；多个结果集合或没有产出会标记失败。净值 CSV 保留原始 Decimal 精度，显示时才四舍五入。合成样例不依赖其他仓库。非回环服务要求指定私网地址、HTTPS 和访问认证；报告服务只允许读取单次运行目录内的 HTML、CSV，以及 `strategy-output` 包内的 JSON 证据。外部报告保留原目录，`result.json` 的 `report` 字段指向其真实位置，确保配方、账本等相对链接可用。

A 股模板按上游约定读取本次输出的 `latest` 集合，默认展示 Q5 组合；保存的自定义方案按分组数量展示最高分组；同一次运行的时间戳副本不会被误判为其他运行。港股模板展示留出期的净值、持仓与委托，以及整份研究报告。未声明结果文件映射的外部模板仍会拒绝歧义集合。

港股研究需要已有快照。可在网页中填写路径，或运行：

```powershell
python -m quant_studio run hk-equity-daily --snapshot F:/Quant/quant-hk-equity/data/hk-snapshot --execute
```

也可设置 `QUANT_HK_SNAPSHOT`；未指定时检查上游仓库的 `data/hk-snapshot`。缺少 `manifest.json` 时明确阻止执行；完整性、日期和业务条件仍由上游校验。Studio 不自动下载或改写快照。模拟盘信号与状态配置迁移时，输入路径继续相对于上游仓库解析。

净值按实际日期排序，拒绝重复日期、无效数值和非正初始净值。多策略 CSV 必须显式选择策略，多组合 CSV 必须指定净值列。模拟盘首次步进的一条净值显示为“单次观测”，不会伪造区间收益或回撤。命令行成功/预览返回 0，运行失败返回 1，前置条件阻断返回 2。

港股留出期以冻结配置的 `initial_cash` 为期初本金，首日盈亏和费用均进入收益、最大回撤。导出的 `nav.csv` 用 `initial_nav` 列保存该口径；曲线将本金标为“期初”，不编造交易日期。有明确本金的一次收盘观测可以计算首日收益；只有快照、没有本金时仍不计算区间表现。

港股新运行同时收集原生`benchmark/standard/returns.csv`中的同池等权基准，
用相同日期和期初本金展示策略/基准累计收益双曲线及区间收益差。两条曲线保留各自原生费用；
同池指本次研究观察名单，不是历史全市场指数。缺少原生基准时收集失败；日期或期初本金
不一致时拒绝比较，页面重读时再次检查。收益差不是年化或风险调整后收益。
旧运行没有已收集基准时仍明确提示缺少，不改写历史结果；完整数据性质和限制见原始报告。
旧港股运行的结果页也会从已保存配置读取期初本金，并优先展示仍在原目录中的报告；读取不会改写旧净值或证据文件。

运行前会检查仓库、可执行命令及`python -m`模块。默认使用启动研究台的解释器，CLI优先从该解释器目录查找。不同应用已有独立环境时，将`QUANT_STUDIO_RUNTIMES`设置为本地JSON配置文件的绝对路径：

```json
{
  "schema_version": "quant-studio.runtimes/v1",
  "python_by_repo": {
    "a-share-multifactor": "H:/Quant/research/.venv/Scripts/python.exe",
    "quant-hk-equity": "H:/Quant/hk/.venv/Scripts/python.exe",
    "quant-paper-sim": "H:/Quant/paper/.venv/Scripts/python.exe"
  }
}
```

路径应换成已安装并验证过的环境；配置中不需要的仓库可以省略。环境页展示实际命令路径，预览保存相同命令。已指定环境的CLI只能从该Python目录取得，缺失时明确阻止运行，不借用PATH上的其他版本。模块预检也在所选Python中执行。配置不可读、格式错误、路径非绝对或指定Python缺失时均明确提示；Studio不会自动安装依赖或更新冻结环境。

启动失败或超时会保留`result.json`和日志；“可运行”仅表示执行环境就绪，数据和业务前置条件仍由上游验证。模拟盘模板每次使用独立状态，不会续接共享账户。

合成样例会在运行目录写出净值页。外部模板默认只生成配置与命令；执行成功后展示模板声明的净值和报告。上游命令失败或缺少本次结果时，保留日志并显示失败原因。Python 子进程统一使用 UTF-8 日志，避免 Windows 英文区域设置导致中文输出失败。

## 期货与Crypto离线样例

`futures-spread-fixture`和`crypto-basis-fixture`提供两类离线样例。
期货使用上游固定四段开平仓、换月及结算计划；Crypto可选择Binance/OKX离线来源、
maker/taker、随机种子和USDT初始资金。两个模板都支持最多8位小数的本金，
仅消费随上游交付的合成/脱敏fixture，不接受外部行情目录，也不访问交易所。

```powershell
python -m quant_studio check crypto-basis-fixture --set source=okx --set liquidity=taker --set initial_cash=250000.12345678
python -m quant_studio run futures-spread-fixture --set initial_cash=250000.12345678 --execute
```

在`QUANT_STUDIO_RUNTIMES`中配置两个仓各自的已安装Python。期货需要原生只读预检版本，
Crypto还需要支持`--initial-cash`及`--liquidity`的版本；CI固定的上游提交见
`.github/workflows/upstream-integration.yml`，模板也记录对应提交。不自动升级原生环境。

正式运行成功后，Studio在同一上游Python中调用冻结QLab核验`standard/v2`，
再把原生账户快照、持仓、委托、成交、保证金、费用及现金账本投影为展示CSV。
Studio基础环境仍只依赖PyYAML。展示文件位于本次`strategy-output/studio-view`，
与不可变标准产物分离；源文件内容、时间戳及清单在转换前后核对。

净值直接使用账本的整数及精度，从已核验配置读取实际初始资金和币种，
不累乘语义不同的收益列、不猜本金，也不建立第二套现金或保证金状态。
UTC事件时点和Crypto毫秒精度完整保留，横轴按事件等距展示。
结果页说明样例性质、观测次数和期初资金；表格预览前12行并提供完整CSV。
非零微小收益按需增加显示精度，缺少基准时明确标示。该流程不提供真实市场或策略有效性认证。

跨仓检查覆盖期货及Crypto四组来源/成交组合的实际CLI、相同参数预检与运行、
精确本金和逐值账本投影、来源不变、重复只读投影及篡改拒绝。

## 统计套利研究

`stat-arb-research`选择已有YAML研究配置文件，可在网页填写路径或设置
`QUANT_STAT_ARB_CONFIG`；`--snapshot`在这个模板中表示配置文件，不是数据目录。
其价格、全收益、行业和ADV相对路径始终以原配置所在目录解析。

```powershell
python -m quant_studio check stat-arb-research --snapshot H:/Quant/research/study.yaml
python -m quant_studio run stat-arb-research --snapshot H:/Quant/research/study.yaml --set gross_budget_scale=0.5 --set cost_multiplier=2 --execute
```

在运行环境配置中为`quant-stat-arb`指定已安装原生预检版本的Python。
两个系数默认1，保持原参数；Studio只保存独立覆盖文件，不复制或修改研究配方。
预检共用原生对齐和滚动窗口校验，不选对、不拟合、不模拟、不执行泄漏审计。
通过后按相同参数运行，运行重新读取并校验输入。

结果显示从1开始的单位净值、研究持仓权重、目标变动和收益比例费用。
不把原生权重列当成股数或市值，不把零基准占位列当成市场基准。
来源性质由原配置显式声明；缺省显示未声明，不猜测为真实或合成。
没有选出配对可正常完成研究；原生`blocked`或损坏输入仍显示失败并保留日志。

统计套利为私有上游，其CI检出固定公共Studio提交运行
`integration/test_stat_arb_upstream.py`；公共CI不持有私有仓凭据。

## 开发检查

```powershell
.venv\Scripts\python -m ruff check src tests
.venv\Scripts\python -m ruff format --check src tests
.venv\Scripts\python -m pytest -q
```

`Upstream integration`工作流在Windows/Linux上使用固定提交的上游依赖，执行港股、模拟盘和基金原生CLI，并检验A股输出、预检及账户检查契约。美股应用为私有仓，其自身CI检出固定提交的公共Studio运行同一集成测试，不向公共工作流增加私有仓访问凭据。基金/美股集成检查输入内容及修改时间、相同配置、原生净值口径、报告和损坏输入拒绝；测试行情为合成fixture，不代表市场表现。
# Optimizer v2 and frozen account environments

New research uses `python_by_repo.quant-pipeline`. When upgrading software while
retaining an existing frozen ETF account, set `python_by_repo.quant-pipeline-frozen`
to that account's verified old Python. The ETF daily bridge and read-only account
inspection then use the frozen environment; research continues to use the new one.
The optional key applies to the connected account registry as a whole. Its accounts
must share that frozen runtime. A missing explicitly configured executable fails;
it never falls back to the research environment. Native frozen-code checks remain
mandatory. Keep the one existing scheduler on the same frozen executable. This
does not re-register, migrate or promote an account or strategy.

## Research navigation and report isolation

Navigation is grouped into Data, Research, Runs/Compare, Accounts and System.
Research findings (`/projects/findings`) lists existing human decisions, including
rejected hypotheses and stopped studies, with the original project revision and
integrity-checked experiment references. It does not infer a positive conclusion
from a successful run. Template cards disclose synthetic defaults or state that
the actual input's provenance still needs verification.

Generated HTML reports run in a CSP sandbox with scripts and downloads enabled,
but without same-origin access, forms or base-URL overrides. Self-contained charts
can run; reports that need parent DOM/cookies or same-origin API reads must be
made self-contained or rendered through a separately authenticated interface.

## 组合与预测

在集成工作台打开 `/portfolio`。设置文件中的 `environment.QUANT_WORKSPACE_ROOT` 指向相邻分仓的父目录，
进程环境变量 `QUANT_STUDIO_MAP` 指向研究地图 JSON。组合子进程使用 Studio 的 Python 和同一工作区的
[组合脚本与离线样例](https://github.com/PureSaber/quant-portfolio/blob/main/docs/STUDIO_REPLAY.md)。
需要对应的研究依赖和输入文件，单独安装网页包不会下载行情。

可用 `QUANT_STUDIO_PORTFOLIO_DATA` 指定含 `inputs.csv` 的目录。默认读取地图旁的
`portfolio-study-1216`。组合历史保存在运行目录下的 `.portfolios`。周末可录入当周周五的人民币策略净值，
首次录入独立起算，不续接历史收益。四 ETF 收盘任务与手动周度账本分开。仅用于离线研究与模拟。
