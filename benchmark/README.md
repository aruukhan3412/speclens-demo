# 复现说明

需要 Git 与 Python 3.10 以上版本。数据来自 [neondatabase/website](https://github.com/neondatabase/website) 的公开历史，本仓库不包含其文档。

```bash
mkdir work && cd work
git clone --filter=blob:none https://github.com/neondatabase/website neon

# 上半年
python ../benchmark/replay.py ../benchmark/rules-h1.json 6fbac409 c072c616 h1.json
python ../benchmark/inject.py col_rules-h1.json work_h1

# 下半年
python ../benchmark/replay.py ../benchmark/rules-h2.json c072c616 f08a8651 h2.json
python ../benchmark/inject.py col_rules-h2.json work_h2
```

| 文件 | 说明 |
| --- | --- |
| `rules-h1.json`、`rules-h2.json` | 两段历史的规则，由人工与 AI 共同选定，仅涵盖价格、额度与期限 |
| `replay.py` | 逐次应用真实变更并检查，输出每次状态变化 |
| `inject.py` | 对每处已登记的数值制造错误或无害改动，统计结果 |

`replay.py` 的输出中，`now` 为 `review` 或 `conflict` 表示阻止，`NEW` 表示新增内容提示，`WORDS` 表示用词变化提示。首次运行需按需下载历史文件，耗时较长。

## 结果口径与复跑

- 默认仍只处理 content/docs 下的 Markdown。若需纳入 MDX 和 TXT，在 replay.py 命令末尾添加 `--all-docs`。扩展范围的分母会改变，需另外报告。
- 每段回放需要新的工作目录名、规则输出名和结果文件名。已有结果不会自动删除。要重复同一实验，请另建工作目录并沿用相同的起止提交。
- 注入程序在临时副本中运行，并恢复每次修改。输出按种类分别给出符合预期数和实际执行数。SKIP 包含未对齐的规则、在证据行内无法唯一定位的数值。程序按完整数字匹配，不会向下搜索其他行代替目标。ERROR 单列读取失败，出现时退出码为 2。跳过与读取错误均不计作检出。比较版本时应取共同的规则、文件、目标位置和变更类型。
- replay.py 和 inject.py 测量规则级检测，未模拟完整 PR 的上下文和覆盖门禁。用 `python -B -m unittest discover -s tests -v` 验证完整检查器的本地行为。旧版结果请使用主说明中列出的原始提交复现。
