"""Evidence-first review. No cleanup plans, shell commands, moves or execution of project code."""
import json, os, stat, re, time
from pathlib import Path
import audit as au
import journal as jr
import monitor
import screening as screen

TIERS={'light':'轻度 · 缓存复核','standard':'标准 · 重建后复核','deep':'深度 · 归档后复核','hold':'保留'}
WHY={'asset':'工程素材或动作资产，保留原件','cache':'缓存通常可重建，先核对程序占用','download':'重用时需联网，先确认包源仍可用',
     'review':'只凭目录名不能确认有其他副本','frames':'可能是返修必需的序列帧，需验证重渲染',
     'render':'可能供合成脚本读取，先找输入和重建方式','archive':'可能是唯一的历史版本，先核对归档',
     'recovery':'恢复文件，需在原软件核实差异','dependency':'重新安装可能需要联网或特定版本'}
TEXT={'.py','.sh','.js','.ts','.tsx','.jsx','.swift','.ps1','.mm','.cpp','.cjs','.mjs','.bat','.cmd'}
def amount(b):
    if b is None:return '未知'
    if b>=1e9:return '%.2f GB'%(b/1e9)
    if b>=1e6:return '%.2f MB'%(b/1e6)
    return str(b)+' B'

def walk(root,meta):
    dev=root.stat().st_dev
    todo=[(root,'')]
    while todo:
        folder,prefix=todo.pop()
        t=folder.lstat()
        if not stat.S_ISDIR(t.st_mode) or jr.unsafe(t) or t.st_dev!=dev:raise ValueError('目录变化，请重新复核')
        with os.scandir(folder) as stream:
            for e in stream:
                meta['visited']+=1
                if meta['visited']>200000:raise ValueError('项目较大，请分子项目只读检查')
                if jr.excluded(e.name):
                    meta['excluded']+=1
                    continue
                t=Path(e.path).lstat() if jr.ui.WIN else e.stat(follow_symlinks=False)
                n=prefix+e.name
                if jr.unsafe(t) or t.st_dev!=dev:
                    meta['skipped']+=1
                    continue
                if stat.S_ISDIR(t.st_mode):
                    todo.append((Path(e.path),n+'/'))
                elif stat.S_ISREG(t.st_mode) and t.st_nlink==1:
                    yield n,t
                else:meta['skipped']+=1

def metric(p,t):
    if jr.ui.WIN:return au.win.allocated(p)
    return au.private(p) if getattr(t,'st_blocks',1) else 0

def guess(n):
    """Match restricted path + format combinations. The generic media rules still apply."""
    parts=n.casefold().split('/')
    name=parts[-1]
    if (parts[0]=='outputs' or set(parts)&au.mg.SOURCE or
        any(au.mg.suffix(x) in au.mg.NATIVE for x in parts) or
        re.search('原片|母版|正式成片|唯一原件|恢复原件|交付|原始素材',n)):return
    s='/'.join(parts)
    if screen.guess(n) and name.endswith(('.json','.pyc')) and not au.mg.static_guard(n):
        return ('light','cache',n.rsplit('/',1)[0])
    if au.mg.static_guard(n) and au.mg.suffix(n) not in au.mg.MEDIA:return
    if '/node_modules/.cache/webpack/' in '/'+s and re.fullmatch(r'[\w.-]+\.pack(?:\.(?:gz|br))?(?:\.old)?',name):
        return ('light','cache','/'.join(n.split('/')[:parts.index('webpack')+1]))
    if ('_cacache' in parts and re.search(r'/_cacache/(?:index-v\d+|content-v\d+)/', '/'+s)
            and re.fullmatch('[0-9a-f]{16,}',name)):
        return ('light','download','/'.join(n.split('/')[:parts.index('_cacache')+1]))
    if '_prebuilds' in parts and name.endswith(('.tgz','.tar.gz')):
        return ('light','download','/'.join(n.split('/')[:parts.index('_prebuilds')+1]))
    if 'node_modules' in parts or '.venv' in parts or '_npx' in parts:
        dep=next(i for i,a in enumerate(parts) if a in ('node_modules','.venv','_npx'))
        return ('deep','dependency','/'.join(n.split('/')[:dep+1]))
    if parts[0]!='work':return
    if any(re.search(r'(^|[-_ ])(assets?|originals?|footage|sources?|masters?|proxies|raw)([-_ ]|$)|素材|原画|原件',a) for a in parts[:-1]):
        return ('hold','asset',n.split('/')[0]+'/'+n.split('/')[1]) if len(parts)>2 else None
    parent=n.rsplit('/',1)[0]
    if name in ('quit.blend','recover.blend') or name.endswith(('.blend1','.blend2')):
        return ('hold','recovery',n)
    if re.fullmatch(r'\d{3,}\.(png|exr)',name):
        return ('standard','frames',parent)
    if name.endswith(('.h264','.rgb','.yuv','.f32','.rgba','.y4m')):
        return ('standard','render',parent)
    if name.endswith(('.zip','.tar','.7z','.rar')):return ('hold','archive',n)
    if jr.role(n)=='preview' and name.endswith(('.jpg','.png','.webp')):
        return ('deep','review',parent)

def explain(n,t,history,live):
    k=jr.key(n)
    r=history.get(k)
    if not r:return
    stale=jr.stamp(t)!=r['stamp'] or r['event'] in ('edited','external')
    declared=r.get('declared') and not stale
    purpose=jr.ROLES.get(r['role'],'未知')
    src='后续有改动，原声明失效' if stale else ('AI 生成声明' if declared else '任务期间新增，来源未确认')
    recipe=r.get('recipe')
    ok=bool(recipe and declared and all(live.get(a,(None,))[0]==sig for a,sig in r['deps'].items()))
    how=('脚本和登记输入未变，未试跑' if ok else '依据缺失或变动，需重新验证' if recipe else '没有重建证明')
    return dict(path=n,origin=src,purpose=purpose,role=r['role'],declared=bool(declared),changed=stale,
                observed_at=r['time'],rebuild=how,evidence=ok,
                recipe=live[recipe][1] if ok else None,
                inputs=[live[a][1] for a in r['deps'] if a!=recipe] if ok else [])

def references(root,scripts,groups):
    # Literal clues only, capped. A missed match is not proof of independence.
    keys={}
    for g in groups:
        if g['kind'] in ('dependency','asset','recovery','archive'):continue
        parents=g['path'].split('/')[:-1] if g['kind']=='frames' else []
        for s in [g['path'],*parents,*g['examples']]:
            base=s.rsplit('/',1)[-1]
            if len(base)>=4 and base.casefold() not in ('work','node_modules','cache','.cache') and not base[:1].isdigit():keys.setdefault(base.casefold(),[]).append(g)
    if not keys:return 0
    budget=8*1024**2
    for n,t in scripts:
        if budget<t.st_size:continue
        budget-=t.st_size
        p=root/n
        if p.resolve()!=p or jr.unsafe(p.lstat()):raise ValueError('脚本目录发生变化')
        with p.open('rb') as f:
            if jr.stamp(os.fstat(f.fileno()))!=jr.stamp(t):raise ValueError('脚本发生变化')
            terms=set(re.findall(r'[\w.-]{4,}',f.read(t.st_size).decode('utf-8','ignore').casefold()))
        for token in terms.intersection(keys):
            for g in keys[token]:
                if len(g['references'])<3 and n not in g['references']:g['references'].append(n)
    return 8*1024**2-budget

def inspect(root,policy=None,refs=False,state=None,inventory=False):
    root=screen.validate(root)
    state=state or monitor.STATE
    d=jr.read(root,state)
    policy=screen.policy_at(policy)
    now=int(time.time())
    cutoff=now-monitor.config()['history_days']*86400
    history={k:r for k,r in d['items'].items() if r['time']>=cutoff}
    live={};records=[];scripts=[];details=[];groups={};dependencies=set()
    for r in history.values():dependencies.update(r.get('deps',{}))
    meta=dict(visited=0,excluded=0,skipped=0)
    meta.update(root=str(root),stage=d['stage'],tracking=d.get('status','no_history'),last_turn=d.get('last_turn'),
                basis='Windows 单链接分配量' if jr.ui.WIN else 'APFS 单链接独占量',
                pending=bool(d.get('pending')),mode='read_only')
    for n,t in walk(root,meta):
        if refs and len(scripts)<800 and t.st_size<=262144 and Path(n).suffix.lower() in TEXT and not (
                {'node_modules','venv','.venv','_npx'} & set(n.split('/'))):
            scripts.append((n,t))
        if history:
            k=jr.key(n)
            if k in dependencies:live[k]=(jr.stamp(t),n)
            if k in history:records.append((n,t))
        if inventory:continue
        hint=guess(n)
        if not hint:continue
        tier,kind,base=hint
        label=screen.labels(n,policy)
        protected=label in ('entries','protect','unknown') or any(
            (n==p or n.startswith(p+'/')) for name in ('entries','protect','unknown') for p in policy.get(name,{}))
        if protected:tier='hold'
        g=groups.setdefault((base,kind),dict(path=base,kind=kind,tier=tier,bytes=0,logical=0,count=0,
            unknown=0,examples=[],reason=WHY[kind],references=[],protected=False))
        if protected:g.update(tier='hold',reason='命中项目保护规则',protected=True)
        if history and k in dependencies:
            g.update(tier='hold',reason='其他生成物登记的脚本或输入',protected=True)
        if history and k in history and (history[k]['stamp']!=jr.stamp(t) or history[k]['event']!='new'
                or history[k].get('declared') and history[k]['role'] not in ('cache','download','render','preview','working')):
            g.update(tier='hold',reason='已修改或登记为保留用途',protected=True)
        a=metric(root/n,t)
        if a is None:g['unknown']+=1
        g['count']+=1;g['logical']+=t.st_size;g['bytes']+=a or 0
        if len(g['examples'])<3:g['examples'].append(n)
    for n,t in records:
        row=explain(n,t,history,live)
        hint=None if inventory else guess(n)
        if hint and history[jr.key(n)].get('recipe') and not row['evidence']:
            g=groups[hint[2],hint[1]]
            g.update(tier='hold',reason='登记的脚本或输入已变化',protected=True)
        details.append(row)
        if not inventory and not hint and jr.key(n) not in dependencies and row['evidence'] and row['role'] in ('working','preview','render','cache') and (
                n.startswith('work/') and not au.mg.static_guard(n) and screen.labels(n,policy) is None):
            a=metric(root/n,t)
            groups[n,'recipe']=dict(path=n,kind='recipe',tier='standard',bytes=a or 0,logical=t.st_size,
                count=1,unknown=int(a is None),examples=[n],reason='有生成声明和重建依据，仍需隔离试跑',
                references=[],protected=False)
    meta['observed']=len(details)
    meta['declared']=sum(r['declared'] for r in details)
    meta['coverage']='仅当前可见文件，超限、排除项及启用前文件无完整历史'
    for g in groups.values():
        if g['kind'] in ('render','frames') and not refs and not g['protected']:
            g.update(tier='hold',reason='未查脚本引用，保留待核')
    if inventory:
        meta['items']=sorted(details,key=lambda r:r['path'])
        return meta
    rows=list(groups.values())
    meta['reference_bytes']=references(root,scripts,rows) if refs else None
    for g in rows:
        if g['protected'] or g['tier']=='hold':continue
        if g['references']:
            g.update(tier='hold',reason='脚本发现同名线索，需核对引用')
        elif g['unknown']:
            g.update(tier='hold',reason='分配量不完整，暂缓估算')
        elif g['kind']=='frames' and g['count']<8:
            g.update(tier='hold',reason='少量图片，来源未知')
        elif meta['pending']:
            g.update(tier='hold',reason='正在记录任务或上次未完成，先保留')
        elif g['tier']=='deep' and d['stage'] not in ('archived','closed'):
            g.update(tier='hold',reason='未确认已归档，保留。'+g['reason'])
    # Never present an unverified raw or a speculative rebuild as immediate savings.
    meta['estimates']={k:sum(g['bytes'] for g in rows if g['tier']==k) for k in TIERS}
    meta['groups']=sorted(rows,key=lambda g:(list(TIERS).index(g['tier']),-g['bytes'],g['path']))
    meta['verified_bytes']=0
    meta['recommendation_only']=True
    return meta

def options(sub):
    for name in ('note','stage','recommend','inventory'):
        p=sub.add_parser(name)
        if name=='recommend':
            p.add_argument('roots',nargs='*',type=Path)
            p.add_argument('--policy',type=Path)
            p.add_argument('--references',action='store_true')
            p.add_argument('--ask',action='store_true')
            p.add_argument('--recent',action='store_true')
        else:p.add_argument('root',type=Path)
        if name=='stage':p.add_argument('value',choices=jr.STAGES)
        if name=='note':
            p.add_argument('--role',choices=jr.ROLES,required=True)
            p.add_argument('--recipe')
            p.add_argument('--input',action='append',default=[])
            p.add_argument('paths',nargs='+')
        if name in ('inventory','recommend'):p.add_argument('--json',action='store_true')

def command(a):
    if a.action in ('stage','note'):
        r=screen.validate(a.root)
        if a.action=='stage':
            with jr.edit(r,monitor.STATE) as data:data['stage']=a.value
            print('已记录项目状态。未授权移动。')
        else:
            cfg=monitor.config()
            if not cfg['enabled'] or not cfg['track_outputs']:raise ValueError('记录已关闭')
            jr.declare(r,monitor.STATE,a.paths,a.role,a.recipe,a.input,os.environ.get('CODEX_THREAD_ID'))
            print('用途声明已登记，任务结束时比对。')
        return
    if a.action=='inventory':
        result=inspect(a.root,inventory=True)
        if a.json:print(json.dumps(result,ensure_ascii=False));return
        print(result['tracking'],result['coverage'])
        for row in result['items']:
            print(screen.clean(row['path']),row['origin'],row['purpose'],row['rebuild'],
                  screen.clean(row['recipe'] or ''),' '.join(map(screen.clean,row['inputs'])))
        return
    roots=a.roots
    if a.ask:roots.append(Path(input('项目绝对路径 > ').strip().strip('"')))
    if a.recent:
        if roots or a.policy:raise ValueError('最近项目和指定路径分开使用')
        rows=monitor.load_state(monitor.STATE/'ledger.json')['projects']
        for v in sorted(rows.values(),key=lambda v:-v['t']):
            try:
                r=monitor.project_path(v['path'])
                if not r or any(r==p or r in p.parents or p in r.parents for p in roots):continue
                candidate=screen.validate(r)
            except (OSError,ValueError):continue
            roots.append(candidate)
            if len(roots)==6:break
        if not roots:raise ValueError('无可用的近期台账，请指定实际项目路径')
    if not roots or len(roots)>20 or (a.policy and len(roots)>1):raise ValueError('请选择 1–20 个独立项目，规则一次用于一个项目')
    paths=[screen.validate(r) for r in roots]
    for i,r in enumerate(paths):
        for other in paths[:i]:au.separate(r,other)
    results=[inspect(r,a.policy,a.references) for r in paths]
    results.sort(key=lambda x:(-x['estimates']['light'],-x['estimates']['standard']))
    if a.json:print(json.dumps(results,ensure_ascii=False));return
    if a.recent:print('仅覆盖台账最近的至多 6 个可访问项目，不代表整台电脑。')
    print('只读推荐。按轻度估算排序，各档不累加。未验证释放量，同盘暂存释放 0 B。')
    for v in results:
        print(screen.clean(v['root']),jr.STAGES[v['stage']],v['basis'],'记录',v['tracking'])
        print('  '.join(TIERS[k]+' '+amount(v['estimates'][k]) for k in ('light','standard','deep')))
        for g in v['groups'][:12]:
            print(' ',TIERS[g['tier']],amount(g['bytes']),screen.clean(g['path']),g['reason'],
                ' '.join(map(screen.clean,g['references'])))
        if len(v['groups'])>12:print('更多分组见 --json')
        print('跳过链接及特殊项',v['skipped'],'排除',v['excluded'],'。'+v['coverage'])
    print('分类仅供复核。执行前另做依赖、占用、重建和恢复检查，再由用户确认。')
