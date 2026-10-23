# 复用来源与许可边界

核查日期：2026-10-23。整理工具：Codex（具体运行模型变体未独立核验）。

本项目的 Apache-2.0 声明仅适用于有权许可的自有内容。它不替代下列第三方许可，也不覆盖仅在需求文档中引用的外部作品。

## 随本仓库分发的代码

| 组件 | 固定来源或版本 | 许可与保留位置 |
|---|---|---|
| PTDS | [上游 solutions/ptds](https://github.com/osszhaoke/sjia-mas-early-warning-platform/tree/822f94a70b3a406b6754d63cd6c7a132d9a44e10/solutions/ptds)，114 个文件逐 Git blob 核对 | Apache-2.0；保留 `prototype/vendor/ptds/LICENSE`、上游 README 和 `THIRD_PARTY_NOTICES.md` |
| sqlite-memory | PTDS 固定快照内的副本；具体来源见其 `SOURCE.md` | MIT；保留 `prototype/vendor/ptds/app/third_party/sqlite_memory/LICENSE` 和来源文件 |
| React / ReactDOM | 18.3.1 | MIT；完整声明见 `explainer/THIRD_PARTY_LICENSES.json` |
| React Flow | `@xyflow/react` 12.11.2、`@xyflow/system` 0.0.79 | MIT；完整声明同上 |
| 图解其他实际打包组件 | classcat、scheduler、use-sync-external-store、zustand 和 9 个 d3 组件 | MIT、ISC；其中 d3-ease 为 BSD-3-Clause；精确版本和各份原文同上 |

图解总计打包 17 个 npm 组件；构建依据 esbuild 实际输入提取其许可与署名，既保存为 JSON，也内嵌到离线 HTML，随单文件一起传播。没有把这些依赖重新许可为 Apache-2.0。公开构建脚本和验证脚本中的路径适配已在文件内标注；PTDS 源文件没有改动。

上游 PTDS 的分发边界仍适用：未附带 Somaloop SDK、受限设备桥、模型权重或上游剔除的嵌入字体。保留接口不等于分发那些组件，也不表示这些设备能力可用。

## 运行或开发依赖，不随仓库分发其安装包

Keycloak、OPA、Authlib、FastAPI、Python、JDK、esbuild、Playwright 等由运行或开发环境另外提供。此仓库保留版本/摘要及调用代码，**不附带**它们的二进制、wheel、虚拟环境或安装缓存。因此不能把本仓库许可证当作这些软件的许可证；日后若发布容器、安装包或二进制，应按实际分发物重新收集许可与 NOTICE，包括传递依赖。

文档中的 OHDSI、DataSHIELD、vantage6、Medplum 等是研究和候选选型，不因被提及就成为已集成代码，也不据此推导本仓库采用 GPL/AGPL 或其他许可。

## 当前许可处理依据

本次实际分发的第三方代码中，未发现要求本项目自有部分改用强 copyleft 许可的组件。自有代码和自有文档采用 Apache-2.0，同时保留第三方的 MIT、ISC、BSD-3-Clause 条款；保留版权、许可、免责和禁止未经许可暗示背书等适用条件。

依据是固定副本中的许可原文，以及 [Apache-2.0 第 4 条](https://www.apache.org/licenses/LICENSE-2.0)、[MIT 许可](https://opensource.org/license/mit)。这是对当前公开清单的工程核查，不是对未来全部组件或所有用途作出的法律保证；新增、替换或重新打包依赖时须再次核查。
