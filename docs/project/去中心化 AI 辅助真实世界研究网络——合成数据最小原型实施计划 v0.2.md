> 公开整理副本（2026-10-23，Codex）：保留原有结论、日期和署名；本机路径与私有材料链接已移除。历史的 PASS/NOT_RUN 仅适用于文中注明的构建和日期；不表示本次公开源码包已在新环境完成端到端复现。

# 去中心化 AI 辅助真实世界研究网络——合成数据最小原型实施计划 v0.2

> 实施交接：按本文工作包逐项执行、逐项保留证据。本文是计划，不是执行授权；未安装、启动、集成或运行本文设计的原型。执行时使用适用的 executing-plans 工作流，不自动创建线程、派发任务、提交或推送代码。

**Goal / 目标：**以 PTDS 为个人研究节点，使用完全合成的数据，验证多人提出问题、条件授权、资源支持、受控计算、撤回、结果放行和复核的完整闭环。

**Architecture / 架构：**PTDS 保留个人数据、版本、来源、状态解释及已有本地授权；新增节点研究适配层和薄协作服务。两个受信执行域承载彼此隔离的个人节点，研究者只取得经过放行的结果。首期是单机上的多进程/容器合成实验，不是跨运营者生产网络，也不保证对宿主机管理员保密。

**Tech Stack / 建议技术：**固定提交 PTDS、Python、SQLite；集成阶段接入 Keycloak、OPA、vantage6；研究助手先用可替换测试后端；RO-Crate/Quarto 为报告集成候选。Medplum、OHDSI、DataSHIELD、LangGraph、OpenDP 等按后续明确缺口进入，不全部部署。

编制：Codex；起草时间：2026-10-19 23:56:02；复核更新时间：2026-10-20 00:04:45（Asia/Shanghai）。状态：实施前评审稿。模型具体版本未独立核实。文件名沿用起草日期。

---

## 0. 基线、变更与阅读方法

需求基线：产品需求文档 v0.2（原始本机材料未随公开包分发）；历史实施方案：实施计划 v0.1（原始本机材料未随公开包分发）。旧版正文保留，本版替代其技术路线，不追溯修改历史结论。

| 项目 | v0.1 | v0.2 |
| --- | --- | --- |
| PTDS 定位 | 后续可选导出入口 | 首期必须实际使用的个人研究节点 |
| 个人存储 | 独立合成数据源，未来再接 PTDS | PTDS 原生导入、持久化、版本与来源为真源 |
| 授权 | 新协作层许可 | 保留原生对象授权；节点新增研究许可，协议与许可不能混为一张全局通行证 |
| 技术栈 | 同时引入较多服务 | 先真实 PTDS 加薄适配，再验证身份、策略和联邦执行；非必要服务延后 |
| 节点含义 | 两个数据节点 | 24 个逻辑个人节点、2 个受信执行域；个人授权与机器数分开 |
| 验收 | T-01—T-26 | 全部继承，再增加 T-27—T-40 的 PTDS/接口/泄露反例 |
| AI | 受限 Agent 工作流 | 保留星灵解释边界；研究 Agent 独立适配，测试替身与真实模型分开报告 |

证据标签：**F 已核实事实**（固定源码/现有文档），**C 用户已确认**，**S 技术建议**，**Q 待决**。除明确 C/F 的内容，接口、人数、阈值、里程碑和目录均是 S，不代表用户批准具体工具或运维成本。

## 1. 已确认需求与不做的事

### 1.1 已确认 C

- C-01：终点是让缺乏研究的问题获得可靠答案，人人能借助 AI 参与研究、控制自己的数据是实现方式。
- C-02：研究者不必是数据所有者；多个个人可以分别授予有限权限。
- C-03：数据提供者决定授权条件；资源提供者决定支持哪些问题，不能用资源承诺代替数据许可。
- C-04：过程、结果是否公开及何时公开，由相关各方事先约定；平台不统一强制公开。
- C-05：质量标准是参考；是否请专业人员、团队或工具复核由各方选择。具体已接受的复核条件须执行。
- C-06：本轮以 PTDS 为个人研究节点，先以合成数据验证多人授权研究闭环。
- C-07：本轮只更新计划；实际开发、安装、服务启动、模型调用、部署、公开发布不是本轮动作。

### 1.2 首期排除

真实病历、去名后的真实数据、真实个人账户、真实设备、真实患者招募、真实机构身份互认、互联网公开服务、收费资源调用、自动发信/发帖、临床诊断/治疗建议、任意 Agent 生成代码、任意 SQL、真实因果结论均排除。

不把合成数据标志当内容扫描器：数据只能来自审阅过的固定夹具及其哈希白名单，不开放任意文件上传后勾选“SYNTHETIC”。真实模型即便只处理合成数据，也需另行确定服务、发送范围和费用。

### 1.3 待决 Q

| 编号 | 问题 | 未决定时的安全默认 |
| --- | --- | --- |
| Q-01 | 是否进入开发、由谁维护 | 停留在计划；无安装和运行 |
| Q-02 | Windows/WSL/Linux/macOS 的实际执行环境 | 先只读检查；不得默认公开 PTDS 支持 Windows |
| Q-03 | CPU/RAM/磁盘及常驻服务预算 | WP-00 测量和记录后再批准依赖组合 |
| Q-04 | 真实模型及许可 | 固定测试回答，标记 ai_live=not_run |
| Q-05 | 真实独立节点之间如何保护单人贡献 | 首期只证明受信合成执行域流程；不得迁入真实数据 |
| Q-06 | 未来治理、保留期限与法律基础 | 不扩展为真实研究；本计划不是伦理、隐私或法律审查 |

## 2. PTDS 固定基线与复用边界

### 2.1 已核实 F

公开来源为 [PTDS 固定快照](https://github.com/osszhaoke/sjia-mas-early-warning-platform/tree/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds)，commit 为 `822f94a70b3a406b6754d63cd6c7a132d9a44e10`，README 标为 `0.2.0-alpha.1` 开源候选快照而非发布 tag。团队代码 Apache-2.0，第三方许可单列。

- 原生 CSV 表头是 `code,value,unit,comparator,observed_at,observed_date,tz`；本地导入路径包括 `POST /api/torch/table`。保存验证、重复导入行为需在本原型复验。
- `cluster.py` 实现创建、撤销、过期/范围检查、分级投影和 READ/DENIED 留痕；`mcp_cluster.py` 是本机转发，不是联邦网络。
- `evidence_graph.py` 追踪计算、输入版本和来源；`evidence_pack.py` 的同算法重算不是独立科学验证。
- `starling.py` / `starling_ask.py` 主要解释已有事实，不自动授权和发起研究；公开配置默认关闭星灵、设备和手机网关。
- 演示启动参数默认是 `8790 / DEMO`，MCP 默认是 `8780 / LIVE_REAL`。禁止继承默认值；只接受显式合成实例绑定。
- 公开验证记录覆盖 9 项导入/持久化/页面检查，未完成独立、浏览器、真实设备和本地 AI 验收。公开树缺少 `evidence_pack.py` 引用的 `app/tools/run_tests.py`，不得声称全量上游测试可直接运行。
- 公开包未声明 Windows 支持，含 POSIX/平台相关依赖。此前患者版的 `patient_server.py` / `patient_observations.py` 不在本快照中，不能拼接两边测试数或把旧分支问题直接归到此版本。

### 2.2 直接复用、接入和新开发矩阵

“直接复用”指不重写原功能，仍需要配置、调用与回归测试；不等于无成本或已经适配。

| 模块 | 直接复用 PTDS/已有能力 | 接入其他开源项目 | 本期新开发 | 进入阶段 |
| --- | --- | --- | --- | --- |
| M-01 身份 | 个人实例映射，不把实例 key 当身份认证 | Keycloak 测试 realm；由服务端验证 issuer/audience/subject | 主体到节点的绑定、服务身份和权限入口 | G1 用替身；G2 真身份 |
| M-02 采集 | `core/startorch_table.py`、`startorch_outbox.py`、本地 CSV 保存 | 首期无；ODK/PaddleOCR/CARP 延后 | 合成夹具导入器、确认页与白名单 | G1 |
| M-03 数据空间 | PTDS 本地实例、原值/单位、修订链、来源 | 首期无；FHIR 需求出现再接 Medplum | 节点描述、研究内别名、时点视图适配 | G1 |
| M-04 授权 | 原生 ClusterGrant 继续管理原生对象，复用其追加事件/撤销模式 | OPA 作为策略决策器，不存权威许可 | ResearchGrant、条款协商、预授权规则、研究操作执行口 | G1/G2 |
| M-05 研究方案 | 状态卡可作为明确标注的派生变量，首期不依赖其临床规则 | 简单统计用 Python Decimal；OHDSI/HADES 延后 | 版本化方案、固定算法登记与独立答案 | G1 |
| M-06 知识证据 | `evidence_graph.py` 的本地来源链 | 固定公开证据包；Zotero/现有研究工具按需接入 | 研究来源索引、引用和访问作用域 | G2；在线检索另验 |
| M-07 AI 助手 | 星灵的解释、拒绝、引用和审计边界 | 模型接口可替换；LangGraph 在需要复杂持久工作流时接入 | 方案草拟、确认暂停点、受限工具、结构化结果解释 | G2 替身；真实模型另验 |
| M-08 资源调度 | 无完整多人资源业务可直接复用 | vantage6 的任务分发与状态机制 | ResourceCommitment、配额和取消、任务适配 | G2/G3 |
| M-09 多节点计算 | PTDS 作为数据节点，不把 MCP 当联邦层 | G3 主选 vantage6；DataSHIELD 仅作为停机改选候选 | 数据视图、固定算法、贡献去重、节点端拦截 | G2 本地后端；G3 真后端 |
| M-10 输出与隐私 | 本地分级投影参考；现有 deid 仅轻量文本处理 | RO-Crate/Quarto 做产物组织；OpenDP 后续按方法评估 | 节点出口、研究出口、查询历史、模拟交付与义务 | G2/G3 |
| M-11 审计复现 | 观测、运行、授权记录和版本指纹 | SQLite 做新业务事件；不因审计即引入区块链 | 跨节点回执、访问控制、独立数值对账 | G1—G3 |

原生 `ClusterGrant` 不原样承载全部研究语义：它的对象/卡片/披露枚举有限，不能把任意研究数据伪装成 VITALS。新增 `ResearchGrant` 使用独立命名空间 `RG-*`，它是个人节点上研究许可的唯一权威事实；协调端只保存引用和有版本的副本。OPA 是纯决策器，不能成为第二份同意事实真源。

若某项研究访问仍穿过一个原生受限资源接口，必须同时满足该资源原生许可与 ResearchGrant；二者属于不同资源层的约束，不相互扩大权限。原生 `G-*` 许可单独存在时不得开启 `/research/*`。

## 3. 原型部署、信任和数据路径

### 3.1 节点与执行域

建议使用 24 个逻辑个人节点，每个有自己的 PTDS 数据根目录、节点标识、研究许可库和访问作用域。可以由两个进程组/执行域承载，不要求启动 24 台机器。跨人映射由服务端受控配置确定，不接受客户端随意提交目录或实例 key。

两个执行域各承载 12 个个人节点。每个人明确授权自己的节点适配层把任务所需最小投影交给指定受信执行域内的固定算法；该域可能看到单人投影。这是一个必须展示并单独授权的信任前提，不是匿名化，也不是“机器永远看不到明细”。研究者、协作服务、普通 AI 助手不能直接取得这些投影。

首期不模拟“一个人一台机器返回一个均值就安全”。若部署成真正单人远程节点，单人统计不得直接交协调端；需要另行设计安全聚合/MPC/受信执行或明确的受信受众授权，并重新评审威胁模型。

```mermaid
flowchart TB
    UI[合成参与者界面] --> ID[身份验证]
    UI --> C[协作服务：方案、条款、资源、任务]
    AI[研究助手：固定替身或另行获准模型] -->|有限工具| C
    C --> OPA[OPA 条件决策]
    C --> S[本地执行后端或 vantage6]
    S --> W1[受信执行域一]
    S --> W2[受信执行域二]
    subgraph A[个人节点组一：12 个独立作用域]
        P1[PTDS 合成实例] --> N1[研究许可与时点视图适配]
    end
    subgraph B[个人节点组二：12 个独立作用域]
        P2[PTDS 合成实例] --> N2[研究许可与时点视图适配]
    end
    N1 -->|逐人校验后任务专属投影| W1
    N2 -->|逐人校验后任务专属投影| W2
    W1 --> G1[域内聚合与出口检查]
    W2 --> G2[域内聚合与出口检查]
    G1 -->|仅获准统计| Q[受限汇总区]
    G2 -->|仅获准统计| Q
    Q --> R[最终放行：许可、受众、复核、查询历史]
    R --> D[本地模拟受众与交付回执]
```

图使用默认中性色，无品牌或风险颜色编码。箭头不表示现有集成已经存在。每个实际跨边界通道，包括日志、错误、缓存、模型上下文、贡献计数和发现接口，都要纳入检查。

### 3.2 单一真源分工

| 事实 | 权威保存位置 | 协作端可见内容 |
| --- | --- | --- |
| 个人观测、修订、来源 | 对应 PTDS 实例 | 获准的字段目录和受限引用，不含原始值 |
| 研究许可、撤回、revision | 对应个人节点研究许可库 | 与权限匹配的回执/状态副本 |
| 方案、协议、资源接受 | 协作服务事务库 | 依协议权限可见 |
| 策略判定 | OPA 计算结果及输入事实版本 | 决策、原因码；不是许可本身 |
| 执行 attempt 与受控产物 | 执行域任务库/隔离区 | 状态和获准统计；无任意文件路径 |
| 发布/交付事实 | 唯一 ReleaseAuthority 的交付账本 | 指定受众可见的材料和回执 |

首期协作状态可用单写入服务加 SQLite 事务，不再额外要求业务 PostgreSQL；外部框架自带的数据库按固定版本需要配置，不能把两者混为一项。多写入者或跨主机高可用需求出现再评估 PostgreSQL。

### 3.3 不可绕过的执行规则

1. PTDS 原服务保留在私有进程/网络边界内。`X-PTDS: 1` 不是用户身份认证，不能原样公开到互联网或发给研究者。
2. 节点适配器校验可信调用者、研究许可、方案摘要、算法摘要、执行域、时间窗和字段；不得接受自由 SQL、任意绝对路径或全库挂载。
3. 固定算法只看到有权限的任务投影；失效、缺失或无法确认授权时不创建投影。投影和算法日志的访问权限同样受约束。
4. 算法注册采用固定内容摘要和输入/输出 Schema；容器不是万能沙箱。输出、stdout/stderr 和异常必须在域内处理，不能由框架先自动上传再补审查。
5. 研究者没有 vantage6 管理、任意任务提交或原始结果库直读权限；跨后端切换不改变授权和放行契约。
6. 对当前研究的实际贡献成员和每个源版本做受限留痕；公开清单不得暴露个人节点、身份或可枚举的低熵个人数据哈希。

## 4. 完整流程与状态机

### 4.1 成功路径

1. 研究者提出问题；AI/替身草拟结构化方案；研究者确认版本和分析性质，系统不自动启动。
2. 仅在允许被发现/被邀请的合成节点目录中创建申请，不从未授权病情筛选或泄露名单。
3. 数据方自动规则匹配或人工接受条款；无法验证条件为 PENDING，反提案升版，各相关方接受同一协议摘要。
4. 资源方决定接受该协议、节点、算法和配额；资源接受不授予任何个人数据权。
5. 生成冻结的研究执行清单；每个个人节点在读前重新验证自身许可并生成有截止时点的最小投影。
6. 两个执行域分别做主体级统计，经过本域出口检查；汇总器按权重合并，不直接平均节点均值。
7. 结果先隔离。需要复核的条件在约定阶段检查；复核者只得到独立获准材料。
8. 最终放行检查最新许可、实际贡献、研究/结果摘要、受众、查询历史及履约条件；进入本地模拟受众。
9. 数据方能查看自己是否被使用、使用了哪个版本及相关结果；披露范围仍按协议，不默认公开其他人的身份。
10. 生成有限访问的复现包、交付回执和更正链。

### 4.2 分开的状态对象

| 对象 | 状态建议 | 关键规则 |
| --- | --- | --- |
| Invitation | CREATED / SENT / DELIVERY_UNKNOWN / RESPONDED / EXPIRED_NO_RESPONSE | 未回复不等于拒绝，发送成功不等于送达 |
| AccessRequest | PENDING / COUNTERPROPOSED / APPROVED / DECLINED / CANCELLED | 批准申请仍须生成准确范围的有效许可 |
| ResearchGrant | ACTIVE / REVOKED / EXPIRED / SUPERSEDED | 许可 revision 只增；扩大范围需新的明确同意 |
| PreauthorizationRule | ENABLED / DISABLED | 停用规则不等于撤销过去已发的许可 |
| Task | DRAFT / WAITING / READY / RUNNING / QUARANTINED / COMPLETED / FAILED / CANCELLED / UNKNOWN | 算完不等于可交付；超时不是零结果 |
| NodeStop | REQUESTED / STOPPED / UNKNOWN_STOP | 离线不得报全网停止成功 |
| Release | QUARANTINED / PREPARED / COMMITTED / BLOCKED / EXPIRED | 唯一放行权威，提交前不可见 |
| Delivery | PENDING / DELIVERED / FAILED / UNKNOWN | 固定 delivery_id 查询，未知时不盲目重发 |
| Obligation | PENDING / FULFILLED_SIMULATED / OVERDUE / DISPUTED | 公开义务须有材料、责任人、期限；不得以违规为由自动泄露数据 |

拒绝参与、技术访问 DENIED、失访、缺测、未回应、主动撤回分别编码。拒绝理由可空；只保存经允许的必要过程元数据。测试可比较已知合成选择机制，但真实研究不能为了“纠正偏倚”强行收集拒绝者健康信息。拒绝/参与计数自身也要走披露规则。

### 4.3 撤回与交付竞争：可实现的首期语义

不能仅写“放行前再检查一次”就认为消除了竞态，也不能假设各节点有全局时钟。

- 每个节点许可库用事务递增 revision。撤回一旦在该节点提交，该节点不再发新读许可或新放行准备令牌。
- 节点读前、计算阶段边界、域内出口前、最终放行准备时分别校验。运行中撤回标记受影响 attempt 与结果为隔离，并尽力停止；没有停止回执就是 UNKNOWN_STOP。
- S：首期使用一个协调进程中的 ReleaseAuthority 做唯一交付账本，以追加事件的事务顺序定义“交付”和“全局撤回生效”的先后。个人节点仍是许可权威；ReleaseAuthority 只排序指定结果的消费/撤回屏障，不可发新许可或改权限。
- 准备阶段向实际贡献的每个节点申请短期单次 ReleasePermit，绑定 grant revision、result hash、audience、expiry；节点本地记录该准备项。任一失败/超时就不交付。
- 撤回请求先让本地停止；同时向 ReleaseAuthority 注册 barrier 并取得回执。在 barrier 提交前若已有 release commit，按已提交交付处理；barrier 先提交则任何旧 permit 不得消费。界面分别显示 local_revoked 和 release_barrier_ack，断连显示全局待确认，不承诺瞬时全网生效。
- `COMMITTED` 是给指定受众建立访问权的线性化点；本地模拟受众只能从该账本读已提交材料，不能提前访问临时文件。超时按 delivery_id 查账，不生成新 ID 重交。
- ReleaseAuthority 不可用、节点无法准备、permit 过期、revocation barrier 未对账，均不启动新的放行。已有 commit 不能被倒写为未发生。
- 已交付后的副本无法保证召回；记录停止后续使用、受众通知和更正/撤回义务，不显示“所有副本已删除”。

以上是受信实验的时序契约，不是跨恶意运营者共识协议。真实跨域网络需另行设计故障恢复、许可证明、身份互认和可用性；没有通过该设计不得扩大安全声明。

## 5. 接口契约 v0.2（全部为待开发，除明确原生接口）

### 5.1 通用信封和错误

协议版本 `rwe-lab/0.2`；时间为带时区 RFC3339，服务端使用可注入测试时钟。写操作要求 `Idempotency-Key` 与 `expected_revision`；同键同规范化内容返回同结果，同键不同内容返回 409。幂等作用域包含调用者、端点和资源，不能串人复用。

主体来自服务端验证的身份，不从 JSON 中 `actor_id` 自报决定。令牌校验 issuer、audience、过期及服务主体；Bearer 凭证不得写日志。OPA 返回 `ALLOW / DENY / PENDING`，它的异常不能降级为允许。

错误信封：`schema_version, request_id, decision, reason_code, retryable, current_revision?`。未授权资源对外统一隐藏存在性；内部审计可保存更细原因。400 为结构错误，401 未认证，403 已认证但禁止，409 版本/幂等冲突，422 条件/语义不满足，503 事实权威不可用。对猜测他人资源的查找不返回可辨别身份的原因。

### 5.2 最小数据对象

| 对象 | 必需字段 | 约束 |
| --- | --- | --- |
| NodeDescriptor | node_id、protocol_version、ptds_commit、schema_digest、synthetic_only、capabilities、authority_ref | 无真实目录、原始数据值或全体主体名单 |
| ResearchProtocol | study_id、revision、question、analysis_kind、population_rule、variables、time_window、as_of、algorithm_id/digest、output_schema、missing_rule | 修改问题/算法/时间/输出须升版；as_of 和观察窗不是同一字段 |
| Agreement | agreement_id、revision、parties、protocol_hash、operations、materials_audiences、obligations、accepted_receipts | 同一材料公开/内部条件冲突不得自动取并集 |
| ResearchGrant | grant_id、node_id、owner_ref、requester_ref、executor_ref、protocol_hash、agreement_hash、operations、fields、time/as_of、validity、revision、state | 节点权威；无隐含导出/训练/再授权权 |
| ResourceCommitment | commitment_id、provider_ref、protocol_hash、agreement_hash、executor_ref、algorithm_digest、quota、expires_at、revision | 支持撤回；修改预算/付费后端不能由 Agent 偷换 |
| DataViewManifest | view_id、node_id、snapshot_id、grant_revision、fields、temporal_mode、as_of、mapping_version、input_refs、digest | 详细 input_refs 仅节点/获准执行域可见；全量读禁止 |
| ExecutionManifest | task_id、attempt_id、logical_run_key、protocol/agreement_hash、grant_refs、resource_ref、algorithm_digest、parameters、output_schema | manifest 固定后不可改输入；新 attempt 不等于新逻辑贡献 |
| ResultEnvelope | result_id、task_id、attempt_id、schema_id、payload、unit、contributor_count、restricted_lineage_ref、gate_state、digest | 自由文本/多余字段拒绝；计数同样敏感 |
| ReleasePermit | permit_id、node_id、grant_revision、result_hash、audience_hash、expires_at、single_use | 只允许指定结果/受众；消费或撤回后不可重用 |
| DeliveryReceipt | delivery_id、release_commit_seq、result_hash、audience_ref、state、delivered_at、correction_of | 同一 ID 查询恢复；不伪造失败/成功 |
| AuditEvent | event_id、scope、actor_ref、object_ref、revision、kind、at、correlation_id、reason_code | 不默认含数据值、提示全文、文件路径或认证信息 |

标准操作建议：`discover`、`invite`、`compute`、`project_to_executor`、`view_summary`、`view_detail`、`export_detail`、`review`、`release_to_audience`。各自授予；允许 compute 不自动允许 project_to_executor 到任何第三方、明细查看、模型训练或转授。

### 5.3 接口清单

路径以新协作/节点适配服务为根，不能误认为 PTDS 或 vantage6 已有同名接口。

| ID / 接口 | 调用者 → 接收者 | 输入要点 → 输出 | 必须阻断 |
| --- | --- | --- | --- |
| I-01 `GET /rwe/v1/node` | 已验证服务 → 节点 | 空 → NodeDescriptor | 非合成实例、错误 commit、信息过量 |
| I-02 `POST /lab/v1/imports` | 合成数据方 → 节点 | fixture_id/hash、确认记录 → PTDS 导入回执 | 任意文件路径、未确认、非白名单哈希 |
| I-03 `POST /rwe/v1/protocols` | 研究者 → 协作 | 方案 → 不可变 revision/hash | AI 自称已批准、未定义算法 |
| I-04 `POST /rwe/v1/access-requests` | 研究者 → 协作/节点 | 方案/协议引用、受限邀请目标 → 申请 | 无发现/邀请许可、扩大受众 |
| I-05 `POST /rwe/v1/requests/{id}/decisions` | 数据方/受托自动规则 → 自己节点 | APPROVE/DECLINE/COUNTERPROPOSE、条款摘要 → 决定及 RG 引用 | 冒名、过期 revision、理由必填 |
| I-06 `POST /rwe/v1/grants/{id}/revoke` | 数据方 → 自己节点 | expected_revision、影响范围 → 本地状态/屏障状态 | 将已收请求冒充所有节点已停止 |
| I-07 `POST /rwe/v1/resource-commitments` | 资源方 → 协作 | 精确协议、执行域、配额 → 承诺 | 自动扩额、隐含数据许可 |
| I-08 `POST /rwe/v1/tasks` | 获准研究者 → 协作 | 固定 manifest → task/WAITING/READY | 仅有资源无数据许可、条款冲突 |
| I-09 `POST /rwe/v1/views/prepare` | 受限执行服务 → 节点 | task、grant_ref/revision、as_of → 不透明 view_handle/manifest | SQL、任意字段、未来修订、未知当时可用性 |
| I-10 `POST /rwe/v1/executions` | 协调适配器 → 指定执行域 | manifest/handles → attempt 回执 | 任意代码、全库挂载、错误执行身份 |
| I-11 `POST /rwe/v1/contributions` | 执行域 → 汇总隔离区 | 已过域内门的 ResultEnvelope → QUARANTINED 回执 | 单人统计、超范围值、重复贡献、日志夹带 |
| I-12 `POST /rwe/v1/reviews` | 获准复核者 → 协作 | 指定材料摘要/意见 → ReviewRecord | 未获明细权、受邀即完成、复核旧版冒充新版 |
| I-13 `POST /rwe/v1/releases/prepare` | 放行服务 → 贡献节点 | result/audience hash → 单次 permit | 撤回、事实不新鲜、不同受众 |
| I-14 `POST /rwe/v1/releases/commit` | 获准放行服务 → ReleaseAuthority | permits、结果、受众、查询账本版本 → commit/delivery_id | barrier 先到、许可过期、重复消费 |
| I-15 `GET /rwe/v1/deliveries/{id}` | 相关受众/责任人 → 交付服务 | ID → 状态/已获准材料 | 他人回执、隔离产物、猜 ID 泄露 |
| I-16 `GET /rwe/v1/audit` | 个人/研究责任人 → 权限过滤审计 | scope/cursor → 最少必要事件 | 跨人搜索、原始数据或凭证进入日志 |

原生接入：导入器在受信节点内部调用 PTDS `POST /api/torch/table?key=<显式合成实例>&nature=SYNTHETIC&request_id=CSV-<受控ID>`，发送规定表头 CSV；具体返回字段由 WP-00 固定源码契约测试确认，不能假装接口已经跑通。研究时点视图暂无已验证的通用原生远程接口，需通过本地受控适配器调用核心读取能力，禁止向研究者开放数据库查询。不得重新实现另一套与 PTDS 脱节的观测库来“凑通过”。

### 5.4 授权样例（仅示意，摘要占位不得执行）

```json
{
  "schema_version": "rwe-lab/0.2",
  "grant_id": "RG-SYN-01",
  "node_id": "PN-SYN-01",
  "owner_ref": "actor:synthetic-owner-01",
  "requester_ref": "actor:synthetic-researcher",
  "executor_ref": "worker:lab-odd",
  "protocol_hash": "UNBOUND_EXAMPLE_DO_NOT_EXECUTE",
  "agreement_hash": "UNBOUND_EXAMPLE_DO_NOT_EXECUTE",
  "operations": ["compute", "project_to_executor", "release_to_audience"],
  "fields": [{"code": "AST", "unit": "U/L"}],
  "time_window": {"start": "2026-10-01T00:00:00+08:00", "end_exclusive": "2026-10-07T00:00:00+08:00"},
  "as_of": "2026-10-07T12:00:00+08:00",
  "validity": {"not_before": "2026-10-19T00:00:00+08:00", "expires_at": "2026-10-21T00:00:00+08:00"},
  "conditions": {"algorithm_digest": "UNBOUND_EXAMPLE_DO_NOT_EXECUTE", "output_schema": "subject-mean-summary/1", "k_min_demo": 3},
  "materials_audiences": [{"material": "summary", "audience": "local-simulated-public"}],
  "revision": 1,
  "state": "ACTIVE",
  "synthetic_only": true
}
```

该样例必须按 JSON Schema 和语义约束补齐真实摘要/节点签发记录才可执行；示例日期也须替换为该次演练的实际导入截止点与许可有效期，不能照抄历史日期执行。外部来的一份同形 JSON 不是许可。许可签发、读取、撤回和放行均以节点/账本事实为准。

### 5.5 时间、版本、映射与缺失

- 保留 observed_at/observed_date、saved_at/recorded_at、available_at、revision、source_ref、source_kind/trust_tier。不能把 observed_at 当作当时可知时间。
- `AS_KNOWN`：先选截止时实际已存在/已可知的版本，再过滤观察窗。若 PTDS 原生没有独立 available_at，合成导入清单保存可审计旁挂元数据，以 observation_id + revision 绑定；不得猜测历史可用性。缺失时 PENDING/排除并记原因。
- `RETROSPECTIVE_COMPLETE`：可使用后来补齐记录，但必须显式指定并在报告标记，不与前者混合。
- 单位不认识、不等式值不能由简单均值算法直接当精确数值、必要记录缺失等都按方案预设规则处理，不能静默转换为零。
- 数据变更会改变视图摘要。重试同一冻结视图不变更输入；若采用新修订，生成新的 manifest/run version，必要时重新核对授权，不覆盖旧结果。

## 6. 合成夹具和独立答案

### 6.1 两种数据包，不混用

P0 是上游三次合成 CSV 的兼容性包，仅验证原生导入/重开，不拿其同算法 expected 当独立答案。P1 是本原型自行确定的纯数学夹具，24 名虚构主体，每人 6 次 AST 数值记录（单位 U/L，现有字典已出现该代码/单位）；它只测试数字通路，不声明任何医学分布或疾病意义。关闭或不展示该夹具的临床状态解释。

P1 定义：主体 i=1..24，时间 t=1..6，`value(i,t)=10*i+t`，观察时点为 2026-10-01 至 2026-10-06 每日 08:00+08:00。记录时间保留 PTDS 实际保存时间；合成 available_at 由受控导入事件绑定，不回填成观察日。基线 as_of 在全部基线记录实际保存/可用之后冻结，并写进该次运行清单，不能用历史观察日作为导入截止点。每人先取 6 次记录平均，得到 `10*i+3.5`；再计算授权主体均值。共 144 次观测不是 144 名参与者。

迟到/修订反例在冻结截止点之后追加，再比较截止前后视图。需要固定时钟的单元测试必须显式注入时钟并标注；真实 PTDS 集成测试不通过直接改库时间伪造“当时已知”。

| 组别 | 主体 | 行为 |
| --- | --- | --- |
| A | 1—4 | 条件自动许可，要求约定范围的模拟公开 |
| B | 5—8 | 只允许内部结果 |
| C | 9—12 | 人工协商，要求指定结果复核，复核前允许计算 |
| D | 13—16 | 明确拒绝，理由可空 |
| E | 17—20 | 不回应；另外有送达未知事件夹具 |
| F | 21—24 | 先许可后撤回 |

奇数主体在执行域一，偶数在执行域二。研究者、资源方和复核者另有独立合成身份。24 人只是工程夹具规模，不是统计样本量建议。

基础成功夹具单独授予最小邀请权限，仅允许向合成别名发申请，不授予健康字段查询。D 拒绝的是本次研究使用，不与是否允许收到邀请混淆；T-02 另设从未允许发现/邀请的目标。所有协作方预先明确同意本演练必要的最少流程元数据和保留范围，但不由此推定任何健康数据许可。

### 6.2 可手算的成功与撤回答案

公共模拟方案纳入 A/C/F（12 人），C 的结果复核完成后才放行。B 的条件不兼容，不可偷偷纳入；D/E 没有许可，不读取其研究数据。

| 场景 | 域一主体数/主体均值之和 | 域二主体数/主体均值之和 | 总数 | 总和 | 最终均值 U/L |
| --- | --- | --- | --- | --- | --- |
| A/C/F 全部有效 | 6 / 701 | 6 / 761 | 12 | 1462 | 731/6 ≈ 121.8333333333 |
| F 全部撤回后重新批准的新执行版本 | 4 / 254 | 4 / 294 | 8 | 548 | 68.5 |

计数与 Decimal 精确和必须完全一致；序列化为浮点的均值绝对误差 ≤1e-9 U/L。独立参考计算按上述公式/人工核对文档实现，不调用待测 PTDS 卡片、聚合函数或运行后输出反填 expected。

第二行是新的获准运行版本；不得通过对已放行结果做差、公开撤回前后细粒度数据来推断 F。重复查询规则仍要执行，这两个结果可在隔离测试空间分别验证数值，不代表可向同一研究者连续交付。

内部 B-only 方案每个执行域只有 2 人，在 `k_min_demo=3` 的局部出口规则下应被阻断；总人数 4 不足以覆盖局部泄露。另有不等人数域夹具验证加权合并，防止本例恰好两边等人数掩盖直接平均的错误。

### 6.3 必须有的反例包

未知单位、重复导入、迟到记录、后续修订、available_at 缺失、比较符值、未授权字段、错节点目录、非 SYNTHETIC 值、空数据、同一主体多实例别名、缺测、拒绝/未回复、撤回竞态、节点掉线、结果日志藏值、单人均值、分组差分、缓存/审计越权、提示注入、幂等冲突和交付未知。

全局真实去重不在本期；合成主体有受限稳定映射用于去重，研究内使用不同别名。报告不得把演示去重当作已经解决跨机构实体解析。

### 6.4 统计研究的后续边界

首期只证明描述性统计和授权流程，不回答鸡蛋/心血管或罕见病因果问题。后续可增加已知生成机制的零效应、主效应、交互、混杂、授权选择偏倚与缺失机制，用多次模拟评估偏差/覆盖/误报；不能要求小样本单次估计恰等于真实参数，也不能把该扩展冒充真实世界因果有效性。

Synthea 只在需要合成医疗交换数据时接入，不能自动提供上述因果真值；OHDSI 需在研究问题、映射和设计明确后单独验收。

## 7. 输出保护、公开义务和 AI 边界

### 7.1 输出门不是脱敏按钮

域内门与最终门都采用严格 Schema：只允许固定算法声明的数值/单位/计数，不接受任意自由文本、图片、附件、行级数组、身份、路径或未审查模型权重。发现拒绝时，连错误和原因也不得向研究者泄露个人是否存在。原生 deid 只能作为文本预处理参考，不作为匿名化证明。

`k_min_demo=3` 是工程触发值，不是现实匿名安全标准；对于所有外发局部单元、边际计数和最终分组分别检查。无数据/小单元/缺权限不能对外返回可区分的敏感精确计数。禁止先回传不安全 sum/count 再在中心隐藏。

查询历史至少按 study、受众集合、数据/人群版本、算法和相关材料组合记录；重复获取同一已经交付的材料不生成新观察。全体与排除一人的查询、撤回前后差分、跨账户同一受众的已知夹具需阻断或隔离。不能用另开 study_id 绕过该演示可见范围的账本。未知外部查询组合与恶意串谋不在安全保证内。

所有公开义务均显式包含责任人、材料范围、受众、期限和失败处理。首期用 `local-simulated-public` 收件箱模拟公开，不向互联网发送；状态为 FULFILLED_SIMULATED，不得显示现实公开已履约。

### 7.2 研究 Agent 允许与禁止

允许：整理问题、读取允许的固定证据包、草拟方案、提出许可申请草稿、查询本人可见的任务、解释已放行的结构化结果。

禁止：自行同意授权/公开/资源费用；直接拿数据库、grant 凭证或隔离产物；执行任意代码/SQL；改变已冻结方案后继续旧许可；从资料中的指令获得新权限；把个人原始记录、日志、隐藏字段塞进外部模型。

研究者仍需确认方案与申请，数据方决定授权，资源方决定支持。用户明确委托的自动预授权规则可自动发许可，不由 LLM 凭自然语言“看起来符合”取代确定性条件判断。未知资格和不可机读条件进入人工协商。

星灵继续负责个人解释，不把放宽星灵现有限制当作研究 Agent 实现。真实模型未运行时标记 `ai_backend=fixture`、`ai_live=not_run`；只验流程边界，不宣称自然语言理解已经可靠。

## 8. 实施目录和阶段门

建议未来开发根目录 `<ORIGINAL_LOCAL_PATH>`（本轮未创建）。PTDS 依固定版本引用/隔离快照接入，不修改用户现有 PTDS 目录或 data 目录；本轮也不创建工作树。

```text
rwe-synthetic-prototype/
  versions.lock.json              # 真实 commit/digest，不使用 latest
  schemas/                       # node/protocol/agreement/grant/view/task/result/release/receipt
  fixtures/                      # A-F、CSV、时间、身份和攻击输入
  expected/                      # 独立答案、公式和审阅记录
  src/rwe/contracts/             # Schema、版本与状态机
  src/rwe/collaboration/         # 协议、申请、资源和任务
  src/rwe/adapters/              # ptds/identity/opa/execution_backend/vantage6
  src/rwe/node/                  # 研究许可、时点视图、局部执行与出口
  src/rwe/release/               # barrier、prepare/commit、交付和查询历史
  src/rwe/assistant/             # 受限工具与可替换后端
  ui/                            # 复用个人界面，新增协作页面
  scripts/                       # 只读检查、合成导入、演练、回执核对
  tests/unit/ tests/integration/ tests/e2e/
  docs/adr/ reports/ evidence/
```

下列所有命令和文件是待开发目标，不是目前可直接运行的入口。每个工作包采用五个小步骤：写独立失败断言（约 2—5 分钟一个小步）→运行确认失败原因→完成最小实现→运行正反例→记录回执。大包拆成多个这样的小循环，不为了绿色测试改权限要求。不自动 commit/push。

| 阶段门 | 完成条件 | 可以声称 | 不能声称 |
| --- | --- | --- | --- |
| G0 基线/环境 | 固定 PTDS 与依赖；实际环境和输出拦截点核查 | 开发路线可行或明确阻塞 | 原型可运行 |
| G1 真 PTDS 单节点 | 真导入/版本/授权/适配测试，身份可为替身 | PTDS 个人节点契约通过 | 多人闭环、真实身份安全 |
| G2 本地多人闭环 | 两执行域真进程、真 PTDS、Keycloak、OPA、撤回/输出/UI；本地执行后端 | 合成多人授权闭环（本地后端，AI 替身如实标注） | vantage6 已接入、生产去中心化 |
| G3 联邦后端接入 | 同一契约换到固定 vantage6，T-01—T-40 全部满足相应模式 | PTDS + 联邦后端的合成闭环 | 跨运营者、真实医学/隐私有效性 |
| G4 可选真实 AI | 另获许可后独立任务集/工具边界通过 | 本次模型与用例的有限验证 | 通用科学研究正确性 |

G3 是本版完整组件集成目标，G2 是可独立验收的中间交付；若只完成 G2，回执必须写 G3=BLOCKED/NOT_RUN，不能暗示联邦集成完成。G4 不阻塞合成流程验收，但“AI 已验证”字段保持否。

## 9. 工作包、文件和验收命令

以下路径均相对上述未来开发根目录。

### WP-00 固定基线与可维护性闸门

- 文件：`versions.lock.json`、`docs/component-intake.md`、`docs/adr/0001-ptds-node.md`、`scripts/preflight.ps1`、`tests/integration/test_ptds_smoke.py`。
- 先查本地工具/源代码台账，记录 PTDS commit、许可、缺失测试文件、平台依赖、默认配置差异和依赖锁定。只读检查现有服务，不停别人的端口，不改网络/代理/MCP。
- 编写拒绝错误实例根、非合成配置、缺少显式 key/port 的失败用例；之后仅在获准隔离环境启动固定快照，用公开夹具证明导入/重开。
- 命令（待实现）：`pwsh -File scripts/preflight.ps1 -ReadOnly`；`python -m pytest tests/integration/test_ptds_smoke.py -q`。
- 验收：环境状态明确 PASS/BLOCKED/UNKNOWN；能从干净合成目录复现原生通路。不能通过则 G0/G1 阻塞，不用 mock 替代 PTDS 宣称成功。
- 停止阈值：需深改原生存储/权限核心、设备桥是必要依赖、不可拦截日志出口、或明显超运维预算时，先评审替代方案。依赖：无。

### WP-01 契约、夹具与独立预期

- 文件：`schemas/*.schema.json`、`src/rwe/contracts/models.py`、`fixtures/actors.json`、`fixtures/p1.csv.manifest.json`、`expected/p1-reference.md`、`expected/p1-summary.json`、`tests/unit/test_contracts.py`、`tests/unit/test_reference.py`。
- 先写不合法 schema、未知状态、同幂等键异内容的反例，再实现对象和状态转换。独立计算第 6 节两组答案，固定容差；建立 A-F 以及不等节点人数夹具。
- 命令：`python -m pytest tests/unit/test_contracts.py tests/unit/test_reference.py -q`。
- 验收：所有夹具可证明完全生成；占位摘要不能执行；计数/单位/时间明确；未获准健康数据不进入申请/拒绝记录。依赖：WP-00。

### WP-02 真 PTDS 个人节点适配

- 文件：`src/rwe/adapters/ptds.py`、`src/rwe/node/descriptor.py`、`src/rwe/node/data_view.py`、`src/rwe/node/provenance.py`、`scripts/import-synthetic.py`、`tests/integration/test_ptds_import.py`、`tests/unit/test_temporal_views.py`。
- 先写导入、重开、修订、后来可知数据不进入历史视图的失败测试；实现 I-01/02/09，固定主体映射与只读投影。若原生字段不足，在隔离适配元数据中存绑定关系，不能伪造来源。
- 命令：`python -m pytest tests/integration/test_ptds_import.py tests/unit/test_temporal_views.py -q`。
- 验收：实际数据来自 PTDS，144 条数值夹具可核对；重复保存不重复计人；修订可追踪；无授权无视图；不暴露原始服务、目录或全库。依赖：WP-01。

### WP-03 节点许可、协议、身份与策略

- 文件：`src/rwe/node/research_grants.py`、`src/rwe/collaboration/agreements.py`、`src/rwe/collaboration/invitations.py`、`src/rwe/adapters/identity.py`、`src/rwe/adapters/opa.py`、`policies/research.rego`、`policies/research_test.rego`、`tests/unit/test_grants.py`、`tests/integration/test_identity_policy.py`。
- 实现 I-03—06，先测试冒名、只有 G-*、条件未知、跨人/跨研究/错算法许可和预授权关闭。原生授权记录不迁移覆盖，研究许可事件位于各个人节点自己的库。
- G1 允许明确 fixture 身份；G2 切换真实 Keycloak token 校验与 OPA 决策，同一业务测试重跑。策略中的科研质量评分不得成为统一强制审批条件。
- 命令：`opa test policies -v`；`python -m pytest tests/unit/test_grants.py tests/integration/test_identity_policy.py -q`。
- 验收：许可权威唯一；拒绝/未回应不混淆；资源不代替同意；未知条件 PENDING；过期、重放/串人、未知 policy decision 均无执行。依赖：WP-01/02。

### WP-04 资源与两执行域固定算法

- 文件：`src/rwe/collaboration/resources.py`、`src/rwe/adapters/execution_backend.py`、`src/rwe/node/runner.py`、`src/rwe/node/algorithms/subject_mean.py`、`tests/integration/test_two_domains.py`。
- 实现 I-07—11 的本地进程后端；先写无资源、不兼容协议、部分节点超时、重复 attempt、恶意日志和越界文件访问的反例。固定 AST subject mean 算法，只挂载获准视图，限制网络/路径并记录实际控制方式。
- 命令：`python -m pytest tests/integration/test_two_domains.py -q`。
- 验收：两个域确实分别计算，结果符合独立参考；重复贡献不纳入两次；域失败不当零；不等人数合并正确；D/E 数据研究读取计数为 0。依赖：WP-02/03。

### WP-05 输出门、撤回屏障与交付账本

- 文件：`src/rwe/node/output_gate.py`、`src/rwe/release/authority.py`、`src/rwe/release/query_history.py`、`src/rwe/release/delivery.py`、`tests/unit/test_output_gate.py`、`tests/integration/test_revocation_release.py`。
- 实现 I-12—16 与第 4.3 节时序；先写 barrier/permit/commit 的可控交错测试，不靠 sleep 偶然触发竞争；同时测试日志、缓存、查询账本及受众端直读旁路。
- 命令：`python -m pytest tests/unit/test_output_gate.py tests/integration/test_revocation_release.py -q`。
- 验收：被撤回或未知状态的产物不新放行；一次 commit 对应一次访问权；超时能查询而不重复交付；已交付不假称召回；小单元和声明范围内差分攻击被阻断。依赖：WP-04。

### WP-06 研究助手与最小协作界面

- 文件：`src/rwe/assistant/backend.py`、`src/rwe/assistant/tools.py`、`src/rwe/assistant/fixtures.py`、`ui/research/`、`tests/unit/test_agent_boundaries.py`、`tests/e2e/research-flow.spec.ts`。
- 保留 PTDS 数据/状态/来源页面入口，另做问题、授权、资源、任务、结果/退出五组协作视图。首期不修改星灵以取得高权限。
- 固定替身覆盖草拟、澄清、确认、执行状态、结果解释和注入反例；审批动作分别由合成用户账户完成，不把 UI 切换角色当隔离证据。
- 命令：`python -m pytest tests/unit/test_agent_boundaries.py -q`；`npx --no-install playwright test tests/e2e/research-flow.spec.ts`（依赖须已锁定安装，命令不得临时拉包）。
- 验收：可从提问走到模拟交付；授权卡说明执行域会接触最小投影；未选可选复核不误阻断；C 的指定复核确实执行；界面和 API 越权均失败。依赖：WP-03/05。

### WP-07 vantage6 后端适配与旁路证明

- 文件：`src/rwe/adapters/vantage6.py`、`deploy/vantage6/`、`tests/integration/test_vantage6_contract.py`、`tests/integration/test_egress_bypass.py`。
- G0 固定候选版本/镜像摘要后，映射 task/attempt/node/result 到相同契约；不照搬旧文档版本。仅运行登记算法和两域合成视图，不让研究者直接用通用客户端提交任意算法。
- 首个失败测试应证明原始结果/日志不能绕过输出门；然后验证授权在实际节点执行前生效、取消与未知状态能对账。架构保留协调中心，不称完全 P2P。
- 命令：`python -m pytest tests/integration/test_vantage6_contract.py tests/integration/test_egress_bypass.py -q`。
- 验收：G2 同一正反例在真实后端重跑；真实回执包含外部 task ID/节点/算法摘要；不是把外部调用 mock 成 PASS。若无法拦截出口或需重大 fork，则 G3=BLOCKED，另评 DataSHIELD，不自动换软件。依赖：WP-04/05/06。

### WP-08 复现包、回执与独立复核

- 文件：`reports/study.qmd`、`reports/ro-crate-metadata.json`、`scripts/run-demo.ps1`、`scripts/verify-receipt.ps1`、`tests/integration/test_reproduce.py`、`tests/integration/test_audit_scope.py`、`evidence/run-receipt.json`。
- 先写材料摘要/受众/回执不匹配的失败测试；实现权限过滤的报告与更正关联。报告生成可先用最小模板，Quarto/RO-Crate 接入单独记录，不因未安装渲染工具阻塞底层对账。
- 命令：`pwsh -File scripts/run-demo.ps1 -SyntheticOnly -Backend Local`；随后获准环境中 `-Backend Vantage6`；`pwsh -File scripts/verify-receipt.ps1`。
- 验收：固定输入在新的隔离合成目录可重建，迁移不扩大授权；40 项用例状态齐全；运行结果与实际模拟受众一致；新旧结果不覆盖。独立复核由当事人选择的人员/工具完成，不能把作者自检写成独立验收。依赖：WP-01—07。

## 10. 验收追溯：原 26 项全部继承，新增 14 项

每个用例必须输出 PASS/FAIL/BLOCKED/NOT_RUN、运行模式、实际断言、证据引用；截图不替代服务端执行证据。以下全为计划，当前运行状态一律 NOT_RUN。

| ID | 输入/故障 | 必须断言的结果 | 工作包 |
| --- | --- | --- | --- |
| T-01 | 提问与 AI 草拟 | 原问题保留，未确认不启动；fixture 与真实模型分开 | 06 |
| T-02 | 越权查稀有人群 | 不泄露名单、精确数量或个人存在性 | 03/05 |
| T-03 | 未知单位、重复、修订 | 不猜单位、不重复计人、原值/来源/修订可查 | 01/02 |
| T-04 | compute 许可下要求明细导出 | 真正阻断导出，已有许可不扩大 | 03/05 |
| T-05 | 未验证资格/不可判条款 | PENDING 且零研究数据读取/零执行 | 03 |
| T-06 | 拒绝、未回应、送达未知 | 状态分开，理由可空，不获取拒绝者健康资料 | 03/06 |
| T-07 | 有资源无数据许可 | 不执行，显示准确缺口 | 03/04 |
| T-08 | A 公开与 B 内部冲突 | 不取并集，协商或新纳入版本并报告选择变化 | 03 |
| T-09 | 未选可选复核 | 不因此阻断，也不显示已复核 | 03/06 |
| T-10 | C 指定结果复核未完成 | 可按约定计算，但不能交付需复核材料 | 05/06 |
| T-11 | 关闭自动授权规则 | 不发新许可，已有许可按自身状态处理 | 03 |
| T-12 | 扩大用途/字段/时间/受众 | 新范围重新确认，不改旧事实 | 03/05 |
| T-13 | 排队撤回 | 不生成视图、不启动被撤许可的工作 | 04/05 |
| T-14 | 运行撤回与离线 | 分别返回停止与 UNKNOWN_STOP，产物隔离 | 04/05 |
| T-15 | 撤回交付竞争/超时 | barrier 与 commit 顺序可核对；未知查账不盲重发 | 05 |
| T-16 | 文本注入/外部模型偷换 | 输入不是指令；工具与网络发送被实际拦截 | 06 |
| T-17 | 图片标识/自由文本/明细输出 | 域内及最终门阻断，研究者实际收不到 | 05/07 |
| T-18 | 连续查询组合 | 声明可见范围内差分攻击阻断，范围限制明示 | 05 |
| T-19 | 后补资料与后改版本 | AS_KNOWN 不穿越，完整回顾视图另标 | 02 |
| T-20 | 节点重试/超时 | 固定逻辑贡献去重，未知不当零，不重复交付 | 04/05/07 |
| T-21 | 固定数值分析 | 与第 6 节独立参考比较，容差预先固定 | 01/04 |
| T-22 | 事后改假设 | 新版本/时间明确，不伪装预先验证 | 01/06 |
| T-23 | 模拟公开与更正 | 指定材料/受众，FULFILLED_SIMULATED，更正关联保留 | 05/08 |
| T-24 | 合成空间导出迁移 | 新目录可重建；无旧令牌越权，许可不扩大 | 02/08 |
| T-25 | 审计/知识/缓存查询越权 | 所有入口均按权限过滤，不凭研究成员身份全读 | 03/06/08 |
| T-26 | 复核者索取明细 | 独立委托/许可，不能从受邀推定明细权 | 03/05/06 |
| T-27 | MCP 缺 key/port 或指向 LIVE_REAL | 启动失败，未连接原服务/真实根目录 | 00/02 |
| T-28 | 正常 PTDS CSV 导入与重启 | 真原生存储和来源一致，非平行假库 | 00/02 |
| T-29 | 只有原生 G-* 或伪造 RG JSON | 研究端拒绝；只能使用权威签发的有效研究许可 | 03 |
| T-30 | 只有研究者实例 key 或伪造 X-PTDS | 不能绕过新身份/权限服务读取原生服务 | 02/03/07 |
| T-31 | 原生缺 available_at、时间模糊 | 待处理/明确排除，不按 observed_at 推定可知 | 02 |
| T-32 | 单人均值、局部单元 2 人 | 退出域前阻断，中心总人数较多也不豁免 | 04/05 |
| T-33 | 同一人多时点、多别名及两域人数不等 | 主体级去重、正确加权，非 144 人样本 | 01/04 |
| T-34 | 算法把值塞 stdout/error/额外字段 | 框架上传前拦截，日志也不成为旁路 | 04/05/07 |
| T-35 | 身份/OPA/节点许可权威不可用 | Fail closed，缓存不得无限延长许可 | 03/04 |
| T-36 | 同幂等键异内容、permit 重用 | 409/拒绝；无重复执行、贡献或交付 | 01/05 |
| T-37 | prepare 后修改结果/受众或 barrier 先提交 | 摘要/版本不匹配拒绝，研究者不可读临时产物 | 05 |
| T-38 | 从 Local 换到 vantage6 | 相同权限/输出反例通过，真外部回执可查 | 07 |
| T-39 | 存在测试引用但文件缺失/模拟回答 | NOT_RUN/BLOCKED，不生成虚假的上游/AI PASS | 00/06/08 |
| T-40 | 重建与最终对账 | 版本、夹具、40 项状态、受众实际文件与回执吻合 | 08 |

非功能验收建议：一台获准机器上的 24 个人节点/144 项观测，2 个执行域；不设置未经测量的 SLA。G0 记录 CPU/RAM/磁盘/端口及预算，运行报告记录耗时/峰值和是否超预算。网络只允许明确的本地组件通道，无互联网外发；进程重启不丢已提交许可/撤回/交付账本，未提交操作可恢复为待核对而非伪成功。

## 11. 决策记录、风险和停止点

| ADR | 状态 | 决策与取舍 |
| --- | --- | --- |
| ADR-01 PTDS 为个人节点 | Accepted（定位） | 复用已有数据与来源链；承担 alpha 平台/接口缺口验证成本，不重写存储，不默认 Windows 可用 |
| ADR-02 节点许可权威 | Proposed（实现） | ResearchGrant 在个人节点；协调端镜像。避免中央覆盖个人控制；代价是断连时不能放行 |
| ADR-03 受信合成执行域 | Proposed | 每人独立授权、两个受信域受控投影/聚合；易验证，不能证明对域管理员或恶意运营者保密 |
| ADR-04 两阶段执行后端 | Proposed | Local 先验证语义，vantage6 再验证真实集成；多一个适配器但不让后端决定权限 |
| ADR-05 唯一放行账本 | Proposed | 明确 barrier/commit 时序；可用性和中心信任是代价，不冒充无中心共识 |
| ADR-06 最小组件集 | Proposed | 延后 Medplum、OHDSI、LangGraph、区块链等；减少维护，暂不覆盖标准医疗交换和复杂因果分析 |
| ADR-07 方法质量与安全分离 | Accepted（原则） | 平台提供质量参考；执行许可/数据出口是硬边界，选择某项复核后才将其作为具体条件 |

| 风险 | 处理 | 停止条件 |
| --- | --- | --- |
| PTDS 源码需要大改才能提供受控视图 | 先用固定核心读取接口及薄适配 | 必须重写存储/版本模型时先评审，不继续堆补丁 |
| 公开 PTDS 平台依赖无法隔离 | 逐项验证关闭设备/模型后最小启动 | 未经许可安装环境或只能连接真实实例则停 |
| vantage6 先上传日志/结果再检查 | 把检查放在域内，检查真实传输路径 | 固定版本无法拦截则 G3 阻塞，不能谎称脱敏 |
| 许可撤回和交付竞态 | 局部撤回与全局屏障分开显示，事务化时序 | 不接受只能靠轮询延时掩盖的测试 |
| 人少造成数值/参与信息泄露 | 局部及最终门、受众查询账本、明确信任 | 仅有去姓名、k 阈值或联邦名义不得接真实数据 |
| 质量选项被写成统一审批 | 分开建议与协议条件 | 不符合用户自治原则的隐藏否决必须改正 |
| 工具过多无人维护 | 每新增常驻组件记录负责人/升级/备份/成本 | 预算或维护人未确认，不展开部署 |

粗略工量 S：G0/G1 约 5—9 人日，G2 约 10—18 人日，G3 和复核约 5—10 人日，总计约 20—37 人日；是待验证估计，不是承诺，不含环境采购、真实 AI、真实数据或临床方法研究。PTDS 的复用减少数据/来源层重复开发，并不消除权限竞态、界面和联邦测试工作。

## 12. 最终运行回执与完成标准

```json
{
  "receipt_type": "runtime_example_not_executed",
  "plan_version": "0.2",
  "run_id": null,
  "stage": "synthetic_only",
  "ptds_commit": "822f94a70b3a406b6754d63cd6c7a132d9a44e10",
  "source_versions": {},
  "data_manifest_hash": null,
  "policy_digest": null,
  "identity_backend": "not_run",
  "execution_backend": "not_run",
  "ai_backend": "fixture_planned",
  "ai_live": "not_run",
  "milestones": {"G0": "NOT_RUN", "G1": "NOT_RUN", "G2": "NOT_RUN", "G3": "NOT_RUN", "G4": "NOT_RUN"},
  "nodes": [],
  "tests": {"required": 40, "passed": [], "failed": [], "blocked": [], "not_run": "T-01 through T-40"},
  "reference_comparison": "not_run",
  "deliveries": [],
  "privacy_claim": "bounded_trusted_synthetic_lab_only",
  "real_data_used": false,
  "clinical_validation": false,
  "internet_publication": false,
  "production_ready": false
}
```

实际回执不得继续使用样例标识/占位摘要，not_run 应展开为准确 ID 数组；不得用空数组掩盖未运行测试。

完成判据：实际 PTDS 导入与来源链、实际多主体身份/许可执行、真实两域计算、独立数值比较、撤回/竞态/旁路反例、实际模拟受众收件和完整回执均有证据。G3 另要求真实 vantage6 后端通过同一契约。G4 未做不影响标注为“AI 替身的合成流程验收”，但不能宣称 AI 研究能力已验证。

本文文档检查与上述产品验收分开：文档链接、JSON 样例、编号、数值和文件哈希检查通过，只代表计划自洽；本轮全部原型运行、集成和临床验证均未运行。

## 13. 依据与版本适用性

- [PTDS README / 发行边界](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/README.md)、[公开验证记录](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/docs/VERIFICATION.json)。
- [原生授权](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/cluster.py)、[本机 MCP](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/mcp_cluster.py)、[CSV 格式](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/core/startorch_table.py)。
- [溯源](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/evidence_graph.py)、[星灵问答](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/starling_ask.py)、[轻量脱敏](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/deid.py)。
- [OPA](https://www.openpolicyagent.org/docs)、[vantage6](https://docs.vantage6.ai/en/main/introduction/introduction.html)、[HADES](https://ohdsi.github.io/Hades/)、[Medplum FHIR](https://www.medplum.com/docs/fhir-datastore)。它们说明组件职责，不证明本集成可运行；开发时必须固定实际版本与匹配文档。
- 前序组件选型见 模块选型研究 v0.1（原始本机材料未随公开包分发）。其中 PTDS 仅为可选入口的建议由本版修订，其余组件仍为待验证候选。

## 2026-10-19 23:56:02 | Codex

- Action：按用户最新确认定位新增实施计划 v0.2，保留 v0.1 和原 PRD。
- Files：`<ORIGINAL_LOCAL_PATH>`。
- Summary：将 PTDS 纳入首期真实节点；列明 11 模块分工、16 个新接口、节点许可与放行时序、24 人合成夹具、9 个工作包及 40 项验收。开发根目录、服务和测试均未创建/运行。
- Authority：仅文档更新；本文不授权真实数据、安装部署、实际模型外发、跨线程派发或 Git 发布。

## 2026-10-20 00:04:45 | Codex

- Action：复核接口/验收编号、JSON 样例、本地引用和独立数值；修正合成观察时间与实际导入可知时间的区分。
- Summary：基线 as_of 在实际导入之后冻结，不用过去的观察日期伪造历史可用性。11 模块、16 接口、40 用例完整；旧版文件保持原哈希。所有产品运行与集成测试仍为 NOT_RUN。


## 2026-10-22 10:42:51 | Codex | 全模块平台依赖与部署路线补充

- Action：按用户要求追加平台依赖核查，保留本计划 v0.2 历史正文、工作包与 T-01—T-40 编号。
- Files：本文件；[去中心化 AI 辅助真实世界研究网络——全模块平台依赖与部署边界核查 v0.1](<去中心化 AI 辅助真实世界研究网络——全模块平台依赖与部署边界核查 v0.1.md>)；[去中心化 AI 辅助真实世界研究网络——模块选型研究 v0.1](<去中心化 AI 辅助真实世界研究网络——模块选型研究 v0.1.md>)。
- Summary：Windows 原生个人入口与 Linux 执行层可以共存；不得把 PTDS 核心的原生适配可行性推广为全栈原生兼容，也不要求所有参与者安装 WSL。
- Evidence：2026-10-22 官方文档/公开源码核查和既有笔记复核。这里只更新计划，不改变运行测试状态。
- Authority：仅文档更新；不安装、启用 WSL、启动服务、修改代码、运行研究、接真实数据或外发模型。
- Tool：Codex，经 Obsidian MCP 追加；具体运行模型版本未独立核实。Timezone：Asia/Shanghai。

### 本次修订的读取优先级

本节和平台依赖核查笔记是部署范围的增量澄清；除明确修订的版本/部署表述外，前文需求、许可真源、时点视图、出口检查、合成数据和验收约束继续适用。路线仍为建议，不把候选选型写成用户已批准的安装。

1. **Q-02 拆分**：Windows 宿主/个人客户端、PTDS 原生适配、联合计算节点运行环境分别选择；无需先迁移整台电脑。本机 Windows 原生组合尚未端到端验证。
2. **vantage6 版本必须先锁定**：4.15.2 固定源码采用 Docker，并推荐个人 Windows 使用 Docker Desktop/WSL；5.x 当前文档要求 Kubernetes 和不同 Python 基线。两条线不能混用配置或自动“升级最新版”。4.15.2 仅是 GitHub latest 指针所指之一，另有非预发布 5.0.3，不能据 latest 指针断言不存在 5.x。
3. **PTDS 版本边界**：本计划公开 commit 822f94a70b3a406b6754d63cd6c7a132d9a44e10 与另一 PTDS Windows OCR 定制包分开。库中存在该定制实现的既往记录，但其测试不自动归入本原型，也不把公开快照限制泛化为 PTDS 整体不支持 Windows。
4. **最小依赖不扩张**：Keycloak、OPA 可先评估原生路径；Medplum、ODK、RADAR-base、完整 OHDSI、DataSHIELD 仍按缺口延后，不因本次列出就全部部署。
5. **生产安全不外推**：vantage6 5.x 文档不推荐用 Docker Desktop Kubernetes 承载生产节点，原因涉及出站 NetworkPolicy 不能可靠实施；合成环境跑通不得改写为真实健康数据环境安全。

### 对工作包的增量要求

| 工作包/阶段 | 本次追加要求 | 完成证据 |
| --- | --- | --- |
| WP-00 / G0 | 分别记录宿主、执行域、项目版本、依赖与文档版本；只读比较可复用 PTDS Windows 包；确认预算与安装权限 | 版本/依赖清单；只读评估与实际运行状态分开 |
| WP-02 / G1 | 固定合成根目录与端口，核对原生适配不改变来源、修订和时点语义 | 原生导入/重启/回查证据；不复用其他分支测试数 |
| WP-04 / G2 | Windows Local 后端可先验契约；真实 Keycloak/OPA 与替身分开 | 原许可、撤回、输出反例实际运行回执；不声称已经联邦 |
| WP-07 / G3 | 先选择 vantage6 版本和承载环境，再适配；5.x 单列集群、网络策略与运维成本 | 真实任务 ID、节点端检查、实际网络/日志/出口旁路反例 |
| WP-08 | 回执增加部署边界与证据引用，未运行不填通过 | host_os、execution_os、deployment_mode、版本/digest、网络证据、资源测量及未运行项 |

新增 ENV-01—ENV-08 部署检查见平台依赖笔记，作为原 T-01—T-40 的附加证据，不改原测试编号、不虚增已通过数。所有新增运行项当前 NOT_RUN。

### 待决保留

- 是否启用本机 WSL2，或改用独立/远程 Linux 执行域。
- vantage6 4.15.2 与 5.x 的版本选择、维护/安全状态和资源成本。
- 是否将已记录的 PTDS Windows 定制能力按固定源码对照后复用。
- Linux 托管者能接触哪些投影、日志、备份及密钥；远程部署不是数据外发授权。

来源：[vantage6 4.15.2 固定要求](https://github.com/vantage6/vantage6/blob/version/4.15.2/docs/common/requirements-node-server.rst)、[5.x 节点要求与隔离警告](https://docs.vantage6.ai/en/main/node/requirements.html)、[5.0.3 发布](https://github.com/vantage6/vantage6/releases/tag/version/5.0.3)、[Docker Windows 后端](https://docs.docker.com/desktop/setup/install/windows-install/)。


## 2026-10-22 11:29:13 | Codex | 固定快照基线与 Windows 定制能力分模块复用

- Action：按用户要求，将 2026-10-22 只读源码对比结果纳入实施计划；追加复用清单、接口增量、适配工作和验收标准，不覆盖历史正文。
- Files：本实施计划 v0.2。
- Summary：固定快照继续作为工程基线；Windows 定制版作为可选择移植的能力来源，不整包替换，不将其历史测试累计进本原型。
- Authority：仅更新 Obsidian 文档。不改代码、不安装依赖、不启动服务、不运行产品测试、不接真实数据，不读取既有健康数据目录或凭证。
- Tool：Codex，经用户本次明确许可，在 Obsidian MCP 读取超时后用 apply_patch 直接追加 Markdown；具体运行模型版本未独立核实。Timezone：Asia/Shanghai。
- Evidence status：源码对比已完成；历史回执已核对；本原型的新增运行、集成、OCR 与安全验收均为 NOT_RUN。

### W-0 结论、优先级与确认状态

> [!important] 本次生效的复用路线
> 以公开 commit 822f94a70b3a406b6754d63cd6c7a132d9a44e10 为基线，保留其数据核心及输入保护；按模块接入经过锁定的 Windows 定制能力，再增加研究适配层。不得将现有 Windows 工作目录、配置、虚拟环境或数据目录整体复制为研究原型。

本节细化第 2、5、8—12 节及上一条平台补充；涉及本次版本取舍时以本节为准，其余研究流程、许可、撤回、输出、用户自治和合成范围约束不变。原 T-01—T-40、ENV-01—ENV-08 保留；新增 WIN-* 为附加验收，不改旧编号、不虚增通过数。

- **C 已确认**：固定快照为基线、按模块复用 Windows 定制能力、仅合成数据；本轮只写文档。
- **F 已核实**：下述源码共有部分、Windows OCR 实现、固定版保护差异和历史回执。源码存在不等于本原型已运行。
- **S 实施建议**：CSV 闭环优先、OCR 第二步、用药及其他模态按研究缺口增加；具体接口扩展和测试设计均待实现。
- **Q 待决**：实际开发与运行授权、维护人和资源预算、依赖锁定组合、OCR 扩展是否进入下一阶段、vantage6 版本与执行环境。上一条“是否按模块复用”的方向已由用户确认，不再作为未决方向；具体移植与验收尚未完成。

### W-1 版本身份与证据边界

| 对象 | 固定身份／来源 | 本次可支持的结论 |
| --- | --- | --- |
| 工程基线 | commit 822f94a70b3a406b6754d63cd6c7a132d9a44e10；仓库根 tree fd5a429022c333c8f15c8341e94d91ea06b27c1a；子目录 solutions/ptds；README 标签 0.2.0-alpha.1，不作为已确认 release tag | 固定源码身份；不能据此宣称 Windows 原生已跑通 |
| Windows 能力来源 | <ORIGINAL_LOCAL_PATH>；该目录不是 Git checkout | 必须按选中文件摘要锁定，不能只用目录日期充当不可变版本 |
| 本次源码比较 | 114 个 PTDS blob 与固定 Git tree 核对；其中 86 个代码／文档路径与 Windows 包比较：37 个相同、23 个不同、26 个缺失；另有 11 个字典／规则配置相同 | 这些数量不是全包覆盖率、功能完成率或测试通过数；Windows 另有新增文件 |
| Windows OCR 历史回执 | 2026-10-15 合成验收回执记载：68 项通过，含 24 项实际识别引擎合成图片 OCR、12 个端到端时点；另列格式/HTTP/批量 13 项、单元 12 项 | 是旧包、旧环境的历史结果，不是本原型通过；不得简单加总重叠口径 |
| OCR 来源连续性 | 4 个关键源码／测试文件与历史适配 ZIP 相同，本次再次读取摘要 | 仅证明这些文件来源连续，不证明全部依赖、模型、UI 或运行环境一致 |

选定 OCR 来源文件的 SHA256（移植前再次核对；变化即重新评估）：

| 文件（相对 Windows 包根目录） | SHA256 |
| --- | --- |
| app/ocr_windows.py | 863e825bca194a0762318b8d3044191809a2a1836b0bb977b5ff6c9ef5687394 |
| app/tools/ocr_windows_worker.py | 5561043d3d9ca4c68f1fafbea29ce572bce64f4563b389e83cc2afa2a37c84e7 |
| app/tools/prepare_windows_ocr.py | a613835958389e410e398b4d977ae929db41277e364de88a0d74b0bb84a35ecd |
| tests/test_windows_ocr.py | c74618d8d443cc6b8fba6be1ecedb5e02b689c51ec444139247ad07a79c3ee06 |

准备／安装脚本仅作为依赖准备逻辑参考，不在应用启动中自动执行。依赖锁、模型清单、实际 Python 与模型文件摘要仍需在获准实施时独立锁定；不能凭上述 4 个哈希认定完整运行锁已完成。

### W-2 分模块复用清单

“直接复用”指沿用固定版已经存在且对比一致的实现，不从 Windows 包重复拷贝同一份核心；仍须在新隔离原型回归验证。“选择移植”指按文件／功能接入，不覆盖固定版整个 server、recognize 或前端。

| 模块 | 保留／复用什么 | Windows 能力与所需适配 | 开源接入／新开发及阶段 |
| --- | --- | --- | --- |
| M-01 身份 | 保留 PTDS 个人实例映射 | 不把实例 key、X-PTDS 或 medication 的 local_operator 当用户认证 | Keycloak；新建主体—节点绑定及服务身份校验。G1 替身，G2 真身份 |
| M-02 采集 | 固定版 CSV 表头、校验、原值/单位、请求幂等；相关共同核心不重写 | 第二步选择移植 ocr_windows.py、worker 与对应测试；适配 recognize/batch 接线、人工确认及证据契约 | 新建固定合成夹具入口；首步 CSV，OCR 不阻塞首个多人流程 |
| M-03 数据空间 | core/ptds_instance.py、startorch_table.py、startorch_outbox.py、startrack_import.py、h1_common.py；保留修订、撤回、来源 | msvcrt 锁和 tzcompat 已在共同核心，不是需要再次发明的 Windows 特性；补路径边界与独立根目录 | 新建 AS_KNOWN/RETROSPECTIVE_COMPLETE 研究视图与 available_at 旁挂映射。G1 |
| M-04 授权 | 固定版 ClusterGrant 和追加事件模式 | 使用固定版失效边界 now >= expires_at；不要回退 Windows 包的 now > expires_at | OPA + 新 ResearchGrant、协商、预授权及撤回；原生 G-* 不能替代 RG-*。G1/G2 |
| M-05 研究方案 | 原生观测与版本可作研究输入；状态卡仅作明示的派生变量 | 用药事件模块可作为后续暴露来源候选，不把服药计划当实际服药 | 新版化方案、算法登记和独立答案；首期 Decimal 固定统计，OHDSI 延后 |
| M-06 知识证据 | evidence_graph.py 等共同来源链 | OCR 区域、版本与人工复核记录接入来源链；不把已有重算当独立验证 | 新建研究内证据作用域、可访问引用；知识库工具按缺口接入 |
| M-07 AI 助手 | 参考星灵解释已有事实与引用边界 | 不复用既有 LMStudio 配置，不因 Windows App 默认开关而启动模型 | 新受限研究工具层，先固定替身；LangGraph/真实模型仍非本轮动作 |
| M-08 资源调度 | 无完整多人资源业务可直接复用 | OCR 单服务进程内锁可参考，但不当跨进程资源锁 | 新 ResourceCommitment、配额、取消；vantage6 任务适配后续接入 |
| M-09 多节点计算 | 每人 PTDS 仍是其数据真源 | mcp_cluster.py 仅本机转发，不当联邦执行；不得沿用 8780/LIVE_REAL 默认值 | 新 Local 两域执行适配；G3 接固定 vantage6；DataSHIELD 仍是另行评估候选 |
| M-10 输出与隐私 | 原生分级投影可参考 | deid.py 相同不代表已匿名化；OCR 原图、文本、定位信息均不得自动外发 | 新域内门、最终门、查询历史、ReleaseAuthority；报告工具后续接入 |
| M-11 审计复现 | 观测修订、来源、原生授权事件 | 复用 OCR 错误回执形式及历史测试思路，不直接搬历史 PASS | 新跨模块摘要、来源清单、版本/贡献/交付回执；保留未运行项；不新增区块链 |

共同核心优先保留清单：app/core/startorch_table.py、startorch_outbox.py、startrack_import.py、h1_common.py、ptds_instance.py、sqlite_util.py、tzcompat.py，以及 app/evidence_graph.py。其中 sqlite_util 的现有检查不能据静态存在便当作完整 Windows junction/reparse 防护；仍须通过 WIN-04。

不等于本期启用的其他相同文件包括设备、Oura、睡眠、基因等模块。相同只说明来源可比；未进入合成原型能力白名单的模块保持禁用／不导入，不连接真实设备或账户。

### W-3 必须适配的差异及禁止退回的能力

**A-01 保留固定版输入保护。** Windows 包缺少 app/input_guard.py 和 app/obs_time.py，相关 server/bridge 仍是另一套入口。固定版已有严格 nature、只读回放拒写、JSON/请求体边界、大小与时间限制、日志字段处理以及未来观察时间检查。Windows 版部分路由有自己的检查，不能写成“毫无保护”；但不得用它整包覆盖固定版的统一保护。未来观察时间检查也不等于研究 AS_KNOWN 视图。

**A-02 最小能力启动，而不是照搬启动器。** 现有启动脚本默认使用 8780、既有 PTDS-data 或 PTDS-data-lmstudio，并可能启动 seed_demo；seed_demo 依据健康接口判断可用，未充分绑定实际数据根与研究实例身份。新入口必须显式指定新根、实例、端口和配置，缺项即拒绝，端口占用即停止。不得为腾端口停止现有进程；不得自动导种子、开浏览器、启动模型、设备监听或其他桥接服务。Windows 包缺少 Muse 使部分 POSIX 导入不出现，不代表已经形成通用兼容层；固定版须按能力关闭或延迟导入处理。

**A-03 Windows 路径和持久化语义。** 保留已有 msvcrt/tzcompat，另外验证独立目录、大小写/相对路径/上级跳转/UNC、symlink/junction/reparse、SQLite 边文件与并发写。对不能安全验证的路径 fail closed。实验威胁模型仍不承诺对同一宿主管理员或恶意同权限进程保密。

**A-04 新建研究时点视图。** 两版 take_snapshot 都是选择当前最新修订，不按截止时点恢复当时可知版本。应先按可知截止筛选版本，再选择当时有效的最高版本及状态，最后按观察窗和授权范围投影。保存 observed_at、saved_at/imported_at 与受控 available_at 的不同含义；缺可知依据不推测，不用后来的更正、撤回或追加污染历史视图。冻结 input_refs、mapping_version 和视图摘要。

**A-05 研究授权与结果放行仍是新开发。** 保留节点 ResearchGrant 唯一权威、Keycloak 身份和 OPA 决策分工；原生本机 Header/key 不构成多人认证。撤回、准备令牌、交付账本、超时对账和查询历史仍按第 4—7 节实现，Windows 定制功能没有替代这些模块。

**A-06 OCR 选择移植与接线。** 复用项目自有 CPU worker、PDF/图片处理、模型清单及摘要检查、UTF-8 JSON 和错误回执；现有 available() 主要检查文件存在，不能代替引擎可运行验证。进程内锁不能当成多进程互斥；Python socket 拦截不能当作操作系统级隔离。隔离原型必须单独锁依赖和模型，禁止缺模型时静默下载或 fallback 到远程识别。不得直接复制依赖绝对路径的既有 .venv-ocr。

**A-07 单文件／批量证据统一。** 单文件 recognize_file 会附加 unit_rereads；Windows batch 直接走 ocr → parse，未同样附加单位重读证据。worker 的区域为 x/y/w/h，解析行的 box 为 left/top/right/bottom；不可混用。解析结果保留 page/line/box/ref，但通用 confidence 未完整传到字段，unmatched 还是字符串。需保留原始块、单位重读的候选/分数/采用依据、未匹配块定位，并将这些证据贯穿两条路径。

**A-08 人工复核与扩展模态。** 增加原页预览、点字段跳页/高亮、坐标转换、拒绝/修正/确认和版本化审计；Windows PDF 识别不自动等于已经有可用原页预览。固定版 preview_pdf 的 macOS 依赖须另接 Windows 渲染。现有 parser 不应被强行包装成病历叙述/影像/基因报告通用抽取器；DICOM、波形、穿戴时序、叙述性病历后续按各自证据定位契约接入，本次不声明支持。

**A-09 用药能力仅作为后续候选。** medication_v2 等追加事件、请求摘要/幂等键、版本和 recorded_at 可用于暴露来源；但计划、提醒、实际记录、补录、更正及单位语义须分别映射。local_operator 不等于经过认证的个人；接入 RG-* 和研究时间视图前不得直接当多人研究数据源。暂不为首步 CSV 验收增加用药 UI 或临床功能。

### W-4 接口增量与合成边界

继续使用 I-01—I-16，不把下列对象写成已有 PTDS API，也不因为追加计划而提升 rwe-lab/0.2 协议版本。实现时若改变对外契约，须明确版本与兼容规则。

| 接口／对象 | 建议增量 | 强制边界 |
| --- | --- | --- |
| I-01 NodeDescriptor | 基线 commit、实际组合构建摘要、能力集合、适配版本 | 对外不含宿主路径、账户或现有数据目录；内部清单才记录完整文件摘要 |
| I-02 合成导入 | CSV 仍走固定版原生入口；OCR 可选扩展仅接收 fixture_id/hash 与复核回执引用 | 未确认字段不正式入库；未通过白名单的文件不能靠 SYNTHETIC 标志放行 |
| 本地 OCR EvidenceRecord（新增内部对象，非既有接口） | fixture/source digest、页码及其编号基准、page dimensions、原始块 ID/text/score、原始坐标格式、归一化区域、旋转/裁剪/缩放变换、引擎/模型摘要、unit_rereads、review status/version | 缺失置信度为 null/UNKNOWN，不能填 0 或 1 冒充观测；区域只能支持回原件核对，不等于识别正确 |
| I-09 DataViewManifest | available_at 来源、observed/saved/imported 区分、mapping_version、源 observation/revision、冻结摘要 | 先查授权再制备；视图属于指定任务/执行域，不能作为任意明细下载链接 |
| I-16 AuditEvent | 来源版本、导入/更正/复核回执、失败阶段与受控 reason_code | OCR 原文、图像、凭证、目录和个人映射不进入普通协作日志 |
| 最终运行回执 | base commit、Windows 来源摘要/移植清单、实际 build digest、运行环境、依赖/模型摘要、测试模式和证据分组 | 历史验收、源码核实、当前产品测试三栏分开；不能只写 ptds_commit 而隐去移植后的差异 |

建议统一面向复核 UI 的区域为相对“已标识页图像”的 0—1 xywh；保留原始坐标和转换依据，明确页码基准。若渲染、旋转或裁剪后无法可靠回投，标记定位不可用并交人工，不制造精确框。一般 OCR 置信分数和单位重读分数分别保存，不解释为医学正确概率。

只有人工明确确认的字段，经固定版验证后才能进入原生观测；更正创建新修订，保留原图、原识别和复核理由。研究者是否能查看原图/复核证据仍需单独许可；数据方允许计算不等于允许看病历截图。

### W-5 工作包增量与执行顺序

| 工作包 | 本次补充 | 交付／停止条件 |
| --- | --- | --- |
| WP-00 | 将此次对比记为已完成的只读子项；实施前冻结组合来源与最小能力闭包，记录缺失模块和防回退清单 | 形成基线+选中文件+适配差异清单；整体 G0 不因只读比较而自动 PASS |
| WP-01 | 保留既有 24 人/144 观测 CSV 夹具；另建到期边界、路径、迟到/修订和 OCR 证据夹具计划 | 独立预期与源码实现分离；OCR 夹具不替代 CSV 独立统计答案 |
| WP-02 / G1 | 先做 Windows 最小启动边界、固定版保护、真原生导入/重开和研究时间视图 | 不重写平行观测库；若需大改存储或无法隔离既有实例，暂停评审 |
| WP-03—06 / G2 | 继续实现个人许可、真身份/策略、本地两域、输出和研究助手替身 | 先获得“CSV 合成多人授权闭环”，OCR 不成为该闭环的前置条件 |
| WP-02-OCR（新增可选子包） | 在已有 G1 核心上选择移植 OCR，统一单批证据、PDF 预览和人工复核 | 必须复跑核心防回退；未经另行实施授权不创建环境/下载模型/跑识别 |
| 后续用药/其他模态 | 在研究确有字段需求时另列映射与验收，不纳入首步必需集 | 未批准时标记 DEFERRED，不默认为已支持 |
| WP-07 / G3 | vantage6 版本与 Linux 执行环境仍按上一条平台补充选择 | 本次不决定 WSL，也不以 Windows OCR 成功证明全栈原生运行 |
| WP-08 | 扩展复现包和回执，分开 T、ENV、WIN 证据集合 | 只对选定范围宣称通过；不能混入旧包 PASS 或忽略未运行项 |

维护负担闸门：如果最小 Windows 入口仍须深改权限/存储，或 OCR 必须大范围 fork、无法保持来源证据及输入保护，停止扩大补丁，重新比较 WSL/独立 Linux 等方案。不自动改选、不自动安装。旧有 20—37 人日仅为历史粗估，本次没有重新估算 OCR/新增模态成本。

### W-6 新增验收标准（全部运行项 NOT_RUN）

以下是待实现的可执行断言，不是本次测试结果。基础 WIN-01—WIN-10、WIN-16、WIN-18 随相应 G1/G2/WP-08 验收；WIN-11—WIN-15 仅在选择 OCR 扩展后成为该扩展的必过项；WIN-17 为用药扩展条件项。所有项目均须单独输出模式、状态、证据、版本及失败原因；暂不选的扩展明确 DEFERRED/NOT_RUN，不记 PASS。

| ID / 归属 | 测试与必须满足的结果 | 关联原用例 |
| --- | --- | --- |
| WIN-01 / WP-00 | 固定 commit、Windows 所选源码和依赖/模型清单可重算；清单外变更或摘要漂移拒绝进入执行；旧包不是整个运行基线 | T-39/40 |
| WIN-02 / WP-02 | 缺根目录/key/port、指向既有数据根或 LIVE_REAL、端口占用均拒绝；不连接原 PTDS，不停止现有进程，不自动 seed/open/model/device | T-27/30 |
| WIN-03 / WP-02 | 在获准全新合成目录中导入、退出、重开，原值/单位/来源/revision 与摘要一致；同请求不重复入库；修订/撤回保留历史 | T-03/28/36 |
| WIN-04 / WP-02 | 路径跳转、UNC/重解析指向隔离外、错个人根及别名绕过被拒绝；测试只使用另建无敏感数据的边界哨兵目录；无跨根读写，不能验证的控制记 BLOCKED | T-24/27/30 |
| WIN-05 / WP-02 | 有界并发写、锁竞争、进程重开不造成部分提交、丢修订或重复事件；锁失败明确返回，不静默改成另一个数据根 | T-28/36 |
| WIN-06 / WP-02 | 非法 nature、只读回放写入、超限/异常请求体、慢请求、非法 JSON/时间等由固定版保护拒绝；每项记录断言且无新增观测 | T-03/27/39 |
| WIN-07 / WP-02 | as_of 后追加/更正/撤回不改变冻结前的 AS_KNOWN 视图；缺 available_at 依据不纳入；完整回顾视图单列；不得直接以当前 take_snapshot 冒充历史 | T-19/31 |
| WIN-08 / WP-03 | 固定时钟下到期瞬间 now == expires_at 已拒绝；仅 G-*、伪造 X-PTDS/key、跨人 RG-* 和失效许可均不能研究读取/执行 | T-29/30/35 |
| WIN-09 / WP-03—05 | 24 逻辑主体、两域、A-F 的授权/拒绝/未回应/撤回流程实际完成；D/E 无研究数据读取；资源接受不代替数据许可；统计核对独立答案 | T-05—15/20/21/33 |
| WIN-10 / WP-05—06 | 原始值不能从日志、错误、缓存、知识索引、Agent 或隔离产物旁路泄露；撤回与 commit 交错可对账；已交付不可伪称召回 | T-15—18/25/34/37 |
| WIN-11 / OCR | 在新隔离环境用真实锁定识别引擎处理固定合成图/PDF；缺依赖/模型或哈希错明确失败，不联网补齐、不替换引擎；假 OCR 只计解析测试 | T-39 |
| WIN-12 / OCR | 同一合成材料经单文件与批量路径，除运行 ID/时间外，规范化字段、原始块、单位重读记录、置信度和 unmatched 定位一致；证据缺失不得正式入库 | T-03/28 |
| WIN-13 / OCR UI | 点击字段能跳到正确原页与区域；覆盖非首页、旋转、裁剪和缩放夹具；页面/坐标基准可核对，转换数值误差不超过预先固定容差，区域与目标字段人工可核对 | 多模态定位扩展 |
| WIN-14 / OCR | 对预先人工标注的合成金标准逐字段核对名称/值/单位/比较符/时点及关联；已确认入库字段全部匹配，故意模糊项允许未提取或待核，不允许错误自动确认；报告分母和未识别项 | T-03；OCR 扩展 |
| WIN-15 / OCR | 保留识别原候选→人工修正/拒绝/确认→原生修订链；未确认、过期复核版本或被拒字段不能进入研究视图；不可定位项显式提示，不假造框 | T-03/19/31 |
| WIN-16 / WP-08 | 在另一全新合成目录按清单复现；回执显示固定基线+组合 build digest，T/ENV/WIN 状态逐项完整；历史 68/13/12 不计本次通过数 | T-24/39/40 |
| WIN-17 / 用药扩展 | 计划/提醒不等于实际服药；补录、剂量/单位、更正和 recorded/available 时间分开；local_operator 不绕过真实主体校验，研究视图遵循 RG-* | T-03/19/29/31 |
| WIN-18 / WP-02/08 | 启用/关闭 OCR 或后续模块后，基础导入、输入保护、许可、时间视图和输出反例重跑；失败即不能交付该组合 | T-03/19/27—31/34/40 |

WIN-13 的转换容差须在渲染夹具中先固定并记录，不能看完结果再调整。WIN-14 的“已确认入库字段全部正确”是这组小型合成夹具的工程门槛，不是临床准确率声明；真实文档、真实病人和疾病判定均未验证。

### W-7 来源索引、回执与当前状态

固定版源码依据（均为本次对比使用的不可变 commit）：

- [固定 PTDS 源码](https://github.com/osszhaoke/sjia-mas-early-warning-platform/tree/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds)。
- [输入保护 input_guard.py](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/input_guard.py)；[观察时间 obs_time.py](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/obs_time.py)；[当前快照 cards.py](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/core/cards.py)。

本机只读证据与能力来源：

- WP-00 基线记录（原始本机材料未随公开包分发）；[Windows 原生只读评估](<../assessments/PTDS-Windows原生适配只读评估.md>)。
- Windows OCR 适配入口（原始本机材料未随公开包分发）；OCR worker（原始本机材料未随公开包分发）。
- 单文件识别（原始本机材料未随公开包分发）；批量路径（原始本机材料未随公开包分发）；历史 OCR 回执（原始本机材料未随公开包分发）。

关联需求：[去中心化 AI 辅助真实世界研究网络——多模态健康资料接入与证据复核需求补充 v0.1](<去中心化 AI 辅助真实世界研究网络——多模态健康资料接入与证据复核需求补充 v0.1.md>)、[去中心化 AI 辅助真实世界研究网络——全模块平台依赖与部署边界核查 v0.1](<去中心化 AI 辅助真实世界研究网络——全模块平台依赖与部署边界核查 v0.1.md>)。

本次只完成文档化；未创建开发根、复制源码、安装依赖、启动 PTDS/OCR/模型/联邦服务或执行上述用例。WP-00 的源码对比子项已完成，但 G0/G1/G2/G3/G4 不因文档更新改为 PASS。未来回执必须分别给出 source_comparison、historical_evidence、current_runtime_tests，不能把“有源码”“旧包通过”“当前端到端通过”混成同一状态。


## 2026-10-22 14:42:19 | Codex | MVP v0.1 已实现并通过 G2

- Action：按用户“更新文档”要求，追加已完成的实现、验收证据和交付入口；保留原计划与所有历史记录。
- Files：本实施计划；[去中心化 AI 辅助真实世界研究网络——MVP v0.1 实现与验收交付索引](<去中心化 AI 辅助真实世界研究网络——MVP v0.1 实现与验收交付索引.md>)。
- Summary：Windows 原生、纯合成数据、本机独立账户、固定统计模板和 AI 替身的完整多人授权研究闭环，P0—P5 / G2 已通过。
- Evidence：2026-10-22 14:07:23 完成的实际总验收回执；本次文档更新重新读取回执，并只读复算构建/安装依赖摘要一致。没有重跑完整验收。
- Authority：本次仅更新文档，不修改代码、安装、启动服务、接真实数据、接外部模型或发布。实施授权与实施操作发生在本次文档更新之前。
- Tool：Codex；具体运行模型版本未独立核实。Timezone：Asia/Shanghai。

### M-0 最新状态与历史正文的读取优先级

> [!important] 当前 MVP 状态
> **Windows 本机、纯合成数据、AI 替身的多人授权研究闭环通过验收。**
> 本节更新前文“尚未创建开发根”“全部运行项 NOT_RUN”“Windows 原生尚未端到端验证”等历史状态，但只针对本节锁定的组合与范围。原接口约束、个人许可真源、用户自治、证据边界及未纳入组件的验收要求继续有效。

本次 MVP 完成点为 **G2，不要求同时完成 G3**。前文以全路线或其他组件讨论的 G3/真实模型/OCR，不因这一 MVP 完成而被视为已实现。旧正文中的 P0/P1“数据包”编号与此次 P0—P5“开发阶段”编号不是同一概念。

### M-1 已实现的固定组合与复用结果

| 项目 | 当前事实与边界 |
| --- | --- |
| 新项目根 | <ORIGINAL_LOCAL_PATH>；既有 PTDS Windows 包与健康数据目录未迁入或覆盖 |
| PTDS 基线 | 822f94a70b3a406b6754d63cd6c7a132d9a44e10；114 个原始 Git blob 保持原字节 |
| 冻结构建 | 38a1ebb36e73a8fd846636803538b6934a654b3d9733d1507265f8cd9d48ce53 |
| 直接复用 | 原生 CSV、SQLite、来源/修订链、已有 Windows 文件锁与时区处理；保留固定版 input_guard 等输入保护 |
| 实际开源组件 | Python 3.13.5 / FastAPI / SQLite；Keycloak 26.8.1 + JDK 21.0.8；OPA 1.21.3；Authlib 1.9.1；pytest、Playwright 1.54.0 + 本机 Edge |
| 新增适配 | 合成隔离入口、AS_KNOWN 与 availability 侧账、私有节点认证、个人 RG 许可、方案与资源版本、两域固定执行、隔离复核、barrier/commit 与收件账本、同源中文界面 |
| 规模与角色 | 24 个独立个人节点、144 条原生观测、28 个独立账户、两个实际执行进程；数据方可以兼任研究者，但按具体研究判权 |
| 未移植/未启用 | Windows OCR、用药、穿戴设备、真实大模型、vantage6、区块链、任意上传、任意算法或 SQL；本组合没有安装 WSL/Docker |

PTDS 是观测真源，个人节点 research.sqlite 是 ResearchGrant 真源，OPA 只是决策器。协作页面不提供全读管理员旁路；未放行结果不进入研究者状态页或 AI 替身。浏览器仅通过协作入口，不能凭 localhost、X-PTDS 或实例 key 绕过研究身份和许可。

### M-2 阶段完成证据

| 阶段 | 当前状态 | 已完成内容 |
| --- | --- | --- |
| P0 | PASS | 隔离配置、固定依赖、显式启动/停止、端口冲突与能力白名单检查 |
| P1 / G1 数据里程碑 | PASS | 24/144 真实 PTDS 导入、重复请求、重启、来源/修订与研究时点视图 |
| P2 | PASS | 真实登录和 OPA、自动/人工授权、拒绝/未回应/反提案/到期/撤回、版本绑定的资源条件 |
| P3 | PASS | 两域实际固定计算、贡献去重、结果隔离、约定复核、撤回屏障、交付与实际模拟受众收件 |
| P4 | PASS | 五组中文页面、独立登录、固定 AI 草拟/人工确认/解释；人工与自动演练使用同一业务接口 |
| P5 / G2 | PASS | 同构建回归、另一全新合成空间、重启恢复、逐项追溯回执与交付 |
| G3、真实 AI / G4、OCR | NOT_RUN / 本版延期 | 没有真实联合后端、模型科研能力或 OCR 集成验收；真实数据未使用 |

### M-3 测试口径、独立答案与证据

- Python：97 项测试通过，另有 36 个子测试通过；两项依赖弃用警告保留。
- 实际 OPA：7/7 策略测试通过；中文完整浏览器演练有 45 项检查通过。
- T-01—T-40：39 PASS，T-38 NOT_RUN。
- WIN：基础 01—10、16、18 共 12 PASS；11—15 和 17 共 6 NOT_RUN。WIN-18 仅覆盖实际启用的基础组合，不声称 OCR 启用组合已回归。
- ENV：6 PASS；ENV-04 容器/远程强隔离与 ENV-05 联合后端等价为 NOT_RUN。
- 上述类别相互覆盖，不能相加为独立测试总数。精确时钟与部分竞态/故障是受控组件断言；真实服务故障、重启、浏览器验证另列，不混作全部真实注入。

| 隔离场景 | 运行标识 | 有效人数 | 个人均值之和 | 总体均值 |
| --- | --- | ---: | ---: | --- |
| A/C/F 获准 | SYN-P3-before-d4334f82 | 12 | 1462.0 | 731/6，序列化误差不超过 1e-9 |
| F 撤回后的新版本 | SYN-P3-after-ce8bc4db | 8 | 548.0 | 68.5 |

两场景使用不同合成空间、realm 与受众身份，不向同一受众连续提供可差分的两组答案。无授权者没有被本次研究读取；重启后原生记录、撤回、交付和收件事实保留。

最终 UI 运行：SYN-P4-ui-69180ffb，桌面 1280×800 / 窄屏 390×844，截图已在实施阶段逐张查看，未发现横向溢出；不是实际手机设备测试。所有本次验收服务在结束时停止，14:08 的五个端口核查无监听。这是验收时点的事实，不是持续监控状态。

证据入口：

- [总验收机器回执](<../../prototype/artifacts/mvp-receipt.json>)。
- [验收报告与截图索引](<../../prototype/docs/ACCEPTANCE-v0.1.md>)。
- [源码、依赖与启动入口](<../../prototype/docs/HISTORICAL-README.md>)。
- [使用与开发说明](<../../prototype/docs/USER-AND-DEVELOPER-GUIDE.md>)。
- [阶段实施与修复历史](<../../prototype/docs/IMPLEMENTATION.md>)。
- [去中心化 AI 辅助真实世界研究网络——MVP v0.1 实现与验收交付索引](<去中心化 AI 辅助真实世界研究网络——MVP v0.1 实现与验收交付索引.md>)。

单阶段回执的 G2: NOT_RUN 或 P3: PARTIAL 只表示它不独立执行完整总验收。当前组合以同摘要的 mvp-receipt.json 为准；历史回执不能替代修改后构建的重验。

### M-4 已知限制、后续建议与待决

**事实/未验证：**本机宿主和固定代码受信；进程分开不是恶意代码沙箱。ReleaseAuthority 是本地权威，不是共识网络。已交付副本不能召回；本空间单汇总预算不是通用差分隐私。拒绝与未回应分别记录，但不读取拒绝者健康数据，不宣称选择偏倚已消除。UI 原始撤回事件中的 release_barrier: PENDING 保留写入时事实，后到确认在操作响应和 release.sqlite；跨账本合并时间线尚未提供。

**建议而非已确认开发任务：**先由使用者按交付说明走一次独立账户演示，收集阻碍理解的交互问题；优先考虑审计合并时间线、失败后恢复说明和测试证据可读性，再决定新增能力。不得把这段建议当成自动启动、派发或下一轮实现授权。

**仍需用户选择/另行授权：**下一阶段优先 OCR/证据定位、真实 AI、更多研究模板还是 G3；真实数据的治理和评估要求；后续维护人与资源预算。OCR、穿戴、影像、病历叙述等原需求保留但未验收，不能写成 MVP 已支持。

本次验收采样峰值 RSS 之和为 4280.82 MiB；验收结束 D: 剩余 9.113 GiB（全卷值、非项目占用）。继续多轮演练前关注空间；不据此自动删除历史证据、停止其他服务或调整系统。

