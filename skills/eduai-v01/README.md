# 学科原创命题 V0.1 试用
1. 在能读取文件的会话中指定 question-author/SKILL.md（或解压 question-author.zip 后读取根入口和引用文件）。本项目当前没有独立命题业务入口，勿绑定组卷或变式代替。
2. 试用指令：按命题 Skill 为人教版八年级上册第一章第3节生成3道原创计算题，简单、适中、困难各1道，已学至本节，不用图。输出 questions.json、review.json 和仅含 questionId、type、stemText、options 的 blind.json。不得写库。
3. 新开不含答案的会话，仅提供 independent-solver.zip 和 blind.json。要求按根 SKILL.md 逐题盲解。将结果带回命题会话逐题对照，冲突退回，缺少独立环境时标未核验。带图题另传学生可见图片。
4. samples/1.json 至 6.json 为手写格式样例，blind.json 为对应净题面。根目录运行 .venv\Scripts\python.exe -B skills/eduai-v01/check.py 可重打包并回归固定样例，会覆盖同名 ZIP 和 blind.json。不会读取数据库。
5. 仅供本地测试。现有解析器 methods 只接受列表，原始对象须保留。样例校验不代表任意新题自动验算。尚未实现自动绘图、全库语义查重、联网趋势更新和私有入库。请勿把测试文件导入公共题库。
