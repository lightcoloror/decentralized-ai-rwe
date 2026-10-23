> 公开整理副本（2026-10-23，Codex）：保留原有结论、日期和署名；本机路径与私有材料链接已移除。历史的 PASS/NOT_RUN 仅适用于文中注明的构建和日期；不表示本次公开源码包已在新环境完成端到端复现。

# P0 Windows 实际探针记录

2026-10-22 · Codex（具体模型未独立核实）。仅新原型目录；不是 G2 验收。

## 已定位的适配点

1. Keycloak 固定 `kc.bat` 根据 `OS=Windows_NT` 决定脚本目录。过度裁剪子进程环境曾造成 QuarkusEntryPoint 类路径错误。保留显式 OS/PATHEXT 后，同一固定包在现有 JDK 21.0.8 上完成版本探针；未修改上游批处理。
2. Windows venv 的 Python 启动器会派生真正的服务进程。实测启动 PID 与 `/health` 的 PID 不同。现在同时校验启动 PID 的创建时间、服务 PID 的父子归属、run_id、角色和本次随机健康凭据；不以单纯端口可达替代归属证明。
3. 固定 Keycloak 在主 HTTP 端口以外出现 `127.0.0.1` 随机监听。验收捕获额外端口后停止了全部本项目进程；没有放宽端口白名单。Narayana 官方文档说明其事务状态管理器默认使用空闲端口；本包对应类的 PropertyPrefix 与字段已只读核对。

## 无额外端口的进程标识适配

最初尝试关闭事务状态／恢复监听，仍出现随机端口，因此该候选配置已撤回，**没有保留禁用事务恢复的设置**。
继续只读检查固定包 Narayana 7.3.4 的 `Utility.initialise`、`CoreEnvironmentBean` 和 `MBeanProcessId` 字节码，发现默认 `SocketProcessId` 会使用套接字标识进程。改用组件自带实现：

```text
-DCoreEnvironmentBean.processImplementationClassName=com.arjuna.ats.internal.arjuna.utils.MBeanProcessId
```

`tests/fixtures/NarayanaPidProbe.java` 已实际断言：该配置生效，组件返回的 PID 等于当前 JVM 的 `ProcessHandle.current().pid()`。这只替换进程标识取得方式，不关闭事务、持久化或恢复。
[官方 CoreEnvironmentBean API](https://docs.jboss.org/jbosstm/5.0.0.CR2/api/jta/com/arjuna/ats/arjuna/common/CoreEnvironmentBean.html)提供历史接口背景；当前行为以固定 7.3.4 包的代码与实际探针为准，不将旧文档当作当前运行证明。

适用边界：不共享 ObjectStore，不运行第二个恢复管理器，不声明适用于集群或生产。
端口是否恢复为恰好五个回环监听，以 `artifacts/p0-service-receipt.json` 的新执行结果为准；持久化／故障恢复仍须在后续阶段实际验证。

2026-10-22 12:31:51 的实际复验通过：五个计划内端口均只监听 127.0.0.1，Keycloak OIDC 发现接口可读取，随后全部项目进程停止。此结果不等于登录／授权或研究闭环验收。

## 依赖警告

当前锁定组合的 Starlette 测试客户端提示 httpx 弃用警告；实际测试通过。没有按警告自动安装 httpx2 或升级组件。
Keycloak 也输出其上游默认功能的弃用提示；本版不因提示改换固定版本。
