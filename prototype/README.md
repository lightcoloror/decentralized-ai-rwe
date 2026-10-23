# 本机模拟数据原型：公开源码说明

这是原开发环境 MVP v0.1 的源码快照，不包含该机器的完整运行环境。历史报告位于 [docs/HISTORICAL-README.md](docs/HISTORICAL-README.md) 和 [docs/ACCEPTANCE-v0.1.md](docs/ACCEPTANCE-v0.1.md)。

## 保留了什么

- `rwe/`：个人节点适配、许可、身份、策略调用、统计、隔离产物与交付账本。
- `scripts/`：显式准备、预检、启动/停止、阶段验收与完整验收入口。
- `ui/`、`policies/`、`tests/`：中文界面、OPA 策略与测试。
- `vendor/ptds/`：上游提交 `822f94a70b3a406b6754d63cd6c7a132d9a44e10` 中的 114 个文件，字节保持原样；`ptds-source.lock.json` 记录 Git blob。
- Python 依赖版本和 wheel 摘要清单、模拟数据生成代码、公开化后的历史回执。

原型业务代码本次没有改写。例外是配置不再携带原机器路径，提供的是 `config.synthetic.example.json`；文档和回执删去了本机路径、私有材料引用。处理方式记录在 [来源清单](../docs/publication/source-snapshot.json)。

## 历史验收与本次检查分开看

原环境 2026-10-22 冻结构建摘要：

`38a1ebb36e73a8fd846636803538b6934a654b3d9733d1507265f8cd9d48ce53`

原报告记录了 P0–P5 / G2 通过，范围是 Windows 本机、24 个模拟个人节点、144 条观测、28 个独立账户、两个执行进程和 AI 替身。`artifacts/*receipt.json` 是历史回执的公开化副本：原摘要保留在 `publication_projection` 中，其文件字节不是原始签章证据。

本次公开整理仅重新运行了：

```powershell
# 在 prototype/ 内，用已有 Python 3.13 执行；不会启动应用服务。
python -I -B tests/test_source_contract.py
python -I -B tests/test_algorithm.py
```

3 项源码契约测试（含全部 114 个 PTDS blob）和 5 项固定算法测试通过。没有重新执行身份服务、两域进程或完整 G2，不把这些 8 项检查等同于历史完整验收。

## 从全新克隆运行前，还缺什么

公开副本刻意不附带 `.venv/`、`.tools/`、`.cache/`、`.runtime/`、真实配置、密码、二进制资产和机器绑定的 `build.lock.json`。历史文档里“依赖已准备好”的话只适用于当时的开发机器。

1. 固定环境为 Python 3.13、JDK 21、Keycloak 26.8.1、OPA 1.21.3、Authlib 1.9.1；不能将缺失依赖默认为已经安装。
2. `scripts/prepare.py` 仍有 Windows GitHub CLI 路径假设。`python` 准备步骤在 wheel 锁已存在、缓存却不存在时还不能自行按锁恢复下载，这是当前公开包的已知冷启动缺口；不要删除锁来绕过它。
3. 需要在新的项目目录准备 `config.synthetic.json` 和 `.runtime/` 父目录，再用 `new_run.py` 生成独立 SYN 运行目录。示例中的占位符不是合法可执行路径，不能使用旧数据根或改为真实数据模式。
4. 需要重建并验证本机依赖、二进制和构建锁；历史 `versions` 和回执不能替代。任何新配置/代码都必须重新验收，不能只把新摘要写入旧 PASS 报告。
5. 只有预检全部通过后，才可显式启动本项目服务；只用本项目停止入口退出，不结束其他占用端口的进程。

因此本版**不提供“克隆后一条命令启动完整平台”的承诺**。最合适的首个开发任务是补齐“保持固定摘要的依赖恢复 + 干净 Windows 目录复现”，之后重跑原验收矩阵。

无需准备这些依赖也可以先看 [离线图解](../explainer/index.html)。

整理：2026-10-23 · Codex（具体运行模型变体未独立核验）。
