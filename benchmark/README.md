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
