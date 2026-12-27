# 原创命题 V0.3 离线试用

保留 V0.1 和 V0.2。本目录是独立工作区，未连接业务写入、上传或发布流程。仅支持人教初中物理八上，其他组合按 [注册表](author/registry.md) 返回 unsupported。168点待逐项审定。

## 入口
- [题目分析](analysis/SKILL.md) → [规律卡](author/patterns.md)与[分组统计](author/patterns.json)。只在获授权的本地机构1工作区使用，禁止将统计包跨机构分发。SQLite 以 mode=ro 和 query_only 打开，仅取已发布公共物理八上题。更新统计会覆盖本目录的 patterns.json，规律卡需另行复核。
- [命题](author/SKILL.md) → [示例](sample/questions.json)。示例指令为“人教版八上物理已学完第一章，出一道适中生活综合题。选两个已学点，让同学在真实操作中产生分歧，生成原创教材插画，封存答案后交独立盲解。” [插画提示词](sample/prompt.md) 使用内置 image_gen，图片在 [cart.png](sample/images/cart.png)。无图像工具时保留待补图。
- [独立解题](solver/SKILL.md) 只接收打乱顺序的 blind.json、必要题图、已学范围。用 audit.blind(q) 构造净题并人工检查题干及选项是否泄答。图选项要提供完整可读材料，否则退回。新上下文返回 solutions.json。[审核记录](sample/review.json) 单独保存，禁止提供给盲解端。
- 三个同名 ZIP 各自以 SKILL.md 为根，供本地解压阅读。分析脚本和审核脚本按本仓库目录运行。未测试平台上传，禁止直接执行上传包脚本。

## 本地复核
在本目录用 Python 3.11+ 执行。分析和审核依赖当前项目库，历史比对依赖相邻 V0.2 的六章100条参数夹具。用户提到的18题未单独定位。无指定批次默认检查 sample。

~~~powershell
python -B analysis/profile_bank.py
python -B check.py sample/questions.json
python -B audit.py sample
python -B test_v03.py
~~~

check 检查字段、图片路径与批内重复，配合 review.json 的结构三元组。audit 检查净题、盲解、去数值文本及物理过程线索。先查模型复核，再看考点关联。仅在本地显示候选标识。关键词不能证明原创。physics.calculate 支持路程、全程平均速度、回声测距、密度，输入依次为速度和时间、总路程和各段时间、声速和往返时间、质量和体积，均为 SI 正数。自动从文本复算仅覆盖示例同措辞参数模板，要求精确值。选择题核标签，其余题逐问人工验算。所有题均需复核图文、解析、评分、重复风险与教学范围。缺项或分歧退回，不自动发布。

现有组卷网预览能解析示例题及图位，本地相对路径依赖随附图片。未验证图片转存、正式导入和 Word 排版。教师原创仍按私有候选处理。
