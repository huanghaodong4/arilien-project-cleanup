"""Local, non-blocking space telemetry. Only writes its own private ledger."""
import argparse, ctypes, datetime, fcntl, hashlib, json, math, os, re, stat, sys, tempfile, time
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import integration as ui
import journal

SKILL = Path(__file__).resolve().parent.parent
SETTINGS = SKILL / 'settings.json'
HOME = Path.home()
CODEX = Path(os.environ.get('CODEX_HOME') or HOME/'.codex').expanduser()
STATE = CODEX / 'arilien-space'
EVENTS = ('UserPromptSubmit', 'Stop')
GB = 10**9
MAX_ROWS = 1500

def config():
    p = json.loads(SETTINGS.read_text(encoding='utf-8'))
    def number(v):
        return type(v) in (int, float) and math.isfinite(v) and v > 0
    p.setdefault('track_outputs',True)
    p.setdefault('suggest_receipt',True)
    for key in ('enabled', 'notify','track_outputs','suggest_receipt'):
        if type(p[key]) is not bool:
            raise ValueError(key)
    for key, n, desc in [('free_gb', 3, True), ('session_gb', 2, False)]:
        a = p[key]
        if not isinstance(a, list) or len(a) != n or not all(map(number, a)) or a != sorted(set(a), reverse=desc):
            raise ValueError(key)
    for key in ('cooldown_hours', 'project_daily_growth_gb', 'memory_pressure_minutes'):
        if not number(p[key]):
            raise ValueError(key)
    for key, lo, hi in [('scan_budget_ms', 10, 1200), ('rescan_seconds', 1, 86400),
                        ('max_entries', 1, 500000), ('history_days', 1, 365)]:
        if type(p[key]) is not int or not lo <= p[key] <= hi:
            raise ValueError(key)
    return p

def gb(n):
    return round(n/GB, 3) if n is not None else None

def disk(root):
    s = os.statvfs(root)
    return s.f_bavail * s.f_frsize

def pressure():
    if sys.platform != 'darwin':
        return None
    level = ctypes.c_int()
    size = ctypes.c_size_t(ctypes.sizeof(level))
    ret = ctypes.CDLL(None).sysctlbyname(b'kern.memorystatus_vm_pressure_level',
                                        ctypes.byref(level), ctypes.byref(size), None, 0)
    return level.value if ret == 0 else None

def within(p, root):
    return p == root or root in p.parents

def project_path(raw):
    if not isinstance(raw, str) or not raw.startswith('/') or any(ord(ch)<32 for ch in raw):
        return None
    path = Path(raw)
    broad = {HOME, HOME/'Documents', HOME/'Documents/Codex', HOME/'Desktop',
             HOME/'Downloads', HOME/'Movies', HOME/'Pictures', HOME/'Projects'}
    if '..' in path.parts or not within(path, HOME) or path in broad:
        return None
    rel = path.relative_to(HOME).parts
    if rel[0].startswith('.') or rel[0] in ('Library', 'Applications', 'Public', 'Music',
        'Downloads', 'Pictures') or re.match(r'(Dropbox|Google Drive|OneDrive|iCloud)',rel[0]):
        return None
    if len(rel)>=3 and rel[:2]==('Documents','Codex') and re.fullmatch(r'\d{4}-\d\d-\d\d', rel[2]):
        if len(rel)<4:
            return None
        path = HOME.joinpath(*rel[:4])
    if path.resolve()!=path or not path.is_dir() or path.stat().st_dev!=HOME.stat().st_dev:
        return None
    return path

def session_size(info):
    raw = info.get('transcript_path')
    sid = info.get('session_id')
    if not isinstance(raw, str) or not isinstance(sid, str) or not re.fullmatch(r'[0-9a-fA-F-]{32,36}', sid):
        return None
    p = Path(raw)
    if not within(p,CODEX/'sessions') or '..' in p.parts or not p.name.endswith(sid+'.jsonl'):
        return None
    try:
        if p.resolve()!=p:
            return None
        s = p.lstat()
        return s.st_size if stat.S_ISREG(s.st_mode) else None
    except OSError:
        return None

def category(folder, name, isdir):
    if isdir and name in {'node_modules','.venv','venv','.pnpm-store','Pods'}:
        return 'dependencies'
    if isdir and name in {'.cache','__pycache__','.next','DerivedData','.build','target','.turbo'}:
        return 'build_cache'
    if folder:
        return folder
    if isdir and name in ('work','outputs'):
        return name
    return 'other'

def measure(path, cfg, full=False, snapshot=None):
    # No data reads, file content matching, links to external trees or subprocesses.
    limit = time.monotonic()+cfg['scan_budget_ms']/1000
    device = path.stat().st_dev
    bins = dict(work=0, outputs=0, dependencies=0, build_cache=0, other=0)
    seen, todo, count = set(),[(path, None)],0
    while todo:
        here, kind = todo.pop()
        try:
            if not full and time.monotonic()>limit:
                return None,'time_limit'
            hs = here.lstat()
            if hs.st_dev!=device or not stat.S_ISDIR(hs.st_mode):
                return None,'mount_or_changed'
            with os.scandir(here) as files:
                for e in files:
                    count+=1
                    if not full and count>cfg['max_entries']:
                        return None,'entry_limit'
                    if not full and time.monotonic()>limit:
                        return None,'time_limit'
                    s = e.stat(follow_symlinks=False)
                    if stat.S_ISLNK(s.st_mode):
                        continue
                    if journal.unsafe(s):continue
                    if s.st_dev!=device:
                        return None,'mount'
                    if stat.S_ISDIR(s.st_mode):
                        if e.name in {'.Trash','.Trashes','CloudStorage','Mobile Documents'}:
                            return None,'excluded_tree'
                        todo.append((Path(e.path),category(kind,e.name,True)))
                    elif stat.S_ISREG(s.st_mode):
                        if snapshot is not None:
                            journal.capture(snapshot,e.path[len(str(path))+1:].replace(os.sep,'/'),s)
                        if s.st_nlink>1:
                            if s.st_ino in seen:
                                continue
                            seen.add(s.st_ino)
                        bins[kind or 'other']+=s.st_blocks*512
        except OSError:
            return None,'changed_or_inaccessible'
    return bins,'complete'

def load_state(path):
    if not path.exists():
        return dict(version=1, projects={}, sessions={}, alerts={})
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid() or st.st_size>8*1024*1024:
        raise ValueError('ledger')
    d=json.loads(path.read_text(encoding='utf-8'))
    if d.get('version')!=1:
        raise ValueError('version')
    return d

def prune(d, p, now):
    cutoff=now-p['history_days']*86400
    for group in ('projects','sessions','alerts'):
        rows=d[group]
        if len(rows)>MAX_ROWS or d.get('pruned',0)<now-3600:
            keys=sorted((k for k in rows if rows[k]['t']>=cutoff),key=lambda k:rows[k]['t'])
            d[group]={k:rows[k] for k in keys[-MAX_ROWS:]}
    if d.get('pruned',0)<now-3600:
        d['pruned']=now

def shortkey(v):
    return hashlib.sha256(v.encode()).hexdigest()[:20]

def observe(d,c,info,now,project,free,ms,session,snapshot=None):
    # Thresholds for disk and memory are shared across projects; no repeated nudges per chat.
    notes=[]
    day=datetime.datetime.fromtimestamp(now).date().isoformat()
    def alert(key,level,msg):
        prev=d['alerts'].get(key,{'level':0,'t':0})
        if level and c['notify'] and (not prev['t'] or now-prev['t']>=3600*c['cooldown_hours']
                                     or level>prev['level']):
            d['alerts'][key]={'level':level,'t':now}
            notes.append(msg)
    d['system']={'t':now,'free':free,'pressure':ms}
    level=sum(free<n*GB for n in c['free_gb'])
    alert('disk',level,('磁盘可用 %.1f GB，'% (free/GB))+['','留意后续增长','建议查看近期增量','大任务前先核对临时空间'][level])
    if ms in (2,4):
        if now-d.get('pressure_last',0)>600 or 'pressure_start' not in d:
            d['pressure_start']=now
        d['pressure_last']=now
        if now-d['pressure_start']>=60*c['memory_pressure_minutes']:
            alert('pressure',ms,'多次检测到内存压力，建议核对并发预览和渲染任务')
    else:
        d.pop('pressure_start',None)
    rawid=info.get('session_id')
    tag=shortkey(rawid) if isinstance(rawid,str) and rawid else None
    proj=str(project) if project else None
    if session is not None and tag:
        row=d['sessions'].setdefault(day+'|'+tag,{'start':session})
        row.update(t=now,day=day,project=proj,size=session,tag=tag)
        lvl=sum(session>=n*GB for n in c['session_gb'])
        alert('session-'+tag,lvl,'当前会话 %.2f GB，较今日首次记录变化 %+.2f GB。%s'% (session/GB,(session-row['start'])/GB,
              '保留学习进度，可用 14 核验无损档案' if lvl==2 else '可用 14 只读分析音画和重复引用'))
    if project:
        key=day+'|'+shortkey(proj)
        row=d['projects'].setdefault(key,{'path':proj,'day':day})
        stop=info['hook_event_name']=='Stop'
        # A fresh end measurement is useful even for a short task. Throttle other rapid repeats.
        age=now-row.get('attempt',0)
        capped=row.get('status') in ('entry_limit','time_limit','entry_or_time_limit')
        limits=[c['max_entries'],c['scan_budget_ms']]
        if row.get('limits')!=limits:capped=False
        interval=max(c['rescan_seconds'],3600) if capped else c['rescan_seconds']
        if (snapshot is not None and not capped) or 'attempt' not in row or age>=interval or (stop and not capped and (not row.get('end_scan') or age>=15)):
            bins,reason=measure(project,c,snapshot=snapshot)
            if snapshot is not None:snapshot['reason']=reason
            row.update(attempt=now,status=reason,end_scan=stop,limits=limits)
            if bins is not None:
                total=sum(bins.values())
                row.setdefault('first',total)
                row.setdefault('first_time',now)
                row.update(bins=bins,total=total,measured=now)
                delta=total-row['first']
                alert('growth-'+shortkey(proj),int(delta>=c['project_daily_growth_gb']*GB),
                      '本项目较今日首次记录增加 %.2f GB，建议核对中间文件'% (delta/GB))
        row.update(t=now,event=info['hook_event_name'],session=tag,files='off_or_unknown')
    d['last_event']=info['hook_event_name']
    prune(d,c,now)
    return '空间提醒 · '+'。'.join(notes)+'。' if notes else ''

def record(info, cfg, folder=STATE, extra=None):
    if not cfg['enabled'] or info.get('hook_event_name') not in EVENTS:
        return ''
    project=project_path(info.get('cwd'))
    session=session_size(info)
    folder.mkdir(mode=0o700, exist_ok=True)
    s=folder.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:
        raise ValueError('private state directory required')
    path=folder/'ledger.json'
    lock=os.open(folder/'ledger.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(lock,'r+b') as fh:
        until=time.monotonic()+.35
        while True:
            try:
                fcntl.flock(fh,fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic()>until:
                    raise TimeoutError('lock')
                time.sleep(.02)
        d=load_state(path)
        now=int(time.time())
        snapshot={'files':{}} if project and cfg.get('track_outputs',True) and journal.tag(info.get('session_id')) else None
        notes=observe(d,cfg,info,now,project,disk(HOME),pressure(),session,snapshot)
        if snapshot is not None:
            try:
                result=journal.advance(project,folder,info,now,snapshot,cfg)
                if result=='baseline' and cfg.get('suggest_receipt',True) and extra is not None:
                    extra['hookSpecificOutput']={'hookEventName':'UserPromptSubmit','additionalContext':
                        '本地项目文件记录已开启。若本轮生成可重建的中间产物，结束前可按 arilien-project-cleanup 的 references/outputs.md 用 project.py note 一次登记用途、脚本和输入。只读任务跳过。登记不授权清理。'}
            except Exception as exc:
                result='unavailable:'+type(exc).__name__
            d['projects'][datetime.datetime.fromtimestamp(now).date().isoformat()+'|'+shortkey(str(project))]['files']=result
        payload=json.dumps(d,ensure_ascii=True,separators=(',',':'))
        if len(payload)>8*1024*1024:
            raise ValueError('ledger full')
        handle,tmp=tempfile.mkstemp(prefix='.record-',dir=folder)
        with os.fdopen(handle,'w') as fp:
            fp.write(payload)
        os.replace(tmp,path)
        return notes

def report(d,all_projects=False):
    current=project_path(os.getcwd())
    def stamp(t):
        return datetime.datetime.fromtimestamp(t).isoformat(timespec='seconds') if t else None
    items=[]
    prev={}
    for v in sorted(d['projects'].values(),key=lambda v:v['t']):
        name=v['path']
        if not all_projects and name!=str(current):
            continue
        complete=v.get('status')=='complete'
        seen=prev.get(name)
        item={'day':v['day'],'project':name,'status':v['status'],'last_scan':stamp(v.get('measured'))}
        latest=v.get('measured') or (seen or {}).get('measured')
        item.update(last_complete=stamp(latest),last_attempt=stamp(v.get('attempt')),
                    failure_reason=None if complete else v.get('status'),
                    result='已完成' if complete else '本次未完成。可选择指定项目执行 full 完整扫描')
        item['file_tracking']=v.get('files','off_or_unknown')
        if complete:
            item.update(allocated_gb=gb(v['total']),today_gb=gb(v['total']-v['first'])
                        if v['measured']!=v['first_time'] else None,
                        since_previous_day_gb=gb(v['total']-seen['total']) if seen else None,
                        previous_day=seen['day'] if seen else None,
                        categories_gb={k:gb(n) for k,n in v['bins'].items()})
        if 'total' in v:
            prev[name]=v
        items.append(item)
    seen=set()
    sessions=[]
    for v in sorted(d['sessions'].values(),key=lambda v:-v['t']):
        if not all_projects and v['project']!=str(current):
            continue
        if v['tag'] in seen:
            continue
        seen.add(v['tag'])
        sessions.append(dict(project=v['project'],tag=v['tag'],sample=stamp(v['t']),
                             size_gb=gb(v['size']),change_gb=gb(v['size']-v['start'])))
    return {'available_gb_now':gb(disk(HOME)),'last_hook':d.get('last_event'),
            'last_sample':stamp(d.get('system',{}).get('t')),
            'last_pressure':d.get('system',{}).get('pressure'),
            'projects':items[::-1],'sessions':sessions}

def full_scan(raw):
    project=project_path(str(raw))
    if project is None or Path(raw)!=project:
        raise ValueError('请显式选择一个本地独立项目绝对路径，不能扫描上级目录或重定向')
    bins,reason=measure(project,config(),full=True)
    data={'project':str(project),'status':reason,'time':ui.when(time.time()),
          'bytes':sum(bins.values()) if bins is not None else None,
          'basis':'allocated','bins':bins}
    if bins is not None:
        ui.store(STATE,'last-full.json',data)
    print(json.dumps(data,ensure_ascii=False))
    if bins is None:raise ValueError('完整扫描未完成 '+reason)
    return data

def entry():
    ap=argparse.ArgumentParser(description='本地空间记录与只读查询')
    ap.add_argument('action',choices=('hook','status','config','full'))
    ap.add_argument('--all',action='store_true')
    ap.add_argument('--limit',type=int,default=12)
    ap.add_argument('folder',nargs='?',type=Path)
    args=ap.parse_args()
    if args.action=='full':
        if args.folder is None:ap.error('请提供一个具体项目绝对路径')
        return full_scan(args.folder)
    if args.action=='hook':
        # No prompt or assistant text is persisted. Never block a user turn on telemetry.
        try:
            raw=sys.stdin.buffer.read(2**20+1)
            if len(raw)>2**20:raise ValueError('input')
            info=json.loads(raw)
            extra={}
            result=record({k:info.get(k) for k in ('hook_event_name','cwd','session_id','transcript_path')},config(),extra=extra)
            if result:extra['systemMessage']=result
            if extra:print(json.dumps(extra,ensure_ascii=False))
        except Exception as exc:
            try:
                ui.store(STATE,'last-failure.json',{'at':ui.when(time.time()),'error':type(exc).__name__,
                        'cause':'台账锁超时' if isinstance(exc,TimeoutError) else
                        '访问被拒' if isinstance(exc,PermissionError) else
                        '事件或配置格式错误' if isinstance(exc,ValueError) else '事件记录失败',
                        'errno':getattr(exc,'errno',None)})
            except Exception:pass
            return
    elif args.action=='config':
        print(json.dumps(config(),indent=2))
    else:
        try:
            ledger=load_state(STATE/'ledger.json')
            rec=report(ledger,args.all)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            ledger={}
            rec=dict(projects=[],sessions=[],history_error=type(exc).__name__)
        rec['monitor']=ui.status(CODEX,STATE,ledger.get('system',{}).get('t'))
        try:rec['last_manual_complete']=ui.read(STATE/'last-full.json') or None
        except Exception:rec['last_manual_complete']='手动记录不可读'
        for k in ('projects','sessions'):
            rec[k]=rec[k][:max(1,min(args.limit,100))]
        print(json.dumps(rec,ensure_ascii=False,indent=2))

if __name__=='__main__':
    entry()
