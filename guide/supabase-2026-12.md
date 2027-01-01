# SpecLens 检查 Supabase 文档：结果与复核

2026 年 12 月 25 日，SpecLens 的 AI 在 Supabase 公开文档中提醒了 12 处疑似矛盾。人工逐条复核后，5 处确实矛盾，5 处没有写全，2 处为误报。2027 年 1 月 1 日调整判断标准后，有一处由误报改为没有写全，见[判断标准](#判断标准)。

## 时间线

| 日期（新加坡时间） | 发生了什么 |
| --- | --- |
| 2026 年 12 月 25 日 | SpecLens 检查计费、项目、存储、函数四组文档，其中一处提醒是：`verify_jwt` 检查接受哪些凭证，两页说法不同（[运行记录](https://github.com/aruukhan3412/speclens-demo/actions/runs/51663222984)，[日志副本](evidence/run-51663222984.log)） |
| 2026 年 12 月 31 日 | Supabase 仓库公开了一个修改请求（[PR 56173](https://github.com/supabase/supabase/pull/56173)），统一文档对同一项检查的说法 |
| 2027 年 1 月 1 日 | 对照原文和上下文，人工逐条复核 12 处提醒，写明理由。此时该修改请求已有两位审核者通过，尚未合并 |

这处提醒比修改请求公开早约 6 天。两者主题相同，指出的具体位置不完全一样。SpecLens 没有向 Supabase 反馈过，Supabase 内部何时发现也无从得知。

## 确实矛盾（5 处）

| 问题 | 两种说法 |
| --- | --- |
| 开启 `verify_jwt` 后，密钥放在 `Authorization` 中能通过吗？ | [函数鉴权页第 33 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/functions/auth-headers.mdx?plain=1#L33)：能通过<br>[错误代码页第 212 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/functions/error-codes.mdx?plain=1#L212)：其中没有受支持的 JWT 就会报错 |
| 暂停的项目随时都能恢复吗？ | [删除项目页第 84 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/delete-project.mdx?plain=1#L84)：随时可恢复，不丢数据<br>[暂停项目页第 30 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/free-project-pausing.mdx?plain=1#L30)：1 年内可以恢复 |
| 付费版单次请求最大能传多大的文件？ | [普通上传页第 10 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/uploads/standard-uploads.mdx?plain=1#L10)：5 GB<br>[S3 上传页第 20 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/uploads/s3-uploads.mdx?plain=1#L20)：500 GB，而[同页第 18 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/uploads/s3-uploads.mdx?plain=1#L18)又称两者行为一致 |
| 网址参数变了，还会用缓存吗？ | [Smart CDN 页第 10 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/cdn/smart-cdn.mdx?plain=1#L10)：参数不同也能减少回源<br>[同一页第 38 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/cdn/smart-cdn.mdx?plain=1#L38)：换一个参数就会重新回源 |
| 哪些状态算命中缓存？ | [流量说明页第 21 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/serving/bandwidth.mdx?plain=1#L21)的示例：只有 `HIT`<br>[缓存指标页第 8 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/cdn/metrics.mdx?plain=1#L8)：另有三种状态也算，[缓存原理页第 39 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/cdn/fundamentals.mdx?plain=1#L39)说法相同 |

除 `verify_jwt` 外，其余 4 处没有查到 Supabase 的公开修改，也未经官方确认。

## 判断标准

1. 两处说法能不能同时成立？不能，就是确实矛盾。
2. 能同时成立，文档要不要改一句才准确？要改，就是没有写全；不用改，才是误报。

最初的标准是：漏写了条件但不影响使用，也算误报。SpecLens 的目标是让文档一致，因此改为只看文档要不要改，[原因与完整说明](unseen-2027-01.md#判断标准)。按新标准，“断点续传的 24 小时期限”由误报改为没有写全，其余不变。

## 没有写全（5 处）

- 恢复暂停的项目：[暂停项目页第 30 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/free-project-pausing.mdx?plain=1#L30)只写 1 年期限，[另一页第 35 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/project-transfer/pause-project.mdx?plain=1#L35)还要求免费版数据库不超过 1 GB，更大的须先转到付费版。
- 签名网址到期：[存储桶说明页第 17 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/buckets/fundamentals.mdx?plain=1#L17)称到期前有效，[Smart CDN 页第 53 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/cdn/smart-cdn.mdx?plain=1#L53)说明缓存可能在到期后继续提供内容。
- 撤销签名密钥：[上传问答页第 29 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/uploads/faq.mdx?plain=1#L29)称旧网址的新请求会失败，但没有提到缓存。[密钥说明页第 28 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/security/signing-keys.mdx?plain=1#L28)写明，须另外清除缓存才能彻底失效。
- 函数互相调用用哪种密钥：[函数安全页第 71 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/functions/auth.mdx?plain=1#L71)使用 secret key，[递归调用页第 106 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/functions/recursive-functions.mdx?plain=1#L106)的示例使用 publishable key，但没有说明须与被调用函数的设置一致。
- 断点续传的 24 小时期限：[断点续传页第 323 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/uploads/resumable-uploads.mdx?plain=1#L323)说的是一般情况，[上传问答页第 35 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/uploads/faq.mdx?plain=1#L35)说的是最后一次请求在到期前已经发出的情形。断点续传页没有写明这一例外，影响较小。

## 误报（2 处）

- 磁盘能否缩小：[磁盘说明页第 176 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/compute-and-disk.mdx?plain=1#L176)说的是用户不能自行缩小，[数据库大小页第 219 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/database-size.mdx?plain=1#L219)说的是升级项目时由系统调整，不是同一种操作。
- 付费项目能否暂停：[暂停项目页第 10 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/free-project-pausing.mdx?plain=1#L10)说的是用户不能主动暂停，[计费问答页第 132 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/billing-faq.mdx?plain=1#L132)说的是平台对超额用户的限制，不是同一件事。

## 当时漏掉的矛盾（3 处）

2027 年 1 月 1 日重新检查同一批文档，又发现 3 处。人工复核后，都是确实矛盾。

| 问题 | 两种说法 | 当时为什么漏掉 |
| --- | --- | --- |
| 签名网址的示例多久到期？ | [JavaScript 示例](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/serving/image-transformations.mdx?plain=1#L152)等：`60000`，约 16.7 小时<br>[Swift 示例](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/serving/image-transformations.mdx?plain=1#L184)等：`60`，1 分钟<br>单位都是秒，页面没有写明 | AI 没有发现 |
| 免费版的 500 MB 数据库额度怎么算？ | [计费页第 68 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/billing-on-supabase.mdx?plain=1#L68)：每个项目 500 MB<br>[数据库大小页第 148 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/platform/database-size.mdx?plain=1#L148)：按整个组织合计 | 两页分在不同的组，没有一起交给 AI |
| Python 下载图片时怎样设置尺寸？ | [第 309 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/serving/image-transformations.mdx?plain=1#L305-L312)：直接写宽和高<br>[第 588 行](https://github.com/supabase/supabase/blob/18c714d4d54b7b7a6ac77217a416e4643945b880/apps/docs/content/guides/storage/serving/image-transformations.mdx?plain=1#L584-L592)：设置须放在 `transform` 中 | 更早的一次运行提示过，这一次没有 |

- **数据库额度：** Supabase 在 2025 年 1 月[公告](https://github.com/orgs/supabase/discussions/33121)中改为按项目计算，因此按组织合计的说法可能没有更新。
- **Python 示例：** 用官方 Python 工具（storage3 2.34.3）模拟运行，第 309 行的写法不会报错，但宽和高会被忽略，下载的是原图。2026 年 9 月 8 日已有人提交[修改请求](https://github.com/supabase/supabase/pull/50136)，早于 SpecLens。

根据这些遗漏，1.7.0 改为多查几遍，并由程序比较代码示例的写法，效果见[评测](../benchmark/README.md)。

## 是谁找出来的

- **AI 找矛盾。** 由 `deepseek-flash` 通读文档并提出提醒。这些内容没有事先登记规则，程序无法发现。
- **程序核对引文。** 确认 AI 引用的句子确实存在，并去掉重复内容。
- **人工复核。** 对照原文和上下文逐条判断，最后定下以上分类。

12 处中有 2 处误报，这也是 SpecLens 只让 AI 提醒、不让 AI 拦截的原因。

## 局限

- 每组文档运行两次，两次列出的内容不完全相同，因此会有遗漏，已知的 3 处见上文。
- 只比较文档之间是否一致，没有在线上实际测试哪种说法正确。
- 链接指向 2026 年 12 月 31 日的文档版本，被引用的句子在当时仍然存在。
- 同一次运行还检查了 Neon 的文档，列出 5 处，尚未全部复核，因此不列入本报告。
- GitHub 上的运行记录会过期，因此于 2027 年 1 月 1 日将原始日志存入仓库，内容未改动。日志使用世界标准时间，比新加坡时间晚 8 小时。
