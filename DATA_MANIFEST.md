# 数据资产与范围 v2

- 深度挖掘语料：3个靶点；将CLDN18.2混合来源E3拆为E3/E14，因此证据记录比旧版多1条，事实句未因分拆增加。原包“人工核验”说法不视为本次独立审核结果。
- Open Targets自动画像：140个；疾病关联与流行病学分开标识，取消未经校准的临床需求/差异化星级。原始字段与来源仍保留。
- Open Targets原始记录：143份，旧快照时间取自遗留数据库。旧日期真实性未独立核实；离线重建仅保留时间，不冒充联网更新。
- 新增primary/37068504.json和37524953.json：Europe PMC提供的两篇原始研究摘要，保留来源URL、访问时间、DOI、PMID、原文哈希及勘误信息。回查不是双人独立核验。
- primary/clinical_trials.json：2项研究、4个终点；助手从摘要整理HR/95% CI/P。SPOTLIGHT OS中位数在摘要未报告，保留为空；SPOTLIGHT勘误影响待核查。
- experiments/datasets/regression.json：21条旧开发题和29条本次助手编写挑战题、27条身份边界、33条检索题。明确为开发回归，不是盲测。SHA256存于summary.json。
- external_blind_template.json与expert_annotation_template.csv：未采集的研究模板，不计作已完成验证。
- 基线旧代码和语料仅用于冻结对照，位于experiments/baseline_v1。

Open Targets与UniProt公开数据的署名和CC BY 4.0说明沿用原提交包的来源记录；不可把转述摘编当成原文。摘要和文献内容的权利属于原作者/出版方，来源链接保留用于核验。当前未分发新训练模型，也不把旧LoRA冒烟结果作为本次证据。
