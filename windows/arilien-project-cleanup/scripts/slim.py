"""Read-only Codex rollout export. No in-place mode, restoration, session indexing or network."""
import sys, os, json, stat, gzip, re, hashlib, base64, tempfile, shutil, datetime, contextlib
from pathlib import Path
from collections import Counter
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import integration as ui

MIB=1024*1024
LIMIT=128*MIB
RESERVE=1024*MIB
ARCHIVE='conversation.jsonl.gz'
MANIFEST='verification.json'
HEADER=re.compile(rb'data:((?:audio|image)/[a-z0-9.+_-]{1,52});base64,',re.I)
B64=re.compile(rb'[A-Za-z0-9+/]+={0,2}')
RAW=re.compile(rb'(?<![a-zA-Z0-9+/])(?:UklGR|iVBORw0K|/9j/|R0lGOD|ZkxhQ)[A-Za-z0-9+/]{120,}={0,2}')
PREFIX='[Arilien media omitted '
TAG=re.compile(r'\[Arilien media omitted (image|audio)/[a-z0-9.+_-]+ [0-9]+ B\]')
def must(condition,msg):
    if not condition:raise ValueError(msg)

def restricted(t):
    return stat.S_ISLNK(t.st_mode) or getattr(t,'st_file_attributes',0)&0x441400 or getattr(t,'st_flags',0)&0x40000000

def safe(p):
    p=Path(p).expanduser()
    must(p.is_absolute() and '..' not in p.parts,'请提供绝对路径，不接受相对跳转')
    ui.guard(p)
    for parent in [*reversed(p.parents),p]:
        try:t=parent.lstat()
        except FileNotFoundError:continue
        must(not restricted(t),'禁止链接、联接及云端占位')
    return p

def room(folder,need=0):
    must(shutil.disk_usage(folder).free>=RESERVE+need,'余量不足，至少留出 1 GiB。改用独立磁盘')

def destination(p):
    p=safe(p)
    denied={'.codex','.agents','.trash','.trashes','sessions','archived_sessions','cloudstorage','mobile documents'}
    must(not any(x.casefold() in denied or x.casefold().startswith(('onedrive','dropbox','google drive','icloud drive')) for x in p.parts),
         '目标须为会话库和同步目录之外的新目录')
    c=os.environ.get('CODEX_HOME')
    if c:
        base=Path(c).expanduser().resolve()
        must(p!=base and base not in p.parents,'不能写入 Codex 用户目录')
    must(p.parent.is_dir() and not os.path.lexists(p),'目标必须不存在，父目录须已存在')
    room(p.parent)
    return p

@contextlib.contextmanager
def reader(p):
    p=safe(p)
    t=p.lstat()
    must(stat.S_ISREG(t.st_mode) and not restricted(t),'只接受普通本地文件')
    fd=os.open(p,os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb',buffering=1024*1024) as f:
        must(os.path.samestat(t,os.fstat(fd)),'打开时身份变动')
        yield f

def snapshot(f):
    size=os.fstat(f.fileno()).st_size
    end=size
    while end>0 and size-end<=LIMIT:
        start=max(0,end-65536)
        f.seek(start)
        buf=f.read(end-start)
        must(len(buf)==end-start,'读取期间源记录缩短')
        j=buf.rfind(b'\n')
        if j>=0:
            f.seek(0)
            return size,start+j+1
        end=start
    raise ValueError('缺少完整行或末行过大')

def magic(b):
    try:h=base64.b64decode(b[:24],validate=True)
    except (ValueError,TypeError):return
    if h.startswith(b'RIFF') and h[8:12]==b'WAVE':return 'audio/wav'
    if h.startswith(b'RIFF') and h[8:12]==b'WEBP':return 'image/webp'
    for sig,kind in [(b'\xff\xd8\xff','image/jpeg'),(b'\x89PNG\r\n\x1a\n','image/png'),(b'GIF87a','image/gif'),
                     (b'GIF89a','image/gif'),(b'fLaC','audio/flac'),(b'OggS','audio/ogg'),(b'ID3','audio/mpeg')]:
        if h.startswith(sig):return kind

def mask(data,stats):
    """Only literal media data URLs with a compatible decoded signature. Leave text around them intact."""
    if b'data:' not in data and not HEADER.search(data):return data
    spans=[];left=pos=0
    while True:
        h=HEADER.search(data,pos)
        if not h:break
        start=h.start()
        pos=h.end()
        a=h.end();kind=magic(data[a:a+24])
        if not kind or kind.split('/')[0]!=h[1].lower().decode().split('/')[0]:
            stats['unmatched_headers']+=1
            continue
        match=B64.match(data,a)
        if not match or match.end()-a<24:continue
        end=match.end()
        if end<len(data) and not data.startswith('…'.encode(),end) and data[end] not in b'"\\ \t\r\n,),]>\x27<;':
            stats['unmatched_headers']+=1
            continue
        spans.extend((data[left:start],marker(kind,end-start,stats)))
        left=pos=end
    if not spans:return data
    spans.append(data[left:])
    return b''.join(spans)

def marker(kind,n,s):
    s['items']+=1
    s['bytes']+=n
    s['count.'+kind]+=1
    s['bytes.'+kind]+=n
    return (PREFIX+kind+' '+str(n)+' B]').encode()

def unique(pairs):
    d=dict(pairs)
    must(len(d)==len(pairs),'存在重复 JSON 键，停止以免改变语义')
    return d

def parse(line):
    result=json.loads(line,object_pairs_hook=unique,parse_constant=lambda _:must(False,'非标准 JSON 数字'))
    must(isinstance(result,dict) and isinstance(result.get('payload'),dict) and isinstance(result.get('type'),str),
         '不是支持的 Codex JSONL 记录')
    return result

def replace_raw(text,stats):
    if len(text)<128 or not any(s in text for s in ('UklGR','iVBORw0K','/9j/','R0lGOD','ZkxhQ')):return text
    def sub(m):
        k=magic(m[0][:24])
        if k:
            stats['raw_media']+=1
            return marker(k,len(m[0]),stats)
        return m[0]
    return RAW.sub(sub,text.encode()).decode()

CLIPPED=re.compile(r'(\[Arilien media omitted ((?:audio|image)/[a-z0-9.+_-]+) [0-9]+ B\](?:…\d+ chars truncated…|\n\.\.\. command output truncated for persistence \.\.\.\n))([a-zA-Z0-9+/]{1024,}={0,2})(?=$|[\r\n"\\])')

def clipped(text,stats):
    if 'truncated' not in text or PREFIX not in text:return text
    def replace(m):
        stats['truncated_tails']+=1
        return m[1]+marker(m[2],len(m[3]),stats).decode('ascii')
    return CLIPPED.sub(replace,text)

def visit(obj,stats,context=''):
    if isinstance(obj,list):
        for i,x in enumerate(obj):obj[i]=visit(x,stats,context)
        return obj
    if not isinstance(obj,dict):
        if isinstance(obj,str) and context in ('aggregated_output','stdout','stderr','output','text','result'):
            return clipped(replace_raw(obj,stats),stats)
        return obj
    typ=obj.get('type')
    for k,v in obj.items():
        if k!='encrypted_content':obj[k]=visit(v,stats,k)
    if typ in ('input_audio','input_image'):
        url='image_url' if typ=='input_image' else 'audio_url'
        literal=obj.get(url)
        if isinstance(literal,str) and TAG.fullmatch(literal):
            # The original modality is invalid without its blob. Keep textual evidence in the same slot.
            extra={k:v for k,v in obj.items() if k not in ('type',url)}
            stats['text_slots']+=1
            return {'type':'input_text','text':literal+(' '+json.dumps(extra,ensure_ascii=False,separators=(',',':')) if extra else '')}
    return obj

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')+b'\n'

def transform(line,stats):
    # Projection is computed without deserializing the large URL fields.
    body=mask(line,stats)
    event=parse(body)
    orig=event['payload']
    k=event['type']
    if k=='response_item' and orig.get('type')=='message':
        role=orig.get('role')
        if role in ('assistant','user','developer'):stats['message.'+role]+=1
    if k=='compacted':stats['compactions']+=1
    if k=='turn_context':stats['turn_contexts']+=1
    if k=='event_msg' and orig.get('type')=='task_complete':stats['finished_turns']+=1
    if k=='session_meta':stats['headers']+=1
    stats['rows']+=1
    if stats['rows']==1:
        must(k=='session_meta' and isinstance(orig.get('id'),str) and orig['id'],'首行不是有效 Codex 会话元信息')
    data=encode(visit(event,stats))
    must(len(data)<=LIMIT,'精简后单行超限')
    return data,event

def snapshot_pass(src,end,*,output=None,compare=None,folder=None):
    src.seek(0)
    source_hash=hashlib.sha256()
    result_hash=hashlib.sha256()
    stats=Counter()
    pos=mark=0
    last=''
    while pos<end:
        line=src.readline(min(end-pos,LIMIT+1))
        must(len(line)<=LIMIT and line.endswith(b'\n'),'单条记录超过 128 MiB、被截断或结尾不完整')
        source_hash.update(line);pos+=len(line)
        result,item=transform(line,stats)
        del line
        if output is not None:
            mark+=len(result)
            if mark>=4*MIB:
                room(folder,8*MIB)
                mark=0
            output.write(result)
        if compare is not None:
            candidate=compare.readline(LIMIT+1)
            must(candidate==result,'逐行核对不一致，第 %d 行'%stats['rows'])
        result_hash.update(result)
        stats['jsonl_bytes']+=len(result)
        last=item.get('timestamp','')
        del item,result
    if compare is not None:must(not compare.read(1),'副本有额外数据')
    must(pos==end and os.fstat(src.fileno()).st_size>=end,'源文件缩短')
    return dict(prefix_bytes=end,source_sha256=source_hash.hexdigest(),jsonl_sha256=result_hash.hexdigest(),
                last_timestamp=last if isinstance(last,str) and len(last)<45 else '',counts=dict(stats))

def digest(file):
    h=hashlib.sha256()
    with reader(file) as f:
        for block in iter(lambda:f.read(MIB),b''):h.update(block)
    return h.hexdigest()

def verify_pair(source,folder,rec):
    source=safe(source)
    f=safe(folder/ARCHIVE)
    must(digest(f)==rec['gzip_sha256'],'压缩文件校验失败')
    with reader(source) as src,reader(f) as packed,gzip.GzipFile(fileobj=packed,mode='rb') as check:
        n=rec['proof']['prefix_bytes']
        must(0<n<=os.fstat(src.fileno()).st_size,'原记录长度不足')
        actual=snapshot_pass(src,n,compare=check)
        must(actual==rec['proof'],'原记录前缀、统计或精简内容发生变化')
        must(os.path.samestat(source.lstat(),os.fstat(src.fileno())),'读取期间源路径被替换')
        return os.fstat(src.fileno()).st_size-n

def load(folder):
    with reader(safe(folder)/MANIFEST) as f:
        b=f.read(MIB)
        must(len(b)<MIB,'回执过大')
    rec=json.loads(b)
    must(rec['format']==1 and rec.get('verified') is True,'需要完整的已验证回执')
    return rec

def export(source,out):
    source=safe(source)
    must(source.suffix.casefold()=='.jsonl','仅支持 Codex JSONL')
    out=destination(out)
    import installation
    with tempfile.TemporaryDirectory(prefix='.arilien-slim-',dir=out.parent) as tmp:
        folder=Path(tmp)/'verified'
        folder.mkdir(mode=0o700)
        archive=folder/ARCHIVE
        with reader(source) as f:
            initial=os.fstat(f.fileno())
            total,end=snapshot(f)
            started=datetime.datetime.now(datetime.timezone.utc).isoformat()
            with archive.open('xb') as dest:
                with gzip.GzipFile(filename='',mode='wb',fileobj=dest,compresslevel=2,mtime=0) as gz:
                    proof=snapshot_pass(f,end,output=gz,folder=folder)
                dest.flush();os.fsync(dest.fileno())
            must(os.path.samestat(source.lstat(),initial),'原记录被替换')
        rec=dict(format=1,started=started,source_bytes_at_start=total,ignored_incomplete_bytes=total-end,
                 proof=proof,gzip_bytes=archive.stat().st_size,gzip_sha256=digest(archive),verified=False)
        print('独立副本已写入，正在重读源快照并逐行比对。',flush=True)
        rec['after_cutoff_bytes']=verify_pair(source,folder,rec)
        must(os.path.samestat(source.lstat(),initial),'校验期间源路径被替换')
        rec['verified']=True
        with (folder/MANIFEST).open('xb') as handle:
            handle.write(encode(rec));handle.flush();os.fsync(handle.fileno())
        destination(out)
        installation.rename(folder,out)
        return rec

def inspect(folder):
    rec=load(folder)
    f=safe(folder/ARCHIVE)
    must(digest(f)==rec['gzip_sha256'],'压缩文件校验失败')
    h=hashlib.sha256()
    n=b=0
    with reader(f) as src,gzip.GzipFile(fileobj=src) as data:
        while True:
            line=data.readline(LIMIT+1)
            if not line:break
            must(len(line)<=LIMIT and line.endswith(b'\n'),'精简记录格式错误')
            n+=1;b+=len(line)
            must(b<=rec['proof']['counts']['jsonl_bytes'],'超出记录长度')
            parse(line)
            h.update(line)
    must(h.hexdigest()==rec['proof']['jsonl_sha256'] and n==rec['proof']['counts']['rows'] and
         b==rec['proof']['counts']['jsonl_bytes'],'记录校验失败')
    return rec

def unpack(folder,out,checkpoint=False):
    """Full extraction or a distinct reading view from the last model compaction, never into live state."""
    out=destination(out)
    rec=inspect(folder)
    path=folder/ARCHIVE
    start=0
    # The last replacement_history is self-contained at the protocol level only.
    if checkpoint:
        with reader(path) as src,gzip.GzipFile(fileobj=src) as data:
            for i,b in enumerate(data):
                v=parse(b)
                h=v['payload'].get('replacement_history')
                if v['type']=='compacted' and isinstance(h,list) and h:start=i
    need=rec['proof']['counts']['jsonl_bytes']
    if not start:room(out.parent,need+MIB)
    import installation
    with tempfile.TemporaryDirectory(prefix='.arilien-view-',dir=out.parent) as tmp:
        stage=Path(tmp)/'view'
        stage.mkdir(mode=0o700)
        target=stage/('checkpoint.jsonl' if checkpoint else 'conversation.jsonl')
        n=mark=0
        h=hashlib.sha256()
        with reader(path) as src,gzip.GzipFile(fileobj=src) as data,target.open('xb') as dest:
            for i,b in enumerate(data):
                h.update(b)
                if i!=0 and i<start:continue
                if mark<=0 or mark<len(b):
                    room(stage,max(8*MIB,len(b)))
                    mark=max(8*MIB,len(b))
                dest.write(b)
                n+=1;mark-=len(b)
            dest.flush();os.fsync(dest.fileno())
        must(h.hexdigest()==rec['proof']['jsonl_sha256'],'解压期间副本发生变化')
        result=dict(checkpoint=checkpoint,retained_start_line=start+1,rows=n,
                    sha256=digest(target),bytes=target.stat().st_size)
        (stage/'index.json').write_bytes(encode(result))
        destination(out)
        installation.rename(stage,out)
        return result

def main():
    os.umask(0o077)
    import argparse
    p=argparse.ArgumentParser(description='AI 会话瘦身 · 只生成独立副本，原记录和索引不变。')
    subs=p.add_subparsers(dest='action',required=True)
    for name,fields in [('export','source out'),('verify','source folder'),('inspect','folder'),
                        ('extract','folder out'),('checkpoint','folder out')]:
        q=subs.add_parser(name)
        for field in fields.split():q.add_argument(field,type=Path)
    subs.add_parser('ask')
    a=p.parse_args()
    if a.action=='ask':
        source=Path(input('原记录 JSONL 绝对路径 > ').strip().strip('"'))
        out=Path(input('新建副本目录绝对路径 > ').strip().strip('"'))
        r=export(source,out)
    elif a.action=='export':r=export(a.source,a.out)
    elif a.action=='verify':
        r=load(a.folder);r['after_cutoff_bytes']=verify_pair(a.source,a.folder,r)
    elif a.action=='inspect':r=inspect(a.folder)
    else:r=unpack(a.folder,a.out,a.action=='checkpoint')
    print(json.dumps(r,ensure_ascii=True,indent=2))
    print('原记录未改动。未释放任何空间。压缩存档不能直接作为在线会话。')

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,EOFError,RecursionError,KeyboardInterrupt) as e:
        print('已停止，未替换原记录。',type(e).__name__,str(e)[:180],file=sys.stderr)
        sys.exit(1)
