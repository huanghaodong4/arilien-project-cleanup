"""Costs are estimates, independently of candidates. No history pruning."""
import json, os, shutil, stat
from pathlib import Path
from collections import Counter

MIN_RESERVE = 16 * 1024**2

def volume(path):
    here = path
    while not here.exists():
        if here.parent == here:
            raise ValueError('无法定位目标磁盘')
        here = here.parent
    return {'location': str(here), 'device': here.stat().st_dev,
            'free': shutil.disk_usage(here).free}

def estimate(records, policy):
    cache = policy.get('cache_only', False)
    members = {k: v for k,v in records.items() if v['state']=='实需' and
               (not cache or k in policy.get('entries', {}))}
    selected = [v for v in records.values() if v['state'].endswith('候选')]
    # Use logical bytes even if a filesystem might clone rather than copy.
    payload = sum(v['stamp'][2] for v in members.values())
    estimate = 65536 + sum(1024 + 5*len(k.encode()) + 2*len(json.dumps(v,ensure_ascii=False).encode())
                           for k,v in records.items())
    return dict(mode='python-source-only' if cache else 'full', files=len(members),
                candidate_count=len(selected), candidate_bytes=sum(v['stamp'][2] for v in selected),
                copy_bytes=payload, report_estimate=estimate,
                estimated_growth=payload+estimate, expected_freed=0,
                physical_overhead='未知，取决于分配、克隆和元数据')

def ensure(target, needed):
    if target['free'] < needed + MIN_RESERVE:
        raise ValueError('目标盘余量不足，已在复制前停止。请另选位置或缩小范围')

def preview(a, report, out, limit=None, enforce=False):
    data=estimate(a['files'],a['policy'])
    data['report_disk']=volume(report)
    data['copy_disk']=volume(out)
    data['report_written']=usage(report)
    data['project_disk']=volume(Path(a['root']))
    data['auto_limit']=min(64*1024**2,max(1024**2,data['candidate_bytes']))
    print('复制前估计（字节）',json.dumps(data,ensure_ascii=False),flush=True)
    if enforce:
        budget=data['auto_limit'] if limit is None else limit
        if type(budget) is not int or budget<0 or data['copy_bytes']>budget:
            raise ValueError('验证副本超过本次预算。核对后用 --copy-budget 指定允许的最大字节数，或缩小验证范围。')
        need=data['copy_bytes']+4096*data['files']
        if data['copy_disk']['device']==data['report_disk']['device']:
            need+=data['report_estimate']
        ensure(data['copy_disk'],need)
        ensure(data['report_disk'],data['report_estimate'])
    return data

def unsafe(p):
    s=p.lstat()
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s,'st_file_attributes',0)&0x441400)

def usage(root):
    # Never follow junctions, placeholder files or links in a report tree.
    total=0
    todo=[root]
    while todo:
        d=todo.pop()
        if unsafe(d):
            return None
        for p in d.iterdir():
            if unsafe(p):
                return None
            if p.is_dir():
                todo.append(p)
            elif p.is_file():
                total+=p.stat().st_size
    return total

def rules(a):
    policy=a['policy']
    return '保留等级 '+a['level']+' 是使用目标，不自动调整保护或授权。已应用规则（路径数） '+ '，'.join(
        label+str(len(policy.get(k,{}))) for k,label in [('entries','入口'),('protect','保护'),
        ('unknown','待核'),('rebuildable','可重建'),('retired','旧版'),('edges','显式依赖源')]) + \
        '。原片、引用链、特殊文件保护始终生效。'+('本批只验证匹配缓存的源码。' if policy.get('cache_only') else '')

def description(a, report):
    data=estimate(a['files'],a['policy'])
    current=report/'cost.json'
    paid=json.loads(current.read_text(encoding='utf-8')) if current.is_file() and not unsafe(current) else {}
    tip=''
    if data['candidate_count'] and data['estimated_growth']>=data['candidate_bytes']:
        tip='验证副本及报告预计不小于候选文件。若只为腾空间，建议保留本组。'
    return tip+('预计同盘暂存释放 0 B。报告预计 %d B，当前已写 %s B。验证副本预计 %d B，已写 %s B。'
            '以上按逻辑大小计，实际磁盘分配另计。重开工程可能重新生成缓存。'%(
            data['report_estimate'],usage(report),data['copy_bytes'],paid.get('copy_written','未知')))

def history(folder):
    """List reports under a selected reports folder, never trust external paths from JSON."""
    if folder.resolve()!=folder or unsafe(folder) or not folder.is_dir():
        raise ValueError('只能指定本地报告目录')
    if os.name=='nt':
        import winio
        winio.checked(folder)
    rows=[]
    for lab in sorted(folder.iterdir()):
        if unsafe(lab) or not lab.is_dir():
            continue
        files={p.name for p in lab.iterdir() if not unsafe(p)}
        if not files.intersection({'report','audit.json','review.json','execution','independent','receipt.json','预览.md'}):
            continue
        review=lab/'review' if 'review' in files else lab
        package=lab/'independent'
        started=os.path.lexists(review/'execution')
        receipt=os.path.lexists(review/'receipt.json')
        status='有回执，保留整批' if receipt else '执行未结，保留整批' if started else '验证或预览资料，需核对引用'
        if files=={'预览.md'}:status='轻筛摘要'
        copy_size=usage(package) if 'independent' in files and package.is_dir() else None
        rows.append(dict(path=str(lab),total_logical=usage(lab),copy_logical=copy_size,
                         status=status,auto_remove=False))
    print(json.dumps(rows,ensure_ascii=False,indent=2))
    return rows
