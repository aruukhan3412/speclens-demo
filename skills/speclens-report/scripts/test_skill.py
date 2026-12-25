"""Checks on the chat skill: cross-language terms, report completeness, rechecks and packaging."""
import copy,json,re,tempfile,unittest
from pathlib import Path
from audit import audit,unpaired
from evidence import canonical
from evidence import checked,unread
from recheck import snapshot,diff,load
from phrases import line_numbers,spaced
from visual import passage,render,plain
from values import locate,said
from severity import difference,level,ranked
ROOT=Path(__file__).resolve().parents[1]

class Skill(unittest.TestCase):
    def setUp(self):
        self.d=json.loads((ROOT/'references/demo.json').read_text(encoding='utf8'))
        self.d['pages'].pop(); self.d['items'].pop()
    def verdicts(self): return [p['verdict'] for p in audit(checked(self.d))]
    def test_terms_join_two_languages(self):
        b=self.d['items'][1]
        b.update(metric='export limit',basis='per account',unit='times')
        b['scope'].update(plan='Free',region='China')
        self.assertEqual(self.verdicts(),[])
        self.assertEqual(unpaired(checked(self.d)),['export limit','导出上限'])
        self.d['terms']={'导出上限':['export limit'],'每账户':['per account'],'次':['times'],'免费':['Free'],'CN':['China']}
        self.assertEqual(self.verdicts(),['conflict_candidate'])
        self.assertEqual(unpaired(checked(self.d)),[])
    def test_term_with_two_meanings(self):
        self.d['terms']={'免费':['Basic'],'专业':['Basic']}
        with self.assertRaises(ValueError): checked(self.d)
    def test_single_page_report(self):
        self.d['pages'].pop(); self.d['items'].pop()
        self.d['report']['findings'][0].update(kind='context',refs=[0],reason='只有一处资料',fix='请找到另一处写法')
        self.assertIn('待确认',render(self.d))
    def test_unreported_conflict(self):
        self.d['report']['findings']=[]
        with self.assertRaisesRegex(ValueError,'missing from findings'): render(self.d)
    def test_three_sources(self):
        self.d['pages'].append(dict(self.d['pages'][1],id='P4',url='https://speclens.example/4'))
        self.d['items'].append(dict(self.d['items'][1],page='P4'))
        self.d['report']['findings'][0]['refs']=[0,1,2]
        self.assertIn('group conflict',render(self.d))
    def test_changed_label_is_not_a_fix(self):
        old=snapshot(self.d)
        new=copy.deepcopy(self.d)
        for r in new['items']: r['scope']['effective']='2026-10'
        self.assertEqual({x['status'] for x in diff(snapshot(new),old)},{'relabelled'})
        self.assertIn('请人工确认',render(new,old))
    def test_attachment_without_url(self):
        for i,p in enumerate(self.d['pages'],1): p['url']=f'doc:题1.txt#文档{i}'
        self.assertEqual(self.verdicts(),['conflict_candidate'])
        page=render(self.d)
        self.assertIn('doc:题1.txt#文档1',page)
        self.assertNotIn('<a ',page)
        self.assertIn('发现 1 处矛盾。',page)
    def test_scope_missing_from_both(self):
        for r in self.d['items']: r['scope'].update(region='?',version='?')
        self.assertEqual(self.verdicts(),['conflict_candidate'])
        self.assertIn('两处原文没有都写明地区、版本，按相同处理。',render(self.d))
        self.d['items'][1]['scope']['region']='CN'
        self.assertEqual(self.verdicts(),['needs_context'])
    def test_attached_file(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'题.txt'
            quotes=[r['quote'] for r in self.d['items']]
            f.write_text('\n\n'.join(['更新日期：2026 年 12 月 1 日',*quotes,'专业版最多 39 人。']),encoding='utf8')
            for i,p in enumerate(self.d['pages'],1): p.update(url=f'doc:题.txt#文档{i}',file=str(f))
            total,left=unread(self.d)
            self.assertEqual((total,[x['line'] for x in left]),(3,[7]))
            self.assertIn('<td rowspan="2">3</td><td rowspan="2">2</td><td rowspan="2">7</td>',render(self.d))
            self.assertEqual(line_numbers([3,7,8,11,12,13,20]),'3、7、8、11–13、20')
            f.write_text('别的内容 5 次',encoding='utf8')
            with self.assertRaisesRegex(ValueError,'not in the attached file'): checked(self.d)
    def test_bad_document_name(self):
        for name in ('doc:','doc:a"b','doc:<b>'):
            self.d['pages'][0]['url']=name
            with self.assertRaises(ValueError): checked(self.d)
    def finding(self,**kw): return dict(self.d['report']['findings'][0],**{'reason':'原因','fix':'改这里',**kw})
    def test_level_follows_consequence(self):
        f=self.d['report']['findings'][0]
        for name,want in (('data_loss','high'),('cost','high'),('wrong_plan','medium'),('blocked','medium'),('confusion','low')):
            f['harm']=name
            self.assertIn(f'<em class="{want}" title=',render(self.d))
        f['harm']='serious'
        with self.assertRaisesRegex(ValueError,'选择后果'): render(self.d)
        row=lambda u,v,q: dict(unit=u,value=v,quote=q)
        price=[row('元/月',39,'39 元'),row('元/月',40,'40 元')]
        self.assertEqual(level(dict(kind='conflict',harm='confusion'),price)[:2],('high','可能多花钱或收错费；数值相差 2.6%'))
        days=[row('天',30,'30 天'),row('周',2,'两周')]
        self.assertEqual(difference(days)[1],'数值相差 2.1 倍')
        self.assertEqual(level(dict(kind='risk',harm='data_loss'),days)[0],'medium')
    def test_worst_consequence_first(self):
        rows=[dict(unit='次',value=v,quote=f'{v} 次') for v in (1,100,10,11,10,30)]
        case=lambda t,h,a: dict(kind='conflict',title=t,harm=h,refs=[a,a+1])
        order=ranked([case('用不了','blocked',0),case('小','data_loss',2),case('大','data_loss',4)],rows)
        self.assertEqual([x[0]['title'] for x in order],['大','小','用不了'])
    def test_likelier_value_needs_proof(self):
        f=self.d['report']['findings'][0]
        self.assertIn('<span class="fix">待确认。</span>',render(self.d))
        f['likely']=dict(ref=1,basis='erratum',by=[1])
        with self.assertRaisesRegex(ValueError,'没有勘误'): render(self.d)
        page,item=self.d['pages'][1],self.d['items'][1]
        page['blocks']['1']=item['quote']='勘误：'+item['quote']
        html=render(self.d)
        self.assertIn('很可能是 3 次，依据：帮助中心的勘误。',html)
        f['likely']=dict(ref=1,basis='majority')
        with self.assertRaisesRegex(ValueError,'不占多数'): render(self.d)
        for p,day in zip(self.d['pages'],('2026-09-01','2026-10-02')):
            p['blocks']['d']='更新于 '+day
            self.d['items'].append(dict(page=p['id'],block='d',quote='更新于 '+day,type='context'))
        f['likely']=dict(ref=1,basis='newer',by=[2,3]); self.assertIn('帮助中心的更新日期最新',render(self.d))
        f['likely']['ref']=0
        with self.assertRaisesRegex(ValueError,'并不是最新'): render(self.d)
    def test_inference_is_not_shown_as_quote(self):
        x=dict(unit='bool',value=False,quote='SSO is available on Enterprise only')
        with self.assertRaisesRegex(ValueError,'没有直接写'): said(x)
        self.assertEqual(said(dict(x,say='仅 Enterprise')),'仅 Enterprise')
        self.assertEqual(said(dict(x,quote='The API is not available on Free')),'不支持')
    def test_agreements_are_listed_by_the_program(self):
        for x in self.d['items']: x['value']=5; x['quote']=x['quote'].replace('3 次','5 次')
        self.d['pages'][1]['blocks']['1']=self.d['items'][1]['quote']
        self.d['report']['findings']=[]
        page=render(self.d)
        self.assertIn('没有发现矛盾。',page)
        self.assertIn('<td>免费导出上限</td>',page)
        self.assertNotIn('id="tools"',page)
    def test_recheck_survives_other_names(self):
        old=snapshot(self.d)
        new=copy.deepcopy(self.d)
        for x in new['items']: x['metric']='每月'+x['metric']; x['scope']['audience']='个人'
        self.assertEqual({x['status'] for x in diff(snapshot(new),old)},{'persists'})
        # 改好其中一处以后仍能认出是同一条
        a,b=new['items']; b['value']=a['value']
        b['quote']=b['quote'].replace('3 次','5 次'); new['pages'][1]['blocks']['1']=b['quote']
        self.assertEqual({x['status'] for x in diff(snapshot(new),old)},{'aligned'})
        # 另一个套餐不是同一条
        for x in new['items']: x['scope']['plan']='专业版'
        self.assertNotIn('aligned',{x['status'] for x in diff(snapshot(new),old)})
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'旧报告.html'; f.write_text(render(self.d),encoding='utf8')
            self.assertEqual(load(f)['pairs'].keys(),old['pairs'].keys())
            self.assertIn('仍然矛盾（1）：免费导出上限',render(self.d,load(f)))
        self.assertEqual(canonical('doc:价.md#全文'),'doc:价.md')
    def test_unsure_is_not_a_conflict(self):
        f=self.d['report']['findings'][0]; f['reason']='按同一功能比较；若不是，请标为误报。'
        with self.assertRaisesRegex(ValueError,'不能算矛盾'): render(self.d)
        f['reason']=''
        for n in range(6): self.d['report']['findings'].append(self.finding(kind='risk',harm='confusion',title=f'提醒{n}'))
        with self.assertRaisesRegex(ValueError,'最多 5 条'): render(self.d)
        self.d['report']['findings'].pop(); render(self.d)
    def test_web_page_places(self):
        self.d['report']['findings'].append(self.finding(kind='context',title='要查证',refs=[0,0]))
        page=render(self.d); at=page.index('group context')
        self.assertEqual(page[at:page.index('<aside>',at)].count('套餐页'),1)
        block=self.d['pages'][0]['blocks'].pop('1'); self.d['pages'][0]['blocks']['导出 / 免费']=block; self.d['items'][0]['block']='导出 / 免费'
        self.assertIn('套餐页 导出 / 免费',render(self.d))
        self.assertEqual(spaced('Plus文件总容量'),'Plus 文件总容量')
    def test_fees_are_not_missed(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'帮助.txt'; f.write_text('流量超出后每 GB 收取 0.5 元。',encoding='utf8')
            page=self.d['pages'][1]; page['file']=str(f); page['blocks']={'1':'流量超出后每 GB 收取 0.5 元。'}
            told=self.finding(kind='risk',harm='cost',title='超额要收费，套餐页没写',refs=[2])
            self.d['items'][1:]=[]; self.d['report']['findings']=[]
            with self.assertRaisesRegex(ValueError,'漏登记金额：帮助中心第 1 行的 0.5 元'): render(self.d)
            fee=lambda page,q,v,m: dict(page=page,block='1',quote=q,metric=m,unit='元',value=v,basis='x',exact=True,context_checked=True,scope=dict(plan='专业版'))
            self.d['pages'][0]['blocks']['1']+='专业版 39 元，年付 398 元。'
            self.d['items']=[fee(self.d['pages'][0]['id'],'专业版 39 元',39,'月付'),fee(self.d['pages'][0]['id'],'年付 398 元',398,'年付'),fee(page['id'],'每 GB 收取 0.5 元',0.5,'超额费')]
            with self.assertRaisesRegex(ValueError,'「超额费」这项收费只写在帮助中心'): render(self.d)
            self.d['report']['findings']=[told]
            self.assertIn('超额要收费',render(self.d))
    def test_registered_is_not_compared(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'题.txt'
            quotes=[r['quote'] for r in self.d['items']]
            f.write_text('\n\n'.join([*quotes,'专业版最多 39 人。']),encoding='utf8')
            for i,p in enumerate(self.d['pages'],1): p.update(url=f'doc:题.txt#文档{i}',file=str(f))
            self.d['pages'][0]['blocks']['5']='专业版最多 39 人。'
            alone=copy.deepcopy(self.d['items'][0]); alone.update(block='5',quote='专业版最多 39 人。',metric='人数',unit='人',value=39,basis='x')
            alone['scope']['plan']='专业版'
            self.d['items'].append(alone)
            page=render(self.d)
            self.assertIn('<td rowspan="2">3</td><td rowspan="2">2</td><td rowspan="2">5</td>',page)
            self.assertIn('「未比较」',page)
        self.assertEqual(said(dict(unit='次',value=1000000,quote='includes 1 million API calls')),'1 million 次')
        self.assertEqual(plain(dict(unit='bool',value=False),'仅 Enterprise'),'不支持（原文：仅 Enterprise）')
    def test_one_document_contradicting_itself(self):
        page=self.d['pages'][1]; page['blocks']['2']='勘误：免费版应为 5 次。'
        item=copy.deepcopy(self.d['items'][1]); item.update(block='2',quote='勘误：免费版应为 5 次。',value=5)
        self.d['pages']=[page]; self.d['items']=[self.d['items'][1],item]
        self.assertEqual(self.verdicts(),['conflict_candidate'])
        self.d['report']['findings'][0].update(refs=[0,1],likely=dict(ref=1,basis='erratum',by=[1]))
        self.assertIn('很可能是 5 次',render(self.d))
        third=copy.deepcopy(item); third['page']='P1'; third.update(block='1',quote='最多导出 5 次',value=5)
        self.d['pages'].insert(0,dict(page,id='P1',url='https://speclens.example/1',label='套餐页',blocks={'1':'每月最多导出 5 次。'}))
        self.d['items'].append(dict(third,context_checked=True))
        first=snapshot(self.d)
        self.assertEqual(len(first['pairs']),3)
        self.d['items'].reverse()
        self.assertEqual(set(snapshot(self.d)['pairs']),set(first['pairs']))
    def test_report_stays_short(self):
        page=render(self.d)
        main=re.sub('<aside>.*?</aside>','',page[page.index('<header>'):page.index('<details class="appendix')],flags=re.S)
        text=re.sub('<[^>]+>','',main)
        self.assertLess(len(text),200)
        for once in ('矛盾。','待确认。'): self.assertEqual(text.count(once),1)
        for gone in ('处理计划','后续建议','判断依据','适用范围'): self.assertNotIn(gone,page)
    def test_order_and_excluded(self):
        self.d['report']['findings']=[self.finding(kind='excluded',title='示例表',fix='无需修改'),
            self.finding(kind='context',title='要查证'),self.finding(kind='risk',harm='cost',title='易误读项'),self.finding(title='真矛盾？')]
        page=render(self.d)
        at=[page.index('<strong>'+x) for x in ('真矛盾','易误读项','要查证')]
        self.assertEqual(at,sorted(at))
        self.assertIn('>中风险</em>',page)
        self.assertIn('示例表。原因',page[page.index('class="appendix"'):])
        self.assertNotIn('未评级',page)
    def test_values_shown_as_written(self):
        def it(unit,value,quote,**k): return dict(unit=unit,value=value,quote=quote,scope=dict(plan='专业版'),**k)
        for item,want,mark in (
            (it('周',2,'每份备份保存两周'),'两周','两周'),
            (it('天',35,'保留三十五天，恢复需要 2 小时'),'三十五天','三十五天'),
            (it('万次',10,'每月 10 万次'),'10 万次','10 万次'),
            (it('次',100000,'每月 10 万次'),'10 万次','10 万次'),
            (it('次',10000,'includes 10,000 API calls'),'10,000 次','10,000'),
            (it('元',39,'每月 ¥39，年付 ¥398'),'¥39','¥39'),
            (it('MB',500,'最多 500 MB',op='le'),'最多 500 MB','500 MB'),
            (it('天',30,'甲 30 天，乙 30 天'),'30 天',None),
            (it('bool',False,'SSO is not available'),'不支持',None)):
            at=locate(item,item['quote'])
            self.assertEqual((said(item),item['quote'][slice(*at)] if at else None),(want,mark))
    def test_table_header_and_column(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'价.md'
            rows=['| 项目 | 免费版 | 专业版 | 团队版 |','| --- | --- | --- | --- |','| 备份 | 30 天 | 30 天 | 90 天 |']
            f.write_text('\n'.join(rows),encoding='utf8')
            page=dict(file=str(f),blocks={'1':rows[2]})
            item=dict(block='1',quote=rows[2],unit='天',value=30,scope=dict(plan='专业版'),offset=0)
            html,claim=passage(item,page)
            self.assertIn('<th>专业版</th>',html)
            self.assertIn('<td>30 天</td><td><mark>30 天</mark></td>',html)
            self.assertEqual(claim,'30 天')
            item['scope']['plan']='企业版'
            self.assertNotIn('<mark>',passage(item,page)[0])
    def test_text_from_sources_is_escaped(self):
        for x in self.d['pages']+self.d['items']:
            if 'blocks' in x: x['blocks']['1']+='<img src=x onerror=1>'; x['label']='<b>页'
            else: x['context_checked']=True
        page=render(self.d)
        self.assertNotIn('<img',page); self.assertNotIn('<b>页',page)
    def test_unknown_kind(self):
        self.d['report']['findings'].append(self.finding(kind='maybe'))
        with self.assertRaisesRegex(ValueError,'Unknown finding kind'): render(self.d)
    def test_same_words_whatever_the_model_writes(self):
        page=render(self.d)
        for text in ('<h1>云页文档核对报告</h1>','核对 2 个页面，发现 1 处矛盾。','<span class="fix">待确认。</span>'):
            self.assertIn(text,page)
        self.d['report'].update(title='别的标题',summary='发现 9 处矛盾')
        self.assertEqual(render(self.d),page)
    def test_unread_pages_are_mentioned(self):
        self.d['pages'].append(dict(id='P9',url='https://speclens.example/9',label='内页',status='blocked',blocks={}))
        self.assertIn('有 1 个页面没有读全，结论可能不完整。',render(self.d))
    def test_model_sentences_are_checked(self):
        f=self.d['report']['findings'][0]
        for key,text,error in (('title','免费版导出次数','问句'),('title','免'*27+'？','太长'),('impact','','缺少影响'),('impact','可能存在相关问题','改写'),('fix','请对页面进行修改','改写'),('reason','长'*71,'太长')):
            old=f[key]; f[key]=text
            with self.assertRaisesRegex(ValueError,error): render(self.d)
            f[key]=old
        render(self.d)
    def test_files_name_their_encoding(self):
        for p in (ROOT/'scripts').glob('*.py'):
            self.assertFalse(re.search(r'read_text\(\)'+'|json.load'+r'\(sys',p.read_text(encoding='utf8')),p.name)

if __name__=='__main__': unittest.main()
