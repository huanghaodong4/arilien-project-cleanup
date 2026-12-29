"""Bounded output, metadata-only first pass. Never produces a movement authorization."""
import contextlib, datetime, heapq, math, os, stat, uuid
import notices
from pathlib import Path
import audit as au
import capacity

SKILL=Path(__file__).resolve().parent.parent
DEFAULT_MIB=64
MIB=1024**2

def limit(value):
    if value is None:
        value=au.load(SKILL/'settings.json').get('screen_min_mib',DEFAULT_MIB)
    au.require(type(value) in (float,int) and math.isfinite(value) and 0<value<=1048576,
               '轻筛阈值必须为正数，单位 MiB')
    return max(1,math.ceil(value*MIB))

def clean(s):
    import batch
    return batch.line(s).replace('*','＊').replace('!','！')

def validate(path):
    au.require(Path(path).expanduser().is_absolute(),'项目需要绝对路径')
    path=Path(path).expanduser().absolute()
    if hasattr(au,'win'):
        au.win.checked(path)
    au.require(path.resolve(strict=True)==path,'不要选择重定向路径')
    root=au.rootdir(path)
    au.mg.validate_root(root)
    return root

def policy_at(path):
    if path is None:return {'level':'L3'}
    p=Path(path).absolute()
    if hasattr(au,'win'):au.win.checked(p)
    au.require(not capacity.unsafe(p) and p.resolve()==p and p.is_file(),'规则必须为普通文件')
    cfg=au.load(p)
    au.require(isinstance(cfg,dict) and cfg.get('level') in ('L1','L2','L3','L4'),'规则配置无效')
    for key in ('entries','protect','unknown','rebuildable','retired'):
        rules=cfg.get(key,{})
        au.require(isinstance(rules,dict),'规则需使用路径映射')
        for n in rules:au.relative(n)
    return cfg

def labels(n,policy):
    parts=n.split('/')
    keys=['/'.join(parts[:i]) for i in range(1,len(parts)+1)]
    for key in ('entries','protect','unknown','retired','rebuildable'):
        if any(k in policy.get(key,{}) for k in keys):
            return key
    return None

def guess(n):
    if n.startswith('.openfilm/cache/probe/') or n=='.openfilm/cache/facts.json':
        return 'OpenFilm 探测与时长索引'
    if n.endswith('.pyc') and Path(n).parent.name=='__pycache__':
        return 'Python 字节码'
    return None

def quick(root,policy,threshold_mib=None):
    """Do not open project files, resolve media, call compilers or infer deletability."""
    threshold=limit(threshold_mib)
    counts={};top=[];holds=[];count=logical=skipped=0
    for n,p,t in au.walk(root):
        count+=1
        if capacity.unsafe(p) or not stat.S_ISREG(t.st_mode):
            skipped+=1
            if len(holds)<4:holds.append(n)
            continue
        size=t.st_size
        logical+=size
        if len(top)<5:heapq.heappush(top,(size,n))
        elif size>top[0][0]:heapq.heapreplace(top,(size,n))
        label=labels(n,policy)
        if (label in ('entries','protect','unknown','retired') or t.st_nlink!=1 or
            p.name=='.DS_Store' or '.film-backups' in p.parts):continue
        kind=guess(n) or ('规则指定的可重建路径' if label=='rebuildable' else None)
        if kind and not au.mg.static_guard(n):
            group=counts.setdefault(kind,[0,0])
            group[0]+=1;group[1]+=size
    total=sum(v[1] for v in counts.values())
    # This floor is a heuristic. A positive signal permits only a read-only audit.
    floor=65536+1024*count
    return dict(files=count,logical_bytes=logical,hits=sum(v[0] for v in counts.values()),
                hint_bytes=total,threshold_bytes=threshold,report_floor=floor,groups=counts,
                auto_deep=bool(total>=max(threshold,floor) and not skipped),
                skipped=skipped,examples=holds,top=sorted(top,reverse=True))

def describe(stats,deep=False):
    h=stats
    lines=['# 项目空间轻筛 · 只读','',
           '共查看 %d 个条目，普通文件逻辑大小 %.3f GB。'%(h['files'],h['logical_bytes']/1e9),
           '按路径初筛 %d 项，共 %s B。设定门槛 %s B。'%(
               h['hits'],format(h['hint_bytes'],','),format(h['threshold_bytes'],','))]
    lines.append('深查还需达到报告成本估值 %s B。'%format(h['report_floor'],','))
    for key,(n,size) in h['groups'].items():
        lines.append('- %s　%d 项，%s B'%(key,n,format(size,',')))
    if h['skipped']:
        lines.append('跳过链接、占位或特殊文件 %d 项，保留待核。'%h['skipped'])
        lines.extend('- '+clean(n) for n in h['examples'])
    if deep:
        lines.append('已选择进一步核对引用和保护规则。')
    elif h['auto_deep']:
        lines.append('按指定模式仅做轻筛。')
    elif not h['hits']:
        lines.append('没有发现匹配已知缓存路径的普通文件。建议保留。')
    elif h['skipped']:
        lines.append('存在无法直接读取的条目，暂缓自动深入。')
    else:
        lines.append('低于自动深入门槛，或预计报告开销不划算。建议保留。')
    lines+=['','轻筛只读文件名、类型和大小等元数据，未核实内容、依赖或能否重建。'
            '初筛量不能计作可释放空间。没有移动文件，同盘暂存预计释放 0 B。','',
            '## 体积较大的文件，仅供定位']
    lines.extend('- %.2f MB　%s'%(s/1e6,clean(n)) for s,n in h['top'])
    if not deep:lines+=['','需要核实工程依赖时，请明确选择深度只读检查。']
    return lines

def preview(source,policy=None,report=None,threshold_mib=None,deep=False,light=False,previous=None):
    import monitor,batch
    root=validate(source)
    au.require(not (deep and light),'轻筛与强制深查不能同时选择')
    if previous:
        previous=Path(previous).absolute()
        if hasattr(au,'win'):au.win.checked(previous)
        au.require(previous.resolve()==previous,'旧报告路径不可重定向')
        au.separate(root,previous)
    cfg=policy_at(policy)
    h=quick(root,cfg,threshold_mib)
    full=deep or (not light and h['auto_deep'])
    base=monitor.STATE/'reports'
    lab=(Path(report).absolute() if report else base/(
        datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:12]))
    if hasattr(au,'win'):au.win.checked(lab,missing=True)
    au.require(lab.is_absolute() and lab.resolve()==lab and not os.path.lexists(lab),
               '报告请用全新、未重定向的目录')
    au.separate(root,lab)
    if previous:au.separate(lab,previous)
    lab.mkdir(mode=0o700,parents=True)
    lines=describe(h,full)
    if full:
        report_dir=lab/'report'
        pol=lab/'policy.json'
        if policy is None:
            # Names are merely candidates. No generated policy is used for verification or moves.
            cfg['rebuildable']={n:guess(n) for n,p,t in au.walk(root)
                if guess(n) and stat.S_ISREG(t.st_mode) and not capacity.unsafe(p)
                and '.film-backups' not in p.parts}
        au.write(pol,cfg)
        with contextlib.redirect_stdout(None):
            au.scan(root,report_dir,pol,False,previous)
            batch.review(lab/'review',[report_dir],view_only=True)
        data=au.load(report_dir/'summary.json')
        lines+=['','## 深查结果','[只读清单](review/review.md) · [逐项清单](report/inventory.csv)',
                '已核对静态引用，暂缓原因 %d 项。尚未验证实际重建，未生成执行授权。'%len(data['blocked'])]
        lines.append('[分组合并及原始序号](report/notice-index.csv) · [完整暂缓原因](report/summary.json)')
        lines.extend('暂缓　'+clean(v) for v in notices.holds(au.load(report_dir/'audit.json')))
        lines.extend(data['notice_index']['summary'])
        for source,target,why in data['notice_index'].get('html_examples',[]):
            lines.append('- '+clean(source)+' → '+clean(target)+'（'+clean(why)+'）')
    output=lab/'预览.md'
    with output.open('x',encoding='utf-8') as f:f.write('\n'.join(lines)+'\n')
    print('\n'.join(lines));print('报告',output)
    return lab

def add_options(p):
    p.add_argument('--policy',type=Path)
    p.add_argument('--report',type=Path)
    p.add_argument('--previous',type=Path)
    p.add_argument('--threshold-mib',type=float)
    choice=p.add_mutually_exclusive_group()
    choice.add_argument('--deep',action='store_true')
    choice.add_argument('--light',action='store_true')
