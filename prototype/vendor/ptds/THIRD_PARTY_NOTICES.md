# 第三方与分发边界

- sqlite-memory：MIT，作者 Daniele Poerio。原文 LICENSE 与 SOURCE.md 保留在 app/third_party/sqlite_memory/；不改变其许可。
- Somaloop SDK / 示例及设备桥：未分发。其 LICENSE 不属于 OSI 开源许可，不能因 PTDS 采用 Apache-2.0 而改变该限制。
- 药盒原生桥、Muse 外部组件、模型权重及其依赖：未分发。保留主程序中的接口不表示分发设备 SDK，也不表示设备能力在公开包中可用。
- 内嵌 Noto Sans SC / Source Sans 3 字体：原工程缺少可绑定的字体字节来源，本包移除内嵌字体，仅沿用 CSS 字体族及平台后备。
- 核心字典、规则与参数来自所选 app/core 快照；模型论文出处沿用其元数据。科研规则不是临床有效性证明。

没有重新许可第三方代码；本说明不是完整法律审查意见。
