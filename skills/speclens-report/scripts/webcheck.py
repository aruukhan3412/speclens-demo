"""Replay selected excerpts and controlled single-field mutations; never fetch live pages."""
import copy,json,sys,argparse,random
from pathlib import Path
from audit import audit
from evidence import checked
from benchmark import score,C,M

def examples():
    d=json.loads((Path(__file__).resolve().parents[1]/'references/web-samples.json').read_text(encoding='utf8'))
    pairs=audit(checked(d))
    if len(pairs)!=8: raise ValueError('Expected 8 comparisons')
    trials=[]
    for pair in pairs:
        orig=[d['items'][i] for i in pair['refs']]
        for mutate in (False,True):
            items=copy.deepcopy(orig)
            pages=[copy.deepcopy(next(p for p in d['pages'] if p['id']==r['page'])) for r in items]
            target=M
            b=items[1]
            if mutate:
                if b['unit']=='basis':
                    b.update(literal='per Worker',basis='worker',quote='per Worker')
                    target='basis_review'
                else:
                    old=b['value']
                    b.update(value=old+1,quote=b['quote'].replace(format(old,','),format(old+1,',')))
                    target=C
                pages[1]['blocks'][b['block']]=b['quote']
            result=audit(checked(dict(pages=pages,items=items)))[0]['verdict']
            trials.append((dict(product=b['scope']['product'],metric=b['metric'],condition=b['scope']['condition'],
                unit=b['unit'],a=items[0]['quote'],b=b['quote']),target,result))
    random.Random(1483).shuffle(trials)
    return {f'Q{i:02}':x for i,x in enumerate(trials,1)}

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    g=parser.add_mutually_exclusive_group()
    g.add_argument('--blind',action='store_true')
    g.add_argument('--responses')
    args=parser.parse_args()
    sys.stdout.reconfigure(encoding='utf8')
    tests=examples()
    if args.blind:
        print('离线双页核对练习。部分短摘录已人为改动，不能用来判断线上产品。请勿联网，逐组独立核对相同字段和给定条件，仅输出一份 JSON 对象。键为题号，值为 consistent（相符）、conflict_candidate（数值矛盾）、basis_review（分母不同）或 needs_context（无法判断）。')
        print(json.dumps({k:t[0] for k,t in tests.items()},ensure_ascii=False,indent=2))
    else:
        def unique(entries):
            if len(dict(entries))!=len(entries):
                raise ValueError("Duplicate answer IDs")
            return dict(entries)
        response=json.loads(Path(args.responses).read_text(encoding='utf-8-sig'),object_pairs_hook=unique) if args.responses else {k:t[2] for k,t in tests.items()}
        if set(response)!=set(tests) or any(x not in (M,C,'basis_review','needs_context') for x in response.values()):
            sys.exit('Invalid IDs or labels')
        pred=[response[k] for k in tests]
        gold=[t[1] for t in tests.values()]
        print(json.dumps(dict(n=len(tests),classification=score(pred,gold),
            misses=[k for k in tests if response[k]!=tests[k][1]],abstained=pred.count('needs_context'))))
