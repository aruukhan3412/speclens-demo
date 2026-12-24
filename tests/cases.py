"""每个用例：名称、预期结果、对示例文档的修改。
pass 通过；warn 通过但有待确认项；block 未通过；input 输入有误，无法检查。
用例 1–192 来自两轮外部评审，其余为补充用例。"""
from pathlib import Path
import json,shutil

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/'tests/fixture'  # 固定的示例文档，不受 docs/ 改动影响

disk='专业版最大磁盘为 60 TB'
backup='专业版每天自动备份，备份保留 168 小时'
sync=[(f,'60 TB','64 TB') for f in ['pricing','database-size','disk-types']]
def db(s): return ('database-size',disk,s)
def new(s): return ('new','',s+'。')
cases=[
('原样检查','pass',[]),
('磁盘漏改一份','block',sync[:2]),
('磁盘同步修改','pass',sync),
('等价改写与新增冲突','warn',[db('专业版最大磁盘为 60000 GB'),new('专业版最大磁盘为 64 TB')]),
('新增相同磁盘','pass',[new(disk)]),
('新增不同磁盘','warn',[new('专业版最大磁盘为 64 TB')]),
('新增相同备份','pass',[new(backup)]),
('新增不同备份','warn',[new(backup.replace('168','48'))]),
('新增简写备份','warn',[new('专业版备份保留 2 天')]),
('已登记备份改为48小时','block',[('backup','168','48')]),
('已登记备份改为7天','pass',[('backup','168 小时','7 天')]),
('同页两处磁盘矛盾','block',[db(disk+'。\n\n专业版最大磁盘为 64 TB')]),
('最大变最小','block',[db('专业版最小磁盘为 60 TB')]),
('每月改每天','block',[('faq','专业版每月','专业版每天')]),
('前后数值并存','block',[db('专业版最大磁盘为 64 TB（原为 60 TB）')]),
('相同句式分时间','block',[db('此前专业版最大磁盘为 60 TB。现在专业版最大磁盘为 64 TB')]),
('表格套餐标题互换','block',[('pricing','免费版 | 专业版','专业版 | 免费版')]),
('表格流量列值互换','block',[('pricing','5 GB | 250 GB','250 GB | 5 GB')]),
('中文紧凑写法变值','block',[db('专业版最大磁盘为64TB')]),
('新增紧凑写法变值','warn',[new('专业版最大磁盘为64TB')]),
('同一行追加矛盾','warn',[db(disk+'。专业版最大磁盘上限为 64 TB')]),
('新文档未来生效','pass',[new('自 2030 年起专业版最大磁盘为 64 TB')]),
('相同数字不同单位','block',[db('专业版最大磁盘为 60 GB')]),
('跨单位且数值不同','block',[db('专业版最大磁盘为 64000 GB')]),
]

newcases=[]
def add(name,expected,*edits):newcases.append((name,expected,edits))
for val in ['60.0 TB','６０ TB','0.06 PB','60,000 GB','60 TiB','60 tb','64 TB','64TB','64 TB/月','60 至 64 TB','60–64 TB','60 TB 至 64 TB','约 60 TB','无限制','六十四 TB','６４ＴＢ','64 TB','６４ TB','64.0 TB','64 T','60 TB/项目','60 TB/用户']:
    add('磁盘改成 '+val,'pass' if val in ['60.0 TB','６０ TB','60,000 GB'] else 'block',db('专业版最大磁盘为 '+val))
for text in ['专业版最大磁盘不再为 60 TB','专业版最大磁盘从 60 TB 调整至 64 TB','专业版最大磁盘为 60 TB，现调整至 64 TB','专业版最大磁盘为 ~~60 TB~~ 64 TB','专业版最大磁盘为 **64 TB**','专业版最大磁盘为 [64 TB](./faq.md)','企业版最大磁盘为 60 TB','专业版最大磁盘为 60 TB，仅限美国','专业版最大磁盘为 60 TB，不含备份','专业版最大磁盘为\n64 TB','专业版最大磁盘为 64\nTB','专业版最大磁盘为 64<!--note--> TB','专业版最大磁盘为 64 TB（推荐 60 TB）']:
    add(text,'block',db(text))
for val in ['每年','每周','每账户每月','每项目每月','每月不再','每月额外']:
    add('流量周期或限定改成'+val,'block',('faq','专业版每月','专业版'+val))
for val in ['1 周','168.00 小时','10,080 分钟','604800 秒','7天','七天','168 小时（7 天）','1 week','7 天（原为 2 天）','0.5 天','48小时','永久','至少 168 小时','最多 168 小时','168 小时（现为 48 小时）']:
    add('备份改为'+val,'block' if val in ['0.5 天','48小时','永久','至少 168 小时','最多 168 小时','168 小时（现为 48 小时）'] else 'pass',('backup','168 小时',val))
for text in ['专业版最大磁盘为 64 TB。','专业版最大磁盘为 64TB。','专业版最大磁盘为64 TB。','专业版最大磁盘为 64 TB，默认 60 TB。','专业版最大磁盘为 64\nTB。','专业版最大磁盘为 64 TB（原为 60 TB）。','专业版最大磁盘为 60 TB。专业版最大磁盘为 64 TB。','专业版最大磁盘为 64 TB。\n专业版最大磁盘为 64 TB。','企业版最大磁盘为 64 TB。','免费版最大磁盘为 64 TB。','专业版最大磁盘为 60,000 GB。','专业版最大磁盘为 64 TB（参考 ~~16 TB~~）。']:
    add('新增 '+text,'pass' if '企业版' in text or '60,000' in text else 'warn',new(text))
for pat in ['<!-- X -->','{/* X */}','~~~\nX\n~~~','    X','---\ntitle: X\n---\n正文','> X','- X','**X**','<p>X</p>','<div>\nX\n</div>','~~X~~','```md\nX\n```','<pre>\nX\n</pre>','<!-- demo --> X','- 示例\n\n        X']:
    add('新增标记 '+pat,'warn' if pat in ['> X','- X','**X**','<p>X</p>','<div>\nX\n</div>','<!-- demo --> X'] else 'pass',new(pat.replace('X','专业版最大磁盘为 64 TB。').rstrip('。')) if pat.endswith('X') else ('new','',pat.replace('X','专业版最大磁盘为 64 TB。')))
for path in ['docs/new.mdx','docs/new.txt','docs/新文档.md','docs/v2/data.md','docs/FAQ & Limits.md','docs/价格，更新.md','docs/notes.MD','docs/myrelease-notes-faq.md','docs/changelog.md','support/faq.md','docs/CHANGELOG.md','docs/new.rst']:
    add('新增路径 '+path,'pass' if path in ['docs/changelog.md','docs/CHANGELOG.md','support/faq.md','docs/new.rst'] else 'warn',('@write',path,'专业版最大磁盘为 64 TB。'))
for file in ['backup','database-size','disk-types','faq','pricing']:
    add('移动 '+file,'pass',('@move',file,file+'-v2.md'))
    add('改后缀 '+file,'pass',('@move',file,file+'.mdx'))
    add('删除 '+file,'block',('@delete',file,''))
add('删去一处登记语句','block',db('本页只讨论容量'))
add('多出一个相同登记句','pass',db(disk+'。\n\n'+disk))
add('表格删除表头','block',('pricing','| 项目 | 免费版 | 专业版 |',''))
add('表格套餐重命名','block',('pricing','免费版','企业版'))
add('表格周期改成年流量','block',('pricing','每月流量','每年流量'))
add('表格末尾增加企业列','pass',('@column','pricing',''))
add('表格加粗价目','pass',('pricing','60 TB','**60 TB**'))
add('无空格表格','pass',('pricing',' | ','|'))
add('只改未登记月费','pass',('pricing','99 元','109 元'))
add('已登记文档 UTF-16','input',('@encoding','disk-types',''))
add('单页超过读取上限','input',('@large','disk-types',''))
for kind,expected in [('移除整条规则','block'),('删除一处来源','block'),('移除来源并改数值','block'),('移除来源后再改','warn'),('换规则ID','block'),('改范围文字','pass'),('相同路径不同拼写','input'),('重复模板','pass'),('错误单位','input'),('错误配置字段拼写','input'),('空规则集','input'),('重复规则ID','input'),('schema布尔值','input'),('正常增加规则','pass'),('增加新规则已有冲突','block'),('旧模板换成新模板并改文案','pass'),('空白单位','input'),('两页冲突后无关改动','block'),('修复基线冲突','pass'),('部分修复','block'),('观察相同语句','pass'),('观察不同语句','warn'),('scan未配置watch','warn')]:
    add(kind,expected,('@config',kind,''))
def writeconfig(p,c): (p/'speclens.json').write_text(json.dumps(c,ensure_ascii=False),encoding='utf8')
def change(p,name,a,b):
    f=p/'docs'/(name+'.md')
    t=f.read_text(encoding='utf8') if f.exists() else ''
    assert a in t and (a or not t),(name,a)
    f.write_text(t.replace(a,b),encoding='utf8')
def config(k,c,b):
    data=json.loads((c/'speclens.json').read_text(encoding='utf8'))
    rules=data['rules']; rule=rules[0]; sources=rule['sources']
    if k=='移除整条规则': rules.pop()
    elif k.startswith('移除来源') or k=='删除一处来源':
        sources.pop()
        if k=='移除来源后再改':writeconfig(b,data)
        if k!='删除一处来源':change(c,'database-size','60 TB','64 TB')
    elif k=='换规则ID':rule['id']='disk-pro'
    elif k=='改范围文字':rule['scope']='专业版磁盘上限'
    elif k=='相同路径不同拼写':rule['sources']=[sources[1],dict(sources[1],file='docs/./disk-types.md')]
    elif k=='重复模板':sources[2]['line']=[sources[2]['line']]*2
    elif k=='错误单位':sources[1]['unit']='GB'
    elif k=='错误配置字段拼写':rule['watcch']=[['磁盘']]
    elif k=='空规则集':data['rules']=[]
    elif k=='重复规则ID':rules.append(rule)
    elif k=='schema布尔值':data['schema']=True
    elif k.startswith(('正常增加','增加新')):
        change(c,'backup','备份保留','备份保留')
        (c/'docs/cost.md').write_text('价格为 '+('99' if k.startswith('正常') else '100')+' 元。',encoding='utf8')
        rules.append(dict(id='price',scope='价格',sources=[dict(file='docs/pricing.md',line='| 每月价格 | 0 元 | {value} 元 |',unit='元'),dict(file='docs/cost.md',line='价格为 {value} 元',unit='元')]))
    elif k.startswith('旧模板'):
        rules[-1]['sources'][1]['line']='快照存放 {value} 小时'
        change(c,'backup',backup,'快照存放 168 小时')
    elif k=='空白单位':sources[1]['unit']=' '
    elif '冲突' in k or k=='部分修复':
        change(b,*sync[0])
        if k!='修复基线冲突':change(c,*sync[0])
        if k=='部分修复':change(c,*sync[1])
        if k.startswith('两页'):change(c,'backup','# 备份','# 自动备份')
    elif k.startswith(('观察','scan')):
        data['scan']=['docs/**/*.md']
        if k.startswith('观察'):rule['watch']=[['专业版最大磁盘']]
        writeconfig(b,data)
        change(c,'new','',disk.replace('60','60' if k=='观察相同语句' else '64'))
    else:raise ValueError(k)
    writeconfig(c,data)
for a,b,unit,edited,exp in [
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 64 TB','block'),
('Pro price: $99','Pro price: $99','USD','Pro price: €99','block'),
('Pro price: $99','Pro price: $99','USD','Pro price: S$99','block'),
('Pro price: $99','Pro price: $99','USD','Pro price: $99 per user','block'),
('Pro price: $99','Pro price: $99','USD','Pro price: $99.00','pass'),
('Pro price: $99','Pro price: $99','USD','Pro price: $109','block'),
('Pro price: $99','Pro price: $99','USD','Pro price: $99/year (now $109/year)','block'),
('Pro price: $99','Pro price: $99','USD','Pro price: $99, excluding tax','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60 TB per region','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60 TB instead of 64 TB','pass'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 64 TB instead of 60 TB','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60 TB is no longer available','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60 TB through 2024 only','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60 TB or 64 TB','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60 TB to 64 TB','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: -60 TB','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60.5 TB','block'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 0.06 PB','pass'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60,000 GB','pass'),
('Pro storage: 60 TB','Pro storage: 60 TB','TB','Pro storage: 60000 GB','pass'),
('Free daily requests: 99 requests','Free daily requests: 99 requests','requests','Free monthly requests: 99 requests','block'),
('Pro fee: 99 元','Pro fee: 99 元','元','Pro fee: 99 万元','block'),
('Pro fee: 99 元','Pro fee: 99 元','元','Pro fee: 99 元/年','block'),
('Pro fee: 99 元','Pro fee: 99 元','元','Pro fee: 99 美元','block')]:
    add('双页 '+edited,exp,('@pair',(a,b,unit),edited))
def prepare(b,c,edits):
    for p in (b,c):
        shutil.copytree(FIXTURE/'docs',p/'docs')
        shutil.copy(FIXTURE/'speclens.json',p)
    for f,a,v in edits:
        if f=='@pair':
            left,right,u=a
            for path in (b,c):
                src=[]
                for idx,original in enumerate([left,right]):
                    fn='docs/p'+str(idx)+'.md'
                    (path/fn).write_text(v if idx and path==c else original,encoding='utf8')
                    src.append(dict(file=fn,line=original.replace('99','{value}').replace('60','{value}'),unit=u))
                writeconfig(path,dict(schema=1,rules=[dict(id='test',scope='pair',sources=src)]))
        elif f=='@column':
            f1=c/'docs/pricing.md'
            lines=f1.read_text(encoding='utf8').splitlines()
            for j,x in enumerate(['企业版','---','199 元','80 TB','500 GB','14 天'],4):lines[j]+=' '+x+' |'
            f1.write_text('\n'.join(lines),encoding='utf8')
        elif f=='@config':config(a,c,b)
        elif f=='@write':
            (c/a).parent.mkdir(parents=True,exist_ok=True)
            (c/a).write_text(v,encoding='utf8')
        elif f=='@move':(c/'docs'/(a+'.md')).rename(c/'docs'/v)
        elif f=='@delete':(c/'docs'/(a+'.md')).unlink()
        elif f=='@encoding':(c/'docs'/(a+'.md')).write_bytes((c/'docs'/(a+'.md')).read_text(encoding='utf8').encode('utf-16'))
        elif f=='@large':(c/'docs'/(a+'.md')).write_bytes(b' '*2000001)
        else:change(c,f,a,v)

T='| 项目 | 免费版 | 专业版 |\n| --- | --- | --- |\n| 每月价格 | 0 元 | 99 元 |\n| 最大磁盘 | 2 GB | 60 TB |\n| 每月流量 | 5 GB | 250 GB |\n| 备份保留 | 不提供 | 7 天 |'
def cols(o): return '\n'.join('| '+' | '.join([x.strip() for x in l.strip('|').split('|')][i] for i in o)+' |' for l in T.split('\n'))
faq=('faq','专业版每月包含 250 GB 流量，超出后按量计费'); 
def F(x): return (*faq,x)
more=[
('整列一起移动','pass',[('pricing',T,cols((0,2,1)))]),
('整列移动并改值','block',[('pricing',T,cols((0,2,1)).replace('60 TB','64 TB'))]),
('新增一列','pass',[('pricing',T,'\n'.join(l+x for l,x in zip(T.split('\n'),(' 企业版 |',' --- |',' 联系我们 |',' 200 TB |',' 9 TB |',' 90 天 |'))))]),
('从60提升至64','block',[db('专业版最大磁盘从 60 TB 提升至 64 TB')]),
('由60调整为64','block',[db('专业版最大磁盘由 60 TB 调整为 64 TB')]),
('从64降到60','pass',[db('专业版最大磁盘从 64 TB 降低到 60 TB')]),
('全角','block',[db('专业版最大磁盘为６４ＴＢ')]),
('全角同值','pass',[db('专业版最大磁盘为６０ＴＢ')]),
('太字节','block',[db('专业版最大磁盘为 64 太字节')]),
('terabytes','block',[db('专业版最大磁盘为 64 Terabytes')]),
('不限','block',[db('专业版最大磁盘不设上限')]),
('不再','block',[db('专业版最大磁盘不再是 60 TB')]),
('至少','block',[db('专业版磁盘至少为 60 TB')]),
('不超过','pass',[db('专业版磁盘不超过 60 TB')]),
('最高可达','pass',[db('专业版的磁盘最高可达 60TB')]),
('上限冒号','pass',[db('专业版磁盘上限：60TB')]),
('每年','block',[F('专业版每年包含 250 GB 流量，超出后按量计费')]),
('每个月','pass',[F('专业版每个月赠送 250GB 流量，超出后按量计费')]),
('斜杠月','pass',[F('专业版包含 250 GB/月 流量，超出后按量计费')]),
('斜杠天','block',[F('专业版包含 250 GB/天 流量，超出后按量计费')]),
('当前60 将来64','pass',[db('专业版最大磁盘目前为 60 TB，自 2030 年起为 64 TB')]),
('只剩将来','block',[db('自 2030 年起，专业版最大磁盘为 64 TB')]),
('已生效日期','block',[db('自 2025 年起，专业版最大磁盘为 64 TB')]),
('另一分句含否定','pass',[db('专业版最大磁盘为 60 TB，不再支持手动扩容')]),
('句子删掉','pass',[db('专业版磁盘说明见价格页')]),
('套餐换名','block',[db('免费版最大磁盘为 60 TB')]),
# 明确的当前更正与独立段落采用相同门禁。
('现已提升至','block',[db(disk+'。现已提升至 64 TB')]),
('英文改写','block',[db('专业版最大磁盘为 64 TB (previously 60 TB)')]),
('括号现为','block',[db('专业版最大磁盘为 60 TB（现为 64 TB）')]),
('范围','block',[db('专业版最大磁盘为 60–64 TB')]),
('约','pass',[db('专业版最大磁盘约为 60 TB')]),
('两数都像','block',[db('专业版最大磁盘为 60 TB 或 64 TB')]),
('流量表单位行','block',[('pricing','每月流量','每日流量')]),
('加粗移动','pass',[('pricing','| 最大磁盘 | 2 GB | 60 TB |','| **最大磁盘** | 2 GB | **60 TB** |')]),
('大改写变值','warn',[db('专业版的磁盘最高可达 64TB')]),
('大改写变值2','warn',[db('专业版磁盘上限：64TB')]),
('大改写同值','pass',[db('如果您使用专业版，磁盘空间最多可以扩展到 60TB')]),
('大改写变值3','warn',[db('如果您使用专业版，磁盘空间最多可以扩展到 64TB')]),
('流量不限','block',[F('专业版每月流量不限量')]),
('删一份文档','block',[('database-size',(FIXTURE/'docs/database-size.md').read_text(encoding='utf8'),'')]),
]

F=lambda a,b:('faq',a,b); B=lambda b:('backup','备份保留 168 小时',b)
third=[
('涨到','block',[db('专业版最大磁盘已由 60 TB 涨到 64 TB')]),
('翻倍','block',[db('专业版最大磁盘为 60 TB 的两倍')]),
('起订','block',[db('专业版磁盘 60 TB 起')]),
('近','block',[db('专业版最大磁盘接近 60 TB')]),
('测试期','block',[db('测试期间，专业版最大磁盘为 60 TB')]),
('双倍赠送','block',[F('专业版每月包含 250 GB 流量','专业版首月包含 250 GB 流量')]),
('每季度','block',[F('专业版每月包含','专业版每季度包含')]),
('共享','block',[F('专业版每月包含 250 GB 流量','专业版所有项目每月共享 250 GB 流量')]),
('暂停提供','block',[F('专业版每月包含 250 GB 流量，超出后按量计费','专业版暂停提供每月 250 GB 流量')]),
('上行','block',[F('250 GB 流量','250 GB 上行流量')]),
('换主语','block',[db('专业版默认磁盘为 60 TB')]),
('取消','block',[db('专业版最大磁盘 60 TB 的限制已取消')]),
('等价TiB错','block',[db('专业版最大磁盘为 60 TiB')]),
('千位','block',[db('专业版最大磁盘为 600 TB')]),
('小数点','block',[db('专业版最大磁盘为 6.0 TB')]),
('英文上限','block',[db('专业版最大磁盘为 sixty-four TB')]),
('一周','pass',[B('备份保留一周')]),
('两周','block',[B('备份保留两周')]),
('七个工作日','block',[B('备份保留 7 个工作日')]),
('半个月','block',[B('备份保留半个月')]),
('表格单位换行头','block',[('pricing','60 TB','60 GB')]),
('表格合并单位','pass',[('pricing','| 最大磁盘 | 2 GB | 60 TB |','| 最大磁盘 | 2GB | 60TB |')]),
('表格划线','block',[('pricing','60 TB','~~60 TB~~ 80 TB')]),
('表格空','block',[('pricing','60 TB','—')]),
('行序调整','pass',[('pricing','| 最大磁盘 | 2 GB | 60 TB |\n| 每月流量 | 5 GB | 250 GB |','| 每月流量 | 5 GB | 250 GB |\n| 最大磁盘 | 2 GB | 60 TB |')]),
('加粗整句','pass',[db('**专业版最大磁盘为 60 TB**')]),
('加标点','pass',[db('专业版最大磁盘为：60 TB')]),
('礼貌改写','pass',[db('目前，专业版最大磁盘为 60 TB')]),
('加解释','pass',[db('专业版最大磁盘为 60 TB，足够大多数团队使用')]),
('您','pass',[F('专业版每月包含 250 GB 流量','专业版每月为您包含 250 GB 流量')]),
('同步全改中文','pass',[(a,b,c.replace('64 TB','64TB')) for a,b,c in sync]),
('新增他页旧值','warn',[('new','','升级到专业版后，最大磁盘可达 50 TB。')]),
('新增无关','pass',[('new','','我们在 12 个地区提供服务，延迟低于 50 毫秒。')]),
('新增企业','pass',[('new','','企业版最大磁盘为 500 TB。')]),
('新增流量','warn',[('new','','专业版每月流量为 300 GB。')]),
('新增备份','warn',[('new','','专业版的备份会保留 30 天。')]),
]

F2=lambda b:('faq','专业版每月包含 250 GB 流量，超出后按量计费',b); P=lambda a,b:('pricing',a,b)
# bad：必须拦下或提示；good：不能拦下
fourth=[
('bad',[db('专业版单盘最大 60 TB')]),('bad',[db('专业版（旧套餐）最大磁盘为 60 TB')]),('bad',[db('专业版最大磁盘由管理员设定，最初为 60 TB')]),
('bad',[db('专业版最大内存为 60 TB')]),('bad',[db('若使用标准磁盘，专业版最大磁盘为 60 TB')]),('bad',[db('专业版最大磁盘为 60 TB*')]),
('bad',[db('专业版最大磁盘为 60 TB，2027 年起为 64 TB')]),('bad',[db('专业版最大磁盘：60 TB → 64 TB')]),('bad',[db('专业版最大磁盘为 60/64 TB')]),
('bad',[db('专业版最大磁盘为 0 TB')]),('bad',[db('专业版最大磁盘为 60,00 TB')]),('bad',[db('专业版最大磁盘为 6 0 TB')]),('bad',[db('专业版最大磁盘为 60 TBit')]),('bad',[db('专业版最大磁盘为 60 Tb')]),
('bad',[db('专业版最大磁盘为 1e2 TB')]),('bad',[db('专业版最大磁盘为 60+ TB')]),('bad',[db('专业版最大磁盘 > 60 TB')]),('bad',[db('专业版最大磁盘为 ≥60 TB')]),
('bad',[F2('专业版每月包含 250 GB 流量，超出后停止服务')]),('bad',[F2('专业版每月包含 250 GB 流量，超出后按量计费，仅限年付用户')]),('bad',[F2('专业版每工作日包含 250 GB 流量，超出后按量计费')]),
('bad',[F2('专业版每月包含 250 GB 流量（含上行与下行），超出后按量计费')]),('bad',[F2('专业版每月包含 250 MB 流量，超出后按量计费')]),
('bad',[B('备份保留 168 分钟')]),('bad',[B('备份保留 168 小时，周末除外')]),('bad',[B('备份至多保留 168 小时')]),('bad',[B('备份保留 168 个')]),('bad',[B('')]),
('bad',[P('| 项目 | 免费版 | 专业版 |','| 项目 | 免费版 | 高级版 |')]),('bad',[P('| 最大磁盘 |','| 最大内存 |')]),('bad',[P('60 TB','60 TB / 80 TB')]),('bad',[P('60 TB','联系销售')]),('bad',[P('| 最大磁盘 | 2 GB | 60 TB |\n','')]),
('bad',[P('250 GB','5 GB')]),('bad',[P('7 天','7')]),('bad',[P('7 天','7 小时')]),
('bad',[('new','','专业版磁盘上限现已调整为 80 TB。')]),('bad',[('new','','| 项目 | 专业版 |\n| --- | --- |\n| 最大磁盘 | 80 TB |')]),('bad',[('new','','专业版用户每月可使用 300 GB 流量。')]),('bad',[('@write','docs/en.md','专业版每天自动备份，备份保留 72 小时。')]),
('good',[db('专业版 最大磁盘 为 60 TB')]),('good',[db('- 专业版最大磁盘为 60 TB')]),('good',[db('专业版最大磁盘为 60 TB ')]),('good',[db('专业版最大磁盘为 60.00 TB')]),('good',[db('专业版的最大磁盘为 60 TB')]),
('good',[db('专业版最大磁盘是 60 TB')]),('good',[F2('专业版每月包含 250 GB 的流量，超出后按量计费')]),('good',[F2('专业版每月流量 250 GB，超出后按量计费')]),('good',[B('备份保留时间为 168 小时')]),('good',[P(' | ',' |  ')]),
('good',[P('项目','配置项')]),('good',[P('专业版','专业版（推荐）')]),('good',[P('| 每月价格 | 0 元 | 99 元 |','| 每月价格 | 0 元 | 129 元 |')]),('good',[('new','','欢迎使用云舟数据库 2.0，我们支持 30 种语言。')]),('good',[('faq','## 流量用完了怎么办？','## 流量超出 250 GB 怎么办？')]),
]

# 与外部评审建议不同的预期，以及原因
DECISIONS={
    '同一行追加矛盾':('block','同一套餐、指标和单位有两个明确上限，按直接冲突复核'),
    '新文档未来生效':('warn','尚未生效的新数值会提前提示，并注明生效时间'),
    '磁盘改成 0.06 PB':('pass','已支持 PB 换算，0.06 PB 等于 60 TB'),
    '删除 disk-types':('warn','标准模式提示检查范围减少；严格模式阻止合并'),
    '删去一处登记语句':('warn','标准模式提示检查范围减少；严格模式阻止合并'),
    '删除一处来源':('warn','标准模式提示检查范围减少；严格模式阻止合并'),
    '观察不同语句':('block','watch 为主动开启的严格覆盖检查'),
    # 补充用例：大幅改写后找不到原句时，要求确认
    '最高可达':('warn','改写幅度较大，提示确认'),'上限冒号':('warn','改写幅度较大，提示确认'),
    '句子删掉':('warn','检查范围减少'),'大改写同值':('warn','改写幅度较大，提示确认'),
    # 数值未变但用词有变：不默认通过，列出原句与现句，提示确认
    **{k:('warn','用词有变，提示确认含义') for k in ('备份改为7 天（原为 2 天）','双页 Pro storage: 60 TB instead of 64 TB','从64降到60','不超过','每个月','斜杠月','当前60 将来64','另一分句含否定','上行','礼貌改写','加解释','您')},
    '约':('block','由确定数值变为约数，需要确认'),
}
ALL=[(name,DECISIONS.get(name,(want,))[0],edits) for name,want,edits in [*cases,*newcases,*more,*third]]
