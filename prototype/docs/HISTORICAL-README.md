> 公开整理副本（2026-10-23，Codex）：保留原有结论、日期和署名；本机路径与私有材料链接已移除。历史的 PASS/NOT_RUN 仅适用于文中注明的构建和日期；不表示本次公开源码包已在新环境完成端到端复现。

# 去中心化 AI 辅助研究：本机合成原型

2026-10-22 14:10（Asia/Shanghai）· Codex（具体运行模型未独立核实）

**MVP v0.1 已完成，P0—P5 / G2 通过最终同构建验收。** 本轮可声称：Windows 本机、纯合成数据、AI 替身的多人授权研究闭环通过验收。

2026-10-22 14:07 完成的总回执为 `artifacts/mvp-receipt.json`，冻结构建为 `38a1ebb36e73a8fd846636803538b6934a654b3d9733d1507265f8cd9d48ce53`。实际覆盖 24 个个人节点、144 条原生观测、28 个独立账户、两个执行进程及中文交互。验收后服务全部停止。

97 项测试（另含 36 个子测试）、7 项 OPA 策略测试和实际服务/浏览器流程通过；不把这些类别或追溯条目相加成一个总测试数。详细证据、截图与未验收项见 [验收与交付说明](<ACCEPTANCE-v0.1.md>)。修改代码后必须重新锁定并回归，旧回执不代表新构建通过。

初始 P0/P1/P2 验收快照及中断/失败证据保留。单阶段回执里的 `G2: NOT_RUN` 表示该阶段未独立执行总验收；当前完整组合以最终总回执为准。

## 安全范围

- 只允许新原型目录、显式 SYN 配置和固定合成夹具。
- 不读取、迁移或修改既有 PTDS 数据、Windows 定制包、服务、模型配置或凭证。
- 无真实数据、OCR、用药、穿戴设备、外部模型、vantage6、区块链或公网服务。
- 不安装系统服务，不改全局 PATH，不自动启动、不自动导入数据、不打开浏览器。
- 本机宿主和项目代码属于受信边界；路径检查和进程分离不是操作系统安全沙箱。

## 固定来源

- PTDS：`822f94a70b3a406b6754d63cd6c7a132d9a44e10`，`vendor/ptds` 的 114 个 Git blob 逐一核对。
- 上游核心保持原字节；新代码放在 `rwe`、`scripts`、`tests`，没有移植整包 Windows server。
- Keycloak `26.8.1`、OPA `1.21.3`、Authlib `1.9.1`；源码、Python wheel、二进制与已安装依赖摘要均已锁定。
- Windows OCR 仅是未来来源，本版没有 OCR 环境，也没有复制其模型或真实数据。

## 当前入口

以下命令在本项目目录内使用 PowerShell 7。安装和运行入口是显式操作，不会由只读预检自动调用。

```powershell
# 只读预检；退出码 1 / BLOCKED 表示不能启动，不是“自动修好”。
& .\.venv\Scripts\python.exe -I -B scripts\control.py preflight --config config.synthetic.json

# 显式依赖准备：下载只发生于 prepare / download_fixed_ranges。
& .\.venv\Scripts\python.exe -I -B scripts\prepare.py python
& .\.venv\Scripts\python.exe -I -B scripts\prepare.py binaries

# 显式执行固定组件的版本和 OPA 表达式探针；不启动应用监听服务。
& .\.venv\Scripts\python.exe -I -B scripts\verify_dependencies.py

# P0 基础测试与回执；必须同时读取 preflight 字段。
& .\.venv\Scripts\python.exe -I -B scripts\verify_p0.py

# 仅启动 P0 三进程骨架，没有研究 UI、身份流程或数据导入。
# 依赖完整性或组件执行回执不满足时直接拒绝。
& .\.venv\Scripts\python.exe -I -B scripts\control.py start --config config.synthetic.json
& .\.venv\Scripts\python.exe -I -B scripts\control.py stop --config config.synthetic.json
```

`start` 的健康校验绑定本次启动随机凭据、run_id、角色和 PID，不把端口上的任意健康响应当成本项目。
`stop` 仅处理本次运行目录的已记录进程，并核对 PID 创建时间和项目命令路径；不查找或结束占用端口的其他程序。
尚未启动的服务返回 `NOT_STARTED`；无法确认停止返回失败，不伪称已停。

下载中断时保留 `.cache/ranges`。分块完整不代表资产可执行；必须先通过官方整文件 SHA256。
本地已有相同文件但摘要错误时保留证据并拒绝使用，不自动换版本。

## 已完成的阶段门槛

1. P0：完整依赖锁、实际组件探针、隔离启动和停止验收。
2. P1：真实 PTDS 导入 24 人 × 6 次，重开、修订、来源和 AS_KNOWN。首个可见数据交付。
3. P2：真实 Keycloak / OPA、个人 ResearchGrant 和资源承诺。
4. P3：两域固定统计、隔离结果、复核、撤回屏障和交付账本。
5. P4：中文交互、独立登录会话、明确标注的 AI 替身。
6. P5：完整反例、第二全新目录复现、逐项回执，达到 G2 才称 MVP 通过。

G3、OCR、真实 AI 和真实数据均不属于此次验收。

## 完整中文演示入口（P4）

项目内固定依赖已经准备完成，不需要再安装系统 Python、Java、WSL、Docker 或浏览器。已有服务和 Windows PTDS 定制包不在本原型运行路径中。

```powershell
Set-Location <ORIGINAL_LOCAL_PATH>

# 仅创建一个新的空合成配置；不会自动导入、启动或打开浏览器。
$rweDemo = & .\.venv\Scripts\python.exe -I -B scripts\new_run.py --name demo | ConvertFrom-Json
& .\.venv\Scripts\python.exe -I -B scripts\control.py preflight --config $rweDemo.config
& .\.venv\Scripts\python.exe -I -B scripts\control.py start --config $rweDemo.config --stage P4

# 演示完毕，只停止此配置对应的本项目进程。
& .\.venv\Scripts\python.exe -I -B scripts\control.py stop --config $rweDemo.config
```

启动后访问 **http://127.0.0.1:18800**。该次运行目录下的 `synthetic-credentials.json` 保存随机演示密码，只在本机查看，不发送到聊天、群或 Git。账户为 `p01`—`p24`、`researcher`、`resource`、`reviewer`、`audience`。`pXX` 同时可作为数据方和研究者；角色不等于对所有研究拥有权限。

- 操作流程、接口和限制：[使用与开发说明](<USER-AND-DEVELOPER-GUIDE.md>)。
- UI 规格：[UI-SPEC](<UI-SPEC.md>)。
- 实际逐阶段记录：[IMPLEMENTATION](<IMPLEMENTATION.md>)。
- 最终验收、截图和已知限制：[ACCEPTANCE-v0.1](<ACCEPTANCE-v0.1.md>)。
- 最终回执：`artifacts/mvp-receipt.json`；其中分别列出 T、WIN、ENV，不把不同测试体系加成一个“通过数”。
- 自动完整验收：`.\.venv\Scripts\python.exe -I -B scripts/verify_mvp.py`；失败后仅对同一个冻结构建可用 `--resume`，不能靠它把旧构建结果算作当前通过。

修改代码后启动会拒绝。只有明确准备重验这个新构建时，才运行 `scripts/lock_build.py --confirm-synthetic-build`。该命令保存旧清单并生成新清单，**不表示新构建已验收**；随后必须重跑验收。正常启动不自动更新依赖或重新锁版本。
