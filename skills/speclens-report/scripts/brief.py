"""Offline raster summary with measured CJK wrapping."""
from pathlib import Path
from PIL import Image, ImageFont, ImageDraw
import os
from evidence import checked
from severity import ranked

def font(size,bold=False):
    suffix='Bold' if bold else 'Regular'
    fonts=[os.getenv('SPECLENS_FONT',''),f'/usr/share/fonts/opentype/noto/NotoSansCJK-{suffix}.ttc',
           'C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc',
           '/System/Library/Fonts/PingFang.ttc']
    for f in fonts:
        if f and Path(f).is_file():
            return ImageFont.truetype(f,size,index=2 if 'CJK' in f else 0)
    raise OSError('Set SPECLENS_FONT to a CJK font')

def preview(d,path):
    """办公文档风格的摘要图：标题、基本信息、前几项问题的表格。"""
    from visual import passage,complete,likely
    from recheck import snapshot
    from phrases import GROUPS,conclusion,coverage,title as heading
    from collections import Counter
    report=d['report']
    pages={p['id']:p for p in d['pages']}
    refs=checked(d)
    ink,soft,rule,head,blue='#1f2329','#646a73','#dee0e3','#eef3fa','#1f4e8c'
    left,right=60,1380
    img=Image.new('RGB',(1440,12000),'white')
    draw=ImageDraw.Draw(img)
    def line(x,y,t,size=25,color=ink,bold=False,width=right-left):
        f=font(size,bold)
        part=''
        for c in str(t):
            if c=='\n' or f.getlength(part+c)>width:
                draw.text((x,y),part,font=f,fill=color,anchor='lt')
                part=''
                y+=int(size*1.5)
            if c!='\n': part+=c
        if part: draw.text((x,y),part,font=f,fill=color,anchor='lt')
        return y+int(size*1.5)
    state=snapshot(d)
    findings=complete(d,refs,state)
    agreed={tuple(sorted(p['refs'])) for p in state['pairs'].values() if p['verdict']=='consistent'}
    same=lambda a,b: a==b or tuple(sorted((a,b))) in agreed
    ordered=ranked(findings,refs)
    lead=conclusion(pages.values(),Counter(f['kind'] for f in findings),ordered)
    y=line(left,56,heading(report,refs),44,blue,True)+6
    draw.rectangle((left,y,right,y+3),fill=blue)
    top=y+24
    y=line(left+26,top+18,lead,29,ink,True,right-left-52)+10
    draw.rectangle((left,top,right,y),fill=head)
    draw.rectangle((left,top,left+6,y),fill=blue)
    line(left+26,top+18,lead,29,ink,True,right-left-52)
    y+=20
    y=line(left,y,'　'.join([report['scope']]+([] if all(p['status']=='full' for p in pages.values()) else [coverage(pages.values())])+[report['date']]),22,soft)+22
    if report.get('chart'):
        c=report['chart']
        peak=max(float(v) for _,v in c['rows']) or 1
        y=line(left,y,c['title'],27,ink,True)+6
        for label,value in c['rows']:
            end=line(left,y,label,24,ink,False,268)
            draw.rectangle((348,y+2,1170,y+22),fill=head)
            width=int(822*float(value)/peak)
            if width: draw.rectangle((348,y+2,348+width,y+22),fill=blue)
            y=max(end,line(1200,y,format(float(value),',.8f').rstrip('0').rstrip('.'),24,ink,True,170))+8
        y=line(left,y+2,c['note'],21,soft)+22
    ordered=[x for x in ordered if x[0]['kind'] not in ('match','excluded')]
    # 与网页版相同：红=矛盾和高风险，橙=留意，绿=一致，灰=不用管。
    kinds=dict(conflict=('#c9302c','#fdecea'),match=('#2b7a4b','#e8f5ec'))
    marks=dict(conflict='#c9302c',risk='#d98200',context='#3b78c4',excluded='#9aa1ab',match='#2b7a4b')
    levels=dict(high=('高风险','#c9302c'),medium=('中风险','#a15c00'),low=('低风险',soft))
    col=(left+20,left+130,870,1270)
    if ordered:
        draw.rectangle((left,y,right,y+50),fill=head,outline=rule)
        for x,t in zip(col,('类别','问题','各处写法','风险级别')): draw.text((x,y+25),t,font=font(21),fill=soft,anchor='lm')
        y+=50
    for item,risk,_ in ordered[:4]:
        top=y
        kind=item['kind']
        sides=[(pages[refs[j]['page']]['label']+(' '+str(refs[j]['block']).replace(' ','') if [refs[k]['page'] for k in item['refs']].count(refs[j]['page'])>1 and pages[refs[j]['page']]['key'].startswith('doc:') else ''),passage(refs[j],pages[refs[j]['page']])[1]) for j in item['refs']] if kind in ('conflict','match') else []
        found=likely(item,refs,same) if kind=='conflict' else None
        good=[bool(found) and same(j,found[0]) for j in item['refs']]
        a=line(col[0],top+24,GROUPS[kind][0],21,soft,False,100)
        b=line(col[1],line(col[1],top+22,item['title'],27,ink,True,640)+2,item['impact'],22,soft,False,640)
        c=top+22
        for (label,claim),ok in zip(sides,good):
            if not claim: continue
            f=font(25,True)
            low=line(col[2],c+2,label,20,soft,False,156)
            fg,bg=kinds['match' if ok else kind]
            draw.rounded_rectangle((col[2]+160,c-7,col[2]+182+f.getlength(claim),c+31),4,fill=bg)
            draw.text((col[2]+171,c+12),claim,font=f,fill=fg,anchor='lm')
            c=max(c+44,low+8)
        if risk in levels:
            word,fg=levels[risk]
            draw.rounded_rectangle((col[3]-4,top+15,col[3]+84,top+52),4,outline=fg,width=2)
            draw.text((col[3]+40,top+33),word,font=font(21,True),fill=fg,anchor='mm')
        y=max(a,b,c)+12
        draw.line((left,y,right,y),fill=rule,width=1)
        draw.rectangle((left,top+1,left+5,y-1),fill=marks[kind])
        draw.line((right,top,right,y),fill=rule,width=1)
    if len(ordered)>4: y=line(left,y+20,f'还有 {len(ordered)-4} 项，详见完整报告',22,soft)
    if y>11960:
        raise ValueError('Shorten summary')
    img.crop((0,0,1440,int(y)+34)).save(path)
