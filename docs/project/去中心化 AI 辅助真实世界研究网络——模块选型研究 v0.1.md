> 公开整理副本（2026-10-23，Codex）：保留原有结论、日期和署名；本机路径与私有材料链接已移除。历史的 PASS/NOT_RUN 仅适用于文中注明的构建和日期；不表示本次公开源码包已在新环境完成端到端复现。

---
type: project
title: "去中心化 AI 辅助真实世界研究网络——模块选型研究 v0.1"
tags: [真实世界研究, 去中心化, 开源选型, 合成数据]
status: active
created: 2026-10-18
---

# 去中心化 AI 辅助真实世界研究网络——模块选型研究 v0.1

核验日期：2026-10-18。整理：Codex。状态：研究与选型建议，未实施、未部署、未接真实数据；`active` 仅表示文档仍在推进。

需求基线：[去中心化 AI 辅助真实世界研究网络——产品需求文档 v0.1](<去中心化 AI 辅助真实世界研究网络——产品需求文档 v0.1.md>)、[去中心化 AI 辅助真实世界研究网络——产品需求文档 v0.2（功能与验收细化）](<去中心化 AI 辅助真实世界研究网络——产品需求文档 v0.2（功能与验收细化）.md>)。配套：[去中心化 AI 辅助真实世界研究网络——合成数据最小原型实施计划 v0.1](<去中心化 AI 辅助真实世界研究网络——合成数据最小原型实施计划 v0.1.md>)。

## 1. 先给结论

**有多个项目在特定模块上比目前检查到的 PTDS 交接版本更适合，但没有找到一个可直接部署、完整满足你全部愿景的开源成品。**这不是说全世界不存在，而是本轮核查的候选未形成这样的证据。

更合理的方向不是“把 PTDS 扩成所有功能”，也不是“找一个软件完全替换 PTDS”，而是：

- 个人记录、病程与来源整理：PTDS 保留为可选入口；医疗标准数据后端优先验证 Medplum。
- 个人授权参与研究的产品范式：重点借鉴 MIDATA、Open Humans、PySyft，不能照搬其治理或旧版接口。
- 研究方法：优先复用 OHDSI；非 OMOP 的首期合成分析使用受限统计程序。
- 身份、策略判断、分布式执行、成果打包：分别使用已有专业组件。
- 新开发集中在“各方如何达成条件、许可如何约束每次执行、结果怎样依约放行”的连接层。

本文的“首选”均为**优先进入合成验证的候选**，不是“已经实跑通过、可接入真实病友数据”。没有做吞吐、安全攻防、临床有效性或部署成本实测，不给虚假的综合分数。

## 2. 怎样判断最适合

先看硬条件，再比较功能与运维：

1. 普通人能否作为问题发起者与数据提供者，而不是必须由机构研究者代表？
2. 个体许可是否能落到具体用途、数据版本、操作、计算环境、受众和期限？
3. 数据节点能否独立拒绝执行，而非只相信中心平台或 AI？
4. 能否绑定来源、时间、修订、分析版本并复现结果？
5. 能否区分协议撤回、停止确认与已交付材料，诚实处理未知状态？
6. 是否可自托管、有可用源码与许可；是否依赖特定商业托管功能？
7. 对当前维护能力而言，能否减少新运行时、重复身份系统、重复状态机？

不是所有模块都应选同一个“大平台”；也不是每一块都必须部署一套独立服务。功能模块、软件包、运行进程是三个不同层次。

证据等级：**E1** 官方文档/仓库说明；**E2** 本轮查到代码或配置中的相关实现；**E3-历史** 本地既往固定源码测试回执；**E3-本轮** 当前环境实际运行验证。本轮没有取得各组件组合的 E3-本轮证据。近期提交只能说明维护活动，不能证明质量或安全。

## 3. 全部 11 个模块的候选决策

以下是一张选型图，不是要求一次安装所有产品。具体依据与限制见第 4 节。

| 模块 | 本轮首选候选 | 最重要的替代/对照 | 仍需开发 | 合成原型位置 |
| --- | --- | --- | --- | --- |
| M01 身份与协作角色 | **Keycloak**：独立 OIDC 身份层 | Medplum 原生身份；跨机构时再考虑 GA4GH Passports | 身份到研究角色、委托、资格状态的映射 | 真登录纳入核心闭环；不自造密码系统 |
| M02 采集与标准化 | **ODK** 表单随访；**PaddleOCR** 报告识别；**CARP** 移动/穿戴采集 | RADAR-base；PTDS 已有录入/OCR 适配 | 来源、时间、单位、确认状态与标准字段转换 | 核心先结构化合成导入；三种采集分支延后验证 |
| M03 个人数据空间 | **Medplum** 作为标准医疗数据后端；**PostgreSQL** 存协作业务 | MIDATA；HAPI FHIR；Solid 数据舱 | 个人界面、研究视图、不可静默丢失的映射与历史可用性 | 初期节点用独立合成文件/本地库；随后单独验收 FHIR 后端 |
| M04 授权与协作条款 | **OPA** 作策略判断；自建窄范围协议/许可服务 | Cerbos；MIDATA consent；PySyft 请求批准 | 条件协商、多人冲突、版本冻结、撤回传播、执行口 | 必须做实，不用勾选框代替 |
| M05 问题与研究方案 | **OHDSI ATLAS + HADES**，适用于 OMOP 观察性研究 | OpenSAFELY 研究工作流；简单方案清单 | 公民可读方案、探索/验证标记、条款与方案版本绑定 | 先做小型结构化方案，不先部署完整 OMOP 栈 |
| M06 知识与证据库 | **Zotero + 现有 ai-research-workflow** 适配 | 单纯文献管理；需要时增加检索索引 | 主张—证据关联、公开文献/受限材料隔离、版本与访问撤回 | 先公开文献与固定证据包；现有工具需按接口复核 |
| M07 AI 研究助手 | **LangGraph** 作有状态、可暂停的助手流程 | PydanticAI：更适合短小、强类型的工具调用 | 受限工具、会话权限、人工选择版本、模型外发控制 | 库级接入；替身测试与真实模型测试分开 |
| M08 资源承诺与调度 | 首期复用 **vantage6 任务机制**；长期复杂协作候选 **Temporal** | Prefect 更偏数据管线 | 谁支持哪项研究、额度、条款、幂等与状态核对 | 不同时引入 Temporal、Prefect 两套调度 |
| M09 多节点受控分析 | 首期 **vantage6 + 受限 Python 分析** | **DataSHIELD** 是统计披露控制更强的重点替代；PySyft | 每人每任务过滤、运行前再授权、输出隔离、贡献清单 | 两个独立节点，固定算法，真实计算合成数据 |
| M10 成果、放行与复核 | **RO-Crate + Quarto**；输出口按需接 **OpenDP** | DataSHIELD 输出控制；OpenSAFELY 结果检查范式 | 按受众放行、合同义务、复核委托、更正与交付回执 | 本地模拟公开，绝不真实发帖/发信 |
| M11 审计、安全与互操作 | **PostgreSQL 业务事件 + OpenTelemetry 运维追踪**；FHIR/Phenopackets 等标准 | Medplum AuditEvent/历史；将来独立签名见证 | 业务审计投影、日志权限、跨节点对账、数据出口测试 | 无区块链；日志与缓存同样受权限约束 |

跨模块测试支撑：**Synthea** 用于医疗交换格式的合成数据；小型确定性生成器用于有独立预期答案的计算验证。二者不能互相替代。

## 4. 各模块：为什么选、为什么不直接用替代品

### M01 身份：Keycloak，不能把研究者角色当成数据许可

Keycloak 提供身份登录与身份联邦能力，适合把身份从某个医疗数据后端中分离。首期如果数据后端尚未引入 Medplum，直接使用独立身份层能避免自写账号密码服务。[Keycloak 官方说明](https://www.keycloak.org/)

另一条合理路线是 Medplum 原生登录，前提是原型从一开始就围绕 Medplum 构建。不能同时维护两套互不一致的用户体系；Keycloak 与 Medplum 的具体联邦映射仍需验证，不在本轮宣称即插即用。Medplum 的后台 App 也不是现成患者门户，患者侧通常要构建专门界面。[Medplum 身份说明](https://www.medplum.com/docs/auth)

多机构资格凭证可以研究 GA4GH Passports，但它是标准和身份/权限声明机制，不会自动让一位普通病友获得数据权限，也不能成为平台统一要求“必须专业研究者”的理由。[GA4GH Passports](https://www.ga4gh.org/product/ga4gh-passports/)

验收重点：修改浏览器角色、伪造主体 ID、持过期或错误 audience 的凭证，均不能读取别人的数据。登录成功不等于已获研究许可。

### M02 采集：按来源选三种组件，不找一个万能采集器

- **ODK**：表单、随访、离线采集和纵向实体最值得优先复用。其项目/表单权限不能直接当作每人的研究用途授权。[Central](https://docs.getodk.org/central-intro/)、[Entities](https://docs.getodk.org/central-entities/)
- **PaddleOCR**：优先测试中文报告、表格、版面结构。保留图片区域、原始文字、识别值、单位、置信信息与人工确认；不把识别文本直接变成确证临床事实。[PP-Structure 文档](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/PP-StructureV3.md)
- **CARP Mobile Sensing**：适合需要自行开发移动应用的传感器/数字表型采集；设备支持、系统后台限制和电池消耗须按真实目标机型另测。[CARP 文档](https://docs.carp.dk/carp-mobile-sensing/)

**RADAR-base** 更适合作为大型持续采集平台对照，不能照旧 RADAR-Docker 教程部署：官方明确该栈已弃用，转向 Kubernetes。[弃用声明](https://github.com/RADAR-base/RADAR-Docker)、[当前部署仓库](https://github.com/RADAR-base/RADAR-Kubernetes)

为什么不直接改 PTDS：PTDS 已有可用的录入思路和本地适配，适合接入而非重写。但所检查交接包未重测 OCR/真实设备，不能据包内存在模块名就声称整条采集链可用。第一轮只导入生成的结构化文件，最便于定位权限与计算问题。

### M03 存储：Medplum 更像工程后端，MIDATA 更像授权研究产品

Medplum 的价值是 FHIR 存储、API、开发组件和访问控制。官方提供包含服务、App、PostgreSQL、Redis 的完整 Docker 配置；这意味着它不只是一个轻量数据库，也有实际运维成本。[Medplum 自托管](https://www.medplum.com/docs/self-hosting)、[官方 Compose 说明](https://github.com/medplum/medplum/blob/main/packages/docs/docs/self-hosting/running-full-medplum-stack-in-docker.md)

必须特别验证其授权边界：资源/字段策略、患者 compartment、Binary 附件和 securityContext；不要使用管理员或宽权限临床角色代替受限研究身份。[Medplum AccessPolicy](https://github.com/medplum/medplum/blob/main/packages/docs/docs/access/access-policies.md)

**MIDATA** 已有个人记录、细粒度 consent、应用接入与研究项目，比 PTDS 更接近整合式“个人数据参与研究”。但文档中研究项目需管理员验证，研究者与研究组织关联；其 consent 并非完全与 FHIR Consent 对应。若要采用，必须先证明这些治理假设可配置或低成本改变，否则可能改变用户已确认的愿景。[MIDATA 核心概念](https://api-doc.midata.coop/overview/concepts.html)、[Consent 资源](https://api-doc.midata.coop/resources/Consent.html)

**HAPI FHIR** 是医疗接口后端的重要替代，适合 Java/FHIR 经验更强的团队；**Community Solid Server** 更贴近个人数据舱和不同托管者，适合数据主权试验。但两者都不能单独完成研究方案、算法、披露与协作条款。[HAPI FHIR](https://github.com/hapifhir/hapi-fhir)、[Solid Server](https://communitysolidserver.github.io/CommunitySolidServer/latest/)

存储建议分离三件事：个人原始资料、面向某项研究的获准投影、协作/许可业务记录。FHIR 不是 OMOP；把数据变成 FHIR 也不会自动完成因果研究。原始字段与未映射信息必须保留在原节点的受控空间。

### M04 授权：OPA 能算规则，但协商产品必须补

OPA 接收结构化输入并输出决策，可以表达比简单允许/拒绝更丰富的结果，因此适合承载 `ALLOW / DENY / PENDING` 及原因码。选择它主要因为规则涉及用途、主体、环境、版本、输出等多个对象，而非只有角色—资源关系。[OPA 概览](https://www.openpolicyagent.org/docs)

OPA 明确不是授权事实的真源。有效许可、撤回事件与签署版本仍需业务存储；每个节点和出口都需执行检查。[OPA 外部数据](https://www.openpolicyagent.org/docs/external-data)

Cerbos 对典型应用权限、principal/resource 属性和角色规则更直观，可作为团队不愿维护 Rego 时的替代。本轮不把它判成性能或安全性较差；只是 OPA 更适合当前跨对象规则实验。[Cerbos 策略模型](https://docs.cerbos.dev/cerbos/latest/policies/index.html)

必须补的业务：申请、反提条件、双方接受、许可发放、条款冲突、复核前提、公开义务与撤回；未知属性、策略异常、过期缓存都不能放行。人可读条款必须与机器可执行版本对应，AI 不能自行“理解后视为同意”。

**未发现能直接承接全部这些约定、且治理方式完全匹配的现成组件。**该层应窄范围新开发，不重新造身份服务器、数据库或策略语言。

### M05 研究方案：OHDSI 是研究底座，不是通用因果答案机

ATLAS 支持在 OMOP 数据之上组织队列与分析；HADES 覆盖人群描述、群体因果效应估计和个体预测，强调可重复分析与诊断。这些方法学工程是比将 PTDS 病程卡直接作为研究结论更合适的路径。[ATLAS](https://github.com/OHDSI/Atlas)、[HADES](https://ohdsi.github.io/Hades/)

数据适用性和队列诊断应结合 DataQualityDashboard、CohortDiagnostics；它们不能证明表型临床准确，也不能补回未测混杂。[DQD](https://github.com/OHDSI/DataQualityDashboard)、[CohortDiagnostics](https://ohdsi.github.io/CohortDiagnostics/reference/index.html)

首期没有大规模 OMOP 数据，先用结构化方案清单表达问题、人群、变量、时间零点、观察窗、缺失处理、探索/验证性质、分析版本与输出，避免先承担整套术语与 ETL 运维。后续为明确研究接 OHDSI，而不是为了“专业”先转换所有信息。

OpenSAFELY 值得借鉴“代码进入受控环境、输出受检”的严谨流程；它面向 NHS 数据与批准研究者的治理，不是个人自由授权网络的直接成品。[OpenSAFELY 工作方式](https://docs.opensafely.org/how-opensafely-works/)

### M06 知识库：文献管理、证据推理和私密记录不能混成一个向量库

Zotero 承担书目信息、附件及引用管理；本地 API 为与工具集成提供入口。[Zotero Local API](https://www.zotero.org/support/dev/web_api/v3/local_api)

现有本地 `ai-research-workflow` 已声明检索、证据/主张、来源轨迹和 coverage gaps 接口，以及模型辅助只生成候选、不能自动提升证据等级的边界。本轮检查的是接口说明，不是当前服务健康或所有后端可用性。本地接口说明（原始本机材料未随公开包分发）

先复用该入口与公开证据包，不另造一个联网研究代理。检索索引只是可重建副本；任何私密材料的检索、摘要、嵌入、缓存都要受许可控制。原型无需先部署专用向量数据库。现有工具的模型/嵌入依赖仍可能受限，不得把历史接口说明当成本轮可用回执。

### M07 AI：LangGraph 适合长期协作；权限仍由业务服务负责

LangGraph 的暂停、checkpoint 与恢复适合“草拟—等待人选择—发申请—等结果—解释”的多步骤助手。恢复时节点代码可能重跑，因此副作用必须幂等；checkpoint 也可能包含私密上下文。[LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)

本地已有固定历史源码的 checkpoint 测试回执，可复用经验，但不是本研究网络的可运行证明，也不代表完整 LangGraph runtime 已被本地采纳。本地既往复核（原始本机材料未随公开包分发）

如果首期只需少量工具和结构化输出，PydanticAI 是更轻的备选。它的官方文档特别指出：人工批准机制不能替代工具内部的身份与权限执行；客户端提交的“同意”不应直接信任。[PydanticAI deferred tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)

无论选择谁，都不给 Agent 任意 SQL、任意容器、任意文件或云模型切换能力。模型只是受限操作的提出者；不担当身份认证、授权裁判或统计计算器。LangGraph 状态不应成为许可/交付业务状态的第二真源。

### M08 资源调度：先复用任务机制，不把资源决策交给平台排名

vantage6 已有协调者、组织节点和任务执行机制，首期不必再叠加通用工作流服务器。需要新补的是资源提供者对研究的选择、预算、期限与条款承诺，而不是重新实现容器调度。

当跨天协商、长任务恢复、补偿和外部回执显著增多，Temporal 是优先验证的持久工作流候选；如果主要需求变为 ETL 与定时数据处理，则 Prefect 更合适。二者不应仅因“功能丰富”同时引入。[Temporal](https://docs.temporal.io/)、[Prefect](https://docs.prefect.io/v3/get-started)

任何自动重试都不能被理解成再次获得许可；任务完成未知时先查询原任务状态。资源提供者愿意支持，也不等于数据提供者已授权。

### M09 联邦研究：vantage6 与 DataSHIELD 不是同一种强项

| 方案 | 最有价值的能力 | 主要不匹配/代价 | 本轮定位 |
| --- | --- | --- | --- |
| vantage6 | 节点本地计算、容器算法、Python 扩展、分布式任务 | 需要协调服务；逐人许可和统计披露要补；算法输出仍可能泄露 | 首期固定算法/合成数据执行优先候选 |
| DataSHIELD + Opal 或 Armadillo | R 统计函数与内置输出披露检查 | 函数、后端和隐私配置需匹配；个体协商仍要补 | 若首个真实问题落在支持方法内，应重新与 vantage6 对跑，可能更优 |
| PySyft | 数据持有者批准计算、模拟/私有数据区分、结果分享工作流 | 新旧 API 大改；当前传输和账号依赖需核实；不能把 Python venv 当强沙箱 | 与愿景高度贴近，重点候选但暂不作为唯一基础 |
| OpenSAFELY | 严格研究执行与输出检查范式 | NHS/机构治理和具体数据环境假设 | 借鉴与方法对照，不直接整体移植 |

vantage6 节点配置允许约束算法、用户和组织，但这不是每个数据主体的逐用途授权。必须固定算法镜像 digest、禁止任意外网、控制日志，并在节点读取数据前再次核对许可。[节点配置](https://docs.vantage6.ai/en/main/node/configure.html)

版本提醒：本轮 GitHub 最新非预发布为 **4.15.2，发布于 2026-09-21**；`main` 和旧 `stable` 文档存在结构差异。具体配置项须与锁定版本源码、测试共同核实，不把 main 的能力直接写成 4.15.2 已支持。[发布页](https://github.com/vantage6/vantage6/releases/tag/version/4.15.2)

DataSHIELD 的核心是预定义统计函数与披露控制，不是简单给每个值加噪声；dsOMOP 为 OMOP 接入提供桥梁，仍需按实际方法和配置审查。不要照旧的“必须全局宽松权限”说法配置。[DataSHIELD](https://datashield.org/)、[dsOMOP 当前说明](https://github.com/isglobal-brge/dsOMOP/blob/main/README.md)、[dsOMOP 安全说明](https://isglobal-brge.github.io/dsOMOPClient/articles/v06_security.html)

PySyft 当前仓库说明 `syft` 0.10+ 是新同步引擎，数据集和任务在 `syft-rds`；旧版 ≤0.9 API 不能直接照搬。文档站也明确说主要覆盖 2024 年的 0.9。当前 README 默认路径使用 Google Drive/OAuth，声明可扩展传输不等于已验证本地无云运行。它值得做独立候选试验，但本轮不能把 README 中的“隔离虚拟环境”当成恶意代码隔离保证。[PySyft 当前代码入口](https://github.com/OpenMined/PySyft)、[官方文档版本提示](https://docs.openmined.org/en/latest/)

### M10 成果与隐私：先管出口，再考虑是否加噪声

RO-Crate 用于把方案、软件、输入引用、运行与结果关联打包；Quarto 生成可重复的报告。它们不会自动审查权限，也不要求将私有数据公开。[RO-Crate](https://www.researchobject.org/ro-crate/about_ro_crate)、[Quarto Python](https://quarto.org/docs/computations/python.html)

OpenDP 是差分隐私工具候选，但其参数、贡献限制、隐私预算与效用要按任务设计。不是加一个随机数就能得到隐私保证。罕见病小样本尤其不能假设任何噪声强度都保留研究价值。[OpenDP 文档](https://docs.opendp.org/en/stable/)

首期只开放固定输出格式；自由文本、原图、细粒度中间量一律隔离。Presidio 等识别工具可做辅助扫描，但不能将“没检测到姓名”视为匿名化成功。连续查询、差分攻击、模型参数和日志同样是出口。

**不丢失太多信息的关键**：尽可能保留节点内高精度原始信息，在获准环境内进行需要的复杂分析，只释放经过约定检查的结果。不是先永久粗化所有资料。若某项分析确实需要更宽的数据范围，应重新申请，不由 AI 悄悄扩大。

### M11 审计与标准：业务回执和运维日志分开

PostgreSQL 保存许可、任务、交付等业务事实及版本；OpenTelemetry 负责运行关联、延迟、失败定位。OTel 不是不可篡改账本，采集请求体/模型上下文还会引入隐私风险，默认只记录必要标识。[OpenTelemetry 安全](https://opentelemetry.io/docs/security/)

研究审计可用追加事件、内容摘要、签名与独立保管的回执提高可核对性；数据库触发器或单点哈希链不能防止掌握整台服务器的管理员重写全部历史。原型不宣称解决恶意托管者或节点串谋。

医疗交换优先 FHIR；罕见病的表型与时间线可考虑 GA4GH Phenopackets，不强行把所有细节压进单一研究表。[Phenopackets](https://www.ga4gh.org/product/phenopackets/)

**区块链不是首期必需模块。**它不能判断病历真实性、研究是否有偏倚，也不能召回已下载数据。未来仅在确有多方独立见证需求时比较链上承诺与更简单的签名回执；不把健康原文、个体可识别元数据或许可全文上公链。

## 5. PTDS 到底保留什么

检查边界是 2026-10-17 患者版与合成病例交接包，不是对 PTDS 所有当前分支或部署作审计。包声明未合并、`clinical_validation=false`；本轮未运行其测试、未打开真实数据库。

| PTDS 能力 | 本轮证据 | 处理建议 |
| --- | --- | --- |
| 个人观察、病程时间线、来源、修订、就诊摘要 | patient_observations.py、patient_server.py 及交接说明 | 保留为可选患者端；与新网络通过适配器连接 |
| 本地授权、撤销、到期、读拒绝审计 | vendor/app/cluster.py 包含 grant_def、grant_event、access_record 与有限投影 | 复用语义和用例；不能直接等同分布式协议 |
| 导出与撤销标记 | patient_server.py 的 exports/requests/records | 借鉴幂等与状态；不能据撤销标记声称外部副本已删除 |
| 按当时可知回放 | active() 当前取最新 revision 后再按时间过滤；缺失/不可解析 available_at 未直接排除 | 存在历史版本/可知性审查点；先构造回归用例，不直接作为研究时间视图 |
| OCR/设备/疾病规则 | 包中有适配与规则，交接验收边界有限 | 单独验证；不将临床结论能力带入第一轮合成网络 |

来源：交接说明（原始本机材料未随公开包分发）、授权模块（原始本机材料未随公开包分发）、时间视图实现（原始本机材料未随公开包分发）、患者服务（原始本机材料未随公开包分发）。

结论是**降低耦合，而不是丢掉已有工作**：研究网络不强制使用 PTDS；PTDS 不承担所有网络角色；将来其他患者应用也应能通过同一受控接口参与。

## 6. 哪些很像，但不作为首选基础

| 项目 | 适合借鉴的点 | 当前限制与处理 |
| --- | --- | --- |
| MIDATA | 个人数据控制、consent、研究参与 | 最接近综合产品候选之一；先验证治理可配置性与中文患者体验 |
| Open Humans | 公民自研究、群体研究、个人授权 | 保留产品范式；官方 Personal Data Notebooks 页面明确项目已结束，不能当作现成在线功能 |
| Fasten OnPrem | 自托管个人/家庭病历 | 仓库已归档；README 明确开源 OnPrem 不直接连医疗机构，不等同商业 Fasten Connect |
| PySyft/SyftBox | 数据持有者批准研究、对等协作 | 必须按当前具体子项目/版本评估，不能拼接不同代文档 |
| Solid | 数据舱和托管选择 | 适合长期主权实验，不直接补齐医疗标准与研究方法 |

证据：[Open Humans 项目结束页](https://www.openhumans.org/activity/personal-data-notebooks/)、[Fasten 官方仓库](https://github.com/fastenhealth/fasten-onprem)。不因一页说明过时就断言整个组织停止；这里只排除未经验证的具体运行依赖。

## 7. 最小组合与长期组合要分开

**首期核心闭环候选：Keycloak + OPA + PostgreSQL + vantage6 + LangGraph 库 + 薄协作/节点/出口适配层。**节点暂存结构化合成数据，固定算法直接执行；报告以 RO-Crate 结构组织，Quarto 在构建时使用。两个数据节点独立进程/容器，不需要每名虚构参与者一整台服务器。

这仍不是“零成本小脚本”。容器、网络隔离、身份与输出检查都需维护；若资源不足，先做离线契约测试，但必须明确那不算完成多人分布式闭环。

后续按需要增加：Medplum/FHIR、ODK、OCR、CARP、OHDSI/OMOP，或用 DataSHIELD 替换某类统计任务后端。**不是把 MIDATA、Medplum、Solid 三套个人数据平台，或 DataSHIELD、vantage6、PySyft 三套计算后端全部同时装上。**

首期的去中心化范围：数据按节点保管、数据方可拒绝执行、资源方独立接受支持、许可可核对。身份发行与任务协调仍有单点；单机多容器不能证明跨机构独立控制、完全 P2P 或抗恶意运营者。

## 8. 暂定架构决定与改选触发条件

| 决定 | 状态 | 理由 | 何时改选 |
| --- | --- | --- | --- |
| ADR-01 PTDS 可选适配，不做网络核心 | 建议 | 避免将疾病/单机语义扩成全网假设 | PTDS 后续有独立验证的网络接口时重新评估 |
| ADR-02 核心闭环先不依赖完整 FHIR/OMOP | 建议 | 先验证许可与执行的真实约束 | 明确医疗研究与数据交换用例后接 Medplum/OHDSI |
| ADR-03 Keycloak 与 OPA 分工 | 建议 | 身份与用途许可不能混同 | 若全栈决定依赖 Medplum，可比较原生身份以减少组件 |
| ADR-04 vantage6 作首个合成执行后端 | 建议 | 固定 Python 算法、易对接现有工作 | 若方法完全落在 DataSHIELD 支持集内，优先对跑其隐私/维护优势 |
| ADR-05 授权与交付以业务库为真源 | 建议 | 防止 AI/调度框架各自形成矛盾状态 | 跨运营者时增加签名回执与权威归属规则，而非复制一份中心总授权 |
| ADR-06 不引入区块链与任意代码执行 | 建议 | 首期不需要其复杂度；避免错误安全承诺 | 有明确见证或高级研究需求并另行审查后再议 |

## 9. 本轮核验与未验证项

已做：需求文档对照、本地工具/源码账本查询、PTDS 包内指定代码只读复核、官方文档与 GitHub 元数据核验。没有安装、运行候选组合、调用真实模型进行研究、创建真实参与者、访问真实病历或发布成果。

部分仓库快照（UTC；是核验时值，不是固定部署版本）：

| 仓库 | 许可元数据 | 归档 | 最近 push / 标记 |
| --- | --- | --- | --- |
| medplum/medplum | Apache-2.0 | 否 | 2026-10-17；main SHA cd49207b9882ecb5f4413b95f28ea9ee9e3a1090 |
| MIDATAcooperative/open-midata-server | GPL-3.0 | 否 | 2026-04-28；main SHA 34c8e76f99a3ed04eb070f97c9d45dfedab2a81b |
| OpenHumans/open-humans | MIT | 否 | 2025-02-21 |
| fastenhealth/fasten-onprem | GPL-3.0 | 是 | 官方页面显示 2026-07-18 归档 |
| OpenMined/PySyft | Apache-2.0 | 否 | 2026-10-16；默认分支 dev，新旧架构有断点 |
| vantage6/vantage6 | Apache-2.0 | 否 | 2026-10-08；最新非预发布 4.15.2 |
| open-policy-agent/opa | Apache-2.0 | 否 | 2026-10-17 |
| langchain-ai/langgraph | MIT | 否 | 2026-10-18 |
| carp-dk/carp.sensing-flutter | MIT | 否 | 2026-10-15 |
| RADAR-base/RADAR-Kubernetes | Apache-2.0 | 否 | 2026-10-06 |

按工具 intake 规则，这些仍是 `not_integrated_candidate` / `not_integrated_reference`，`evidence_status=not_run`（针对本研究网络）。源码存在和 README 能力不等于“已验证可复用”。后续必须补固定 commit/digest、依赖锁、实际模块调用、测试回执及维护成本，再决定正式采用。不修改全局注册表以制造“已集成”状态。

许可只作组件识别；仓库许可、模型权重、术语库与云服务条件不能混为一谈。本轮不对再分发/商用作法律结论，个人合成研究也不因尚未做全面许可审计而停止候选比较。

## 10. 还需明确的决定

- 接受首期“中心协调、节点独立授权”的边界，还是要求先证明跨运营者/身份发行者独立？本计划暂按前者作可逆建议。
- 开发者主要熟悉 Python、TypeScript 还是 R/Java？这可能改变 Medplum、HAPI 与 DataSHIELD 的实际成本排序。
- 首个真实研究问题确定后，再比较分析后端；目前不要将合成示范的算法选型永久固定。
- 何种条件必须由指定复核者检查，取决于各方约定；平台安全执行与适用法律要求不能因此取消。
- 真实数据阶段的托管、合规、伦理、未成年人代理授权和安全责任需另行明确。此报告不是上线许可。

## 2026-10-18 20:18:17 | Codex

- 意图：按用户要求逐模块寻找最适合候选，复核是否应继续以 PTDS 为中心。
- 决策：新建选型研究文档；保留 PRD v0.1/v0.2，不将建议改写成确认需求。
- 理由：多个专业组件可减少自建，但没有证据表明一个成品满足整套治理与研究目标。
- 证据：本地交接源码、既有接口/复核记录、官方文档与公开仓库实时核验；本轮运行验证未做。
- 范围：仅研究与计划；不修改 PTDS、不接真实数据、不部署、不公开发布。


## 2026-10-22 10:42:51 | Codex | 平台依赖与版本解释修订

- Action：追加全模块 Windows/WSL/Linux 核查的入口和关键更正，不覆盖旧调研快照。
- Files：本文件；[去中心化 AI 辅助真实世界研究网络——全模块平台依赖与部署边界核查 v0.1](<去中心化 AI 辅助真实世界研究网络——全模块平台依赖与部署边界核查 v0.1.md>)；[去中心化 AI 辅助真实世界研究网络——合成数据最小原型实施计划 v0.2](<去中心化 AI 辅助真实世界研究网络——合成数据最小原型实施计划 v0.2.md>)。
- Summary：候选项目是否适合 Windows 必须按组件、版本、客户端/服务端和部署方式判断，不能仅按语言或有无 Docker 示例判断。
- Evidence：2026-10-22 官方部署说明、发行资产和固定源码核查；未在本机安装/运行组合。
- Authority：仅文档修订；无产品代码、环境、服务或真实数据变更。
- Tool：Codex，经 Obsidian MCP 追加；具体运行模型版本未独立核实。Timezone：Asia/Shanghai。

### 对旧正文的限定与更正

1. **PTDS 定位**：第 5/7/8 节“可选入口”等旧建议已由实施计划 v0.2 修订为“首期个人研究节点”；这是应用层定位，不代表 PTDS 承担身份、全网调度、统计方法与全部隐私能力。
2. **vantage6 版本**：旧稿“最新非预发布为 4.15.2”不够准确。本次核查 GitHub latest 指向 4.15.2，同时 releases 存在非预发布 5.0.3；不能把指针当作全部版本线结论。4.15.2 是 Docker 路线，5.x 当前文档要求 Kubernetes；必须按锁定版本读取文档。
3. **不需要 WSL 的重要候选**：Keycloak、OPA、HADES 的 Windows 路径，以及 Prefect、Temporal 本地开发服务器，均不可直接归类为必须 Linux。库级 LangGraph/PydanticAI 与完整服务部署分开。
4. **优先按 Linux 执行环境评估**：vantage6 实际计算节点、ODK Central、Medplum 容器全栈、RADAR-Kubernetes、Broadsea、DataSHIELD 服务端组合、Arachne；其中“需要 Linux 环境”不等于每位参与者本机都必须 WSL。
5. **保留待验证**：Cerbos Windows 原生、PySyft 各代部署、Solid Windows 存储/权限、Beiwe 在现代 WSL2 中的行为，均不承诺已兼容。
6. **不把设备问题混成 WSL 问题**：macOS Vision/iOS 能力、穿戴设备权限和字段到原件定位，需要对应平台或适配器；安装 WSL 不自动解决。
7. **组件集以实施计划 v0.2 为准**：本稿较早的 PostgreSQL/LangGraph 等最小组合建议，不再被理解成首期必装清单。新平台笔记是部署参考，不是新增集成授权。

完整的 11 模块矩阵、较早备选、PTDS 公开快照/定制实现区分、建议路线和 ENV-01—ENV-08 见平台依赖笔记。产品测试与临床验证状态不因文档核查发生变化。

来源：[vantage6 4.15.2](https://github.com/vantage6/vantage6/releases/tag/version/4.15.2)、[vantage6 5.0.3](https://github.com/vantage6/vantage6/releases/tag/version/5.0.3)、[4.15.2 固定运行要求](https://github.com/vantage6/vantage6/blob/version/4.15.2/docs/common/requirements-node-server.rst)、[5.x 当前运行要求](https://docs.vantage6.ai/en/main/node/requirements.html)。其余逐项官方依据收录在平台依赖笔记。
