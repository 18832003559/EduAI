# 输出契约 v0.4
UTF-8，单章 questions.json 参照 sample/questions.json，所有字段保留。meta.pageTitle 为章名+练习题/试题及答案-学段学科教材册名，questionCount 和 answerCount 据实统计。原创ID用EDUAI-批次-序号，重试保持。knowledgePoints 用原名，methods 对象含解题方法、关键能力数组，实验另加实验数组。HTML文本转义，图用 img src，contentHtml 含选项，options 项含 label/text。answerAvailable 仅表示有答案。
review.json 按 questionId 记录 pointIds、structure（三元字符串数组）、六维 vector、依据、版本、阶段记录、警告、分值和采分点、盲解及复算结果、相似题及差异、待教师状态。题面不泄露这些资料。
## 九类检查
单选题：四项同维度，唯一真项，答案单字母。多选题：至少两项正确，依序连写不重复，检查漏项。
填空题：按空序列答案，区分空内与题面单位。判断题：单一命题，错误须举反例或纠正。
计算题：列中间量、单位、舍入和等价解。简答题：分别给现象、原因、因果联系，允许同义。
实验题：明确器材、控制变量、观察量和误差方向，不伪造实测。作图题：给基准、方向、交点、虚实线和允许误差。
综合题：每问独立标注，前问结论传递错误避免重复扣分。

