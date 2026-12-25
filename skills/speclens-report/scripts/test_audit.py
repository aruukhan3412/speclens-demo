import unittest,copy,json
from pathlib import Path
from recheck import snapshot,diff
from visual import render
from evidence import checked
from audit import audit,automatic
from benchmark import cases,make

class AuditTests(unittest.TestCase):
    def setUp(self):
        self.d=json.loads((Path(__file__).resolve().parents[1]/'references/demo.json').read_text(encoding='utf8'))
        self.old=snapshot(self.d)
    def test_cases(self):
        for name,a,b,target in cases():
            with self.subTest(name=name):
                self.assertEqual(audit(checked(make(a,b)))[0]['verdict'],target)
    def pair(self,one,two):
        rows=[dict(source=s,page=s,metric='m',scope=dict(product='x',plan='pro'),unit=u,value=v,quote=q,status='full',exact=True,binding_checked=True)
              for s,(u,v,q) in zip('ab',(one,two))]
        return audit(rows)[0]['verdict']
    def test_multipliers_and_spelled_numbers(self):
        for one,two,want in [
            (('次',10,'10 万次 / 月'),('次',10000,'10,000 API calls'),'conflict_candidate'),
            (('次',100000,'10 万次 / 月'),('次',10000,'10,000 API calls'),'conflict_candidate'),
            (('万次',10,'10 万次 / 月'),('次',100,'100k API calls'),'consistent'),
            (('次',100,'100 万次 / 月'),('次',1,'1 million API calls'),'consistent'),
            (('天',30,'30 天'),('周',2,'每份备份保存两周。恢复一次通常需要 2 小时左右。'),'conflict_candidate'),
            (('TB',2,'2 TB'),('GB',2000,'2,000 GB'),'consistent'),
            (('TB',2,'2 TB'),('GB',500,'500 GB'),'conflict_candidate'),
            (('¥',39,'¥39'),('元',39,'39 元'),'consistent'),
            (('¥',39,'¥39'),('$',39,'$39'),'incomparable_units'),
        ]:
            with self.subTest(one=one,two=two): self.assertEqual(self.pair(one,two),want)
    def test_align(self):
        p=self.d['pages'][1]
        r=self.d['items'][1]
        r['value']=5
        p['blocks']['1']=r['quote']=r['quote'].replace('3 次','5 次')
        new=snapshot(self.d)
        self.assertIn('aligned',[x['status'] for x in diff(new,self.old)])
        self.assertIn('regressed',[x['status'] for x in diff(self.old,new)])
    def test_blocked(self):
        self.d['pages'][0]['status']='blocked'
        with self.assertRaises(ValueError): snapshot(self.d)
        self.d['items'].pop(0)
        changes=diff(snapshot(self.d),self.old)
        self.assertEqual(sum(x['status']=='not_rechecked' for x in changes),2)
    def test_reorder(self):
        self.d['items'].reverse()
        self.assertEqual(set(self.old['pairs']),set(snapshot(self.d)['pairs']))
    def test_stale(self):
        self.d['items'][0]['quote']='invented'
        with self.assertRaises(ValueError): snapshot(self.d)
    def test_number(self):
        self.d['items'][0]['value']=999
        with self.assertRaises(ValueError): snapshot(self.d)
    def test_bad_link(self):
        self.d['pages'][0]['url']='javascript:alert(1)'
        with self.assertRaises(ValueError): snapshot(self.d)
    def test_alias_url(self):
        self.d['pages'][0]['url']=self.d['pages'][1]['url']+'?utm_source=x'
        self.d['items']=self.d['items'][:2]
        self.assertFalse(snapshot(self.d)['pairs'])
    def test_ambiguous(self):
        with self.assertRaises(ValueError): automatic({'quote':'v2: 200 GB'})
    def test_report(self):
        self.d['report']=dict(title='<svg onload=x>',date='2026-12-22',scope='Test',summary='Test',findings=[
            dict(kind='conflict',title='X？',impact='Y',refs=[0,1],reason='T',fix='Z',harm='cost',reviewed=True)])
        h=render(self.d,self.old)
        self.assertNotIn('<svg onload=x>',h)
        self.assertIn('仍然矛盾',h)
        self.d['report']['findings'][0]['refs']=[0,2]
        with self.assertRaises(ValueError): render(self.d)
    def test_truncated(self):
        self.d['items'][0]['quote']='5 次'
        self.assertIn('needs_context',[x['verdict'] for x in audit(checked(self.d))])

if __name__=='__main__':
    unittest.main()
