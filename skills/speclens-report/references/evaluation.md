# 评测工具

从技能根运行 python -B scripts/test_audit.py 和 python -B scripts/benchmark.py。后者比较 30 组自编结构化开发案例与只比较 value 的规则，正类是 conflict_candidate。分类、单位、条件由测试输入给定。不能代表实际用户成功率。
python -B scripts/webcheck.py 回放 references/web-samples.json 的八对公开网页短摘录及其八对控制变体。来源为 2026-12-22 读取的 Cloudflare Workers、AWS Lambda、Supabase 和 Vercel，标签与字段经过人工预处理。仅比较选定字段；七处数字改动和一处分母变化是模拟，不是线上缺陷。记录原始来源，不把变体当网页内容。这个测试不衡量网页抽取效果。
python -B scripts/webcheck.py --blind 输出无标签的对照题。用户给出同题独立模型 JSON 后用 python -B scripts/webcheck.py --responses 文件.json 评分。只接受每题唯一 ID 和规定类别；记录模型、提示、日期及重复次数。分母不同归待核不计数值冲突。比较限定在短摘录判别，模型与程序输入条件不同，不得当成完整流程优越性证明。公平端到端试验还需独立标注的新页面、相同输入与工具预算，按产品留出并盲审误报漏报。
