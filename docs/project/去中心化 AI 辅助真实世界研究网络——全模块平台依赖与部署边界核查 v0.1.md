> 公开整理副本（2026-10-23，Codex）：保留原有结论、日期和署名；本机路径与私有材料链接已移除。历史的 PASS/NOT_RUN 仅适用于文中注明的构建和日期；不表示本次公开源码包已在新环境完成端到端复现。

# 去中心化 AI 辅助真实世界研究网络——全模块平台依赖与部署边界核查 v0.1

> [!important] 当前结论与证据边界
> 整套研究网络后续很可能需要 Linux 执行环境，但不要求所有模块迁入 WSL，也不要求每位参与者安装 WSL。Windows 原生个人节点与 Linux 计算节点可以共存。
>
> 本文记录 2026-10-22 的官方文档/公开源码核查及已有笔记复核，不是部署验收。没有安装、启用 WSL、启动服务、修改代码、读取真实病历或运行研究。这里的“可运行路径”不等于已在本机跑通。

- 编制与更新时间：2026-10-22 10:42:51（Asia/Shanghai）。
- 操作者：Codex；具体运行模型版本未独立核实。
- 需求与实施基线：[去中心化 AI 辅助真实世界研究网络——合成数据最小原型实施计划 v0.2](<去中心化 AI 辅助真实世界研究网络——合成数据最小原型实施计划 v0.2.md>)。
- 候选清单基线：[去中心化 AI 辅助真实世界研究网络——模块选型研究 v0.1](<去中心化 AI 辅助真实世界研究网络——模块选型研究 v0.1.md>)；后者涉及 PTDS 定位和最小组件集的旧建议，以实施计划 v0.2 为准。
- 多模态范围：[去中心化 AI 辅助真实世界研究网络——多模态健康资料接入与证据复核需求补充 v0.1](<去中心化 AI 辅助真实世界研究网络——多模态健康资料接入与证据复核需求补充 v0.1.md>)。
- 本文版本是平台依赖核查 v0.1，不把既有实施计划重命名为 v0.3，也不表示已选择或集成所有候选。

## 1. 已确认、证据、建议与待决

| 标签 | 含义 | 本次适用内容 |
| --- | --- | --- |
| C 已确认 | 用户确认的目标与边界 | PTDS 作为个人研究节点；先只用合成数据验证多人授权研究；本轮更新文档 |
| F 文档事实 | 本次检索到的官方说明、固定源码或现有笔记内容 | 平台发行包、容器/集群要求、版本差异；不是本机验证 |
| S 建议 | 尚未实际采用的工程路线 | Windows 个人入口加按需 Linux 执行层；延后不必要常驻服务 |
| Q 待决 | 需要选择或执行证据才能确认 | vantage6 版本线、WSL/VM/远程 Linux、资源预算、维护人和部署权限 |

只读评估或文档更新不授予安装、服务变更、真实模型外发、真实数据接入或生产部署权限。既有合成原型测试的 NOT_RUN/BLOCKED 状态，不能因本次文档更新改为 PASS。

## 2. 判定口径：Linux 依赖不等于 WSL 依赖

1. **Windows 原生路径**：直接使用 Windows 发行包或受支持的 Python/R/Java/Node 运行方式，不要求 Linux 内核。
2. **Linux 容器路径**：软件及其依赖运行在 Linux 容器中。在 Windows 上需要相应 Linux 承载环境；WSL2 是一个选择，不是这类开源项目特有的要求。
3. **Linux 服务端/集群路径**：完整系统按 Linux 服务器或 Kubernetes 规划更合理，不宜把全部运维工作视为一个小兼容层。
4. **设备平台依赖**：手机、Apple Watch、macOS Vision、iOS 构建环境等不能由 WSL 替代。
5. **待核实**：没有 Windows 成品包或文档未声明，不等于技术上绝对不能移植；但也不能承诺少量适配即可运行。

Docker Desktop 当前文档列出 WSL2、Hyper-V 及 Docker VMM 等后端，具体可用性取决于安装模式、系统和功能状态。Docker 支持某种后端，不等于某个项目已验证该组合。远程 Linux 节点可以使 Windows 客户端不安装本地 WSL，但会引入托管者、网络与数据可见性问题。[Docker Windows 安装说明](https://docs.docker.com/desktop/setup/install/windows-install/)

本表区分客户端与服务端、运行与源码构建、库级使用与完整平台、合成原型与生产环境。特别是“有 Python 包”与“有 Java JAR”都不足以证明完整系统无需 Linux。

## 3. 十一个模块的平台依赖矩阵

以下列出现有候选，不代表全部应安装。不同模块共用同一个项目时不重复计算独立服务。

| 模块 | 可不依赖 WSL 的路径 | 引入 Linux 环境或尚需核实的部分 | 当前处理 |
| --- | --- | --- | --- |
| M-01 身份 | Keycloak 有 Windows ZIP/kc.bat 路径及 Windows 服务文档 | 若选 Medplum 全栈认证，其服务端依赖随全栈评估；GA4GH Passports 本身是规范 | G2 的 Keycloak 可优先评估原生路径；未运行 |
| M-02 采集 | PaddleOCR、Umi-OCR 有 Windows 路径；CARP 采集端属于手机/可穿戴环境 | ODK Central 使用 Docker Compose；RADAR-base 完整后端采用 Kubernetes；ebook/RapidOCR 的具体版本、模型及工作流另验 | G1 仍只使用受控合成 CSV；多模态扩展不自动并入首期 |
| M-03 数据空间 | PTDS 核心按固定源码评估小范围原生适配；PostgreSQL 有 Windows 包；HAPI FHIR 可走 Java/Maven 非容器路线 | Medplum 便捷全栈含 Redis、PostgreSQL、服务端和前端容器；MIDATA 安装流程偏 Linux；Solid 原生 Windows 组合尚未验收 | PTDS/SQLite 是当前首期路径，其他方案按缺口接入 |
| M-04 授权 | OPA 有 Windows 可执行文件；身份认证与许可事实仍分开 | Cerbos 本次核查 v0.56.0 成品包仅见 Linux/macOS，Windows 原生构建未验证；PySyft 请求机制随具体版本另验 | 继续以 OPA 为候选，不因某个替代方案增加整体移植 |
| M-05 研究方法 | HADES 官方有 Windows 的 R/Rtools/Java 配置；原型简单统计不需 Linux | Broadsea 整套 ATLAS/WebAPI/HADES 走 Docker；OpenSAFELY 的可复现执行也用 Docker；单包 DQD/CohortDiagnostics/Strategus 的具体依赖仍需锁定 | 不为合成流程先装完整 OHDSI 平台 |
| M-06 知识证据 | Zotero 有 Windows 版；现有本地 ai-research-workflow 可按已登记入口复用，当前服务健康未重验 | 新向量数据库、检索服务尚未选择；其平台依赖不能预先判定 | 使用固定公开证据包优先；不先建新常驻知识平台 |
| M-07 AI 助手 | LangGraph/PydanticAI 库级使用不要求一个 Linux 服务端，可作为 Windows 路径候选 | 完整 Agent 服务、checkpoint 后端、推理引擎和插件各有依赖；部分容器化部署会引入 Linux | G2 保留替身与真实模型分开记录；不因 AI 名称默认需要 WSL |
| M-08 调度 | Prefect 有 Windows server/worker 文档；Temporal CLI 的本地开发服务器支持 Windows | Temporal 生产集群不能用开发服务器结论替代；Docker/Kubernetes Worker 随执行环境变化 | 首期不叠加两套通用调度平台；与 M-09 共用任务后端 |
| M-09 多节点计算 | 研究客户端与计算节点可分离；Windows 客户端不必部署整个后端 | vantage6 4.x 为 Docker 路线、5.x 为 Kubernetes 路线；DataSHIELD 服务端组合与 Arachne 优先按 Linux 计算环境评估；PySyft 另核版本 | 最可能推动 G3 引入 Linux 环境的模块；未安装 |
| M-10 输出与隐私 | OpenDP 当前提供 Windows wheel；Quarto 有 Windows 发行版；RO-Crate 是打包规范 | Presidio 文本/图像组件及附加依赖分开验；任意引擎是否支持 Windows 不等于输出隐私保证 | 延用出口控制与查询历史契约；不默认加噪声即安全 |
| M-11 审计与复现 | SQLite/PostgreSQL、OpenTelemetry Collector 有 Windows 路径 | 区块链未选定且非首期必需；链或数据库都不能自动保证资料真实或对管理员不可篡改 | 审计业务事件与运维日志分开，不为此提前安装 WSL |

矩阵依据：

- 身份/权限：[Keycloak ZIP](https://www.keycloak.org/getting-started/getting-started-zip)、[Keycloak Windows 服务](https://www.keycloak.org/server/windows-service)、[OPA](https://www.openpolicyagent.org/docs)、[Cerbos v0.56.0 发行资产](https://github.com/cerbos/cerbos/releases/tag/v0.56.0)。OPA 运行有 Windows 包，不等于其源码构建脚本无需 Bash/Make。
- 采集：[PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)、[Umi-OCR](https://github.com/hiroi-sora/Umi-OCR)、[CARP](https://github.com/carp-dk/carp.sensing-flutter)、[ODK Central 安装](https://docs.getodk.org/central-install/)、[RADAR-Kubernetes](https://github.com/RADAR-base/RADAR-Kubernetes)。
- 存储：[PostgreSQL Windows](https://www.postgresql.org/download/windows/)、[HAPI FHIR starter](https://github.com/hapifhir/hapi-fhir-jpaserver-starter)、[Medplum 全栈容器](https://github.com/medplum/medplum/blob/main/packages/docs/docs/self-hosting/running-full-medplum-stack-in-docker.md)、[MIDATA](https://github.com/MIDATAcooperative/open-midata-server)。
- 方法与知识：[HADES Windows 环境](https://ohdsi.github.io/Hades/rSetup.html)、[Broadsea](https://github.com/OHDSI/Broadsea)、[OpenSAFELY Docker](https://docs.opensafely.org/install-docker/)、[Zotero Windows 下载](https://www.zotero.org/download/)。OpenSAFELY 旧说明中的 Docker 后端操作不可代替当前 Docker 官方要求。
- Agent 与调度：[LangGraph 库](https://docs.langchain.com/oss/python/langgraph/install)、[PydanticAI](https://ai.pydantic.dev/install/)、[Prefect Windows](https://github.com/PrefectHQ/prefect/blob/main/docs/v3/how-to-guides/self-hosted/server-windows.mdx)、[Temporal 开发服务器](https://github.com/temporalio/documentation/blob/main/docs/develop/run-a-development-server.mdx)。
- 输出与审计：[OpenDP 发布文件](https://pypi.org/project/opendp/#files)、[Quarto 下载](https://quarto.org/docs/download/)、[RO-Crate](https://www.researchobject.org/ro-crate/about_ro_crate)、[OpenTelemetry Windows](https://opentelemetry.io/docs/collector/install/binary/windows/)。

## 4. vantage6 的版本分岔：必须先锁定再部署

| 项目 | 4.15.2 固定 tag | 5.x 当前文档 |
| --- | --- | --- |
| 基本运行方式 | 节点、服务端、算法使用 Docker 容器 | Kubernetes 环境 |
| Python 文档基线 | 3.10 | 3.13（文档说明适用于 5.0.0 及以后） |
| Windows 个人开发路径 | 官方推荐 Docker Desktop，并启用 WSL | Docker Desktop Kubernetes 可作开发环境；不能据此推定生产适用 |
| 对原型的影响 | 更接近此前最小合成原型的部署设想 | 集群、网络策略、资源和回归范围需重新评估 |
| 当前选择状态 | 候选，尚未完成版本/镜像锁定与运行验收 | 候选，未批准迁移；不得静默“升级最新版” |

来源：[4.15.2 固定源码要求](https://github.com/vantage6/vantage6/blob/version/4.15.2/docs/common/requirements-node-server.rst)、[5.x 当前节点要求](https://docs.vantage6.ai/en/main/node/requirements.html)。

> [!warning] 不把合成环境当生产隔离证据
> 5.x 当前文档明确提醒 Docker Desktop Kubernetes 不能可靠落实其所需的出站网络策略，不推荐用作生产 vantage6 节点。创建 NetworkPolicy 对象不等于实际阻断网络；必须在最终选择的执行环境内验证。[官方要求与警告](https://docs.vantage6.ai/en/main/node/requirements.html)

历史选型稿写“最新非预发布为 4.15.2”，本次需收窄：核查时 GitHub 的 latest 指针为 4.15.2，但 releases 同时存在非预发布 5.0.3，二者均在 2026-09-21 发布。latest 指针不是“没有更高版本线”的证明，不能据此继续混用 main/stable/tag 文档。[4.15.2 发布](https://github.com/vantage6/vantage6/releases/tag/version/4.15.2)、[5.0.3 发布](https://github.com/vantage6/vantage6/releases/tag/version/5.0.3)

固定版本至少记录：仓库、tag、commit、镜像 digest、Python/依赖锁、匹配文档版本、容器/集群后端和网络策略实现。其他后端是否兼容同样要有实测，不因 Docker 支持替代后端而自动标为通过。

## 5. 其他联合计算及较早候选

| 候选 | 平台判断 | 仍缺证据 |
| --- | --- | --- |
| DataSHIELD + Opal/Rock | 研究者 R 客户端与服务端可分开；完整服务端优先按 Linux/容器路线规划 | Opal 是 Java 服务不能证明 Rserve/Rock、隔离和所有函数都在 Windows 原生支持；需按方法验证 |
| DataSHIELD + Armadillo | 主服务可用 JAR，但 DataSHIELD 的 R profile 仍涉及 Docker | 不能只测试 Java 启动就宣称整套原生兼容 |
| dsOMOP | OMOP/分析桥梁，平台依赖随客户端、服务端和方法组合 | 不自动消除 DataSHIELD 服务端依赖 |
| Arachne | 官方 Docker 部署路径，按 Linux 容器执行环境规划 | 固定版本及算法执行/出口检查 |
| PySyft/SyftBox | 分子项目和代际核实；当前 syft 0.10+ 与旧 ≤0.9 API 不同，研究数据/任务在 syft-rds | 版本、传输、身份和后台服务的真实依赖；不能只按旧 Datasite 教程分类 |
| Community Solid Server | Node.js 直接启动，Docker 可选 | Windows 路径/文件权限及所选存储后端未在本机验证 |
| LibreClinica | 当前系统要求列 Debian/Ubuntu | Windows 原生完整组合不能当成已支持 |
| Beiwe | 后端按 Linux/服务器规划；README 保留部分本地队列流程的 WSL 不兼容提醒 | 该历史提醒对现代 WSL2 的适用性未实测，不能承诺装 WSL 就解决 |
| Synthea | Java 项目并提供 gradlew.bat，是原生合成数据生成候选 | 锁定版本及生成结果验收；首期固定夹具不必依赖它 |

来源：[Opal](https://opaldoc.obiba.org/en/dev/admin/installation.html)、[Rock](https://rockdoc.obiba.org/en/latest/admin/installation.html)、[Armadillo](https://molgenis.github.io/molgenis-service-armadillo/pages/dev_guides/)、[Arachne](https://github.com/OHDSI/Arachne)、[PySyft](https://github.com/OpenMined/PySyft)、[Solid Server](https://communitysolidserver.github.io/CommunitySolidServer/latest/docs/)、[LibreClinica](https://libreclinica.org/download.html)、[Beiwe](https://github.com/onnela-lab/beiwe-backend/blob/main/README.md)、[Synthea](https://github.com/synthetichealth/synthea)。

## 6. PTDS、ebook 与设备：防止跨版本误推

### 6.1 公开固定快照与本机定制包分开

原型目前采用 PTDS commit `822f94a70b3a406b6754d63cd6c7a132d9a44e10`。上一轮“小范围 Windows 核心适配值得尝试”只适用于这个基线及其限定功能，不表示当前所有 PTDS 分支都没有 Windows 能力。

本次更新笔记时另见 PTDS Windows项目内置识别适配与端到端排障记录（原始本机材料未随公开包分发）：其 2026-10-15 记录描述另一部署目录中的 Windows OCR worker、项目独立环境与既往回归回执。这里只核实“笔记存在并有该记录”，未打开病历、重跑测试或确认当前服务状态。

因此：

- 不把该定制包的测试数迁入公开快照或本研究原型的完成率。
- 不把公开快照的平台限制写成“PTDS 整体没有 Windows OCR”。
- 如考虑复用该包，应先做代码/版本差异、来源与许可、隔离目录、合成夹具和受控接口的只读对照，再决定是否移植；本次不授权移植。
- WSL 不能提供 macOS Vision；可复用 Windows OCR 适配是另一技术路线，不是让苹果框架在 WSL 中运行。

### 6.2 多模态与人工核对不由操作系统解决

- ebook/RapidOCR 的引擎、模型和 Windows 封装需要按实际版本核验；OCR 识别好坏须用字段、关系与定位的标注基准衡量。
- 页码、区域框、旋转/裁剪坐标变换、字段到原件关联、人工确认/修改/无法判断记录属于接入契约与界面能力；迁到 WSL 不会自动补齐。
- CARP、Apple Health/Health Connect 和设备接入取决于手机权限、平台 SDK、协议与可导出数据；iOS/macOS 专用构建能力不能由 WSL 替代。
- 影像序列、波形、视频等专用后端尚未选型，不新增“已选产品”或 Windows 支持承诺。
- FHIR、OMOP、Phenopackets、GA4GH Passports、RO-Crate 是规范或数据模型；操作系统限制来自具体实现，不来自规范名称。

## 7. 建议部署路线，不是执行命令

### S-01：Windows 个人入口，按需增加 Linux 执行层

1. **G0/G1**：只读确认基线、可复用适配和隔离边界；获准后再验证 PTDS 核心与固定合成夹具。
2. **G2**：Keycloak、OPA 及本地执行后端可优先评估 Windows 路径，验证主体、许可、撤回和结果出口。只有 Local 回执不能算 vantage6 集成。
3. **G3**：先决定 vantage6 版本线。4.15.2 可评估官方 Windows/Docker Desktop/WSL 路线，或单独 Linux 节点；5.x 则单列 Kubernetes、网络策略和资源验收。
4. Medplum、OHDSI 全栈、RADAR-base、ODK、DataSHIELD 不同时进入首期，只有明确缺口才启动各自依赖评估。
5. 正式网络可以有不同操作系统和托管方式；需要稳定的是授权、来源、输入/输出、取消和回执契约，而非全网使用同一桌面系统。

远程部署不意味着可以发送数据：节点执行方、管理员、备份方和模型服务能看到什么，都要写进信任边界与授权条件。首期只用合成数据；同一宿主机的多进程/容器不能证明对宿主机管理员保密。

### S-02：优先减少常驻依赖，而不是全面移植

暂不以“所有模块 Windows 原生”或“所有模块必须 WSL”作为产品要求。若某关键项目需要深度移植，重新比较 Linux 承载、替代组件和维护成本；不默认开展大改。

## 8. 对实施计划的增量工作与验收

不改动原 T-01—T-40 编号。新增以下部署证据清单，作为 WP-00/WP-07 的前置与附加验收，当前均为计划且未运行：

| 编号 | 验收对象 | 通过所需证据 |
| --- | --- | --- |
| ENV-01 版本一致 | 项目及依赖固定 | tag、commit、镜像 digest、文档版本匹配；无浮动 latest；4.x/5.x 不混用 |
| ENV-02 Windows 核心 | PTDS/适配与原生组件 | 在获准隔离目录导入、重启、来源回查；用实际日志证明，不以语法检查替代 |
| ENV-03 后端隔离 | 执行域与数据挂载 | 仅合成目录、最小投影、独立端口/身份；无真实库、宿主敏感目录、管理 socket 暴露给算法 |
| ENV-04 网络边界 | 选定 Docker/Kubernetes/远程执行环境 | 用受控反例验证未许可网络访问被阻断；策略配置存在不等于生效 |
| ENV-05 同一研究契约 | Local 与真实联合计算后端 | 同一许可、撤回、去重、时点视图和输出反例复跑；真实外部任务 ID 可对账 |
| ENV-06 资源预算 | 全部实际启用组件 | 记录空闲/峰值 RAM、CPU、磁盘、GPU 如适用及维护人；不使用未经测量 SLA |
| ENV-07 停止与恢复 | 原型生命周期 | 正常停止与重启后许可/撤回/交付账本一致；不改现有服务，未知任务不伪成功 |
| ENV-08 回执分层 | 文档/单元/运行/生产声明 | 明确 PASS/FAIL/BLOCKED/NOT_RUN；合成通过不外推真实数据、恶意管理员防护或临床有效性 |

运行清单建议增加：`host_os`、`execution_os`、`deployment_mode`、`component_versions`、`image_digests`、`documentation_refs`、`network_enforcement_evidence`、`synthetic_data_root`、`resource_measurements`、`tests_not_run`。这些是拟议字段，不是已完成接口变更。

## 9. 尚未决定

- 本轮不决定启用 WSL，也不决定安装 Docker/Kubernetes。
- vantage6 采用 4.15.2 还是 5.x？需要维护周期、固定版本安全状态、所需能力和本机资源一起评估；部署更轻不自动意味着长期更合适。
- Linux 执行域放本机、独立设备还是远程？实际访问者与权限、预算、网络及维护责任未定。
- 是否复用已记录的 PTDS Windows 定制实现？固定源码对照与合成回归未做，不默认合并。
- 多模态真实解析引擎、影像/波形后端和穿戴设备优先级仍待选择。
- 各原生路线的本机安装和端到端兼容仍未验收；本文不声称现有 WSL/Docker/硬件满足要求。

## 2026-10-22 10:42:51 | Codex

- Action：按用户“更新文档”要求，新增全模块平台依赖核查，并向实施计划 v0.2 与选型研究 v0.1 追加对应修订。
- Files：本文及两份基线文档；不覆盖、删除或重命名历史笔记。
- Summary：区分 Windows 原生、Linux 容器、Linux/Kubernetes 服务端、设备平台与未验证路径；补充 vantage6 版本分岔、PTDS 固定快照/定制包边界与 ENV-01—ENV-08。
- Evidence：本轮前序官方网页/公开源码检索结果，以及本次读取的既有计划、选型与 PTDS Windows OCR 记录；本次文档落库不是产品测试。
- Authority：仅文档更新；无安装、代码修改、服务启动、真实数据、模型外发、生产部署或跨线程派发。
- Tool：Codex，通过 Obsidian MCP 写入；具体模型版本未独立核实。
- Timezone：Asia/Shanghai。
