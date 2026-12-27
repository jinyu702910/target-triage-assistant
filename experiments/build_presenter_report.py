"""Presenter-facing global report using the supplied reference's visual style."""
from pathlib import Path
import json,html,re,ast
from bs4 import BeautifulSoup
from latex2mathml.converter import convert

ROOT=Path(__file__).resolve().parents[1]
APP_VERSION=(ROOT/'VERSION').read_text(encoding='utf-8').strip()
layout=json.loads((ROOT/'report/reference_layout.json').read_text(encoding='utf-8'))
current=BeautifulSoup((ROOT/'report/靶点梳理助手_全局实验报告_v3.2.html').read_text(encoding='utf-8'),'html.parser')
checks=json.loads((ROOT/'experiments/results_v2/release_checks.json').read_text(encoding='utf-8'))
def p(t):return '<p>'+t+'</p>'
def table(headers,rows):return '<div class="table-scroll"><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def eq(tex,note):return '<div class="equation">'+convert(tex,display='block')+'</div>'+p(note)
parts=[]
def module(title,purpose,theory,flow,result,talk):
 n=len(parts)
 parts.append(f'<section><h2>模块 {n} {title}</h2><h3>{n}.1 目的：为什么需要这一步</h3>'+p(purpose)+f'<h3>{n}.2 原理：它为什么能起作用</h3>'+theory+f'<h3>{n}.3 实际流程：系统如何完成</h3>'+flow+f'<h3>{n}.4 结果与解读：可以说明什么</h3>'+result+'<blockquote class="talk"><strong>汇报时可以这样说</strong>'+p(talk)+'</blockquote></section>')

market=json.loads((ROOT/'report/定位研究章节_v3.4.json').read_text(encoding='utf-8'))
module('药企为什么选择本产品','明确药企实际购买的价值。',market['position']+p('更准确的优势不是“发明了新的大模型算法”，而是把成熟检索、证据分级、条件约束和可追溯审核组合成药企新人能使用的工作流：先把文献和数据库资料拆成可定位的事实单元，再围绕靶点、药物、试验、人群、线次和终点回答。BM25、RAG和模型调用本身都是常见技术；真正可能逐步沉淀为壁垒的是结构化证据库、适用范围规则、专家修订记录、失败案例与企业真实任务验证集。'),p('围绕肿瘤靶点学习、临床证据核对和研发简报建设可复用任务包。'),p('当前是可运行原型；减少返工与迁移成本的效果尚待独立用户研究。'),'我们提供药企任务的方法、字段和审核流程，能否比已有工具更有用，要用真实任务证明。')
module('竞品与专业平台比较','避免只比较几个聊天工具或把通用能力当成独有优势。',market['competition'],p('先核实公开来源，再按研究任务设计产品对照。'),p('12个对象中8个有支持其定位的公开正文，4个待进一步核实；没有开展性能排名。'),'Codex也能扩展专业技能。我们比较的是实际交付的质量和成本，而不是有没有Agent功能。')
module('生物医药专业板块设计','为乙方明确先建设哪些场景。',market['modules'],p('先共享靶点身份、临床字段与原文证据结构，再增加场景说明和审核项。'),p('近期三个板块已有基础；标志物、转化、PK/PD、安全性与CMC专门能力仍需开发与专业验证。'),'先让新人读懂靶点、读对临床数据、完成汇报，再扩展到相邻专业任务。')
module('效率与准确性如何形成可验证优势','把价值主张变成可以复核的实验问题。',market['cost']+market['accuracy'],market['evaluation'],p('现有工程与开发题成绩不构成真实用户收益或竞品优势证明。'),'要同时看总成本、返工和专业质量。少调用一次模型不是最终目标，按要求完成任务才是。')

module('研究问题与总体设计',
 '本项目回应的任务是：药企研发新人如何借助AI，快速读懂一个肿瘤靶点。新人需要建立概念、理解证据并完成汇报，而不是只得到一段看似专业的文字。',
 p('“读懂”包含四件事：知道靶点是什么，解释为什么可能成药，理解已有临床结果，以及识别尚不清楚的地方。系统同时组织知识、证据和学习过程；是否值得立项仍需更全面的专业评估。'),
 '<div class="process">明确靶点与目标 → 修改学习计划 → 收集并检索证据 → 解释与追问 → 审核 → 汇报材料</div>'+p('已有的靶点卡片提供学习起点；新上传资料、公开检索和模型回答则支持补充调研。每一部分都应保留其来源和适用范围。'),
 p('目前已经形成可运行的研究辅助原型。工程功能的可用性已有测试；新人是否学得更快、更准确，需要另外开展用户研究。'),
 '我们希望帮助新人从“知道一些名词”走到“能够解释一个靶点，并回答关键结论的依据是什么”。')

module('两条工作路径与AI的作用',
 '把已有证据整理与大模型生成区分开，才能说明哪些结果来自固定规则，哪些环节真正使用了AI。',
 table(['路径','通俗理解','适合任务','主要限制'],[['固定靶点规则','按已整理资料和明确条件组织答案','稳定展示、条件核对、离线学习','无法回答语料没有覆盖的问题'],['资料与Agent','先找资料，再让配置的模型组织并执行任务','处理上传资料、追问、生成与预审','依赖模型能力，也可能错误理解证据']]),
 p('例如，同样问“样本量是多少”，规则路径在既有靶点资料里查找；文档路径在当前项目的文件里检索，再由模型组织回答。模型不会因为语句流畅而自动获得正确性。'),
 p('报告中39/50与49/50的比较属于固定靶点规则路径。新的Agent和多模型分工已有接口测试，但没有独立的模型准确率结果。两个分母不能混在一起。'),
 '我们保留可以独立复核的规则路径，也提供AI辅助的扩展路径，并分别评价它们。')

module('核心算法与证据分级',
 '说明系统到底靠什么把问题对应到证据，同时避免把常见搜索算法包装成“突破性算法”。',
 p('本产品的检索底座主要是BM25。BM25是信息检索领域非常经典的排序函数：它按词项匹配、词项区分度和文档长度归一化来给候选文本打分，适合做关键词相关性排序，但并不自动理解医学因果、人群线次或证据质量。因此，本项目不把BM25本身作为壁垒，而是把它放在一套药企证据工作流中使用。')+
 table(['层次','系统做什么','当前状态','不能夸大的地方'],[['证据结构化','把文献/数据库条目整理为靶点、证据编号、标题来源、level、kind、sections、claims、引用地址和核验状态','已实现；claim 是检索和回答的最小单元','不是完整知识图谱，也不是自动完成医学审核'],['来源分级','沿用 L1-L6：L1 同行评议文献，L2 临床试验登记/会议或论文数据，L3 监管公告或数据库，L5 企业公告/行业媒体，L6 专利/年报','字段已进入语料和排序，BM25结果叠加少量等级权重','不是传统系统综述的纳入排除标准'],['范围约束','回答前检查靶点、药物、试验、癌种、治疗线次和指标是否匹配','固定靶点问答已实现基础规则','不能保证覆盖所有别名、适应症和复杂临床语境'],['可追溯回答','返回原始 claim 和证据编号，资料问答要求引文逐字存在，数字不能凭空出现','工程测试覆盖伪造引用和数字阻断','“引文存在”不等于“引文一定支持结论”'],['更新流程','Europe PMC 增量发现候选，候选隔离，AI相关性初筛和条目起草，结构与数字规则检查后转正','v3.6 已完成全库首跑','AI审核医学准确率、召回率和专家一致性待验证']]),
 '<div class="process">证据条目 → claim 事实单元 → BM25/可选向量检索 → 证据等级微调 → 同来源去重 → 条件检查 → 原文 claim/引文返回</div>'+p('固定靶点问答默认不调用外部大模型，向量后端不可用时明确退回纯BM25。中文切分采用单字和双字组合，英文及数字按词处理；每条索引不仅包含当前 claim，还拼入证据标题和同一证据的其他 claims，减少“单条事实句没有直接出现靶点名”导致的漏检。排序时以相关性为主，证据等级只做轻量加权，并限制同一来源重复占据结果。'),
 p('旧版报告强调SHP2语料的来源分布：L1同行评议文献12条、L2临床试验3条、L5行业媒体/企业公告5条、L6专利/年报1条。这种分布说明系统能保存不同来源层级，但它仍是“证据分级”，不是PRISMA式系统综述。v3.6当前文献更新实现的是“广泛发现候选文献—相关性初筛—结构化整理—规则检查—待人工核验”的流程，可以降低浏览和整理成本，但尚未替代药企专家对纳入、偏倚风险、终点质量和结论准入的判断。'),
 '核心算法板块可以这样讲：BM25是成熟检索底座，不是我们的独家发明；我们的产品价值在于把证据拆成有来源、有等级、有适用范围的事实单元，再用规则和审核流程控制回答边界。')

module('资料从哪里来以及可信程度如何理解',
 '建立能持续积累的靶点资料库，并让读者分清覆盖数量、资料来源和人工核验程度。',
 p('资料来源可靠，不代表每条转录和解释都正确；整理得深入，也不等于已经经过独立专家审核。因此需要同时标明资料出处、内容类型、版本或日期，以及仍缺什么。')+table(['资料组成','数量或范围','正确理解'],[['早期精调提示词靶点','3个','开发早期用更完整的提示词生成，整理较深入；与其余语料同为AI流程生成，未经人工核验'],['Open Targets自动画像','141个（含用户申请新增）','数据库信息自动组织，不等于完整临床证据'],['当前靶点覆盖','144个','表示收录范围，不是144次医学正确性验证'],['来源等级字段','L1/L2/L3/L5/L6','用于保存证据来源层级并辅助排序；不是双人筛选、偏倚评价或系统综述纳排流程'],['新靶点申请入口','本地预检→候选确认→联网增量入库','生成物一律为“数据库自动画像（未经人工核验）”；新靶点不进入已冻结评测题集'],['文献证据增量更新','首跑2870条候选、290条转正','AI审核加规则硬门槛转正，标签“AI流程生成（未经人工核验）”；医学判断准确率待验证'],['临床摘要示例','SPOTLIGHT、GLOW两项研究','用于数值和来源展示，尚不足以构成抽取金标准']]),
 p('既有资料先保留原有出处，再形成可检索的证据摘编。用户文件另存入所属项目；检索摘要明确标记为摘要，不冒充网页全文或论文全文。v3.5新增“申请新靶点”：输入库外名称时先本地预检，再联网检索Open Targets候选由用户确认，确认后增量生成画像并写入语料变更记录；离线模式下该入口自动禁用。v3.6新增“更新中心”：数据库画像一键刷新与文献证据增量更新，详见下一模块。'),
 p('当前144张卡片通过内部引用检查。这个结果说明卡片与系统记录之间的引用关系可以检查，并不能证明每项医学事实都正确。'),
 '144是覆盖量，其中1个来自用户申请入口。我们同时告诉使用者：资料来自哪里、整理到什么程度、哪些内容还需要进一步核验。')

module('在库靶点证据如何持续更新',
 '靶点画像和文献证据都在随时间变化：数据库按版本发版，新文献不断发表。一次性建立的靶点库如果不更新，证据会逐渐过时；更新如果没有隔离和门槛，又会把未核验内容直接混进语料。',
 p('更新分两级。Level A“数据库画像刷新”：重新抓取Open Targets并与当前画像做差异对比，用户在确认卡上看到“有变化/无变化/失败”三栏后才落库，旧数据自动归档，可回溯。Open Targets按季度发版，因此合理频率是每季度一次，频繁刷新没有意义——2026年9月13日全库144个靶点重抓对比，实际变化为零，印证了这一节奏。Level B“文献证据增量更新”：以每个靶点自己的更新日期（cutoff）为基准，只检索该日期之后Europe PMC新收录的文献，与既有语料按DOI/PMID/标题去重后先进入候选隔离区，不直接进正式语料、不进问答引用池。'),
 '<div class="process">cutoff基准检索 → 候选隔离区 → AI审核（相关性初筛与条目起草） → 规则硬门槛（结构校验、数字必须在摘要原句逐字找到） → 高置信自动转正 / 低置信留待续审</div>'+p('候选转正的硬门槛是阻断性的：起草条目中的每个数字都必须能在摘要原句中逐字找到，否则不予转正。转正条目追加新证据编号、摘要原文存档并记录校验值，标签统一为“AI流程生成（未经人工核验）”，全部决策写入语料变更记录。前端“更新中心”提供两个页签，可对全部在库靶点或仅当前靶点执行检查与审核。'),
 p('2026年9月13日全库首跑（deepseek-flash）：Level A共144/144靶点重抓对比，零变化、零失败；Level B共检出2870条新文献候选并全部隔离入库，全库cutoff滚动至当日。AI审核策略为KRAS G12C全审（20条中转正17条）加其余143个靶点各审最相关3条，全库合计转正290条，130/144个靶点获得新证据，其余2580条留存在候选区可继续审核。对全部候选做深度审核估计需要600万到1000万token，列为获得算力资源后的下一步。'),
 '更新不是重新抓取全部文献，而是以每个靶点上次的更新日期为基准只做增量；新证据先隔离、经AI审核和数字回查硬门槛后再转正，并如实标注未经人工核验。')


module('先认清靶点再寻找证据',
 '避免名称相近就被当成同一个对象，尤其要区分基因、蛋白亚型和突变位点。',
 p('临床证据通常对应具体对象。KRAS与KRAS G12C的范围不同，CLDN18与CLDN18.2也不能自动互换。名称标准化负责识别同义名称；边界规则负责防止把不同对象合并。'),
 p('系统先识别用户输入，再核对明确别名。遇到多个候选、错误变体或不明确输入时，应提示澄清。确认对象之后，才进入证据检索与问答。'),
 p('在27条开发身份边界题中，原版通过13条，修订版通过27条。这说明已测试的命名边界有所改善，尚不能外推为任意新名称都能正确识别。'),
 '找资料前先确认研究对象，防止把另一种突变或亚型的数据用来回答当前问题。')

module('检索如何把问题对应到证据',
 '从许多资料中先找出相关片段，使后续回答有明确依据，也减少把无关内容发送给模型。',
 p('可以把检索理解为“先找到值得翻看的几页”。目前主要使用BM25，一种根据关键词匹配程度排序的方法：罕见且与问题有关的词更有区分力，较长文章不会仅因字多就一直排在前面。它是成熟、常见的搜索排序方法，擅长关键词匹配，但不等于已经理解全部医学含义。')+p('固定靶点问答的最小检索单位不是整篇论文，而是一条 claim。系统先识别靶点，再检查药物、试验、癌种、治疗线次和 ORR/PFS/OS/DCR/样本量等指标；能命中已整理问答时直接返回，未命中时从 claim 级证据中检索，并返回原始 claim 与证据编号。检索增强生成（RAG）就是先找证据，再让模型回答。它能缩小回答依据的范围，但如果相关原文没被找出，后面的模型也可能遗漏重要内容。'),
 p('文件先转为可读取文字，再分成部分重叠的片段，保留页码或文字位置。当前按1200字符分块、步长1000字符，检索最多返回6个正匹配片段。重叠的作用是减少句子恰好被切断带来的信息丢失。'),
 p('系统已经验证上传、分块、项目隔离和检索的工程流程。扫描版PDF没有可读取文字时需要先做文字识别，目前没有内置OCR；也未验证表格与图片中的完整信息提取。'),
 '模型收到的是与问题有关的证据片段。能查到原文，比一次把所有资料塞进去更便于核对。')

module('回答、引用和拒答怎样配合',
 '使回答不仅有来源编号，还能指出支持这条结论的具体文字；缺少依据时保留缺失。',
 p('“有引用”与“引用支持结论”是两回事。文献中确实出现了一个数字，并不代表它属于当前癌种、人群或治疗线次。系统要先检查引用存在，再检查引句和数字是否一致，最后仍由人复核语义与研究条件。'),
 table(['检查步骤','系统做什么','仍可能遗漏什么'],[['来源定位','核对片段编号和对应资料','来源本身的错误或过时'],['引句检查','检查摘录是否出现在资料里','引句虽存在，但被误解'],['数字检查','阻断回答中缺乏引句支持的数字','单位解释、否定、跨研究比较'],['范围不足','部分回答或说明证据不足','可能因资料缺失而不必要拒答']]),
 p('已有测试覆盖伪造引用和篡改数字的阻断。正确说法是“可以识别并阻断部分错误”，不能据此声称“零幻觉”。对部分可回答的问题，应该保留已知部分并列出缺失。'),
 '我们让依据、结论和缺失分别可见，并用检查减少错误；专业判断仍然需要核验。')

module('临床量化信息怎样呈现',
 '把“提到了某项疗效”变成能理解、能核对、能判断适用条件的数据。',
 table(['指标','汇报时怎么解释','常见误读'],[['PFS 无进展生存期','从规定起点到进展或死亡的时间终点','把它当成总体生存期'],['OS 总体生存期','从规定起点到死亡的时间终点','忽略随访与成熟度'],['HR 风险比','比较两组在随访过程中的相对事件风险','把它直接解释为寿命增加比例'],['95% CI 置信区间','反映估计的不确定性；解释依赖统计方法','把区间当作个体患者结局范围'],['P值','在特定统计假设下衡量数据的不相容程度','把它当成治疗有效的概率']]),
 p('每条数值一起展示研究名称、人群、比较组、终点、单位、区间和出处。字段没有报告时写“未报告”；跨试验条件不同时不直接排名。中位数相减可以描述组间差值，但不能替代完整效应分析。'),
 p('当前内部整理56条数值记录，并保留两项研究4个摘要终点的HR、区间和P值。这是资料整理与案例展示结果，不是独立提取精确率或召回率。')+''.join(str(x) for x in current.select('#clinical-example table, #clinical-example img')),
 '数字必须和研究条件一起看。我们展示的不只是数值，还有它比较了谁、测量了什么、存在多大不确定性。')

module('实验如何设计才便于评价改进',
 '判断行为改善来自算法变化，还是仅仅因为加入了更多资料。',
 p('主比较让原版和修订版使用同一份冻结旧语料。这样可以尽量避免“新资料更完整”影响算法比较。消融实验则每次拿掉一个功能，看结果怎样改变，相当于检查这个部件是否在当前题目上发挥作用。'),
 table(['实验组','设置','回答的问题'],[['原版','旧逻辑与同一旧语料','原来的行为是什么'],['完整修订','全部修订逻辑与同一旧语料','整体变化有多大'],['去掉条件约束','不使用对应范围控制','人群与研究条件约束是否有帮助'],['去掉同义扩展','不扩充索引中的同义词','同义匹配有无额外贡献'],['去掉等级权重','不使用对应排序加权','来源等级加权有无额外贡献']])+p('问答包含21条旧回归题和29条开发者编写的挑战题，共50条；另有27条身份边界题和33条检索题。题目曾用于修复系统，属于开发评测，不能称为独立盲测。'),
 p('这套实验适合检查修订有没有改善已知行为。要论证对新任务也有效，还需冻结未参与开发的测试集，并由独立人员标注。'),
 '我们先在同一资料上比较版本，再逐项去掉功能观察变化，同时承认这批题目属于开发阶段。')

module('定量结果与失败分析',
 '既展示提高了多少，也保留退步和无法支持的结论。',
 table(['结果','原版','完整修订'],[['50条开发问答通过数','39/50','49/50'],['27条身份边界通过数','13/27','27/27'],['检索Recall@5','1.000','1.000']])+p('去掉条件约束后，问答通过46/50；去掉同义扩展或等级权重，均为49/50。因此，条件约束在这批题目上表现出帮助，另外两项在问答终点上未显示额外增益。'),
 p('逐题对照发现11条改善和1条退步，净增加10条通过。保留的失败与冻结语料缺少明确一线治疗范围标签有关：较严格的规则也可能因信息不足而拒绝本可回答的问题。'),
 p('49/50相当于该开发题集上98%的通过率，但不是医学准确率98%。检索候选池较小也会使前5条覆盖相关证据更容易，不能用这个成绩宣称开放文献搜索优于其他产品。')+''.join(str(x) for x in current.select('#quantitative-results figure, #quantitative-results .figure')[:2]),
 '改进主要体现在已知问题的处理更稳定；我们同时保留失败，不把开发成绩包装成广泛医学正确性。')

module('怎样理解统计指标与不确定性',
 '帮助汇报者解释指标的含义，而不是只朗读一个百分比。',
 eq(r'\hat p=\frac{x}{n}','x表示通过的题数，n表示总题数。例如49/50是这一批题的观察比例；分母换了，指标的意义也会变化。')+p('置信区间描述抽样不确定性，小样本往往有更大波动。即使区间看起来较好，也不能修复“题目参与过开发”带来的偏倚。')+p('Recall@5关注前5条结果是否覆盖应找到的证据，回答正确性关注最终回答是否符合题目要求。这两者不能相互代替。'),
 p('现有报告使用比例区间、按靶点成组的重复抽样，以及探索性的配对比较。成组抽样是为了考虑同一靶点下的问题可能相似，避免把每道题都当作完全独立。当前仅有5个靶点簇，统计推断能力仍然受限。'),
 p('正式汇报应同时说明分子、分母、任务范围与标注方式。对于尚未标注的字段提取精确率、专家一致性和用户学习收益，应写“待测”，不能用工程通过率代替。'),
 '指标必须带上分母和适用范围。统计方法帮助表达不确定性，不能把开发集变成独立验证。')

module('先澄清需求，再形成计划',
 '减少目标不清造成的遗漏与返工。药企新人说“帮我调研一个靶点”时，学习、管线判断和组会汇报需要的资料和交付不同。',
 p('参考AI Hero的grill-me：先围绕已明确的信息分轮追问，允许用户反驳和说不知道，不急着代替用户制定计划。遇到“版式好不好”这类需要实际观看的问题，建议先做一页样稿。原版技能不保存工作区，本产品增加可修改、可追溯的需求确认卡。')+table(['轮次','本轮重点','药企例子'],[['第一轮','目的与研究边界','给新人讲CLDN18.2；关注胃癌一线，排除二线'],['第二轮','资料与交付','用上传文献；需要两页PPT内容大纲'],['第三轮','验收与未知','保留HR、区间、单位与出处；模板待确认']]),
 p('新建任务默认进入需求澄清，简单任务可取消此选项。用户可直接填写，也可每次主动调用一次澄清模型补充追问。模型建议不自动成为用户答案。需求确认后生成六步可编辑计划；保存修改会取消之前的确认，执行开始后需求锁定，需要改变范围时新建任务。')+p('确认卡传给规划、引用回答和可选模型预审，人工审核增加需求核对项。资料范围是任务约束，尚非自动检索过滤器。模板仍是内容大纲与人工填稿，不表示已经自动生成排版PPT。'),
 p('本轮新增8项自动检查，加上既有69项，共77项工程测试通过；另用独立浏览器和本地兼容模型验证追问、版本保存、计划衔接、审核清单和阶段用量。2026年9月13日补充真实模型验证：接入DeepSeek deepseek-flash后，澄清追问一次实测返回3个专业问题、2条矛盾提示和1条样稿建议（如提示限定HER2阴性与CLDN18.2阳性阈值），用量271+2374=2645 token；前三次调用因默认输出上限1200被截断，系统如实报“未返回有效问题”并保留草稿，将该阶段上限调至4000后成功——这同时验证了失败不伪造与分阶段调参。追问质量的系统业务评估仍需对照实验。')+table(['待开展对照','记录方法','解释边界'],[['直接执行 vs 先澄清再执行','相同任务、模型与证据条件，记录需求遗漏和审核返工次数','目前没有真实用户对照结果'],['总资源消耗','累加澄清、计划、回答、预审及返工的token与耗时','不能只统计执行阶段，也不能把缺失用量当零'],['最终交付质量','由独立审核者按预先定义要求评阅，报告完成率与失败','对照题目不能反复用于修改后再冒充独立测试']]),
 '这一步像研究开始前的需求访谈：先明确给谁看、查到哪里、交付什么，再按这些要求执行和审核。多问几轮是否划算，要看总耗时和返工，不能只凭体验下结论。')

module('Agent如何按计划推进任务',
 '让用户提出完整研究目标后，系统能选择工具、检查返回结果并继续下一步，而不只回答单个问题。',
 p('Agent可以理解为“能够安排并执行步骤的助手”。模型决定下一步调用哪个已注册工具，工具完成真实操作，再把结果返回给模型。模型提出调用不等于操作已经成功，执行记录要区分成功、失败和结果不确定。'),
 '<div class="process">提出目标 → 生成场景计划 → 用户修改并确认 → 选择工具 → 执行并查看结果 → 继续或结束</div>'+p('目前提供新人靶点认知、管线调研和组会汇报三个计划场景。计划修改保留版本；执行记录可查看输入和结果。无模型模式只按固定流程摘录证据，不声称能够理解并执行任意计划。'),
 p('模型驱动的自建工作流、工具执行、引用回答和计划确认已用本地兼容接口进行测试；2026年9月13日起，需求澄清与带引用回答两个环节另用真实模型（DeepSeek deepseek-flash）完成链路验证，用量进入审计。本地测试接口按预设规则返回结果，用于验证软件连接和执行流程；单次真实模型成功不代表该模型在所有任务上的稳定质量。'),
 'Agent的价值是把任务步骤接起来。我们展示每一步真实做了什么，同时把接口跑通与模型做得好分别验证。')

module('研究过程中补充消息与排队任务','研究进行中允许用户纠正条件和安排后续工作。',p('Steer是对当前任务的补充要求，在下一步决策前生效；Queue在当前一段结束后按顺序接续。消息不是工具权限，不能凭一句话打开外网或任意脚本。'),p('未生效消息可撤回，Queue可改为Steer；正在进行的调用先结束。停止或关页后不自动后台续跑，重新打开可继续。前段回答和消息记录保留，旧审核在新要求生效后失效。'),p('本轮增加8项消息工程测试，包含进行中消息保存、结束时消息竞态、队列顺序、撤回和权限不变；独立浏览器验证输入草稿不因刷新丢失及新增要求进入审核。总85项测试通过。'),'研究不是一次性提问。可以随时补充范围，把后续任务排好，同时看清哪些要求已经接入、哪些尚未完成。')

module('技能、插件与工具连接如何拓展',
 '让乙方能为新任务增加研究方法和数据来源，尽量复用现有操作。',
 table(['名称','容易理解的含义','在本产品中的作用'],[['Skill 技能','一份可重复使用的研究操作说明','规定要关注哪些条件、怎样组织输出'],['Plugin 插件','把字段、说明和允许的步骤打包','形成可调用的研究工作流'],['MCP 工具连接','让软件与外部工具交流的接口约定','发现并调用明确授权的工具'],['GitHub导入','从公开代码仓库取回技能资料','记录固定版本，支持更新与回退']]),
 p('Agent可以寻找公开技能、确认目录后导入，也能写自己的Skill与工作流Plugin。当前工作流只调用系统已注册的检索、搜索和引用回答步骤；MCP工具则需要按本任务明确授权。'),
 p('已经验证扩展创建、调用、固定版本导入和回退。任意Python/R脚本、自动安装依赖以及所有第三方插件兼容并未实现。技能文档提到了某项科学软件，也不代表那项软件已经安装或可以执行。'),
 '技能是方法说明，工具负责真正执行。我们把两者连起来，并明确哪些功能当前可运行、哪些还需要配置。')

module('多模型分工与节省token',
 '根据需求澄清、计划、回答、预审四个阶段分配模型，减少不必要的重复输入，并让调用成本有记录可查。',
 p('Token是模型处理文字时使用的计量单位，并不等于固定数量的汉字。费用通常还取决于模型价格、输入输出类型等。换成本较低的模型主要改变单价；减少重复上下文才直接减少输入量。')+table(['阶段','主要工作','配置建议'],[['需求澄清','发现模糊点、矛盾和待验证问题','选善于理解与追问的模型'],['计划与工具选择','理解计划并决定下一步动作','选工具指令稳定、成本适合的模型'],['带引用回答','结合证据组织专业回答','按理解和表达质量选择'],['可选模型预审','检查回答与引句是否支持','按核验能力选择；会额外产生调用']]),
 p('四个阶段可分别设置模型、服务地址和输出上限，未设置时沿用默认模型。默认输出上限分别为4000、900、2000、4000 token（澄清与预审原默认1200，实测被截断后上调）。计划阶段只读取近期有限的执行记录；回答保留检索原文；预审只读取回答及引句。'),
 p('界面和接口测试已验证分阶段调用。真实节省比例尚未测量；上下文缩短也可能遗漏信息。后续应对同一冻结任务比较单模型与分工模型，同时记录质量、用量、耗时和返工，不能只追求更少token。'),
 '我们让不同阶段使用合适的模型，并减少重复传入的文字；是否省钱、省多少，要在任务质量相当的情况下测量。')

module('运行模式与调用审计',
 '让使用者知道本次是否使用大模型、是否访问外网，并能查看实际发生的调用。',
 table(['大模型','外网','对应模式'],[['关闭','关闭','本地规则、文件检索与原文摘录'],['关闭','开启','在上述功能上增加手动公开搜索'],['开启','关闭','连接本机模型；外网搜索、下载与MCP关闭'],['开启','开启','使用配置模型及授权的联网工具']]),
 p('系统分别记录允许的模式和实际调用。日志包含阶段、模型、目标主机、调用状态，以及接口提供的token用量。接口没有返回用量时显示缺失，不把未知解释为零费用。密钥不写入报告或交付包。'),
 p('四种模式的入口阻断已测试。该审计覆盖应用自身管理的调用，不是电脑全部网络活动的监控。未来的四组业务实验还要控制模型版本、任务难度和资料范围，才能解释AI及联网各自的贡献。'),
 '我们同时回答“本次允许做什么”和“实际上做了什么”，为后续评价AI增益留下依据。')

module('人工审核与企业汇报模板',
 '把研究草稿转成可以复查、可继续修订的材料，并适配企业已有的汇报习惯。',
 p('模型预审可以提示潜在问题，但不能替代专业判断。人工审核关注身份、适应症、人群线次、终点单位、来源支持与缺失；审核通过应对应一个明确版本的材料。'),
 p('任务结束后，用户可以调用预审模型，再填写场景审核清单，记录通过或退回意见。审核与当前计划和回答版本对应。企业Word/PPT模板可按项目保存、下载，生成的带引用材料可用于填稿。'),
 p('当前审核是本地人工自报记录，不是企业电子签名或医学认证。模板原样保留；自动将内容排入Word/PPT版式尚未实现。没有企业实际模板的排版测试时，不能宣称自动套版完成。'),
 '输出先作为研究草稿，再由人审核，最后进入企业模板。我们把实际已完成的步骤与后续需要开发的能力分开说明。')

module('工程验证、研究局限与后续实验',
 '把软件能运行、答案可信和新人受益三个层面的证据分开。',
 table(['评价层面','当前证据','仍需补充'],[['工程可用性','116项测试通过（含新靶点申请、画像刷新与证据更新）；另有浏览器流程验证','真实供应商与部署条件下的验收'],['方法定位','BM25、RAG、LLM调用均为成熟常见技术；本项目把它们组织成claim级证据、来源等级、范围约束和审计流程','独立证明这些流程在企业真实任务中减少遗漏、返工和审核成本'],['真实模型链路','deepseek-flash实测：澄清追问（271+2374 token）与带引用回答（375+359 token）通过，引文逐字核验；默认输出上限截断时如实失败，可按阶段调参恢复；answer路由同口径实测Kimi、DeepSeek、Qwen、MiniMax四家通过','多模型分工对照、节省比例与长期稳定性'],['证据更新链路','Level A全库144/144重抓零变化（印证季度发版节奏）；Level B首跑2870条候选隔离、AI审核转正290条、130/144靶点有新证据，数字回查硬门槛生效','AI审核的医学判断准确率；全量深审（估600万–1000万token）待算力资源'],['固定规则行为','冻结旧语料开发对照与消融','未参与开发的独立题目'],['医学内容正确性','原文定位、引用与数字检查、案例展示','专家双人原文核验、PRISMA式检索方案、偏倚风险评价与完整字段标注'],['新人学习与效率','尚未开展真实用户研究','理解正确率、用时、关键遗漏与返工次数']]),
 p('建议让背景相近的新人完成同等难度任务，记录是否能解释机制、读懂临床条件、找到原文并完成汇报。由独立审核者评价产出，明确主要终点和样本量；公开保留失败与缺失。')+p('对于模型效果，应固定模型与证据条件；对于联网效果，应保存检索快照。未运行新模型训练，也未用旧训练脚本证明本轮能力提升。'),
 p('当前材料可以支持原型实现、方法说明和开发评测报告。独立盲测、专家核验及用户效益尚未完成，不能直接称为达到发表或临床使用标准。'),
 '工程测试证明链路能运行，独立内容验证证明结果是否正确，用户研究才能证明新人是否真正受益。')

module('乙方如何接手与扩展',
 '让接手团队知道下一步该改哪些内容，以及如何证明新场景可用。',
 p('迁移应以具体任务为单位。新人简报、管线调研和组会汇报可以复用项目、资料、引用、计划和审核流程；各自需要不同的字段、研究说明、审核清单与企业模板。'),
 table(['接手步骤','具体交付','怎么验收'],[['恢复项目','项目记录、原始资料、历史结果','确认资料对应正确项目'],['配置模型','阶段分工与本地密钥配置','真实模型完成一次引用回答与预审'],['增加任务包','计划、字段、Skill、审核与模板','用户走完新任务，原任务不退步'],['接入新数据','来源说明和授权连接','空结果、失败和出处都能记录'],['开展独立验证','任务集、标签和错误分析','按新场景给分母、质量与时间']]),
 p('应记录开发工时、改动量、用户完成率、用时、求助和返工次数，再判断复用收益。当前没有实际测得迁移天数、成本节省百分比或跨领域准确率。'),
 '乙方先围绕一个真实药企任务补齐资料、方法和验收，再扩大范围；可复用的界面并不自动等于可复用的专业结论。')

refs=f'<section><h2>参考资料与版本说明</h2>'+p('<a href="https://www.aihero.dev/skills-grill-me">AI Hero：The /grill-me Skill</a>：需求澄清方法参考；本轮按药企场景独立实现，未安装原技能，未照搬其工作区行为。')+p(f'本报告覆盖产品v{APP_VERSION}（含v3.4的claim级证据与BM25说明，以及2026年9月13日的新靶点申请、真实模型链路验证、多厂家互通、画像缺陷修复、数据库画像刷新与文献证据增量更新），采用用户提供交互HTML的版式和分模块讲解颗粒度。正文面向汇报同学，不展示源码和文件校验码。HTML公式为MathML，非Office公式对象。')+p('<a href="https://github.com/aipoch/open-science/releases/tag/v0.26.0">AIPOCH Open Science v0.26.0</a>：工作台、技能、计划和记录方式参考，不作性能竞争；<a href="https://arxiv.org/abs/2512.06879">WisPaper公开论文</a>：学术检索工作流参考，未复现其模型。')+p('<a href="https://nlp.stanford.edu/IR-book/html/htmledition/okapi-bm25-a-non-binary-model-1.html">Stanford IR Book：Okapi BM25</a>与<a href="https://lucene.apache.org/core/9_10_0/core/org/apache/lucene/search/similarities/BM25Similarity.html">Apache Lucene BM25Similarity</a>：BM25为成熟信息检索排序方法的参考，不作为本项目独家算法声明。')+p('<a href="https://www.opentargets.org/">Open Targets</a>：自动靶点画像来源；<a href="https://europepmc.org/article/MED/37068504">SPOTLIGHT原始文献</a>与<a href="https://europepmc.org/article/MED/37524953">GLOW原始文献</a>：临床量化案例来源。结果解释需结合原文、随访与勘误。')+p('核心改进顺序：证据结构化 → 明确靶点边界 → 加强条件与引用核验 → 保留数值上下文 → 项目资料积累 → Agent与可编辑计划 → 场景审核与模板 → 四模式审计 → 多模型分工。独立医学和业务效果验证仍待完成。')+'</section>'
intro=f'<h1>靶点梳理助手全局实验报告<br>从研究设计到药企任务工作台</h1><p class="intro-meta">产品 v{APP_VERSION} · 汇报讲解版 · 2026年9月16日修订</p>'+p('本报告说明项目为什么这样设计、每个模块如何工作、实际验证到了哪一步，以及哪些结论还不能下。读者不需要计算机背景；专业术语随文解释，临床指标与实验分母保留。本次修订整合v3.4中“claim级证据、BM25检索、L1-L6证据分级”的方法说明，并按v3.6现状降低夸张表述：BM25、RAG和模型调用是成熟技术，产品优势主要来自结构化证据库、适用范围规则、更新审计和企业任务流程。v3.6相对v3.5新增：画像缺陷修复（药物适应症相关性排序、疾病关联分层）、数据库画像一键刷新（Level A）、文献证据增量更新（Level B，含候选隔离与AI审核流水线），并完成全库144个靶点的首次更新实跑。')+'<div id="reading-tools"><button onclick="window.print()">打印 / 保存PDF</button></div>'
main_html=intro+''.join(parts)+refs
assert not re.search(r'SHA256|[a-f0-9]{64}',main_html)
descriptions={'messages.py':'在执行边界接入用户补充要求，并保留队列与回答历史','messages_ui.js':'展示补充消息、排队状态、撤回和继续操作','clarification.py':'保存需求版本、分轮追问并形成可确认的执行约束','clarification_ui.js':'展示需求卡、模型问题与用户确认操作','app.py':'接收页面操作并分发到对应功能','mcp_library_server.py':'向授权工具提供只读资料检索','providers.py':'按阶段选择模型，并组织带证据的回答','research_agent.py':'保存计划、执行步骤与审核状态','governance.py':'控制模型和联网模式，并过滤日志中的敏感凭据','library.py':'整理上传文件，保留位置并检索相关片段','extensions.py':'管理技能和插件的导入、校验与版本','service.py':'连接页面操作与后台功能','mcp_client.py':'发现并调用已配置的外部工具','web_search.py':'获得公开搜索的标题、链接和摘要','templates.py':'保存与下载企业模板原文件','bm25.py':'依据关键词计算资料相关性','store.py':'组织靶点身份与证据','qa.py':'根据条件匹配组织规则回答','verification.py':'检查引用与数值，不替代医学判断','pipeline.py':'组织靶点卡片与临床数值','routing_ui.js':'展示阶段模型配置与用量','agent_ui.js':'展示可编辑计划、步骤和审核','platform_ui.js':'展示资料、扩展与工具连接','workspace_ui.js':'管理项目、收藏与笔记','search_ui.js':'展示文献搜索与追踪操作'}
notes={'complete':'依据模型配置发起调用，结果仍需核对。','grounded_answer':'使用检索证据生成回答，并核对引用。','review_answer':'生成模型预审建议，不代表人工审核通过。','route':'选择当前阶段的模型和输出限制。','step':'执行一个步骤，并记录返回结果。','retrieve':'筛选与当前问题相关的证据片段。','scrub':'过滤已配置的敏感凭据；业务隐私仍需另行检查。','resolve_target':'识别靶点名称、别名与变体。'}
sources=[ROOT/'app.py',ROOT/'mcp_library_server.py']
for folder in ['rag','platform_core','agent']:
 sources+=sorted((ROOT/folder).glob('*.py'))
sources += [ROOT/x for x in ['workspace_ui.js','search_ui.js','platform_ui.js','agent_ui.js','routing_ui.js','clarification_ui.js','messages_ui.js']]
appendix='<section id="source-appendix"><h2>附录：带阅读注释的源码</h2>'+p('正文已完整说明研究设计与结果，汇报时无需逐段讲代码。以下源码按文件折叠展示，供接手团队查阅。中文阅读注释用于说明功能，不改变程序行为。仅包含实现文件，不包含密钥配置、用户资料或运行日志。')+'<div class="source-actions"><button id="expand-source">展开全部源码</button> <button id="collapse-source">收起全部源码</button></div>'
source_count=0
for path in sources:
 if not path.exists():continue
 raw=path.read_text(encoding='utf-8-sig')
 if not raw.strip():continue
 desc=descriptions.get(path.name,'实现'+path.stem+'模块的内部处理；结合正文流程阅读')
 inserts={}
 if path.suffix=='.py':
  for node in ast.walk(ast.parse(raw)):
   if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
    explanation=notes.get(node.name)
    if not explanation:
     docstring=ast.get_docstring(node)
     explanation=('原有说明：'+docstring.splitlines()[0]) if docstring else ('定义'+('一组相关操作' if isinstance(node,ast.ClassDef) else '处理步骤')+' '+node.name+'；作用属于“'+desc+'”。')
    inserts.setdefault(node.lineno-1,[]).append(' '*node.col_offset+'# 阅读注释｜'+explanation)
 lines=[]
 for index,line in enumerate(raw.splitlines()):lines.extend(inserts.get(index,[]));lines.append(line)
 annotated=('// ' if path.suffix=='.js' else '# ')+'阅读注释｜'+desc+'\n'+'\n'.join(lines)
 if path.suffix=='.py':ast.parse(annotated)
 appendix+='<details class="codebox"><summary>'+html.escape(path.relative_to(ROOT).as_posix()+' · '+desc)+'</summary><div class="codebar"><button class="copy-source">复制带注释源码</button></div><pre><code>'+html.escape(annotated)+'</code></pre></details>'
 source_count+=1
appendix+='</section>'
soup=BeautifulSoup(main_html+appendix,'html.parser')
for tab in soup.select('table'):
 if 'table-scroll' not in tab.parent.get('class',[]):
  wrapper=soup.new_tag('div',attrs={'class':'table-scroll'})
  tab.wrap(wrapper)
links=[]
for i,h in enumerate(soup.select('h1,h2,h3')):
 h['id']='section-'+str(i);links.append((h.name,h['id'],h.get_text(' ',strip=True)))
nav=''.join('<a class="toc-item '+('lv1' if tag=='h3' else '')+'" href="#'+key+'">'+html.escape(title)+'</a>' for tag,key,title in links)
mobile='<details class="mobile-toc"><summary>展开报告目录</summary>'+''.join('<a href="#'+key+'">'+html.escape(title)+'</a>' for tag,key,title in links if tag!='h3')+'</details>'
css='''html{scroll-behavior:smooth;scroll-padding-top:24px}.table-scroll{overflow-x:auto}.intro-meta{color:#718096;font-size:12px}.process{padding:18px;background:#f0f4fa;border:1px solid #e2e8f0;border-radius:8px;line-height:2}.talk{border-left-color:#2b6cb0;background:#f5f8fc}.talk p{margin:5px 0}.equation{overflow-x:auto;padding:15px 0}figure{margin:20px 0}figcaption{font-size:12px;color:#718096}.mobile-toc{display:none}#reading-tools button,dialog button{padding:7px 14px;background:#f5f8fc;border:1px solid #e2e8f0;border-radius:5px;cursor:pointer}dialog{max-width:95vw;border:0;padding:14px;border-radius:8px}dialog::backdrop{background:#15243dcc}dialog img{max-width:90vw;max-height:80vh;object-fit:contain}.toc-title small{display:block;font-size:11px;font-weight:400}a:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid #2b6cb0}@media(max-width:900px){.mobile-toc{display:block;padding:12px;border:1px solid #e2e8f0}.mobile-toc a{display:block;padding:4px}.layout{display:block}}@media print{.mobile-toc,#reading-tools,dialog{display:none!important}.talk,.process{break-inside:avoid}}'''
js='''const links=[...document.querySelectorAll('#toc a')];function track(){let active=links[0];for(const a of links){if(document.querySelector(a.hash).getBoundingClientRect().top<140)active=a}links.forEach(a=>a.classList.toggle('active',a===active))}addEventListener('scroll',track,{passive:true});track();const box=document.querySelector('dialog');document.querySelectorAll('main img').forEach(img=>{img.tabIndex=0;function open(){box.querySelector('.image-host').replaceChildren(img.cloneNode());box.showModal()}img.onclick=open;img.onkeydown=e=>{if(e.key==='Enter')open()}});box.querySelector('button').onclick=()=>box.close();'''
css+='''main{min-width:0}main img{max-width:100%;height:auto}.codebox{max-width:100%;margin:12px 0}.codebox summary{overflow-wrap:anywhere;cursor:pointer}.codebox pre{overflow:auto;max-height:560px;white-space:pre;font-size:12px}.codebar,.source-actions{padding:10px 0}.source-actions button,.copy-source{padding:8px 12px;border:1px solid #cbd5e0;background:#f5f8fc;border-radius:5px;cursor:pointer}@media print{.source-actions,.codebar{display:none}.codebox pre{max-height:none;white-space:pre-wrap;overflow-wrap:anywhere}.codebox{break-inside:auto}}'''
js+='''const sources=[...document.querySelectorAll('.codebox')];document.querySelector('#expand-source').onclick=()=>sources.forEach(x=>x.open=true);document.querySelector('#collapse-source').onclick=()=>sources.forEach(x=>x.open=false);document.querySelectorAll('.copy-source').forEach(b=>b.onclick=async()=>{try{await navigator.clipboard.writeText(b.closest('details').querySelector('code').textContent);b.textContent='已复制'}catch(e){b.textContent='请在下方源码中选择并复制'}});let printState=[];addEventListener('beforeprint',()=>{printState=sources.map(x=>x.open);sources.forEach(x=>x.open=true)});addEventListener('afterprint',()=>sources.forEach((x,i)=>x.open=printState[i]));'''
doc='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>靶点梳理助手 · 全局实验报告 · 汇报讲解版</title><style>'+layout['css']+css+'</style></head><body><div class="layout"><nav id="toc"><div class="toc-title">实验报告 · 目录<small>全局实验报告 · 汇报讲解版</small></div>'+nav+'</nav><main>'+mobile+str(soup)+'</main></div><dialog><button>关闭 · Esc</button><div class="image-host"></div></dialog><script>'+js+'</script></body></html>'
out=ROOT.parent/f'靶点梳理助手_v{APP_VERSION}_全局实验报告_汇报讲解版.html';out.write_text(doc,encoding='utf-8')
(ROOT/'report/全局实验报告_汇报讲解版.html').write_text(doc,encoding='utf-8')
print(json.dumps({'modules':len(parts),'characters':len(soup.get_text()),'figures':len(soup.select('img')),'formulas':len(soup.select('math')),'output':str(out)},ensure_ascii=False))
