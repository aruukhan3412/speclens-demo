"""python -m unittest discover -s tests"""
from pathlib import Path
import json,os,subprocess,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # so that one file can be run alone
from cases import ALL,ROOT,fourth,db,disk,prepare,sync

def run(edits,base=True,strict=False):
    with tempfile.TemporaryDirectory() as tmp:
        t=Path(tmp); prepare(t/'base',t/'candidate',edits)
        if strict:
            for p in ('base','candidate'):
                f=t/p/'speclens.json'; f.write_text(json.dumps(dict(json.loads(f.read_text(encoding='utf8')),mode='strict')),encoding='utf8')
        args=[sys.executable,'-B',str(ROOT/'tools/speclens/docs_ci.py'),'--root',str(t/'candidate'),'--out',str(t/'out')]
        if base: args+=['--base',str(t/'base')]
        p=subprocess.run(args,cwd=t,capture_output=True,encoding='utf8',env=dict(os.environ,GITHUB_ACTIONS='true',PYTHONIOENCODING='utf8'))
        if p.returncode==2: return 'input',p.stderr,{}
        if p.returncode not in (0,1): raise AssertionError(p.stderr)
        files={f.name:f.read_text(encoding='utf8') for f in (t/'out').iterdir()}
        return 'block' if p.returncode else 'warn' if '⚠️' in files['report.md'] else 'pass',p.stdout,files

class Checker(unittest.TestCase):
    def test_cases(self):
        for i,(name,want,edits) in enumerate(ALL,1):
            with self.subTest(number=i,name=name): self.assertEqual(run(edits)[0],want)
    def test_no_silent_pass_and_no_wrong_stop(self):
        for i,(kind,edits) in enumerate(fourth,1):
            with self.subTest(number=i,edits=edits):
                self.assertIn(run(edits)[0],('block','warn') if kind=='bad' else ('pass','warn'))
    def test_strict_mode_blocks_smaller_coverage(self):
        for edits in ([('@delete','disk-types','')],[db('本页只讨论容量')],[('@config','删除一处来源','')]):
            with self.subTest(edits=edits): self.assertEqual(run(edits,strict=True)[0],'block')
        self.assertEqual(run([],strict=True)[0],'pass')
    def test_each_page_is_read_on_its_own(self):
        """两份文档的旧值相同、新值不同，不能因为旧值一致而通过。"""
        got,_,files=run([('backup','168 小时','48 小时（原为 168 小时）'),('pricing','7 天','8 天（原为 7 天）')])
        self.assertEqual(got,'block')
        row=next(r for r in json.loads(files['report.json']) if r['id']=='rule-5')
        self.assertEqual({h['raw'] for h in row['current']['evidence']},{'8 天','48 小时'})
    def test_same_change_of_meaning_everywhere(self):
        one=('faq','专业版每月包含 250 GB 流量','专业版每个项目每月包含 250 GB 流量')
        self.assertEqual(run([one])[0],'block')
        got,out,_=run([one,('pricing','| 250 GB |','| 每个项目 250 GB |')])
        self.assertEqual(got,'warn'); self.assertIn('含义同步发生变化',out)
        both=[('faq','专业版每月包含 250 GB 流量','专业版每个项目每月不再包含 250 GB 流量'),('pricing','| 250 GB |','| 每个项目 250 GB |')]
        self.assertEqual(run(both)[0],'block')
    def test_old_value_marked_after_the_new_one(self):
        for text in ('专业版最大磁盘为 64 TB (previously 60)','专业版最大磁盘为 64 TB（新），60 TB（旧）'):
            with self.subTest(text=text): self.assertEqual(run([db(text)])[0],'block')
        self.assertEqual(run([db('专业版最大磁盘为 60 TB（新），64 TB（旧）')])[0],'warn')
    def test_note_in_a_cell_may_name_another_plan(self):
        self.assertEqual(run([('pricing','60 TB','60 TB（高于免费版）')])[0],'warn')
    def test_hint_is_in_every_report(self):
        _,out,files=run([('new','','专业版最大磁盘为 64 TB。')])
        for name in ('report.md','report.html','report.json'): self.assertIn('docs/new.md',files[name],name)
        self.assertIn('::warning',out)
    def test_blame_points_at_the_page_in_doubt(self):
        _,out,_=run([('@config','移除来源并改数值','')])
        self.assertIn('database-size.md',out.split('::error')[-1])
        self.assertIn('按原规则检查未通过',out)
    def test_new_wording_is_never_silent(self):
        got,out,files=run([('faq','250 GB 流量','250 GB 上行流量')])
        self.assertEqual(got,'warn')
        for name in ('report.md','report.html','report.json'): self.assertIn('上行流量',files[name],name)
        self.assertIn('::warning',out)
    def test_line_of_a_wrapped_number(self):
        _,out,_=run([db('专业版最大磁盘为\n64 TB')])
        self.assertIn('file=docs/database-size.md,line=6',out)
    def test_scope_of_the_run_is_stated(self):
        self.assertIn('未检查规则变更',run([],base=False)[1])
        _,out,files=run([('@write','docs/guide.rst','专业版最大磁盘为 64 TB')])
        self.assertIn('guide.rst',out); self.assertIn('guide.rst',files['coverage.json'])
    def test_other_failures_are_not_called_synced(self):
        for r in json.loads(run([('@delete','disk-types','')])[2]['report.json']): self.assertNotEqual(r['status'],'changed_together')

if __name__=='__main__': unittest.main()
