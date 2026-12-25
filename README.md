# SpecLens

[English](README.en.md)

[![SpecLens](https://github.com/aruukhan3412/speclens-demo/actions/workflows/speclens.yml/badge.svg?branch=main)](https://github.com/aruukhan3412/speclens-demo/actions/workflows/speclens.yml)

同一条产品规则常常写在好几份文档里：定价页、帮助中心、接口说明。改了一处，别处容易忘。SpecLens 找出这些对不上的地方，标明文件、行号和原文。

真实例子：2026 年 9 月，Supabase 的技术文档把磁盘上限由 16 TB 改为 64 TB，定价页 32 天后才同步（[详情](guide/evaluation.md#真实案例supabase-磁盘上限)）。

## 两种用法

| | 适合什么时候 | 怎么用 |
| --- | --- | --- |
| **Claude 技能** | 手上有几份文档，想查一次 | [下载 speclens.skill](skills/speclens.skill)，添加到 Claude 后把文档或网址发给它，得到一份报告 |
| **GitHub 工具** | 文档经常有人改，想持续把关 | 见[接入步骤](guide/manual.md#接入自己的仓库)。改动文档时，程序按规则拦截，AI 提醒规则没有覆盖的矛盾 |

技能生成的报告（“星屿网盘”为虚构产品）：

![SpecLens 报告样例：三份文档中的五处矛盾](skills/sample-report.png)

技能的源文件在 [skills/speclens-report](skills/speclens-report)。它与 GitHub 工具共用 `tools/speclens` 中的检查程序，修改后运行 `python tools/build_skill.py` 重新打包。

## 怎么分工

有人修改文档时，程序和 AI 同时检查：

| | 程序 | AI 提醒（可选） |
| --- | --- | --- |
| 检查什么 | 登记过的规则，如价格、额度、期限 | 通读文档，只提出规则没有覆盖的矛盾 |
| 发现问题后 | **阻止合并** | **留言**，由人判断 |
| 为什么 | 结果固定，每次相同 | 能理解文字，但可能出错 |

报告中的内容按可信程度分开：

- ❌ **未通过**：登记过的内容对不上，程序已确认。
- ⚠️ **待确认**：疑似有关但程序不能确定，以及 AI 的提醒，需要人工判断。
- **未检查**：读不了或看不懂的内容会单独列出，不当作通过。

没有登记、AI 也没有提到的内容，不保证没有问题。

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
| AI：Supabase 与 Neon 的公开文档 | 列出 22 条，约 13 条值得处理 |

- 题目由 AI 编写，不代表真实环境中的准确率。公开文档的提醒是否值得处理，也由 AI 对照原文判断。
- 有写入权限的人可以在同一个合并请求中修改检查流程，或把文档与标准值一起改错。报告会提示，但需要第二位审核者才能真正防住。本仓库只有一名维护者，没有验证多人审批。
- 尚未在真实团队中使用。

方法、完整数据与更多局限见[效果评估](guide/evaluation.md)。

## 本地运行

环境要求：Python 3.10 或以上版本。

```bash
# 检查已登记的规则
python -B tools/speclens/docs_ci.py

# 与变更前的版本对比，同时检查新增内容和规则变更
python -B tools/speclens/docs_ci.py --base 变更前的项目目录

# 运行全部测试，约需两分钟
python -B -m unittest discover -s tests
```

报告默认保存至 `reports/日期-时间/`。

其他命令、规则写法与接入步骤见[使用手册](guide/manual.md)。

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `docs/` | 示例产品文档 |
| `guide/` | 使用手册与效果评估 |
| `speclens.json` | 一致性规则：在哪些文档的哪些位置核对 |
| `policies.json` | 标准值：经负责人确认的数值（可选） |
| `tools/speclens/` | 检查程序 |
| `skills/speclens.skill` | 可直接下载的 Claude 技能，源文件在 `skills/speclens-report/` |
| `skills/speclens/` | 供编程助手起草规则的简短说明 |
| `tests/` | 边界用例、固定的测试文档与自动化测试 |
| `action.yml` | 供其他仓库直接引用的 GitHub Action |
| `benchmark/` | 历史回放、错误注入与新说法用例 |
| `.github/workflows/` | GitHub Actions 配置 |

## 说明

本项目在 AI 编程工具的辅助下开发，以 [MIT 许可证](LICENSE)发布。版本变化见 [CHANGELOG.md](CHANGELOG.md)。
