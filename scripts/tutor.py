"""Course-local index and study checkpoints. Python 3.9+, standard library."""
import argparse, os, sys, re, json, hashlib, tempfile, datetime as dt
from pathlib import Path
from urllib.parse import quote
from materials import TYPES, EXTRA, CATEGORIES, category, number, natural, compact, inspect_file

NAME='学习档案'
MARK='.course-tutor-v1'
HEADER='<!-- course-tutor 生成的视图，请在独立笔记中写批注 -->'
SKIP={'node_modules','venv','__pycache__','vendor','dist','build','target','out','输出','__MACOSX',NAME}
def fail(s):raise SystemExit(s)
def root_dir(s):
    p=Path(os.path.abspath(os.path.expanduser(s)))
    if not p.is_dir() or p in (Path(p.anchor),Path.home()):fail('请指定单门课程文件夹')
    if any(x.is_symlink() for x in [p,*p.parents]):fail('课程路径包含符号链接，请改用授权的实际课程目录')
    return p
def put(p,s):
    if p.is_symlink():fail('拒绝写入链接 '+str(p))
    if p.suffix=='.md' and p.exists() and not p.read_text(encoding='utf8').startswith(HEADER):fail('已有同名笔记，未覆盖 '+str(p))
    with tempfile.NamedTemporaryFile(mode='w',dir=p.parent,encoding='utf8',delete=False) as f:
        f.write(s)
    os.replace(f.name,p)
def js(p,val):put(p,json.dumps(val,ensure_ascii=False,indent=1)+'\n')
def get(p,empty):
    if p.is_symlink():fail('记录为链接，停止')
    return json.loads(p.read_text(encoding='utf8')) if p.exists() else empty
def prepare(root,create=False):
    d=root/NAME
    if d.is_symlink():fail('学习档案不能为链接')
    if not d.exists():
        if not create:fail('尚未建档，请先 index')
        d.mkdir(mode=0o700)
        put(d/MARK,'course-tutor 1\n')
    if (d/MARK).is_symlink() or not (d/MARK).is_file():fail('已有同名学习档案，未写入。请确认专用目录')
    cache=d/'.cache'
    if cache.is_symlink():fail('索引目录不能为链接')
    if create:
        cache.mkdir(mode=0o700,exist_ok=True)
        demo=d/'交互演示'
        if demo.is_symlink():fail('演示目录不能为链接')
        demo.mkdir(exist_ok=True)
    return d

def stamp(p):
    st=p.stat()
    return [st.st_size,st.st_mtime_ns,st.st_ctime_ns]
def cachepath(d,src):
    return d/'.cache'/(hashlib.sha256(src.encode()).hexdigest()+'.json')
def escape(s):return compact(s).replace('|','&#124;').replace('[','【').replace(']','】').replace('<','&lt;')
def safe_source(root,name):
    rel=Path(name)
    if rel.is_absolute() or '..' in rel.parts or not rel.parts:fail('越界路径')
    p=root
    for part in rel.parts:
        p=p/part
        if p.is_symlink():fail('跳过符号链接，请重新 index')
    return p
def input_files(root):
    items=[]
    for parent,subs,files in os.walk(root,followlinks=False,onerror=lambda e:print('未能访问',e.filename,file=sys.stderr)):
        base=Path(parent)
        subs[:]=[n for n in subs if not n.startswith('.') and n not in SKIP and not (base/n).is_symlink()]
        for n in files:
            p=base/n
            if n.startswith(('.','~$')) or n=='AGENTS.md' or p.is_symlink() or not p.is_file():continue
            if p.suffix.lower() in TYPES|EXTRA:items.append(p.relative_to(root).as_posix())
    return sorted(items,key=natural)
def topic_hints(sections):
    # Candidate headings only. Avoid exposing raw answer snippets.
    headings=[]; seen=set()
    for tag,txt in sections:
        first=True
        for line in txt.splitlines():
            title=compact(line)
            if not (3<=len(title)<=90) or '�' in title:continue
            if first or re.match(r'^(?:#{1,6} |第.{1,8}[章讲节]|[0-9]+[.、]\d* |[一二三四五六七八九十]+、)',title):
                title=title.strip('# ')
                if title and title not in seen:
                    headings.append([tag,title]);seen.add(title)
            first=False
    return headings

def index(a):
    files=input_files(a.root)
    if not files and not (a.root/NAME/MARK).is_file():fail('未找到课件，请确认当前文件夹是课程目录。未创建档案')
    d=prepare(a.root,True)
    old=get(d/'index.json',{})
    meta={}; changed=[]; gaps=[]; rows=[]
    for name in files:
        p=safe_source(a.root,name)
        tag=stamp(p); cache=cachepath(d,name)
        if cache.is_symlink():fail('缓存条目为链接')
        if not a.rebuild and name in old and old[name]['stamp']==tag and 'headings' in old[name] and cache.is_file():
            rec=old[name]
        else:
            sections,warn=inspect_file(p);kind=category(name)
            head=next((compact(line)[:75] for _,txt in sections[:3] for line in txt.splitlines() if 3<=len(compact(line))<=150),'') if kind in ['讲义','大纲','笔记','公式'] else ''
            rec=dict(headings=topic_hints(sections) if kind in ('讲义','笔记','公式','大纲','其他') and p.suffix.lower()!='.xlsx' else [],stamp=tag,kind=kind,blocks=len(sections),warn=warn,title=head,lecture=number(name) if kind=='讲义' else None)
            if stamp(p)!=tag:fail('文件读取期间有变化，请重试')
            js(cache,sections); changed.append(name)
        meta[name]=rec
        rows.append('| [{}](../{}) | {} | {} | {} | {} |'.format(escape(name),quote(name),rec['kind'],rec['blocks'],escape(rec['title']),escape(rec['warn'])))
    removed=sorted(set(old)-set(meta))
    nums=sorted({r['lecture'] for r in meta.values() if r['lecture'] is not None})
    for x,y in zip(nums,nums[1:]):
        if y-x>1:gaps.append(str(x+1) if y==x+2 else f'{x+1}–{y-1}')
    gaptext='按文件名推测的讲次空档（请对照大纲） '+('、'.join(gaps) or '未发现或无连续编号')
    doc=[HEADER,'# 课程索引','',gaptext,'','类型和标题仅供检索。少字页及公式图表请查看原件。','','| 文件 | 推测类型 | 分段数 | 标题线索 | 阅读提示 |','|---|---|---:|---|---|',*rows]
    hints=[HEADER,'# 知识点索引','','来自目录、页首和小标题的候选线索。实际对应关系以原文与讲次关联为准。','']
    for src,entry in meta.items():
        if not entry['headings']:continue
        hints.extend(['## ['+escape(src)+'](../'+quote(src)+')',''])
        for tag,heading in entry['headings']:
            hints.append('- '+tag+'　'+escape(heading))
        hints.append('')
    put(d/'知识点索引.md','\n'.join(hints)+'\n')
    put(d/'课程索引.md','\n'.join(doc)+'\n');js(d/'index.json',meta)
    for name in removed:
        cache=cachepath(d,name)
        if cache.is_file() and not cache.is_symlink():cache.unlink()
    flagged=[f for f,r in meta.items() if r['warn']]
    print('文件',len(meta),'本次处理',len(changed),'移除',len(removed),'需核对',len(flagged))
    print(gaptext)
    if removed:print('已移出目录',removed[:10])
    if changed and old:print('新增或更新',changed[:12])
    for f in flagged[:5]:print(f,meta[f]['warn'])
    for f,r in list(meta.items())[:12]:print(r['kind'],f,r['title'])
    print(d/'课程索引.md')
def blocks(a,d,name,r):
    p=safe_source(a.root,name)
    if not p.is_file() or stamp(p)!=r['stamp']:fail('资料已变动，请重新 index')
    return get(cachepath(d,name),[])
def locate(a,d):
    indexdata=get(d/'index.json',{})
    if a.cmd=='read':
        name=a.path
        if name not in indexdata:fail('未索引此路径。先 index，使用相对路径')
        r=indexdata[name]
        data=blocks(a,d,name,r)
        if a.first<1 or a.first>len(data):fail(r['warn'] or '页或段号超出范围')
        print(name,r['kind'],r['warn'])
        for i,(tag,t) in enumerate(data[a.first-1:a.first-1+a.count],a.first):
            print(f'[{i}] {tag}\n'+t[a.offset:a.offset+5000])
            if len(t)>a.offset+5000:print('还有内容，用 --offset',a.offset+5000)
        return
    terms=[compact(x).casefold() for x in a.terms if compact(x)]
    hits=[]
    for name,r in indexdata.items():
        if a.kind and r['kind']!=a.kind:continue
        if not a.kind and r['kind']=='答案':continue
        fn=compact(name).casefold()
        pages=blocks(a,d,name,r) or [['需读原件','']]
        best=[]
        for i,(tag,t) in enumerate(pages,1):
            z=compact(t).casefold()
            score=sum((4 if w in z else 0)+min(z.count(w),4)+(3 if w in fn else 0) for w in terms)
            if score or not terms:best.append((score,i,tag))
        for score,i,tag in sorted(best,key=lambda x:-x[0])[:(2 if terms else 1)]:
            hits.append((score,f"{r['kind']} | {name} | 段号 {i} | {tag}"))
    for _,line in sorted(hits,key=lambda x:-x[0])[:a.limit]:print(line)
    if not hits:print('无匹配。换同义词、取消类型过滤，或检查少字页。')

def summarize(events):
    issues={}
    for n,e in enumerate(events,1):
        if e['mistake']:issues[n]=e
        if e['resolved']:issues.pop(e['resolved'],None)
    return issues
def record(a,d):
    path=d/'records.json'
    events=get(path,[])
    issues=summarize(events)
    if a.cmd=='save':
        if a.resolved is not None and a.stage!='独立通过':fail('仅在独立复测通过时结清错题')
        if a.resolved is not None and a.resolved not in issues:fail('没有该未解决错题编号')
        if bool(a.mistake)!=bool(a.fix):fail('错因和纠正方法一起填写')
        if a.stage=='待作答' and not a.question:fail('待作答需保存完整练习题')
        fields='lesson topic stage source question next mistake fix resolved'.split()
        new={f:getattr(a,f) for f in fields}
        new['date']=dt.date.today().isoformat()
        if not events or events[-1]!=new:
            events.append(new)
            js(path,events);issues=summarize(events)
    if a.cmd in ('save','refresh'):
        hist=[HEADER,'# 学习进度','','最新进度在前。','']
        errors=[HEADER,'# 错题本','']
        for i,e in reversed(list(enumerate(events,1))):
            title=f"#{i} · {e['date']} · {e['lesson']} · {e['topic']}"
            hist.extend(['## '+title,'',e['stage']+' · '+e['source'],''])
            if e['question']:hist.extend([e['question'],''])
            hist.extend(['下一步　'+e['next'],''])
            if e['mistake']:
                errors.extend(['## '+title,'','待复习' if i in issues else '已通过复测','',e['source'],'',e['mistake'],'',e['fix'],''])
        put(d/'学习进度.md','\n'.join(hist)+'\n')
        put(d/'错题本.md','\n'.join(errors)+'\n')
    if not events:print('没有学习记录');return
    print('最近一次',json.dumps(events[-1],ensure_ascii=False))
    print('未解决错题',len(issues))
    for i,e in list(issues.items())[:6]:print(i,e['lesson'],e['topic'],e['mistake'])
def main():
    ap=argparse.ArgumentParser();ap.add_argument('root',type=root_dir)
    sub=ap.add_subparsers(dest='cmd',required=True)
    sub.add_parser('index').add_argument('--rebuild',action='store_true')
    sub.add_parser('status');sub.add_parser('refresh')
    s=sub.add_parser('find');s.add_argument('terms',nargs='*');s.add_argument('--kind',choices=CATEGORIES);s.add_argument('--limit',type=int,default=10)
    s=sub.add_parser('read');s.add_argument('path');s.add_argument('first',type=int,nargs='?',default=1);s.add_argument('--count',type=int,choices=range(1,7),default=1);s.add_argument('--offset',type=int,default=0)
    s=sub.add_parser('save')
    for t in ['lesson','topic','source','next']:s.add_argument('--'+t,required=True)
    s.add_argument('--stage',required=True,choices=['讲解中','待作答','需复习','已练习','独立通过','已跳过'])
    for t in ['question','mistake','fix']:s.add_argument('--'+t,default='')
    s.add_argument('--resolved',type=int)
    a=ap.parse_args()
    if a.cmd=='index':index(a);return
    d=prepare(a.root)
    if a.cmd in ('read','find'):locate(a,d)
    else:record(a,d)
if __name__=='__main__':main()
