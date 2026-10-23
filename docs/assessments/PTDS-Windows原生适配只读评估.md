> 公开整理副本（2026-10-23，Codex）：保留原有结论、日期和署名；本机路径与私有材料链接已移除。历史的 PASS/NOT_RUN 仅适用于文中注明的构建和日期；不表示本次公开源码包已在新环境完成端到端复现。

# PTDS Windows 原生适配只读评估

评估对象：固定提交 822f94a70b3a406b6754d63cd6c7a132d9a44e10，solutions/ptds。  
编制：Codex；时间：2026-10-20T11:07:55+08:00（Asia/Shanghai）；模型具体版本未独立核实。  
本轮边界：不改应用代码、不安装、不启动 PTDS/WSL/Docker 或其他服务、不接真实数据。只新增本评估及证据文件。

## 1. 决策摘要

**合成研究需要的 PTDS 核心，有条件地适合先做小范围 Windows 适配；完整 PTDS 功能不能靠一个小兼容层解决。现在不必立即转向 WSL。**

关键依据：

1. 不是从零移植。原生 outbox 已包含 msvcrt 文件锁、Windows 下不执行目录 fsync 的分支；bridge/oura 有 O_BINARY 处理；主入口已调用时区回退。
2. 本次静态导入审计发现的明确、无条件 Unix 专属导入阻断，集中在 Muse 的 fcntl。它是会话资产/设备相关扩展，不是 CSV/H1/SQLite 必需的数据路径。
3. Muse 不能“只换一把锁”：安全打开、目录落盘、所有者/权限检查、外部组件也需要处理。对首期无需 Muse 的合成研究，正确的小改路线是**功能可用性门控与延迟加载**，不是伪造兼容实现。
4. 原生 Windows 仍要验证锁竞争、文件发布、重开恢复、junction/重解析点边界。现有 Windows 分支是可复用代码，不是已通过的 Windows 验收。
5. 本机现有 Python 目录已有 tzdata 2025.2；三种时区文件可由标准库解析，不能把本次 -S 检查中找不到时区误判成机器必须安装 tzdata。

建议状态：WINDOWS_SYNTHETIC_CORE_CANDIDATE；未实施、未运行。固定源码原样仍是 WINDOWS_NATIVE_BLOCKED；WP-00/G0 仍未验收。

这里的“小范围”是有边界的工程判断，不是承诺只改几行，也不是完整跨平台产品认证。

## 2. 本轮证据范围

- 从固定提交获取 GitHub tree 和 tarball，归档只在内存中读取，没有解压源码到磁盘，没有执行其中代码。
- 对 PTDS 的 **114 个文件逐个核对 Git blob SHA**，与固定提交 tree 清单一致。
- 全部 **72 个 Python 文件、22,592 行**完成 AST 语法解析与导入/平台调用扫描；再人工复核核心调用点。AST 解析不执行 import，也不是单元测试。
- 补充检查网页 JS/HTML 的 Muse 入口，确认页面和直接 API 都需要能力门控。
- 本机仅做标准库属性检查、D 盘文件系统类型查询、现有 tzdata 元数据及 TZif 文件读取；没有创建锁、数据库、链接或测试目录。
- 核对 Python 3.13 官方文档与 Microsoft Win32 文档。检索扫描存在误报（例如变量 grp/resource），不把所有命中项都当平台依赖。
- 沿用本任务 WP-00 已完成的工具台账发现结果；未注册或部署 PTDS，未更改台账、知识库或实施计划。

范围不包括：执行全部 Python 文件、完整动态调用覆盖、所有前端行为、文件系统写入/崩溃实验、Windows 安全审计或临床方法验证。

## 3. 平台依赖清单

路径均相对于 solutions/ptds；行号属于本次固定提交。

| 分类 | 源码依据 | 实际影响 | 首期建议 |
| --- | --- | --- | --- |
| Muse 无条件导入 | server.py:92；muse_sessions.py:10 | fcntl 在本机 Windows 不存在，阻断整个主入口 | 主入口延迟加载；关闭 Muse 时 API 明确不可用 |
| Muse 安全文件操作 | muse_sessions.py:69–131、199–219；muse_daemon.py:35 | O_NOFOLLOW/O_DIRECTORY/O_NONBLOCK/getuid、0700 所有者校验、目录 fsync；不能机械替换常量为 0 | 首期不移植 Muse 后端；以后独立评审 Windows 等价语义 |
| Muse 间接调用 | starling_history.py:60–99；server.py:962–1034 | 历史查询函数另有 from muse_sessions import Store；状态接口即使组件缺失仍调用 Store.list() | 处理第二入口和异常分支；不可用不伪装为零条 |
| H1/outbox 文件锁 | core/startorch_outbox.py:19–23、230–246 | 已有 msvcrt 字节锁；超时行为不同于 POSIX flock | 直接复用，先测竞争/超时/异常退出，暂不重写 |
| H1 不覆盖发布 | core/startorch_outbox.py:249–272 | fsync 文件 + 同目录临时文件硬链接发布；Windows 已跳过目录 fsync | 在本地 NTFS 测试；不能用普通覆盖/复制替代不可覆盖语义 |
| 数据库路径约束 | core/sqlite_util.py:35–49；其他路径检查 | 使用 is_symlink 和链接计数，未看到显式 junction 检查；Windows 目录联接不等于普通符号链接 | 小兼容层补齐 Windows 路径/重解析点检查；根目录禁止旧实例和路径别名 |
| 时区 | server.py:29–33；core/tzcompat.py:12–32 | 主入口已有固定上海/UTC 回退；不是通用 IANA/DST 替代 | 优先使用现有真实时区数据；回退只允许受限合成范围并明示 |
| 原子替换与权限 | batch.py:44–50；state_reports.py:223–238、338–360；bridge.py:564–570 | os.replace/os.link 有跨平台接口，但占用、共享、权限、持久性仍需实测；chmod(0600)不是 Windows DACL | 核心先复用并验收；报告推送/设备写路径首期关闭 |
| OCR | recognize.py:168–179；tools/ocr_vision.swift | 明确依赖 macOS Vision/Swift；非 darwin 拒绝 | 首期只 CSV/手工合成录入；未来另接跨平台 OCR |
| 桌面/蓝牙/通知 | desktop_tail.py:43–66；pillbox.py:25–47；core/cards.py:469–474 | xcrun、AppKit/WebKit/CoreBluetooth、osascript | 关闭；已有部分平台判断，构造 Manager 不等于启动原生桥 |
| 手机 QR/推送 | phone_tail.py:192、233–239；report_webpush.py:59、99–122 | OpenSSL CLI、Swift/CoreImage、POSIX 私钥 mode 校验 | 首期禁用对应入口；以后独立做 QR/凭据/证书适配 |
| 凭据与模型进程 | oura.py:38–68；recognize.py:379–384；starling_memory.py:113–118 | macOS Keychain 分支；非 Mac 文件回退；llama-server 和用户目录日志 | 不调用真实模型/设备；隔离密钥、日志和二进制目录；仅配置关闭不等于强隔离 |
| 启动和后台线程 | server.py:813–823、2040–2058；phone_tail.py:675–692 | 即使功能关闭仍有 Manager 构造、恢复/撤回逻辑和后台线程 | 严格新空根；按能力配置限制无关入口/工作线程，不能复用旧真实目录 |
| 测试/外部资源缺失 | evidence_pack.py:124 等 | 公共包无 tools/run_tests.py、Muse 固定组件及部分 Swift 桥源码 | 与平台问题分列；不以安装 Linux 冒充补齐资源 |

核心来源：[outbox](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/core/startorch_outbox.py#L19)、[Muse 文件安全代码](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/muse_sessions.py#L69)、[历史查询](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/starling_history.py#L60)、[SQLite 路径检查](https://github.com/osszhaoke/sjia-mas-early-warning-platform/blob/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds/app/core/sqlite_util.py#L35)。

### 3.1 已有 Windows 分支可以复用，但不能扩大其保证

outbox 在 Windows 使用 msvcrt.LK_LOCK，读取同一个锁文件的第一个字节。官方文档确认可锁定 EOF 之后的区域，所以“新锁文件为空”本身不是已确认 bug；但拿不到锁时的重试次数有限，必须覆盖超时而非无限等待。[Python msvcrt](https://docs.python.org/3.13/library/msvcrt.html)

outbox 也有 Windows 跳过目录 fsync 的分支。代码注释把它解释为 NTFS 日志保障，**本评估不把该注释当作与 POSIX fsync 完全等价的崩溃持久性证明**。要分别验证正常重开、进程中断恢复；未做断电实验时不能声称断电保证。[Microsoft FlushFileBuffers](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-flushfilebuffers)

本机 D 盘已确认 NTFS，符合硬链接候选条件；同卷和实际权限仍需验证。不得把“有 os.link 函数”当作具体路径必然支持。[Microsoft 硬链接与 junction](https://learn.microsoft.com/en-us/windows/win32/fileio/hard-links-and-junctions)

### 3.2 安全打开与权限是移植边界，不是语法问题

- Python 3.13 在 Windows 对 mkdir(mode=0o700)已有特殊 ACL 处理，因此不能笼统地说 Windows 忽略所有 mode。
- 但 chmod(0o600)、st_uid/getuid、Unix permission bits 不构成完整 Windows 权限实现；Muse 的这些检查不能原样成立。
- is_symlink() 与 is_junction() 是不同检查。应将 junction、其他不接受的重解析点、UNC/共享盘、保留名、盘符相对路径纳入所选合成环境的前置拒绝规则。
- 检查后再打开仍可能有路径竞争；对同用户恶意进程/管理员的强防护不能靠几次 Path 检查宣称完成。本原型仍是受信本机合成环境。
- 如以后必须完整支持 Muse，需要 Win32 句柄/重解析点、安全描述符、锁和持久化语义的单独适配，不能用空函数、常量置零或只检查权限位来通过验收。

依据：[Python os.mkdir / chmod](https://docs.python.org/3.13/library/os.html)、[Path.is_junction](https://docs.python.org/3.13/library/pathlib.html#pathlib.Path.is_junction)、[Windows 文件访问控制](https://learn.microsoft.com/en-us/windows/win32/fileio/file-security-and-access-rights)、[CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)。

### 3.3 时区是“已有资源待接通”，不是已确认安装缺口

本次 Python 3.13.5 的 -I -S -B 标准库检查中，TZPATH=[]，直接 ZoneInfo 查找失败。-S 排除了 site-packages，不能据此判断普通运行环境没有 tzdata。

随后只读检查同一解释器的 site-packages：

- tzdata 版本元数据为 2025.2。
- Asia/Shanghai、UTC、America/New_York 文件存在，使用 ZoneInfo.from_file 解析成功。
- 2026 年 1 月/7 月：上海均 +08:00，纽约分别 -05:00/-04:00。
- 没有执行 tzdata 包初始化、site 启动代码或 PTDS 模块，也没有安装任何东西。

因此暂未发现要新增时区包的必要；后续要验证实际启动器对这份数据的可见性与版本锁定。现有 tzcompat 固定偏移回退可用于明确的 2026 上海合成夹具，但没有日期范围强制，不能据此承诺历史上海时间或其他 DST 地区正确；直接运行 core 下脚本也未必走主入口的回退初始化。[Python zoneinfo](https://docs.python.org/3.13/library/zoneinfo.html)

## 4. 推荐的小改路线：合成核心能力配置

建议能力配置名 SYNTHETIC_CORE（只是设计名称，尚未开发）：

| 保留并真实验证 | 显式不可用，不伪装成功 |
| --- | --- |
| 独立合成实例、CSV 导入、原值/单位/时间 | Muse 会话与设备采集 |
| SQLite 正式观测、修订、来源、H1 outbox | macOS OCR、药盒/腕带桥、桌面置顶窗 |
| 原生保存、重开、读取、已有本地授权语义 | 手机 QR/外部推送、真实设备账号 |
| 后续 ResearchGrant 适配所需数据入口 | 真实 AI 模型进程、任意外部工具执行 |

实现方式是“少量能力门控 + Windows 路径/运行环境辅助”，不是完整 POSIX 模拟层。关闭扩展不应替换 CSV/SQLite 真路径，更不能把多人研究功能写成 PTDS 已有能力。

### 4.1 具体改动候选（本轮全部未改）

| 文件/位置 | 建议改动 | 规模判断 |
| --- | --- | --- |
| app/server.py | 去掉对关闭扩展的强制加载；Muse GET/POST 在构造 Store 前明确拒绝；给主入口、相关 API 和无关工作线程一致的能力状态 | 必需、局部；要覆盖异常处理中的 MuseError 引用，不能只包一层 try/except import |
| app/starling_history.py | 延迟 Muse 读取，并显示未检查/不可用；有旧 Muse 数据时不得静默报“零条” | 必需、局部；查询与回答两边同时修正 |
| app/web/ptds_live.js | Muse 两处入口和轮询按后端能力显示不可用；不要允许 UI 发起必败流程 | 必需、局部；前端隐藏不能替代后端拒绝 |
| app/core/sqlite_util.py + 新路径辅助模块 | 保留原数据库 schema/事务；扩充 Windows 路径前置检查，根与内部文件均校验 | 必需、局部候选；不能宣称抵御任意同用户进程竞争 |
| 新合成启动器，或小改 run_demo.py（二选一） | 显式解释器、UTF-8、配置/key/端口、新空数据根；限定现有 tzdata、密钥与日志目录；清理继承的 PTDS 默认指向 | 必需；不修改全局 PATH/环境，不接现有服务 |
| 新能力描述模块 | 维护 enabled/disabled/unavailable 原因；供服务器、历史查询和页面共用 | 建议新增薄层，避免多个开关互相矛盾 |
| core/startorch_outbox.py | 优先不改；测试已有 Windows 锁/硬链接/恢复；只有具体失败才追加修正 | 有条件，不为整齐而重构 |
| core/tzcompat.py | 优先不改默认逻辑；在启动器验证数据版本和回退范围；若做通用产品再约束历史回退 | 有条件 |
| config / README / 新测试 | 固定合成能力配置、支持边界、运行证据和 Windows 测试 | 必需文档/夹具，不计成能力实现 |

从静态耦合看，**约 4 个既有代码文件的局部调整 + 2—3 个薄模块/入口，再加配置与测试**是合理的首轮范围假设。若选择改 run_demo.py 而非新增入口，既有文件数量相应增加。此数字不是最终 diff 或工期保证；以实际小补丁与验收结果为准。

没有发现必须重写核心 H1 数据格式、SQLite schema、观测版本链或既有授权账本的依据。若实施时要求修改这些核心语义，说明已经超出“小范围适配”，应停止并重新评审。

### 4.2 不能只关一个开关的原因

- server.py 无条件导入 Muse；当前 config 没有能避开该 import 的 Muse 开关。
- starling_history.read 还有独立的 Muse import，可能在后续查询时再次触发。
- /api/muse/status 同时调用 status() 和 list()；缺组件不保证接口只返回不可用，list 会尝试进入锁/目录路径。
- 当前网页包含“来源分组”和“数据列表”两个 Muse 入口，还会轮询状态。
- 某些设备接口可通过直接 API 请求触发。只隐藏菜单、只设置星灵关闭或只不点击按钮，都不是本期所需的能力隔离。

这些是能力边界的接线改动，和“移植 Muse 存储实现”是两条不同路线。

## 5. 完整功能 Windows 移植：另一个工作量等级

如果要求 Muse、OCR、蓝牙药盒、桌面置顶、手机推送和凭据存储全部可用，需要独立的：

1. Windows 安全文件与凭据后端；
2. OCR 后端替换；
3. 蓝牙/桌面 UI 后端；
4. 手机 QR、证书和推送兼容；
5. 第三方组件完整版本/许可/资源与实机验收。

公开树内缺少 Muse 的 integrations/muse-atom-0.1.0、desktop_tail/WearablePanel.swift、pillbox_bridge/PillboxBridge.swift、tools/PhoneTailQR.swift、tools/run_tests.py。OCR 的 tools/ocr_vision.swift 则确实存在，不应把这些缺口混为“所有 Swift 都缺失”。

缺失组件与操作系统不兼容是两类问题。**WSL 也不会提供 macOS Vision/AppKit/CoreBluetooth，更不会自动补回未公开组件。**所以全功能支持不是“换 Linux 就解决”。

## 6. 必须保留的验收清单（全部 NOT_RUN）

| 编号 | 未来验证内容 | 通过要求 |
| --- | --- | --- |
| W-01 | 能力关闭时启动/导入链 | 不加载 Muse POSIX 后端，核心真实启动；本轮未启动 |
| W-02 | 直接请求关闭的 API | 明确 unavailable；无目录写入、设备/模型进程、外部连接 |
| W-03 | 历史查询与网页 | 不二次导入 Muse，不把未读取记录报为零；两个 UI 入口一致 |
| W-04 | 原生合成 CSV | 原值、单位、性质、来源实际写入 PTDS，不使用平行假库 |
| W-05 | 关闭/重开 | 同一数据、来源、修订和导出记录一致；不重复增加 |
| W-06 | 文件锁竞争 | 两个受控写进程互斥、超时可见、异常退出释放，不能假成功 |
| W-07 | 不覆盖发布 | 同名同内容幂等；同名异内容拒绝/修复留痕；文件占用失败不丢原件 |
| W-08 | 写入中断 | 各提交边界中断后恢复可解释；不把普通重开等同断电耐久 |
| W-09 | Windows 路径反例 | junction/symlink/越界/UNC/保留名/盘符相对路径被拒绝；未实际创建链接 |
| W-10 | 空根与配置 | 缺配置、REAL、旧根、缺 key/端口、路径别名启动前失败 |
| W-11 | 时间与字节 | 2026 上海/UTC/纽约、跨日/DST、中文/空格路径、UTF-8/换行摘要不漂移 |
| W-12 | 非预期资源访问 | 无现有密钥/真实目录读取，无设备、模型、手机网关与互联网外发 |
| W-13 | 两节点独立性 | 实例、端口、许可、日志/缓存不串；不代表完整多人授权闭环已完成 |
| W-14 | 上游测试与缺项 | 真实跑过的逐项记结果；symlink 权限/缺失脚本不能标 PASS |
| W-15 | macOS/其他平台回归 | 若修改公共模块需相应回归；没有环境时记录 NOT_RUN 而非声称兼容 |

测试需要的新目录、文件写入、子进程、临时服务或异常注入均不在本轮权限内。没有把 AST 解析、时区数据解析或上游 9 项 PASS 算入这些测试。

## 7. 何时继续 Windows，何时再考虑 WSL

**继续 Windows 的条件：**

- 首期同意排除 Muse/设备/OCR 等非必要扩展；
- 改动保持在能力接线、路径边界与启动器，不触动核心数据/权限语义；
- 已有 Windows outbox 分支通过 W-04—W-08；
- 原型只在受信合成实验域运行，且满足计划要求的实际文件/网络控制；不把兼容层当沙箱。

**停止小改并比较 WSL 的条件：**

- CSV/SQLite 原生链仍有分散的大量 POSIX 假设；
- 需要自行重建一整套 Win32 安全存储层才能满足首期目标；
- 文件锁、提交恢复或路径约束不能稳定通过；
- 与后续执行后端集成后，Windows 本地维护负担明显高于 Linux 执行域。

WSL 保留为候选执行环境，Linux PTDS 兼容性仍未运行验证。最终网络可以有 Windows/macOS 个人节点与 Linux 执行域，但跨平台协议/授权/隔离必须各自验收，不由本报告直接证明。

## 8. 交付与边界

- 平台扫描证据（原始本机材料未随公开包分发）：72 个 Python 文件的导入与候选命中点；含误报，结论以本报告复核为准。
- 只读评估回执（原始本机材料未随公开包分发）：身份核验、标准库/时区检查、变更候选和未运行测试。
- 前序 WP-00 报告（原始本机材料未随公开包分发）：保留历史原文；本报告补充已有 Windows 分支和时区资源，未将其状态改为通过。
- 实施计划 v0.2（原始本机材料未随公开包分发）：哈希保持不变。

本报告是实现前判断，不是实施许可。没有修改源码、安装软件、启动服务、接触真实健康数据、创建原型目录、执行模型调用、提交 Git 或进行知识库写回。静态分析使用 agent-reach 的 GitHub 只读通路，避免把检索到的源码直接作为程序运行。

## 2026-10-20 11:07:55 | Codex

- Action：完成 Windows 原生适配只读评估，新增报告与证据。
- Summary：确认已有 Windows 锁/时区分支；分开合成核心的小改路线与全功能移植；给出具体文件级改动候选及 15 项未运行验收。
- Authority：只读评估与工作区诊断文档；所有代码、安装、服务、真实数据与正式试跑保持未执行。
