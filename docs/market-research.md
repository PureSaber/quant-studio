# 六市场研究中心

将 QUANT_STUDIO_MAP 指向本地研究地图 JSON 后，从数据页进入 /research-map#markets。旧地图缺少 markets 时仍可使用其它视图。该页读取已有研究快照，不执行交易或启动下载。原始行情、账户台账和本机配置由快照生成方保管。

## 快照字段

在已有地图根对象增加 markets，其中 revision 为发布版本，accounts 和 sources 为数组，paper 为独立模拟观察摘要。

- accounts 每项提供 key、label、currency、initial、gross、base、double、chart、contributors。base 包含 start、end、sessions、total_return、max_drawdown、fees、fills 和可选 pending。double 与可选 equal 提供 total_return。可选 description 说明假设。run、stress 指向原生运行编号，离线时隐藏。
- chart 按日期排序，至少一个点。每个点依次为日期、单位净值、回撤。收益和回撤使用小数，统计量由完整回放计算。contributors 的每项为标的和本币贡献金额。
- sources 按 key 关联账户。a-exercise 与 a 共享输入，us-sectors 与 us 共享输入。每项包含 label、kind、start、end、count、version、scope、issue，分别展示市场、来源、覆盖范围、交易日数、版本、范围和限制。
- paper 提供 date、count、nav、positions、fills。只展示独立研究观察，原账户状态以 /today 为准。

图表和金额按账户分别展示。比较前请核对币种、交易日、费用和数据覆盖。研究报告由地图中的 phase4 项目提供。
