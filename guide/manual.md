# 使用手册

[返回首页](../README.md)

## 1. 梳理现有文档

```bash
python -B tools/speclens/discover.py --root 项目目录
```

不需要配置，也不用 AI。列出数值不同的地方（需人工判断，其中常有误会），并把一致的内容生成规则草稿 `speclens.found.json`。

可选：`--plan launch=Launch,启动版` 登记套餐名，`--scan "docs/**/*.md"` 限定范围，`--code` 另列代码文件中的数值。已有带引文的声明时，可用 `tools/speclens/draft.py` 生成草稿，格式见 [tests/example.json](../tests/example.json)。

## 2. 写规则

在根目录创建 `speclens.json`，每条规则登记至少两份文档：

```json
{
  "schema": 1,
  "rules": [
    {
      "id": "seats",
      "scope": "席位 · 启动版",
      "sources": [
        {"file": "docs/pricing.md", "line": "| 席位 | {_} 个 | {value} 个 |", "unit": "个", "column": "启动版"},
        {"file": "docs/team.md", "line": "启动版最多 {value} 个席位", "unit": "个"}
      ]
    }
  ]
}
```

- `scope` 写明指标与套餐，全文扫描据此判断哪些句子相关。
- `{value}` 是要核对的数字，`{_}` 是同一句中不用管的数字，`column` 是表格的列名。

以下均为可选：

| 需要 | 写法 |
| --- | --- |
| 指标有别的叫法 | 规则中加 `"terms": ["席位", "成员", "seat"]` |
| 特殊的套餐名 | 顶层加 `"plans": {"launch": ["启动版", "Launch"]}` |
| 扫描更多文件夹 | 顶层加 `"scan": ["blog/**/*.md"]`，默认为已登记文档所在的顶层文件夹 |
| 数字写在代码或配置文件里 | 直接登记那一行，如 `"line": "maxSize: '{value} TB',"`。同样的写法出现多次时，用 `"after": ["name: 'Pro',"]` 指定从哪里往后找 |
| 文档引用 JSON 数据，如 `{limits.pro.disk}` | 顶层加 `"variables": {"limits": "data/limits.json"}` |
| 先试用，不拦截 | 顶层加 `"mode": "trial"`，合并后生效，此后的错误只提示、不拦截。由正常检查改为试用，须写明原因 |
| 只试用某一条规则 | 该规则中加 `"trial": true`。新规则可以直接这样登记，发现问题只提示、不拦截，其他规则照常拦截。没有误报后删除 `trial` 即可生效。已经在拦截的规则改为试用，须写明原因，合并后生效 |
| 更严格 | 顶层加 `"mode": "strict"`，登记的语句减少或上下文有变时也要求复核。新增忽略、缩小扫描范围、修改检查程序或流程，都须写明原因 |

`10 万次`、`10k`、`$2 million` 会自动换算。1 TB 等于 1000 GB，写成 1024 GB 视为不一致。不同货币不换算。代码文件支持常见的前端、JSON、YAML、TOML、HTML 格式，按行读取，不运行代码。

## 3. 登记标准值

只比较文档，发现不了“所有文档一起写错”。在 `policies.json` 中登记确认过的数值，再在规则中加 `"policy": "pro-storage"`：

```json
{
  "schema": 1,
  "policies": [
    {"id": "pro-storage", "name": "专业版最大磁盘", "value": 60, "unit": "TB", "owner": "产品负责人", "reason": "首次登记"}
  ]
}
```

| 改动 | 结果 |
| --- | --- |
| 文档全部改了，标准值没改 | 阻止 |
| 标准值改了，有文档没改 | 阻止，列出还没改的文档 |
| 标准值改了，没写新的原因 | 阻止 |
| 标准值与文档都改了，写明原因 | 通过，提示负责人确认 |

## 4. 接入 GitHub

1. 新建 `.github/workflows/speclens.yml`，将 `提交编号` 换成本仓库某次提交的完整编号：

   ```yaml
   name: SpecLens
   on:
     pull_request:
       types: [opened, synchronize, reopened, ready_for_review, edited]
     push:
       branches: [main]
   permissions:
     contents: read
   jobs:
     consistency:
       runs-on: ubuntu-latest
       timeout-minutes: 5
       steps:
         - uses: actions/checkout@v7
           with:
             path: candidate
             persist-credentials: false
         - if: github.event_name == 'pull_request'
           uses: actions/checkout@v7
           with:
             ref: ${{ github.event.pull_request.base.sha }}
             path: base
             persist-credentials: false
         - uses: aruukhan3412/speclens-demo@提交编号
           with:
             root: candidate
             base: ${{ github.event_name == 'pull_request' && 'base' || '' }}
   ```

2. 先用 `"mode": "trial"` 观察误报，再用测试请求确认能拦住。
3. 在分支规则中把 `consistency` 设为必需检查。多人协作时，建议同时勾选“Require branches to be up to date before merging”，否则两个各自通过的请求先后合并，仍可能互相矛盾。没有勾选时，合并后的 `main` 会再检查一次并显示失败，但内容已经合并。

### 保护检查配置

**写明原因不等于有人批准。** 两者由不同的机制负责：

| | `approvals` 中的原因 | GitHub 的分支规则 |
| --- | --- | --- |
| 作用 | 留下记录，说明为什么改 | 强制由另一个人批准 |
| 谁来做 | 提交者自己可以填写 | 提交者不能批准自己的请求 |
| 能否防止有意绕过 | 不能 | 能，前提是没有人可以绕过分支规则 |

提交者还可以在同一个合并请求中修改工作流，使检查失效，程序自身防不住。因此，用作团队的强制门禁时，请完成以下设置（至少需要两个人）：

1. 参照 [CODEOWNERS](../.github/CODEOWNERS)，为检查程序、工作流、`speclens.json` 和 `policies.json` 指定负责人。
2. 在 Settings → Rules 的分支规则中勾选“Require a pull request before merging”，把所需批准数设为 1 以上，并勾选“Require review from Code Owners”和“Dismiss stale pull request approvals when new commits are pushed”。
3. 让“Bypass list”保持为空。

### AI 提醒（可选）

复制 `.github/workflows/ai-hint.yml` 与 `tools/ai_hint/`，在仓库 Settings → Secrets and variables → Actions 中新建 `DEEPSEEK_API_KEY`。没有设置时自动跳过。

- 只留言，不阻止合并。请勿设为必需检查。
- 出错、超时、余额不足或文档太长时，会留言“本次没有完成检查”，请人工查看。留言也写不进去时，这项检查显示为失败，仍不影响合并。
- 引用的原文由程序核对，找不到的不显示；最多列出 20 条。是不是误报，只由人来判断。
- 文档内容会发送给 DeepSeek，按用量收费。内部文档请先取得许可。
- 来自复刻仓库的请求不会运行，也接触不到密钥。有写入权限的成员可以读取密钥。
- 默认模型为 `deepseek-flash`，可用变量 `SPECLENS_AI_MODEL` 更换。

**程序和 AI 怎么配合**

1. 程序选材料：文档总量超过上限时，优先发送改动的页面和内容最接近的页面。文档和设置都没有变化时，沿用已有的留言，不调用 AI。
2. AI 通读文档，找出矛盾。程序同时比较代码示例，列出与多数写法不同的地方。
3. 程序核对引文，去掉规则已经检查的内容和重复的提醒。
4. 程序为每条提醒找出上下文和其他页面的相关段落，AI 再回答几个具体问题，例如两处能否同时成立、原文有没有写明例外。
5. 程序按固定标准得出结论，分类列出。数字矛盾可以登记成规则，以后由程序检查。

| 分类 | 含义 |
| --- | --- |
| 确实矛盾 | 两处说的是同一件事，不能同时成立，原文也没有写明例外 |
| 没有写全 | 可以同时成立，但有一处漏写了范围、例外或条件，需要补充才准确 |
| 待人工确认 | 三次复查中只有一次认为有问题、引文对不上、资料不足，或 AI 复查后没有看出问题。最后一种排在末尾 |

AI 不排除任何一条提醒，是不是误报由人判断。用户照做可能出错的，另外注明“影响”，方便决定先改哪一处。

**人工怎么判断**

1. 两处说法能不能同时成立？不能，就是确实矛盾。写着“每个”“全部”或没有加限制的，按字面理解，不替文档补充原文没有的条件。
2. 能同时成立，文档要不要改一句才准确？要改，就是没有写全；不用改，才是误报。

影响大小只决定先改哪一处，不影响分类。

除 `pages` 外，以下步骤默认打开。要调整，在 Settings → Secrets and variables → Actions → Variables 中新建 `SPECLENS_AI_STEPS`，只填要保留的步骤，例如 `passes,recheck`；填 `none` 则只提问一次，填 `all,pages` 则全部打开。

| 步骤 | 作用 |
| --- | --- |
| `passes` | 换三种页面顺序各查一遍。只被发现一次的也保留 |
| `samples` | 单独比较代码示例中的数值、单位和参数写法 |
| `calls` | 由程序比较代码示例：同一功能在其他语言中数值不同，或参数位置与多数示例不同。查找不用 AI |
| `pages` | 逐页单独检查（每次最多 30 页），默认关闭。能多找到一些单页内的矛盾，但费用约增加八成，需要人工判断的提醒也明显增多，适合偶尔做一次全面检查 |
| `recheck` | 结合上下文再判断两次，意见不一致时判断第三次，按多数归类 |
| `draft` | 把数字矛盾写成规则草稿。程序自己也能读出这处矛盾才会给出，数字不明确就不写。草稿不会自动生效 |
| `remember` | 保留以前找到、原文没有改动的问题；不再列出人工判为误报的提醒，见下 |

人工判断记录在根目录的 `ai-verdicts.json`。任何一处原句改动后，这条记录自动失效：

```json
{"verdicts": [{"verdict": "误报", "reason": "一处指用户暂停，一处指平台限制",
  "places": [{"file": "docs/a.md", "text": "原句一"}, {"file": "docs/b.md", "text": "原句二"}]}]}
```

**用量**

默认设置的费用约为只提问一次的 5 至 6 倍，效果见[评测](../benchmark/README.md)。以约 60 页、44 万字符的文档完整检查一遍计，约用输入 45 万、输出 64 万 tokens。平时只改几页时会少一些。

- `SPECLENS_AI_CHARS`：每次发送的字符上限，默认 120000。调小会省一些，也更容易漏掉其他页面的矛盾。
- `SPECLENS_AI_EFFORT`：思考深度，可填 `low` 或 `high`；写成 `low/high` 时，前一个用于查找，后一个用于复查。测试中 `low` 用于复查时误判明显增多，不建议使用。

## 5. 看懂结果

| 结果 | 含义 | 阻止合并 |
| --- | --- | --- |
| 通过 | 数值与说法一致 | 否 |
| 提示 | 说法有变、疑似相关、检查范围减少 | 否 |
| 未通过 | 数值不一致、含义改变（如“每月”改为“每年”、“可以”改为“不能”）、无法确定数值 | 是 |
| 无法检查 | 文件读不了，或规则写错 | 是 |

- 登记语句旁边写“已调整为 80 TB”，会阻止合并；写明将来才生效的，到期前只提示。需要到期自动检查时，请给工作流加 `schedule`。
- 没解决的矛盾会一直列出，并区分“本次新增”与“此前已存在”。
- 看不懂的新句子单独列出，不当作通过。

供程序读取：退出码 0 为没有阻断，1 为需要处理，2 为出错。`report.json` 的 `blocking` 是每条规则的判定，`coverage.json` 列出检查范围和没看懂的句子（`unread`）。

## 6. 例外与忽略

```json
"approvals": [{"rule": "seats", "reason": "补充示例，含义不变"}],
"ignore": [{"file": "docs/history.md", "text": "专业版磁盘上限为 40 TB。", "reason": "历史版本说明"}]
```

- `approvals`：删除规则、更换标准值的关联或改写登记语句时，写明原因即可放行。只对这一次改动有效，不能放行数值错误。`rule` 填 `检查设置`，可放行检查模式等设置的改动。
- `ignore`：不再提示这句话，对 AI 提醒同样有效。原句改动后自动失效。

两者都会在报告中列出，由负责人审核。程序不核实是否有人批准，见[保护检查配置](#保护检查配置)。
