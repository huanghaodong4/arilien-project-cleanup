"""Stage an independent copy, verify, prepare a review and move exact files on macOS."""
from audit import *
import cacheflow
import tempfile, datetime, subprocess, shutil, unicodedata, uuid

def time_now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')

def read_audit(report):
    a=load(report/'audit.json')
    root=rootdir(a['root']);separate(root,report)
    require(str(root)==a['root'],'源路径已改变')
    return a,root

def snapshot(a,root):
    require({n:stamp(p) for n,p,t in walk(root)}=={n:r['stamp'] for n,r in a['files'].items()},'目录已变化，请重新盘点')

def check_package(a,root,out):
    separate(root,out)
    require(out.is_dir() and out.resolve()==out,'包路径异常')
    expected=cacheflow.members(a)
    require(expected,'缺少入口')
    for n,r in expected.items():
        p=out/relative(n)
        require(p.parent.resolve()==p.parent and p.resolve(strict=True).is_relative_to(out),n)
        if r['kind']=='file':
            require(p.is_file() and not p.is_symlink() and p.stat().st_nlink==1 and digest(p)==r['sha'],n)
            if (root/n).exists():require(not p.samefile(root/n),'源与包是硬链接')
        else:
            require(r['kind']=='link' and os.readlink(p)==r['target'] and not Path(r['target']).is_absolute(),n)
    for n,p,t in walk(out):
        require(n in expected and p.resolve(strict=True).is_relative_to(out),'包内新增或链接越界 '+n)
    print('独立包校验',len(expected))

def package(report,out,limit=None):
    a,root=read_audit(report)
    out=out.resolve();separate(out,root);separate(out,report)
    snapshot(a,root)
    require(not out.exists() and any(r['state']=='实需' for r in a['files'].values()),'需要有效入口和全新目标')
    selected=cacheflow.members(a)
    costs=capacity.preview(a,report,out,limit,enforce=True)
    out.mkdir()
    for n,r in selected.items():
        p=out/relative(n);p.parent.mkdir(parents=True,exist_ok=True)
        require(p.parent.resolve()==p.parent and not os.path.lexists(p),'目标冲突 '+n)
        if r['kind']=='file':
            require((root/n).is_file() and not (root/n).is_symlink(),n)
            if sys.platform=='darwin' and root.stat().st_dev==out.stat().st_dev:
                subprocess.run(['/bin/cp','-cp',str(root/n),str(p)],check=True)
            else:shutil.copy2(root/n,p)
        elif r['kind']=='link':
            dest=r['target']
            require(not Path(dest).is_absolute() and (p.parent/dest).resolve().is_relative_to(out) and r['deps'],n)
            p.symlink_to(dest)
        else:raise ValueError('需手工收集 '+n)
    check_package(a,root,out)
    costs.update(copy_written=capacity.usage(out),output=str(out),disk_free_after=capacity.volume(out)['free'])
    costfile=report/'cost.json'
    if not costfile.exists():write(costfile,costs)
    print('已写副本逻辑字节',costs['copy_written'],'目标卷剩余',costs['disk_free_after'])

def audit_hash(report):return digest(report/'audit.json')

def verify(report,out,cmd):
    a,root=read_audit(report);out=out.resolve();separate(out,report)
    check_package(a,root,out)
    snapshot(a,root)
    if a['policy'].get('cache_only'):
        require(not a['notes'],'先核对全部警告')
        require(cmd==['cache'],'精简包仅可核验 Python 缓存')
        proof=cacheflow.compile_only(a,root,out)
        check_package(a,root,out);snapshot(a,root)
        write(report/'tested.json',dict(audit=audit_hash(report),package=str(out),time=time_now(),proof=proof))
        return
    if not cmd:
        print('只完成文件核验，尚无业务测试');return
    require(sys.platform=='darwin' and Path('/usr/bin/sandbox-exec').is_file(),'缺少本机隔离工具，仅完成静态校验')
    require(not (report/'tested.json').exists(),'此报告已有证据，请另建报告')
    # Data paths only. Do not permit sandbox-policy syntax in directory names.
    require(not any(x in str(root) for x in ['"','\\','\n','\r']),'源路径无法编码')
    profile='(version 1)(allow default)(deny network*)(deny file-read* file-write* (subpath "'+str(root)+'"))'
    prefix=['/usr/bin/sandbox-exec','-p',profile]
    probe="""import os,sys,socket
try:os.listdir(sys.argv[1])
except PermissionError:pass
else:sys.exit('历史目录可读')
try:socket.create_connection(('127.0.0.1',9),timeout=1)
except PermissionError:pass
else:sys.exit('未禁网')
"""
    with tempfile.TemporaryDirectory(prefix='isolated-project-') as tmp:
        env={k:os.environ[k] for k in ('PATH','LANG','LC_ALL') if k in os.environ}
        env.update(HOME=tmp,CFFIXED_USER_HOME=tmp,TMPDIR=tmp,XDG_CACHE_HOME=tmp,
                   XDG_CONFIG_HOME=tmp,PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1')
        subprocess.run(prefix+[sys.executable,'-B','-c',probe,str(root)],cwd=out,check=True,env=env)
        subprocess.run(prefix+cmd,cwd=out,check=True,env=env)
    check_package(a,root,out)
    write(report/'tested.json',dict(audit=audit_hash(report),package=str(out),time=time_now(),command=Path(cmd[0]).name))
    print('隔离命令通过，请核实实际业务结果')

def checked(report):
    a,root=read_audit(report)
    t=load(report/'tested.json')
    if a['policy'].get('cache_only'):
        require(t.get('proof',{}).get('type')=='cache','精简包验收依据无效')
    require(t['audit']==audit_hash(report),'验收后清单变动')
    check_package(a,root,Path(t['package']))
    snapshot(a,root)
    return a,root,t

def busy(paths):
    require(sys.platform=='darwin','仅支持本机 macOS 废纸篓')
    p=subprocess.run(['/usr/sbin/lsof','-nP','-u',str(os.getuid()),'-Fn'],capture_output=True,check=True)
    def canonical(s):return unicodedata.normalize('NFC',str(s)).casefold()
    opened={canonical(os.fsdecode(l[1:])) for l in p.stdout.splitlines() if l.startswith(b'n/')}
    require(opened,'无法核实进程占用')
    conflicts=[str(k) for k in paths if canonical(k) in opened]
    require(not conflicts,'在用 '+str(conflicts[:3]))

def subset(a,ids):
    mg.validate_root(Path(a['root']))
    guards=a.get('safety',{})
    require(guards.get('schema')==mg.VERSION,'先用本版复核旧清单；旧回执仍可恢复')
    require(not guards.get('blocked'),'该工程暂缓 '+str(guards.get('blocked')))
    require(isinstance(ids,list) and ids and all(type(i)==int for i in ids) and len(set(ids))==len(ids),'逐项指定有效编号')
    wanted=set(ids)
    take={n:r for n,r in a['files'].items() if r['id'] in wanted}
    require(len(take)==len(ids),'有未知编号')
    for n,r in take.items():
        relative(n)
        require(mg.static_guard(n) is None and not r['reasons'].get('protected_asset'),'受保护 '+n)
        require(r['state'] in ('旧版候选','可再生候选') and r['kind']=='file' and r['stamp'][4]==1,'受保护 '+n)
        require(set(r['refs'])<=take.keys(),'仍有保留者引用 '+n)
    return take

def prep(report,selection):
    a,root,t=checked(report);x=load(selection)
    take=subset(a,x['ids'])
    for key in ('impact','recovery','external_review','test_result'):
        require(isinstance(x.get(key),str) and x[key].strip(),'补全 '+key)
    require(x.get('unresolved')==[],'待核项不得纳入')
    review=x.get('warnings',{})
    require(isinstance(review,dict) and set(review)=={str(i) for i in range(len(a['notes']))}
            and all(isinstance(v,str) and v.strip() for v in review.values()),'逐项说明 warnings.json 中的警告')
    busy([root/n for n in take])
    entries=[];sizes=0
    for n,r in take.items():
        p=root/n;h=digest(p);sizes+=r['stamp'][2]
        require(stamp(p)==r['stamp'],n)
        entries.append(dict(id=r['id'],path=n,sha=h,stamp=r['stamp'],bytes=r['stamp'][2],private=r['private'],
                          refs=r['refs'],why=r['reasons']))
    plan=dict(root=str(root),tested=t,review=x,items=entries,bytes=sizes)
    write(report/'plan.json',plan)
    table(report/'plan.csv','编号|路径|字节|独占字节|依据|直接引用|外部引用核查|影响|恢复|内容摘要',
          [(z['id'],root/z['path'],z['bytes'],z['private'],str(z['why']),str(z['refs']),x['external_review'],x['impact'],x['recovery'],z['sha']) for z in entries])
    print('待用户确认',len(take),'项，逻辑字节',sizes,'计划摘要',digest(report/'plan.json'))

def pin(p,h):
    require(not p.is_symlink() and digest(p)==h,'清单摘要不符')
    return load(p)

def trash_root():
    p=Path.home()/'.Trash'
    require(sys.platform=='darwin' and p.is_dir() and p.resolve()==p and p.stat().st_uid==os.getuid(),'需要本机同卷废纸篓')
    return p

def check_item(base,z,original):
    p=base/relative(z['path'])
    require(base.resolve()==base and p.parent.resolve()==p.parent,'有路径被重定向')
    s=stamp(p);wanted=z['stamp']
    require(stat.S_ISREG(s[5]) and s[4]==1 and s[:6]==wanted[:6] and (not original or s==wanted),'文件已变化 '+str(p))
    require(digest(p)==z['sha'] and stamp(p)==s,'内容变动 '+str(p))
    return p

def relocate(p,q,z,original):
    import ctypes
    require(q.parent.resolve()==q.parent,'目标路径被重定向')
    q.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(q.parent.resolve()==q.parent and not os.path.lexists(q) and p.parent.resolve()==p.parent,'路径冲突')
    s=stamp(p)
    require(s[:6]==z['stamp'][:6] and (not original or s==z['stamp']),'移动前发生变化')
    # macOS renamex_np with RENAME_EXCL refuses an existing destination atomically.
    lib=ctypes.CDLL(None,use_errno=True)
    if lib.renamex_np(os.fsencode(p),os.fsencode(q),4)!=0:
        raise OSError(ctypes.get_errno(),str(p))
    require(stamp(q)[:6]==s[:6],'复核失败 '+str(q))

def log_event(f,path):
    f.write(json.dumps([time_now(),path],ensure_ascii=False)+'\n')
    f.flush();os.fsync(f.fileno())

def move(report,token,selection_pin=None):
    # No direct moves from a standalone plan, including through the legacy CLI.
    require(selection_pin and report.parent.name=='execution','只读模式，请先按批次确认')
    sel=pin(report.parent/'selection.json',selection_pin)
    require(sel.get('once') and sel['bundle']==str(report.parent.parent) and
            any(j['code']==report.name and j['token']==token for j in sel['projects']),
            '单次授权未覆盖该项目')
    plan=pin(report/'plan.json',token)
    a,root,t=checked(report)
    require(plan['root']==str(root) and plan['tested']==t,'根或验证记录变化')
    allowed=subset(a,plan['review']['ids'])
    require(list(allowed)==[z['path'] for z in plan['items']],'列表不一致')
    name=next(j['hold'] for j in sel['projects'] if j['code']==report.name and j['token']==token)
    require(re.fullmatch('ProjectCleanup-[0-9a-f]{32}',name),'暂存目录与清单不符')
    dest=trash_root()/name
    require(root.stat().st_dev==dest.parent.stat().st_dev,'非同卷')
    separate(root,dest);separate(report,dest)
    for z in plan['items']:
        require(allowed[z['path']]['stamp']==z['stamp'],'指纹不一致')
        check_item(root,z,True)
    busy([root/n for n in allowed])
    snapshot(a,root)
    require(not (report/'batch.json').exists(),'该批已经启动过')
    dest.mkdir(mode=0o700)
    batch=dict(plan=token,directory=dest.name,start=time_now())
    write(report/'batch.json',batch)
    with (report/'move.jsonl').open('x',encoding='utf-8') as f:
        for z in plan['items']:
            n=z['path']
            relocate(root/n,dest/n,z,True)
            log_event(f,n)
    for z in plan['items']:check_item(dest,z,False)
    check_package(a,root,Path(t['package']))
    receipt=dict(batch=batch,finish=time_now(),count=len(allowed),log=digest(report/'move.jsonl'))
    write(report/'receipt.json',receipt)
    print('仅移入，未释放空间。请重新测试业务。回执摘要',digest(report/'receipt.json'))

def restore_tasks(report,token):
    # Handles interrupted moves too. Skip only unchanged files already at source.
    batch=load(report/'batch.json');plan=pin(report/'plan.json',token)
    require(batch['plan']==token and re.fullmatch('ProjectCleanup-[0-9a-f]{32}',batch['directory']),'批次不符')
    root=rootdir(plan['root']);dest=trash_root()/batch['directory']
    require(str(root)==plan['root'] and dest.resolve(strict=True)==dest,'目录异常')
    tasks=[]
    for z in plan['items']:
        n=relative(z['path'])
        if os.path.lexists(dest/n):
            require(not os.path.lexists(root/n) and (root/n).parent.resolve(strict=True)==(root/n).parent,'恢复位置冲突 '+n)
            tasks.append((check_item(dest,z,False),root/n,z))
        else:check_item(root,z,False)
    return tasks

def restore(report,token):
    root=rootdir(pin(report/'plan.json',token)['root'])
    tasks=restore_tasks(report,token)
    if not tasks:
        print('已在原位，无需再次恢复')
        return 0
    busy([p for p,q,z in tasks])
    with (report/('restore-'+uuid.uuid4().hex+'.jsonl')).open('x',encoding='utf-8') as f:
        for p,q,z in tasks:
            relocate(p,q,z,False);check_item(root,z,False);log_event(f,z['path'])
    print('恢复完成',len(tasks))
    return len(tasks)
