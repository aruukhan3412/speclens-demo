# SpecLens

[English](README.en.md)

[![SpecLens](https://github.com/aruukhan3412/speclens-demo/actions/workflows/speclens.yml/badge.svg?branch=main)](https://github.com/aruukhan3412/speclens-demo/actions/workflows/speclens.yml)

同一条产品规则常常写在好几份文档里：定价页、帮助中心、接口说明。改了一处，别处容易忘。SpecLens 找出这些对不上的地方，标明文件、行号和原文。

真实例子：2026 年 9 月，Supabase 的技术文档把磁盘上限由 16 TB 改为 64 TB，定价页 32 天后才同步（[详情](guide/evaluation.md#真实案例supabase-磁盘上限)）。

2026 年 12 月 25 日，SpecLens 提醒 Supabase 文档对 `verify_jwt` 检查的说法前后不一；约 6 天后，Supabase 公开了针对同一主题的修改请求（[经过与复核结果](guide/supabase-2026-12.md)）。

## 两种用法

| | 适合什么时候 | 怎么用 |
| --- | --- | --- |
| **Claude 技能** | 手上有几份文档，想查一次 | [下载 speclens.skill](skills/speclens.skill)，添加到 Claude 后把文档或网址发给它，得到一份报告 |
| **GitHub 工具** | 文档经常有人改，想持续把关 | 见[接入步骤](guide/manual.md#4-接入-github)。改动文档时，程序按规则拦截，AI 提醒规则没有覆盖的矛盾 |

技能生成的报告（“星屿网盘”为虚构产品）：

![SpecLens 报告样例：三份文档中的五处矛盾](skills/sample-report.png)

## 怎么分工

有人修改文档时，程序和 AI 同时检查：

| | 程序 | AI 提醒（可选） |
| --- | --- | --- |
| 检查什么 | 登记过的规则，如价格、额度、期限 | 通读文档，只提出规则没有覆盖的矛盾 |
| 发现问题后 | **阻止合并** | **留言**，由人判断 |
| 为什么 | 结果固定，每次相同 | 能理解文字，但可能出错 |

AI 找到的每一处，程序都会核对引文，再结合上下文复查，按固定标准分成“确实矛盾”“没有写全”“待人工确认”。是不是误报，只由人判断。数字矛盾可以登记成规则，以后由程序检查。

报告中的内容按可信程度分开：

- ❌ **未通过**：登记过的内容对不上，程序已确认。
- ⚠️ **待确认**：疑似有关但程序不能确定，以及 AI 的提醒，需要人工判断。
- **未检查**：读不了或看不懂的内容会单独列出，不当作通过。

没有登记、AI 也没有提到的内容，不保证没有问题。AI 提醒需要设置 `DEEPSEEK_API_KEY`，文档内容会发送给 DeepSeek；没有设置时自动跳过。

## 演示场景

| 场景 | 变更内容 | 检查结果 | 合并状态 |
| --- | --- | --- | --- |
| [场景一：遗漏更新](https://github.com/aruukhan3412/speclens-demo/pull/1) | 标准值已更新，三份文档中仅更新两份 | 未通过，标明待更新的文件 | 已阻止 |
| [场景二：同步更新](https://github.com/aruukhan3412/speclens-demo/pull/2) | 标准值与三份文档全部更新，并写明原因 | 通过，提示负责人确认标准值变更 | 允许 |
| [场景三：改写与新增](https://github.com/aruukhan3412/speclens-demo/pull/3) | 调整一处表述，并新增一份数值不同的文档 | 通过，附提示 | 允许 |

另有三次完成后关闭的测试：[AI 找到规则查不到的矛盾](https://github.com/aruukhan3412/speclens-demo/pull/17)、[程序与 AI 一起检查](https://github.com/aruukhan3412/speclens-demo/pull/20)、[改错后拦截、改正后放行](https://github.com/aruukhan3412/speclens-demo/pull/15)。

仓库中的“云舟数据库”为虚构产品。

## 效果与局限

| 测试 | 结果 |
| --- | --- |
| 逐一改错复杂文档中 58 处登记的数字 | 全部阻止 |
| 回放 Neon 公开文档半年 1,406 次真实变更 | 23 条规则中 4 条被阻止，其中 2 条为误报 |
| AI：76 道自编题，每题三次 | 没有漏报，正常内容误报 7.9% |
| AI：Supabase 公开文档（2026 年 12 月 25 日） | 提醒 12 处，人工复核后 5 处确实矛盾，5 处没有写全，2 处误报；事后补查出 3 处遗漏（[报告](guide/supabase-2026-12.md)） |
| AI：Appwrite、Clerk、Upstash 公开文档（2027 年 1 月 1 日） | 提醒 38 处，人工复核后 17 处确实矛盾，13 处没有写全，8 处误报（[报告](guide/unseen-2027-01.md)） |

- 题目由 AI 编写，不代表真实环境中的准确率。公开文档的提醒由人工对照原文复核，多数未经官方确认。
- 有写入权限的人可以在同一个合并请求中修改检查流程，或把文档与标准值一起改错。报告会提示，但需要第二位审核者才能真正防住。本仓库只有一名维护者，没有验证多人审批。
- 尚未在真实团队中使用。

方法、完整数据与更多局限见[效果评估](guide/evaluation.md)。

## 本地运行

需要 Python 3.10 或以上，不用安装其他东西。

```bash
python -B tools/speclens/docs_ci.py                          # 检查当前文档
python -B tools/speclens/docs_ci.py --base 改动前的项目目录     # 与改动前对比
python -B -m unittest discover -s tests                      # 运行全部测试，约两到三分钟
```

报告保存在 `reports/`。规则写法与接入步骤见[使用手册](guide/manual.md)。

## 目录

| 路径 | 内容 |
| --- | --- |
| `docs/`、`speclens.json`、`policies.json` | 示例文档、规则、标准值 |
| `tools/` | 检查程序与 AI 提醒 |
| `skills/` | Claude 技能与报告样例（[技能源码存档](https://github.com/aruukhan3412/speclens-demo/tree/fc7a2932ef53bf9bbf15e6c9cd194e93e140cdad/skills/speclens-report)） |
| `guide/` | 使用手册与效果评估 |
| `tests/` | 自动化测试 |
| `action.yml` | 供其他仓库引用 |

借助 AI 编程工具开发，以 [MIT 许可证](LICENSE)发布。[更新记录](CHANGELOG.md)
