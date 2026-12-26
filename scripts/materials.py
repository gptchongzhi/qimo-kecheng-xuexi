"""Local course extraction. Text is data only. No office macros, no web clients."""
import json, re, shutil, subprocess, unicodedata, zipfile
from xml.etree import ElementTree as ET
from pathlib import Path

TYPES={'.pdf','.pptx','.docx','.xlsx','.txt','.md','.markdown','.tex','.csv','.tsv','.rst','.srt','.vtt','.jsonl'}
EXTRA=set('.ppt .doc .xls .pages .key .epub .rtf .heic .jpg .jpeg .png .webp .tiff .bmp .wav .m4a .mp3 .mp4 .mov .mkv .ipynb'.split())
CATEGORIES=('大纲','讲义','笔记','作业','试卷','答案','公式','其他')
RULES=[
 ('答案',r'参考解|答案|解答|题解|解析|詳解|解答|詳解|solutions?|answers?|marking.?scheme|解題|(?:^|[ _.-])(sols?|ans|key)(?:\d|[ _.-]|$)'),
 ('大纲',r'大纲|大綱|教学计划|课表|課表|syllab|outline|schedule'),
 ('公式',r'公式|速查|cheat.?sheet|formula'),
 ('试卷',r'试卷|試卷|真题|真題|考试|考試|期中|期末|测验|測驗|exam|quiz|midterm|final'),
 ('作业',r'作业|作業|习题|習題|练习|練習|homework|assignment|problem.?set|exercises?|tutorial|(?:^|[^a-z])(?:hw|pset|ps)(?![a-z])'),
 ('笔记',r'笔记|筆記|notes?'),
 ('讲义',r'讲义|講義|课件|課件|第.{1,6}[讲講课課章]|lecture|slides?|chapter|(?:^|[^a-z])lec(?![a-z])')]
def category(path):
    def match(s):
        return next((label for label,pat in RULES if re.search(pat,s,re.I)),None)
    p=Path(path)
    kinds=[match(s) for s in [p.stem]+list(reversed(p.parent.parts))]
    if '答案' in kinds:return '答案'
    return next((k for k in kinds if k),'其他')

def natural(s):
    return [int(v) if v.isdigit() else v.casefold() for v in re.split(r'(\d+)',s)]
def number(path):
    m=re.search(r'(?:lecture|lec|chapter|chap|week|第|课件|讲义)[. _-]*0*(\d{1,3})(?!\d)',Path(path).stem,re.I)
    if not m:m=re.match(r'^0*(\d{1,3})(?!\d)',Path(path).stem)
    return int(m[1]) if m else None

def decode(b):
    if b.startswith((b'\xff\xfe',b'\xfe\xff')):return b.decode('utf-16')
    try:return b.decode('utf-8-sig')
    except UnicodeDecodeError:return b.decode('gb18030')
def chunk(lines):
    for start in range(0,len(lines),60):
        yield '行 %d–%d'%(start+1,min(start+60,len(lines))), '\n'.join(lines[start:start+60])
def xml(z,name):
    if z.getinfo(name).file_size>48*1024*1024:raise ValueError('单段 XML 过大，请分段阅读')
    return ET.fromstring(z.read(name))
def paragraphs(root):
    for node in root.iter():
        if node.tag.endswith('}p'):
            yield ''.join(x.text or '' for x in node.iter() if x.tag.endswith('}t'))
def extract(p):
    ext=p.suffix.lower()
    if ext=='.pdf':
        if shutil.which('pdftotext'):
            r=subprocess.run(['pdftotext','-layout','-enc','UTF-8',str(p),'-'],capture_output=True,timeout=180)
            if r.returncode:raise ValueError('PDF 可能受保护或损坏')
            vals=r.stdout.decode('utf-8','replace').split('\f')
            if vals and not vals[-1].strip():vals.pop()
        else:
            try:from pypdf import PdfReader
            except ImportError:raise ValueError('未找到 pdftotext 或 pypdf，请使用可用的 PDF 阅读工具')
            vals=[page.extract_text() or '' for page in PdfReader(str(p)).pages]
        for i,v in enumerate(vals,1):yield 'PDF 第%d页'%i,v.strip()
    elif ext in ('.docx','.pptx','.xlsx'):
        with zipfile.ZipFile(p) as z:
            if sum(s.file_size for s in z.infolist())>400*1024**2:raise ValueError('文档解压后过大，需单独阅读')
            if ext=='.docx':
                lines=list(paragraphs(xml(z,'word/document.xml')))
                for tag,t in chunk(lines):yield tag.replace('行','段落'),t
            elif ext=='.pptx':
                # Presentation order can differ from the physical slide filenames.
                import posixpath
                files=sorted((n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml',n)),key=natural)
                if 'ppt/_rels/presentation.xml.rels' in z.namelist() and 'ppt/presentation.xml' in z.namelist():
                    rel={r.get('Id'):posixpath.normpath(posixpath.join('ppt',r.get('Target',''))).lstrip('/') for r in xml(z,'ppt/_rels/presentation.xml.rels')}
                    seq=[rel.get(v) for r in xml(z,'ppt/presentation.xml').findall('.//{*}sldId') for k,v in r.attrib.items() if k.endswith('}id')]
                    if seq and all(f in files for f in seq):files=seq
                for i,n in enumerate(files,1):yield '幻灯片 %d'%i,'\n'.join(paragraphs(xml(z,n)))
            else:
                shared=[]
                if 'xl/sharedStrings.xml' in z.namelist():
                    shared=[''.join(n.itertext()) for n in xml(z,'xl/sharedStrings.xml')]
                for n in sorted(z.namelist(),key=natural):
                    if not re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n):continue
                    rows=[]
                    for row in xml(z,n).findall('.//{*}row'):
                        cells=[]
                        for c in row.findall('{*}c'):
                            v=c.findtext('{*}v','')
                            if c.get('t')=='s' and v:v=shared[int(v)]
                            if c.get('t')=='inlineStr':v=''.join(c.itertext())
                            if v:cells.append(c.get('r','')+'='+v)
                        if cells:rows.append(' '.join(cells))
                    for i,(_,txt) in enumerate(chunk(rows),1):yield Path(n).stem+' 块%d'%i,txt
    elif ext in TYPES:
        yield from chunk(decode(p.read_bytes()).splitlines())
    else:raise ValueError('需用对应工具查看原件')
def inspect_file(p):
    try:blocks=list(extract(p))
    except Exception as ex:
        return [],(str(ex)[:130] if type(ex) is ValueError else type(ex).__name__+'，需查看原件')
    weak=[tag for tag,t in blocks if len(re.sub(r'\s','',t))<10 or t.count('\ufffd')>len(t)*.04]
    if not blocks:return [],'未提取到正文，需查看原件'
    return blocks,('少字或乱码，核对原件 '+ '、'.join(weak[:4])+(' 等%d处'%len(weak) if len(weak)>4 else '') if weak else '')
def compact(s):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',s)).strip()
