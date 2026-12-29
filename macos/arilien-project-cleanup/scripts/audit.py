"""Read-only inventory, dependency closure and a conservative review table."""
import media_guard as mg
import capacity, notices, html_media
import csv, ctypes, hashlib, json, os, re, stat, struct, sys
from pathlib import Path
from collections import defaultdict, deque, Counter
from urllib.parse import unquote

def require(value, why):
    if not value:
        raise ValueError(str(why))

def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as src:
        for b in iter(lambda: src.read(2**20), b''):
            h.update(b)
    return h.hexdigest()

def load(p):
    return json.loads(p.read_text(encoding='utf-8'))

def write(p, obj):
    with p.open('x', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())

def table(p, titles, rows):
    def safe(x):
        return "'"+x if isinstance(x,str) and x.lstrip().startswith(('=', '+', '-', '@')) else x
    with p.open('x', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(titles.split('|'))
        w.writerows([safe(x) for x in r] for r in rows)

def relative(s):
    require(isinstance(s,str) and s and s!='.' and not Path(s).is_absolute() and
            '..' not in Path(s).parts and str(Path(s))==s and not any(ord(c)<32 for c in s),
            '无效相对路径 '+repr(s))
    return s

def rootdir(p):
    p = Path(p).expanduser().resolve(strict=True)
    require(p.is_dir() and p != Path.home().resolve() and len(p.parts)>=3 and
            not p.is_relative_to((Path.home()/'.Trash').resolve()), '只选一个项目目录')
    return p

def separate(p,q):
    """Compare the filesystem identity of each existing ancestor before writing.
    In particular a nonexistent output can have a parent that aliases the source.
    """
    message='源、输出与报告必须彼此独立'
    p,q=Path(p).absolute(),Path(q).absolute()
    require(not p.is_relative_to(q) and not q.is_relative_to(p),message)
    p,q=p.resolve(),q.resolve()
    require(not p.is_relative_to(q) and not q.is_relative_to(p),message)
    for origin,candidate in ((p,q),(q,p)):
        try:identity=origin.stat()
        except FileNotFoundError:continue
        for ancestor in (candidate,*candidate.parents):
            try:other=ancestor.stat()
            except FileNotFoundError:continue
            require(not os.path.samestat(identity,other),message)

def stamp(p):
    t = p.lstat()
    return [t.st_dev, t.st_ino, t.st_size, t.st_mtime_ns, t.st_nlink, t.st_mode, t.st_ctime_ns]

def private(p):
    if sys.platform!='darwin': return None
    buf = ctypes.create_string_buffer(64)
    attrs = struct.pack('=HHIIIII',5,0,0x80000000,0,0,0,8)
    if ctypes.CDLL(None).getattrlist(os.fsencode(p),attrs,buf,64,33)==0:
        v=struct.unpack_from('=IIIIIIQ',buf)
        if v[0]>=32 and v[5]&8:return v[6]
    return None

def walk(root):
    def fail(e):raise e
    for dr,ds,fs in os.walk(root,onerror=fail):
        for name in sorted(ds+fs):
            p=Path(dr)/name
            t=p.lstat()
            require(t.st_dev==root.stat().st_dev,'跨卷目录 '+str(p))
            if stat.S_ISDIR(t.st_mode):continue
            yield relative(str(p.relative_to(root))),p,t

def discover(root, policy, hashes=False, previous=None, extra=None):
    prior={}
    if previous is not None:
        earlier=load(Path(previous)/'audit.json')
        require(earlier['root']==str(root),'旧报告属于其他项目')
        prior=earlier['files']
    if extra is None:extra={}
    reuse=0
    empty=[]
    cfg=load(policy)
    keys={'level','entries','protect','retired','rebuildable','edges','unknown','web_root','cache_only'}
    require(isinstance(cfg,dict) and set(cfg)<=keys and cfg.get('level') in ['L1','L2','L3','L4'],'检查 policy 字段与等级')
    require(type(cfg.get('cache_only', False)) is bool,'缓存模式无效')
    web=cfg.get('web_root','.')
    webdir=root if web=='.' else root/relative(web)
    require(webdir.is_dir() and webdir.resolve()==webdir,'网站根目录越界或不存在')
    records={}; graph=defaultdict(set); back=defaultdict(set); notes=[]; bysize=defaultdict(list)
    for name,p,t in walk(root):
        kind='link' if stat.S_ISLNK(t.st_mode) else 'file' if stat.S_ISREG(t.st_mode) else 'special'
        records[name]=dict(kind=kind,stamp=stamp(p),allocated=t.st_blocks*512,private=private(p) if kind=='file' and t.st_nlink==1 else None)
        if kind=='file':bysize[t.st_size].append(name)
    def expand(key, skip_empty=False):
        relative(key)
        if key in records:return [key]
        matches=[n for n in records if n.startswith(key+'/')]
        if (not matches and skip_empty and previous is not None and
                (root/key).is_dir() and (root/key).resolve()==root/key and
                any(v.startswith(key+'/') for v in prior)):
            empty.append(key)
            return []
        require(matches,'未找到路径 '+key)
        return matches
    labels=defaultdict(dict)
    for group in ('entries','protect','retired','rebuildable','unknown'):
        rules=cfg.get(group,{})
        require(isinstance(rules,dict),group)
        for pat,why in rules.items():
            require(isinstance(why,str) and why.strip(),pat+' 缺说明')
            for n in expand(pat,group in ('retired','rebuildable')):labels[n][group]=why
    blocks,related=mg.inspect(root,records,labels)
    for src,targets in cfg.get('edges',{}).items():
        require(src in records and isinstance(targets,list),'检查依赖源 '+src)
        for dst in targets: graph[src].update(expand(dst))
    types={'.xml','.fcpxml','.ffconcat','.edl','.otio','.m3u8','.txt','.yaml', '','.js','.ts','.jsx','.tsx','.mjs','.cjs','.json','.gltf','.py','.html','.htm','.css','.xml','.svg','.vue','.sh','.toml','.yml','.yaml'}
    for n,r in records.items():
        p=root/n
        if r['kind']=='link':
            raw=os.readlink(p);r['target']=raw;q=None
            try:
                q=p.resolve(strict=True)
                direct=Path(os.path.normpath(p.parent/raw))
                require(not Path(raw).is_absolute() and direct==q and q.is_relative_to(root) and q!=root,'外链或多级链接')
                graph[n].update(expand(str(q.relative_to(root))))
                for t in graph[n]:labels[t].setdefault('link','符号链接 '+n)
            except (OSError,RuntimeError,ValueError) as e:
                labels[n]['unknown']='链接待核 '+str(e);notes.append(n+' '+str(e))
                try:
                    if q is not None and q.is_relative_to(root) and q!=root:
                        for x in expand(str(q.relative_to(root))):labels[x]['unknown']='链接引用 '+n
                except ValueError:pass
            continue
        if r['kind']!='file' or p.suffix.lower() not in types: continue
        timeline=mg.timeline(n)
        ordinary=p.suffix.lower()=='.txt' and not timeline
        if r['stamp'][2]>(16 if ordinary else 4)*1024**2:
            issue=n+' 过大，请拆分副本核对引用或导出依赖清单后复查'
            blocks.add(issue);notes.append(issue);continue
        try:
            rawtext=p.read_bytes()
            try:
                text=rawtext.decode('utf-8-sig')
            except UnicodeError:
                if not ordinary:raise
                if rawtext.startswith((b'\\xff\\xfe',b'\\xfe\\xff')):
                    text=rawtext.decode('utf-16')
                else:
                    text=rawtext.decode('gb18030')
                    if text.encode('gb18030')!=rawtext:raise UnicodeError()
            if '\\0' in text:raise UnicodeError()
        except UnicodeError:
            issue=n+' 编码或二进制待核，请用原软件导出 UTF-8 引用清单，保留源文件'
            blocks.add(issue);notes.append(issue);continue
        if timeline:
            try:
                if p.suffix.lower() in ('.json','.otio'):
                    parsed=json.loads(text)
                    require(isinstance(parsed,(list,dict)), '非结构化时间线')
                    # Decode escaped JSON paths before analysing references.
                    text=json.dumps(parsed, ensure_ascii=False)
                if p.suffix.lower() in ('.xml','.fcpxml'):
                    import xml.etree.ElementTree as ET
                    if '<!ENTITY' in text:raise ValueError('需要原软件核查')
                    doc=ET.fromstring(text)
                    for node in doc.iter():
                        for raw in list(node.attrib.values())+[node.text or '']:
                            if len(raw)<4096:
                                v=unquote(raw.strip().removeprefix('file://localhost').removeprefix('file://'))
                                mg.collect(root,n,v,records,graph,blocks,related)
            except Exception:
                blocks.add(n+' 时间线结构无法验证，请用原软件核对媒体')
        handled=html_media.inspect(root,webdir,n,text,records,graph,blocks,related)
        for raw in re.findall(r"""["'`(]([^"'\n\r`()]{1,512})["'`)]""",text):
            if html_media.handled(raw,handled):continue
            v=unquote(raw.split('#')[0].split('?')[0].strip().removeprefix('file://'))
            if raw.startswith('file://localhost/'):v=unquote(raw[len('file://localhost'):])
            if len(v)>4096 or v.startswith(('data:', 'blob:')):continue
            mg.collect(root,n,v,records,graph,blocks,related)
            if not v or '\0' in v or '://' in v or v.startswith('data:'):continue
            is_web=p.suffix.lower() in ('.js','.jsx','.mjs','.ts','.tsx','.html','.htm','.css','.vue','.svg','.json')
            if is_web and v.startswith('/') and not v.startswith('//'):
                q=Path(os.path.normpath(webdir/v.lstrip('/')))
                if q.is_relative_to(webdir) and str(q.relative_to(root)) in records:
                    graph[n].add(str(q.relative_to(root)))
                    continue
            for parent in (p.parent,root):
                q=Path(os.path.normpath(parent/v))
                if q.is_relative_to(root):
                    dest=str(q.relative_to(root))
                    if dest in records and dest!=n:graph[n].add(dest)
            if (v.startswith(('../','./','/')) or is_web and '/' in v) and Path(v).suffix and (not Path(os.path.normpath(p.parent/v)).is_relative_to(root) or not (p.parent/v).is_file()):
                notes.append(n+' 请查 '+v[:160])
            if v.startswith('/') and (str(root) in v or v.startswith(('/Users/','/Volumes/'))):
                notes.append(n+' 绝对路径 '+v[:160])
    for n,targets in graph.items():
        for t in targets:back[t].add(n)
    def reach(seed):
        via={n:None for n in seed};todo=deque(via)
        while todo:
            n=todo.popleft()
            for t in sorted(graph[n]):
                if t not in via:via[t]=n;todo.append(t)
        return via
    current=reach(n for n in records if 'entries' in labels[n])
    protected=reach(n for n,r in records.items() if set(labels[n])&{'protect','unknown','link','protected_asset'} or
                    r['kind']!='file' or r['stamp'][4]!=1 or not set(labels[n])&{'retired','rebuildable'} or
                    '.git' in Path(n).parts or '.Trash' in Path(n).parts)
    groups=defaultdict(list)
    for n,r in records.items():
        lab=labels[n]
        if n in current:state='实需'
        elif 'unknown' in lab:state='待核'
        elif n in protected:state='保护' if (lab or protected[n] or r['stamp'][4]!=1 or r['kind']!='file') else '待核'
        elif 'rebuildable' in lab:state='可再生候选'
        else:state='旧版候选'
        via=current if n in current else protected
        r.update(state=state,via=via.get(n),reasons=lab,refs=sorted(back[n]),deps=sorted(graph[n]))
        if r['kind']=='file' and ((n in current and (not cfg.get('cache_only') or n in cfg['entries'])) or hashes and len(bysize[r['stamp'][2]])>1):
            old=prior.get(n,{})
            if old.get('stamp')==r['stamp'] and re.fullmatch('[0-9a-f]{64}',old.get('sha','')):
                r['sha']=old['sha'];reuse+=1
            else:r['sha']=digest(root/n)
            if hashes:groups[r['sha']].append(n)
        require(stamp(root/n)==r['stamp'],'扫描时发生变化 '+n)
    same=sum(prior.get(n,{}).get('stamp')==r['stamp'] for n,r in records.items())
    extra.update(schema=mg.VERSION,blocked=sorted(blocks),related=sorted(related),empty_rules=empty,
        delta={'same':same,'added':len(records.keys()-prior.keys()),'removed':len(prior.keys()-records.keys()),
        'modified':len(prior.keys()&records.keys())-same,'reused_sha':reuse} if previous is not None else None)
    return records,notes,groups,cfg['level']

def scan(root,report,policy,hashes,previous=None):
    root=rootdir(root);report=report.resolve();separate(root,report)
    require(not report.exists(),'报告目录已存在')
    safety={}
    files,notes,groups,level=discover(root,policy,hashes,previous,safety)
    policy_used=load(policy)
    cost=capacity.estimate(files,policy_used)
    cost['report_disk']=capacity.volume(report)
    capacity.ensure(cost['report_disk'],cost['report_estimate'])
    report.mkdir(parents=True)
    rows=[];count=Counter();logical=Counter();seen=set();total=0;estimate=0;missing=0
    for i,(n,r) in enumerate(sorted(files.items()),1):
        r['id']=i;st=r['stamp'];k=r['state'];count[k]+=1;logical[k]+=st[2]
        key=tuple(st[:2])
        if key not in seen:seen.add(key);total+=r['allocated']
        if k.endswith('候选'):
            if r['private'] is None:missing+=1
            else:estimate+=r['private']
        rows.append([i,n,k,st[2],r['private'],r['via'],' | '.join(r['reasons'].values()),' | '.join(r['refs']),r['kind'],st[4],r.get('sha','')])
    table(report/'inventory.csv','编号|相对路径|状态|逻辑字节|独占字节|上游入口或引用者|依据|全部直接引用线索|类型|链接数|SHA256',rows)
    if hashes:table(report/'duplicates.csv','哈希|路径|状态|字节',[(h,n,files[n]['state'],files[n]['stamp'][2]) for h,g in groups.items() if len(g)>1 for n in g])
    summary=dict(level=level,count=count,logical_bytes=logical,allocated_dedup_inode=total,candidate_known_private=estimate,candidate_unknown_private=missing,warnings=len(notes))
    summary.update(space=cost,rules=capacity.rules(dict(level=level,policy=policy_used)))
    summary.update(blocked=safety['blocked'],delta=safety['delta'],external_count=len(safety['related']))
    table(report/'related.csv','引用入口|发现的关联路径|状态',safety['related'])
    summary['notice_index']=notices.index(dict(root=str(root),files=files,safety=safety,notes=notes),report,table)
    write(report/'summary.json',summary);write(report/'warnings.json',notes)
    write(report/'audit.json',dict(root=str(root),level=level,policy=policy_used,files=files,notes=notes,safety=safety))
    print(json.dumps(summary,ensure_ascii=False))
