"""Stage an independent copy, verify, prepare a review and move exact files on local Windows NTFS."""
from audit import *
import cacheflow
import datetime, shutil, uuid, importlib.util, struct

def time_now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')

def read_audit(report):
    win.checked(report)
    a=load(report/'audit.json')
    root=rootdir(a['root']);separate(root,report)
    require(str(root)==a['root'],'源路径已改变')
    return a,root

def snapshot(a,root):
    require({n:stamp(p) for n,p,t in walk(root)}=={n:r['stamp'] for n,r in a['files'].items()},'目录已变化，请重新盘点')

def check_package(a,root,out):
    win.checked(out)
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
    out=win.checked(out.absolute(),missing=True);separate(out,root);separate(out,report)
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
            shutil.copy2(root/n,p)
        else:raise ValueError('禁止打包链接或不可读文件 '+n)
    check_package(a,root,out)
    costs.update(copy_written=capacity.usage(out),output=str(out),disk_free_after=capacity.volume(out)['free'])
    costfile=report/'cost.json'
    if not costfile.exists():write(costfile,costs)
    print('已写副本逻辑字节',costs['copy_written'],'目标卷剩余',costs['disk_free_after'])

def audit_hash(report):return digest(report/'audit.json')

source_for=cacheflow.source_for

def verify(report,out,cmd):
    a,root=read_audit(report);out=win.checked(out.absolute());separate(out,report)
    check_package(a,root,out);snapshot(a,root)
    require(not a['safety']['blocked'],'存在未解决的工程风险')
    if a['policy'].get('cache_only'):
        require(not a['notes'],'先核对全部警告')
        require(cmd==['cache'],'精简包仅可核验 Python 缓存')
        proof=cacheflow.compile_only(a,root,out)
        check_package(a,root,out);snapshot(a,root)
        write(report/'tested.json',dict(audit=audit_hash(report),package=str(out),time=time_now(),proof=proof))
        return
    if not cmd:
        print('仅完成文件校验，不能据此移动。');return
    candidates=[n for n,r in a['files'].items() if r['state'].endswith('候选')]
    require(candidates,'没有候选项')
    if cmd==['cache']:
        # Only reproducible CPython bytecode. Compile without importing project code.
        for n in candidates:
            src=source_for(root/n)
            require(src and a['files'][n]['state']=='可再生候选','仅缓存模式不能处理该项 '+n)
            rel=src.relative_to(root).as_posix()
            require(a['files'][rel]['state']=='实需','源码须在独立包内')
            compile((out/rel).read_bytes(),rel,'exec',dont_inherit=True)
        proof={'type':'cache','checks':len(candidates)}
    elif len(cmd)==2 and cmd[0]=='external':
        # Evidence from an independently tested offline copy. Never run files from a project.
        evidence=win.checked(Path(cmd[1]).absolute())
        separate(root,evidence);separate(out,evidence)
        data=load(evidence)
        require(data['audit']==audit_hash(report) and data['package']==str(out)
                and data['passed'] is True and data['offline'] is True and data['original_disconnected'] is True,
                '独立验收记录与本次清单不符')
        for k in ['test','result','reviewer']:
            require(type(data.get(k)) is str and data[k].strip(),'验收缺少 '+k)
        proof={'type':'external','evidence':data,'record_sha256':digest(evidence)}
    else:raise ValueError('只支持 cache 或 external 加外部验收记录路径，禁止执行项目命令')
    check_package(a,root,out);snapshot(a,root)
    write(report/'tested.json',dict(audit=audit_hash(report),package=str(out),time=time_now(),proof=proof))
    print('核验类型',proof['type'],'。外部记录由实际验收人负责。')

def checked(report):
    a,root=read_audit(report)
    t=load(report/'tested.json')
    if a['policy'].get('cache_only'):
        require(t.get('proof',{}).get('type')=='cache','精简包验收依据无效')
    require(t['audit']==audit_hash(report),'验收后清单变动')
    check_package(a,root,Path(t['package']))
    snapshot(a,root)
    require(t.get('proof',{}).get('type') in ('cache','external'),'缺少验收依据')
    return a,root,t

busy=win.busy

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
    require(t.get("proof",{}).get("type") in ("cache","external"),"请重新验证")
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
    table(report/'plan.csv','编号|路径|字节|分配估计字节|依据|直接引用|外部引用核查|影响|恢复|内容摘要',
          [(z['id'],root/z['path'],z['bytes'],z['private'],str(z['why']),str(z['refs']),x['external_review'],x['impact'],x['recovery'],z['sha']) for z in entries])
    print('待用户确认',len(take),'项，逻辑字节',sizes,'计划摘要',digest(report/'plan.json'))

def pin(p,h):
    require(not p.is_symlink() and digest(p)==h,'清单摘要不符')
    return load(p)

def hold_parent(root):
    win.guard_project(root)
    win.fixed(root,ntfs=True)
    require(root.stat().st_dev==root.parent.stat().st_dev,'必须使用同一卷')
    return root.parent

def check_item(base,z,original):
    p=win.checked(base/relative(z['path']),recovery=True)
    require(base.resolve()==base and p.parent.resolve()==p.parent,'有路径被重定向')
    s=stamp(p);wanted=z['stamp']
    require(stat.S_ISREG(s[5]) and s[4]==1 and s[:6]==wanted[:6] and (not original or s==wanted),'文件已变化 '+str(p))
    require(digest(p)==z['sha'] and stamp(p)==s,'内容变动 '+str(p))
    return p

def relocate(p,q,z,original):
    win.checked(q,missing=True,recovery=True)
    require(q.parent.resolve()==q.parent,'目标路径被重定向')
    q.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(q.parent.resolve()==q.parent and not os.path.lexists(q) and p.parent.resolve()==p.parent,'路径冲突')
    s=stamp(p)
    require(s[:6]==z['stamp'][:6] and (not original or s==z['stamp']),'移动前发生变化')
    win.rename(p,q,z)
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
    require(re.fullmatch('Arilien-Recovery-[0-9a-f]{32}',name),'暂存目录与清单不符')
    dest=hold_parent(root)/name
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
            n=relative(z['path'])
            relocate(root/n,dest/n,z,True)
            log_event(f,n)
    for z in plan['items']:check_item(dest,z,False)
    check_package(a,root,Path(t['package']))
    receipt=dict(batch=batch,finish=time_now(),count=len(allowed),log=digest(report/'move.jsonl'))
    write(report/'receipt.json',receipt)
    print('已暂存于',str(dest),'。请重新打开工程。回执摘要',digest(report/'receipt.json'))

def restore_tasks(report,token):
    # Handles interrupted moves too. Skip only unchanged files already at source.
    batch=load(report/'batch.json');plan=pin(report/'plan.json',token)
    require(batch['plan']==token and re.fullmatch('Arilien-Recovery-[0-9a-f]{32}',batch['directory']),'批次不符')
    root=rootdir(plan['root']);dest=hold_parent(root)/batch['directory']
    require(str(root)==plan['root'] and dest.resolve(strict=True)==dest,'目录异常')
    win.checked(dest,recovery=True)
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
