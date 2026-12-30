"""Local per-project turn ledger. No file contents, prompt, command or literal path in state."""
import hashlib, json, os, re, stat, time
from pathlib import Path
from contextlib import contextmanager
import integration as ui

ROLES={'cache':'构建缓存','download':'下载缓存','preview':'效果检查或预览','render':'渲染中间件',
       'report':'分析报告','script':'脚本或源码','deliverable':'交付物','asset':'工程资产',
       'working':'工作中间件','unknown':'用途待确认','dependency':'工具依赖'}
STAGES={'working':'制作中','delivered':'已交付','archived':'已归档','closed':'已结项'}
MAX=12000
LIMIT=4*1024*1024
HIDDEN={'.git','.hg','.svn','.codex','.agents','.ssh','.aws','.trash','.trashes',
        'credentials','keychains','cookies','sessions','archived_sessions','secrets',
        'system volume information','$recycle.bin','cloudstorage','mobile documents'}
def key(s):
    return hashlib.sha256(os.fsencode(os.path.normcase(s))).hexdigest()[:32]

def stamp(t):
    return key(repr((t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns,t.st_nlink,t.st_mode)))

def unsafe(t):
    return (stat.S_ISLNK(t.st_mode) or getattr(t,'st_file_attributes',0)&0x441400 or
            getattr(t,'st_flags',0)&0x40000000)

def excluded(name):
    s=name.casefold()
    return (s in HIDDEN or s.startswith(('.env','arilien-recovery-','onedrive','dropbox','icloud drive','google drive'))
            or s.endswith(('.pem','.key','.p12','.jsonl','.db','.sqlite','.sqlite3'))
            or s in ('auth.json','login data','local state','.ds_store','.netrc','.npmrc'))

def role(n):
    s=n.casefold()
    p=s.split('/')
    if p[0]=='outputs':return 'deliverable'
    if '/node_modules/.cache/webpack/' in '/'+s or '__pycache__' in p or s.startswith('.openfilm/cache/'):
        return 'cache'
    if '_cacache' in p or '_prebuilds' in p:return 'download'
    if 'node_modules' in p or '.venv' in p:return 'dependency'
    if s.endswith(('.py','.sh','.js','.mjs','.cjs','.swift','.cpp','.ps1','.ts','.tsx','.mm')):return 'script'
    if s.endswith(('.blend','.prproj','.aep','.psd','.glb','.fbx')):return 'asset'
    if any(re.search(r'(^|[-_])(review|qa|preview|proof|checks?)($|[-_])|预览|验片',a) for a in p):return 'preview'
    if s.endswith(('.md','.csv','.pdf')):return 'report'
    if s.startswith('work/') and (s.endswith(('.rgb','.h264','.yuv','.f32')) or
            re.search(r'/\d{3,}\.(png|exr)$',s)):return 'render'
    return 'working' if p[0]=='work' else 'unknown'

def capture(snapshot,name,t):
    if snapshot is None or snapshot.get('overflow') or unsafe(t) or t.st_nlink!=1:return
    # Skip dependency trees except their generated build caches.
    if ('node_modules/' in name.casefold() and 'node_modules/.cache/' not in name.casefold()) or any(excluded(s) for s in name.split('/')):return
    k=key(name)
    if len(snapshot['files'])>=MAX or k in snapshot['files']:
        snapshot['overflow']=True
        return
    snapshot['files'][k]=(stamp(t),name)

def location(root,state):
    return Path(state)/('files-'+key(str(root))+'.json')

def read(root,state):
    f=ui.guard(location(root,state))
    try:t=f.lstat()
    except FileNotFoundError:return dict(version=1,stage='working',items={})
    if unsafe(t) or not stat.S_ISREG(t.st_mode) or t.st_nlink!=1 or t.st_size>LIMIT or (
            not ui.WIN and (t.st_uid!=os.getuid() or t.st_mode&0o077)):raise ValueError('台账权限异常')
    d=json.loads(f.read_text(encoding='utf-8'))
    if d['version']!=1 or d['stage'] not in STAGES or not isinstance(d['items'],dict):raise ValueError('台账格式异常')
    return d

@contextmanager
def edit(root,state):
    ui.guard(state).mkdir(mode=0o700,parents=True,exist_ok=True)
    t=state.lstat()
    if unsafe(t) or not stat.S_ISDIR(t.st_mode) or (not ui.WIN and (t.st_uid!=os.getuid() or t.st_mode&0o077)):
        raise ValueError('台账目录异常')
    lock=ui.guard(state/'files.lock')
    fd=os.open(lock,os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'r+b') as f:
        t=os.fstat(fd)
        if not stat.S_ISREG(t.st_mode) or t.st_nlink!=1:raise ValueError('文件记录锁异常')
        if ui.WIN:ui.winio.lock(f)
        else:
            import fcntl
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        d=read(root,state)
        yield d
        if len(json.dumps(d,ensure_ascii=True))>LIMIT:raise ValueError('文件记录超限')
        ui.store(state,location(root,state).name,d)

def tag(sid):
    if isinstance(sid,str) and re.fullmatch(r'[\w.-]{1,160}',sid):return key(sid)

def advance(root,state,info,now,snapshot,cfg):
    """Pair complete snapshots only. Turn correlation alone is never a producer claim."""
    session=tag(info.get('session_id'))
    if not session:return 'no_session'
    start=info['hook_event_name']=='UserPromptSubmit'
    reason=snapshot.get('reason','skipped')
    with edit(root,state) as d:
        # Invalid or missing baselines never become empty project baselines.
        pending=d.pop('pending',{})
        d['time']=now
        keep=now-cfg['history_days']*86400
        d['items']={k:r for k,r in d['items'].items() if r['time']>=keep}
        def status(msg):
            d['status']=msg
            return msg
        if reason!='complete' or snapshot.get('overflow'):
            return status('file_limit' if snapshot.get('overflow') else reason)
        current=snapshot['files']
        fresh=0<=now-pending.get('time',0)<=6*3600
        if start:
            if pending and fresh and pending['session']!=session:
                return status('overlap')
            for k,r in list(d['items'].items()):
                if k not in current:
                    del d['items'][k]
                elif current[k][0]!=r['stamp']:
                    d['items'][k]=dict(stamp=current[k][0],time=now,event='external',role=role(current[k][1]))
                    d['stage']='working'
            d['pending']=dict(time=now,session=session,before={k:v[0] for k,v in current.items()},claims={})
            return status('baseline')
        if not pending or not fresh or pending.get('session')!=session:
            return status('unpaired')
        before=pending['before']
        counts={'new':0,'edited':0,'declared':0,'gone':len(before.keys()-current.keys())}
        for k in list(d['items']):
            if k not in current:del d['items'][k]
        for k,(sig,name) in current.items():
            if before.get(k)==sig:continue
            event='edited' if k in before else 'new'
            claim=pending['claims'].get(k)
            row=dict(stamp=sig,time=now,event=event,role=role(name))
            if claim and claim['stamp']==sig and event=='new':
                row.update(claim)
                counts['declared']+=1
            d['items'][k]=row
            counts[event]+=1
        if any(counts.values()):d['stage']='working'
        d['last_turn']=dict(time=now,**counts)
        return status('complete')

def target(root,item):
    p=Path(item)
    if p.anchor or '..' in p.parts or not p.parts or any(excluded(v) for v in p.parts):
        raise ValueError('仅接受项目内的普通文件相对路径')
    if any(q.casefold()=='node_modules' and '.cache' not in p.parts for q in p.parts):raise ValueError('依赖目录不登记')
    f=ui.guard(root/p)
    t=f.lstat()
    if not stat.S_ISREG(t.st_mode) or unsafe(t) or t.st_nlink!=1 or t.st_dev!=root.stat().st_dev:
        raise ValueError('跳过链接、占位、挂载或多链接文件')
    return key(p.as_posix()),stamp(t)

def declare(root,state,files,purpose,recipe,inputs,sid=None):
    if not 1<=len(files)<=256 or len(inputs)>12 or purpose not in ROLES or (inputs and not recipe):
        raise ValueError('一批 1–256 个生成物，最多 12 个输入，列输入时要给出脚本')
    deps=dict(target(root,s) for s in ([recipe]+inputs if recipe else []))
    if recipe and len(deps)!=1+len(inputs):raise ValueError('重建依据重复')
    pairs=dict(target(root,s) for s in files)
    if len(pairs)!=len(files) or pairs.keys()&deps.keys():raise ValueError('输入与产物不得重复')
    with edit(root,state) as d:
        p=d.get('pending')
        if not p or not 0<=time.time()-p['time']<=21600 or (sid and p['session']!=tag(sid)):
            raise ValueError('缺少同一任务的完整起点，保留为未知来源')
        if pairs.keys()&p['before'].keys():raise ValueError('既有文件不能补报为本轮新生成')
        if len(set(pairs)|set(p['claims']))>512:raise ValueError('本轮生成声明超限')
        for k,sig in pairs.items():
            p['claims'][k]=dict(stamp=sig,role=purpose,declared=True,deps=deps,
                                recipe=next(iter(deps),None))
