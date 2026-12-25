# EduAI

面向物理教师的本地开发版。首次使用没有预置账号、题目、学生、渠道或密钥。开发依据见 [开发说明书](docs/development.md)，验证范围和遗留项见 [开发进度](PROGRESS.md)。

## Windows 启动

使用 Python 3.12、Node.js 22.23 或 24。双击 start.cmd，脚本在本目录创建独立的 .venv、安装 Python 依赖、构建前端并启动应用。首次运行需要访问包仓库。根据终端提示创建唯一管理员，密码至少 6 位且包含英文字母和数字，输入时不回显。访问 http://127.0.0.1:8765 ，使用刚才输入的账号和密码登录。关闭前按 Ctrl+C。已有独立依赖和构建产物后，可直接执行以下命令。

~~~powershell
.venv/Scripts/python.exe run.py
~~~

本地开发库是 .local/eduai.db，附件位于 .local，开发密钥位于 .local/local.key。保护整个目录，禁止提交、同步或共享。正式环境单独管理主密钥。不要用本地实例存储真实学生材料。

## 手工验证流程

1. 管理员在用户管理中创建教师。维护教材从知识库页面进入，初始章节只用于开发验证，需要按实际版次补齐。
2. 题库管理选择管理员录入题，上传组卷网 JSON。确认教材和章节后提交到公共草稿，再编辑并核验题目。编辑时可以从组卷网转存题图，只读取 staticzujuan.xkw.com 的 HTTPS 题图路径。转存失败可按编号手动上传，未补齐时不能发布。教师手工、PDF 或图片录题进入私有库。
3. 教师建档，在题库手动选题、改分或锁题，预览选人，确认出卷后下载 Word。我的试卷可以回到考试记录。
4. 在考试记录上传答卷或手工给分，逐题复核，可同时添加巩固。确认归档后查看错题本、复查计划和重点巩固。更正需要说明原因。
5. 在知识库上传 Markdown。在技能中录入 MD 或根目录含 SKILL.md 的 ZIP，绑定对应学段与知识库。技能按文档加载，禁止执行上传脚本。用脱敏材料试跑，再启用。
6. 管理员配置 OpenAI 兼容渠道。Base URL 需包含路径前缀，例如 /v1。服务端环境变量 EDUAI_MODEL_HOSTS 为逗号分隔的可信主机名，默认仅 api.openai.com。渠道只支持 HTTPS，不能填写密钥到 URL。没有模型时手动出卷和判分可用。真实模型请求可能产生费用，启用前需确认数据授权与留存规则。AI 助教下可以查看任务并重试。

## 开发及测试

~~~powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
npm.cmd ci --registry=https://registry.npmjs.org
npm.cmd run build
$env:PHYSICSOS_SOURCE = 'D:/myproject/PhysicsOS-main'
.venv/Scripts/python.exe -m unittest discover -s tests -v
.venv/Scripts/python.exe -B validation/test_m0.py -v
npm.cmd run test:e2e
~~~

浏览器回归使用当前 PATH 中的 python，请先激活 .venv 或将 .venv/Scripts 加到 PATH。默认使用已安装的 Edge。测试服务只在随机环回端口运行，凭据随机生成。缺少授权样例时不设置 PHYSICSOS_SOURCE，与外部文件相关的测试会跳过。锁文件为 npm 格式，项目不依赖 PhysicsOS 的 node_modules。

## 隔离集成方案（未部署）

部署配置位于 deploy/compose.yaml，包含 PostgreSQL 16、API 和独立 Worker，必须使用独立项目和存储。仅在获得部署授权后操作。以外部密钥管理注入 EDUAI_DB_PASSWORD 和 EDUAI_MASTER_KEY，前者需 URL 安全，后者为 Fernet 密钥。不得将密钥写进仓库。正式 Cookie 要求经 HTTPS 反代访问，API 只绑定环回地址，反代需配置上传限制及访问控制。容器包含 LibreOffice、Pandoc 和中文字体。Worker 通过数据库任务表抢占和租约恢复，未依赖 Redis。

初次初始化使用 docker compose -f deploy/compose.yaml run --rm api python -m services.api.init，创建唯一管理员。已有数据库升级前备份数据库、密钥版本和附件，在隔离副本恢复验证后再操作。migrations/v001.py 为首次建库入口，migrations/001_postgres.sql 为同版 PostgreSQL DDL，二者不要重复执行。回退时停止 Worker 和写入，切换回原版应用以及配套的数据库与附件备份，核对作答、任务和回执。禁止对已有数据直接删表。后续字段变更需要新增迁移版本。

## 多步骤诊断演示

在知识库中建立初中物理库并上传 [示例知识](samples/knowledge-demo.md)，启用后新建初中诊断技能，上传 [演示 ZIP](samples/diagnosis-demo.zip) 并绑定该库。使用脱敏材料试跑，例如「学生将 8 米除以 4 秒得到 2 m/s，随后写成 2 km/h，如何练习速度换算？」。试跑会向已配置的真实模型发送材料，演示包有两步加一次汇总，预计三次调用。未设置真实渠道时只能运行模拟测试。

根目录 SKILL.md 负责汇总。可选的 workflow.json 采用 `{"steps":["evidence/SKILL.md","review/SKILL.md"]}`。各步骤按顺序接收材料和上一步结论，应返回含 text 字符串的 JSON。缺少文件、重复路径或循环依赖会被拒绝。教师可在 AI 助教的最近任务中查看结果、重试或取消。

## 3D 实验室 · 独立浏览器版

[本地引擎](vendor/physicsos)包含 15 个领域引擎包及运行时依赖，共注册 22 个引擎。Vite 从项目内解析引擎，Docker 构建同样包含该目录。运行、构建、实验测试均无需原项目目录、模型或仿真后端。PHYSICSOS_SOURCE 仅用于可选的旧题库 JSON 样本回归。

实验目录含 55 个场景。杠杆提供专用三维器材视图，其他场景通过浏览器 Worker 运行，按返回状态展示空间轨迹、时间曲线或静态读数。参数以场景原始单位显示，调整后点击重新计算。运行 node tests/engines.mjs 校验全引擎覆盖。

[清单](vendor/physicsos/manifest.json)记录文件摘要。原始快照无 Git 提交号，保留 [LICENSE](vendor/physicsos/LICENSE) 和 [NOTICE](vendor/physicsos/NOTICE.md)。二者许可声明存在冲突，当前为本地集成，商业使用或对外分发前需核实权利。

## 多步骤诊断演示

在知识库中建立初中物理库并上传 [示例知识](samples/knowledge-demo.md)，启用后新建初中诊断技能，上传 [演示 ZIP](samples/diagnosis-demo.zip) 并绑定该库。使用脱敏材料试跑，例如「学生将 8 米除以 4 秒得到 2 m/s，随后写成 2 km/h，如何练习速度换算？」。试跑会向已配置的真实模型发送材料，演示包有两步加一次汇总，预计三次调用。未设置真实渠道时只能运行模拟测试。

根目录 SKILL.md 负责汇总。可选的 workflow.json 采用 `{"steps":["evidence/SKILL.md","review/SKILL.md"]}`。各步骤按顺序接收材料和上一步结论，应返回含 text 字符串的 JSON。缺少文件、重复路径或循环依赖会被拒绝。教师可在 AI 助教的最近任务中查看结果、重试或取消。

## 3D 实验室 · PhysicsOS 杠杆

构建默认从 EduAI 同级的 PhysicsOS-main 读取 packages/engine-lever/src/statics.ts、rotational-dynamics.ts 和 packages/shared/src/errors.ts。其他位置可在构建前用 PHYSICSOS_SOURCE 指定可信源码根目录。更换源码后重新构建。通过 Vite 按需打包原模块，浏览器运行时无需访问源目录或 Compute 服务。实验室使用 EduAI 自有的 Three.js 画面和局部样式。

仅接入杠杆。若构建时找不到原模块，该实验显示暂不可用，不回退到自写算法。当前 Docker 构建上下文仅包含 EduAI，默认不含本机同级源目录。对外发布含引擎的产物前仍需核实上游许可及声明。
