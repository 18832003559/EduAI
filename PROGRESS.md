# EduAI 开发进度

## 第一阶段账号体系

初始化仅创建唯一管理员，登录输入账号与密码。后台仅新增教师，服务端禁止更改角色或停用、删除管理员。保留内部数据隔离字段，旧多数据空间不自动合并。3D 实验室进度保留。

## 3D 实验室 · 项目内独立迁移

已将全部 15 个引擎包和依赖迁入 vendor/physicsos（24 个包、198 个来源文件，另有摘要清单），不再链接原工程。实验目录独立保留原场景工厂，浏览器内完成计算。杠杆有专用器材视图，其他场景依据返回数据共用三维轨迹、曲线或静态读数视图，未搬入原站页面。历史条目中的外部引擎引用已废止。

清除 PHYSICSOS_SOURCE 后，构建、55 个样例试算、22 个引擎覆盖和 Edge 逐场景访问通过。M0 本地快照校验通过，未设置外部样例目录时只跳过题库 JSON 检查。保留原许可声明，未发布。

## 历史 · 杠杆引擎切换

已移除独立力矩和旋转积分实现。构建时只读引用 PhysicsOS 原始 momentsOf、resolveLeverRotationalModel 和 integrateLeverAngular。已通过生产构建和 Edge 平衡、加力旋转、暂停、重置回归。此前的静力示例记录为历史状态。其他学科实验引擎未接入，未对外发布。

## 当前增量 · 本地开发验证

- 14 项业务测试、8 项 M0 检查通过，TypeScript 构建及 Edge 主流程通过。覆盖子技能中断后重试、取消、平均速度核验、重复图片在 Word 中按位置出现。
- 技能 ZIP 支持 workflow.json 的 steps 数组。按列出的相对路径顺序调用 1 到 8 个子技能，最后主技能汇总。旧包不自动推断步骤。每次调用单独计量，已完成步骤可复用。取消不会撤回已发出的供应商请求。
- 题图通过编号定位，支持管理员按需转存和手动补图。实验室新增独立杠杆动态演示，可暂停、重置和读取转角。未引入许可尚未明确的引擎源码。
- 待验收项包括真实模型与教师技能包、联网图片转存、PostgreSQL 恢复、Office 排版、完整 T01–T33、并发压力及脱敏试点。当前没有生产发布。

## M1–M4 本地开发版 · 2026-12-22

业务代码已经落在本仓库。Windows 已获准开发与本地验证，正式集成和部署边界保持不变。双击 [start.cmd](start.cmd) 按提示创建管理员，详见 [README](README.md)。

| 阶段 | 已实现的主流程及代码 | 仍需完成或验证 |
|---|---|---|
| M1 | [登录、权限和档案](services/api/auth.py)、[学生页面](apps/web/src/students.tsx)、[后台](apps/web/src/manage.tsx)、[数据模型](services/api/db.py) | PostgreSQL 环境迁移和恢复演练、完整教材校对 |
| M2 | [题库接口](services/api/bank.py)、[选题与预览](apps/web/src/bank.tsx)、[出卷与导出](services/api/exams.py) | 远程题图需人工补齐，复杂公式、扫描件、PDF 转换和实际打印待验收 |
| M3 | [技能、知识库和模型](services/api/ai.py)、[异步任务](services/worker/run.py)、[杠杆实验](apps/web/src/lab.tsx) | 真实诊断包、模型渠道、用量对账待联调。技能通过文本上下文传入，尚无完整多步编排。3D 为独立静力示例，PhysicsOS 引擎授权待核实 |
| M4 | [考试归档、错题、复测及更正](services/api/exams.py)、[逐题复核与巩固](apps/web/src/students.tsx) | 真实手写阅卷和变式质量、并发压力、完整 T01–T33 回归与脱敏试点 |

项目目录中已验证前端构建、[11 组接口测试](tests/test_app.py)和 [Edge 浏览器主流程](tests/browser.mjs)。测试使用临时 SQLite、真实 JSON 样例及模拟模型响应。浏览器覆盖登录、已选栏、五行选人、滚动、定稿、逐题批改、错题和重点巩固。未上线。下方为早期 M0 记录。

## M0 风险验证

依据 [V2.0 第 24 章](docs/development.md)。当前为独立离线验证，未启动正式服务。Python 3.12.2 与 Node 22.23.2 在本机运行 8 项检查，全部通过。正式环境按第 02 章使用 Node 24。未连接生产数据库或外部模型。

| 项目 | 已验证 | 仍需确认 |
|---|---|---|
| 来源 | [摘要清单](validation/sources.json) 固定 8 个文件，包含许可文本和实验入口。未复制 PhysicsOS 源码、原题或凭据 | 本地 PhysicsOS 快照无 Git 提交信息。LICENSE 和 README 的 Apache 2.0 与 NOTICE 的非商业声明不一致。引入或分发前核实授权、来源提交和依赖范围 |
| 组卷网 | 真实 136255 单选 8、多选 1、填空 1，136268 解答 10。ABC、4 个填空、9 个图片位置与 7 个资源均验证。20 题答案和解析保留为待核验。旧文件 196241 声明 40、实际 11，均缺答案 | 仅校验离线结构。M2 增加管理员鉴权、资源转存、教材确认、审核与幂等入库。原始字段不允许直接渲染 |
| 杠杆 | 对本地真实 statics.ts 调用三次，力矩差依次为 0、1、−1 N·m，加载前检查文件摘要 | 未迁移引擎，未验收浏览器 3D 渲染 |
| 网关 | HTTPX 模拟 OpenAI 兼容接口，120 输入、48 输出，重复回执去重，未定价保留未知，超时无虚假回执 | 未调用真实供应商，没有产生实际费用。M1 持久化用量，M3 联调重试、预算、渠道 |
| 诊断 | 合成入学报告 demo-1 引用 kb-1 平均速度与作答证据，检查引用及分数越界 | 未接入实际 Skill、知识库或模型，未归档学生数据 |
| Word | [学生卷](samples/student.docx) 与 [教师卷](samples/teacher.docx)，合成内容。检查 A4、边距、题图、OMML 分式、页码和答案隔离 | 未用实际 Office 渲染校对分页，M2 验证固定字体、PDF 预览与动态排版 |

下一阶段 M1 按 T01、T14 验证登录、用户管理、机构与授课权限、学生建档、课堂记录、教材目录、任务与基础用量。保持 PhysicsOS 独立，未获授权的模块不进入应用。

## 复现

在 EduAI 根目录使用独立 Python 3.12 环境及 Node 22.23 或 24。以下为 PowerShell 示例，来源路径指向可信本地快照，三个 JSON 位于其 tmp 目录。

~~~powershell
uv venv --python 3.12
uv pip install -r validation/requirements.txt
$env:PHYSICSOS_SOURCE = 'D:/myproject/PhysicsOS-main'
.venv/Scripts/python.exe -B validation/test_m0.py -v
~~~

不设置 PHYSICSOS_SOURCE 时跳过三项外部文件检查，不能作为完整验收。运行 python validation/word.py 会重新生成两份样张。测试本身使用临时文件。来源变动时先核实差异再更新摘要。

