"""Group verified project reports. No shell commands from policy and no permanent removal."""
import sys, argparse, os, csv, json, shutil, stat, re
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import actions as act
import recovery, notices
import winio as win
import media_guard as mg
from audit import digest, load, write, table, require, separate, walk, stamp, relative

def space(roots):
    return {p.anchor:shutil.disk_usage(p).free for p in roots}

def paths(bundle, report):
    report=Path(report)
    require(report.is_absolute() and report.resolve(strict=True)==report,'报告路径被重定向')
    separate(report,bundle)
    audit,root=act.read_audit(report)
    separate(root,bundle)
    require(audit.get('safety',{}).get('schema')==mg.VERSION,'请先用新版复扫 '+str(root))
    return audit,root

def amount(entries):
    return dict(count=len(entries),logical=sum(e['bytes'] for e in entries),
                private=sum(e['private'] or 0 for e in entries),
                unknown=sum(e['private'] is None for e in entries))

def line(x):
    return str(x).replace('|',' / ').replace('\n',' ').replace('\r',' ').replace('\\','/').replace('[','［').replace(']','］').replace('<','＜').replace('>','＞').replace('`','′')[:300]

def review(bundle,reports,view_only=False):
    require(not os.path.lexists(bundle) and reports,'需要新目录与至少一份报告')
    win.checked(bundle,missing=True)
    rows=[]; inputs=[]; roots=[]; external=[]
    for i,path in enumerate(reports,1):
        report=Path(path).absolute()
        a,root=paths(bundle,report)
        for other in roots:separate(root,other)
        roots.append(root)
        act.snapshot(a,root)
        g=a['safety']
        row=dict(project='P'+str(i),root=str(root),report=str(report),audit=digest(report/'audit.json'),
                 level=a['level'],hold=list(g['blocked']),groups={},related=g['related'])
        for n,where,why in g['related']:
            external.append((i,n,Path(where),why))
        if not (report/'plan.json').is_file():
            row['hold'].append('未完成独立验收及选项核查，仅列出')
        if not row['hold']:
            checked,source,tested=act.checked(report)
            plan=load(report/'plan.json')
            require(plan['root']==str(source) and plan['tested']==tested,'计划或验收变动')
            take=act.subset(checked,plan['review']['ids'])
            require(list(take)==[z['path'] for z in plan['items']],'计划条目不匹配')
            row['plan']=digest(report/'plan.json')
            row['impact']=plan['review']['impact'];row['recovery']=plan['review']['recovery']
            row['test']=plan['review']['test_result']
        else:plan=None
        rows.append(row);inputs.append((a,plan))
    for row in rows:
        for src,n,path,why in external:
            if src==int(row['project'][1:]):continue
            root=Path(row['root'])
            if path==root or root in path.parents:
                row['hold'].append('被 P'+str(src)+' 跨项目引用，保留并先复核')
                break
    results=[];keep=[];shown=[];notes=[];details=[]
    for row,(a,plan) in zip(rows,inputs):
        ident=row['project'];root=row['root']
        chosen={}
        if plan and not row['hold']:
            for x in plan['items']:
                chosen[x['path']]=x
            for suffix,kind in [('A','可再生候选'),('B','旧版候选')]:
                parts=[z for n,z in chosen.items() if a['files'][n]['state']==kind]
                if not parts:continue
                idx=ident+suffix
                ids=[z['id'] for z in parts]
                members=set(ids)
                needs=sorted({ident+('A' if a['files'][source]['state']=='可再生候选' else 'B')
                    for z in parts for source in z['refs'] if a['files'][source]['id'] not in members})
                group=dict(ids=ids,requires=needs,**amount(parts))
                row['groups'][idx]=group
                shown.append((idx,kind,group,row))
                for e in parts:
                    results.append([idx,e['id'],root,e['path'],e['bytes'],e['private'],str(e['refs']),str(e['why']),e['sha']])
        for n in sorted(set(a['files'])-set(chosen)):
            item=a['files'][n]
            keep.append([ident,root,n,item['state'],item['stamp'][2],item['via'],str(item['reasons'])])
        row['held_count']=len(a['files'])-len(chosen)
        current,old=notices.partition(a,'related')
        for scope,bucket in [('单列',current),('历史',old)]:
            for src,target,reason,ids in bucket:
                notes.append([ident,scope,src,target,reason,len(ids),','.join(map(str,ids))])
        details.extend([f"### {ident}　{line(root)}",f"保留等级 {row['level']}，保留或暂缓 {row['held_count']} 项，外部或待核线索 {len(row['related'])} 条。"])
        details.extend([act.capacity.rules(a),act.capacity.description(a,Path(row['report']))])
        details.append(notices.describe('关联线索',notices.stats(current,old)))
        details.append(notices.describe('扫描提示',notices.stats(*notices.partition(a,'notes'))))
        details.append('完整风险见原报告 summary.json 的 blocked。序号对应原报告 audit.json 中的 safety.related、notes、safety.blocked，均从 1 起。')
        if row['hold']:
            extra=[v for v in row['hold'] if v not in a['safety']['blocked']]
            details.append('整组暂缓。')
            details.extend('- '+line(v) for v in extra+notices.holds(a))
        else:
            details.extend([f"影响　{line(row['impact'])}",f"恢复　{line(row['recovery'])}",f"验收　{line(row['test'])}"])
        row['related_count']=len(row.pop('related'))
        for n,where,why,_ in current[:5]:details.append(f"- {line(n)} → {line(where)}（{line(why)}）")
        details.append('')
    safe=[idx for idx,_,v,_ in shown if idx.endswith('A') and not v['requires']]
    rec=[v for idx,_,v,_ in shown if idx in safe]
    lines=['# 清理预览 · 文件都在原位','']
    if view_only:
        lines.append('本单已锁定为只读。可以查看明细，不能用它移走文件。')
    elif safe:
        unknown=sum(v['unknown'] for v in rec)
        lines.append(f"**只移推荐项**　{sum(v['count'] for v in rec)} 项可重建文件，已知分配估算 {sum(v['private'] for v in rec)/1e6:.3f} MB。对应 {', '.join(safe)}。")
        if unknown: lines.append(f'另有 {unknown} 项分配空间未知。')
    if shown and not view_only:
        lines.append('回复“只移推荐项”或点名要移入同盘撤回区的组。旧版必须单独选中。没有合适的选项就保留。' if safe else '没有可独立移动的推荐项。只有明确选中的组才会移入同盘撤回区。')
        lines.append('仅限本次，可凭回执撤回整批。同盘撤回区中的文件移除后无法靠回执找回。')
    if safe and any(act.capacity.estimate(a['files'],a['policy'])['estimated_growth']>=sum(v['logical'] for v in row['groups'].values()) for row,(a,_) in zip(rows,inputs) if row['groups']):
        lines.append('**先看成本。** 部分项目的验证和报告预计不小于候选文件。若只为腾空间，建议跳过这些组。')
    lines+=['','原件、工程、未选项与待核项留在原位。','','| 组号 | 类别 | 文件 | 逻辑 MB | 分配估算 MB | 分配未知项 | 需同选 |','|---|---|---:|---:|---:|---:|---|']
    for idx,kind,v,row in shown:
        lines.append(f"| {idx} | {kind} | {v['count']} | {v['logical']/1e6:.3f} | {v['private']/1e6:.3f} | {v['unknown']} | {', '.join(v['requires']) or '无'} |")
    if not shown:lines.append('\n没有经核验的移动候选，不请求删除权限。')
    lines.extend(['','暂存不释放空间。此工具不提供永久删除。', '','[候选逐项清单](choices.csv) · [保留项](keep.csv) · [外部线索](related.csv)','']+details)
    bundle.mkdir(mode=0o700,parents=True)
    table(bundle/'choices.csv','组号|编号|项目|相对路径|字节|分配估计字节|引用者|依据|内容摘要',results)
    table(bundle/'keep.csv','项目号|根目录|路径|分类|字节|入口或上游|保护理由',keep)
    table(bundle/'related.csv','项目号|范围|示例入口|外部或未解析路径|处理|出现次数|关联序号',notes)
    (bundle/'review.md').write_text('\n'.join(lines),encoding='utf-8')
    manifest={'version':2,'bundle':str(bundle),'view_only':view_only,'recommended':safe,'created':act.time_now(),'projects':rows,
              'display':{n:digest(bundle/n) for n in ('choices.csv','keep.csv','related.csv','review.md')}}
    write(bundle/'review.json',manifest)
    print('仅预览。项目',len(rows),'选项',[k for k,_,_,_ in shown],'移入前待确认的清单摘要',digest(bundle/'review.json'))

def selected(bundle,token,groups):
    review=act.pin(bundle/'review.json',token)
    require(review.get('version')==2 and review.get('bundle')==str(bundle),'请重新预览，清单版本或位置不符')
    require(review.get('view_only') is False,'本单锁定为只读，不能移入')
    for fname in ('choices.csv','keep.csv','related.csv','review.md'):
        require(not (bundle/fname).is_symlink() and digest(bundle/fname)==review['display'][fname],'展示清单已变化')
    require(isinstance(groups,str) and groups,'当前只读，未指定本次选择')
    if groups=='recommended':
        codes=review['recommended']
        require(codes and codes==[key for row in review['projects'] if not row['hold']
                for key,v in row['groups'].items() if key.endswith('A') and not v['requires']],
                '无有效推荐组')
    else:codes=groups.split(',')
    valid={code for p in review['projects'] if not p['hold'] for code in p['groups']}
    require(len(codes)==len(set(codes)) and set(codes)<=valid and codes,'需逐组明确选择，不能包含未列出或暂缓的组')
    jobs=[]
    for row in review['projects']:
        chosen=[v for k,v in row['groups'].items() if k in codes]
        if not chosen:
            frozen,where=paths(bundle,Path(row['report']))
            require(str(where)==row['root'] and digest(Path(row['report'])/'audit.json')==row['audit'],'未选报告发生变化')
            act.snapshot(frozen,where)
            continue
        code=row['project']
        require(re.fullmatch('P[1-9][0-9]*',code) and not row['hold'],'错误的项目组')
        require(all(set(v['requires'])<=set(codes) for v in chosen),'存在未选中的依赖组，不自动扩选')
        report=Path(row['report'])
        audit,root=paths(bundle,report)
        require(str(root)==row['root'] and digest(report/'audit.json')==row['audit'],'已核查的工程改变')
        plan=act.pin(report/'plan.json',row['plan'])
        checked,source,tested=act.checked(report)
        require(tested==plan['tested'] and str(source)==plan['root'],'验收或源变动')
        ids=[x for v in chosen for x in v['ids']]
        take=act.subset(checked,ids)
        if groups=='recommended':
            require(all(v['state']=='可再生候选' for v in take.values()),'推荐项不能包含旧版')
        selected_ids=set(ids)
        items=[z for z in plan['items'] if z['id'] in selected_ids]
        require(list(take)==[e['path'] for e in items],'选择与原清单不符')
        plan.update(items=items,bytes=sum(z['bytes'] for z in items))
        plan['review']['ids']=ids
        jobs.append((code,report,plan,row['audit']))
    return jobs,codes

def apply(bundle,token,*,once=None):
    require(not os.path.lexists(bundle/'execution'),'已经启动过，请查回执')
    win.checked(bundle)
    jobs,codes=selected(bundle,token,once)
    require(jobs,'没有已确认的条目')
    # Catch cross-project busy files and non-local volumes before touching the first root.
    roots=[]
    candidates=[]
    for _,_,plan,_ in jobs:
        root=Path(plan['root'])
        act.hold_parent(root);roots.append(root)
        candidates.extend(root/relative(z['path']) for z in plan['items'])
    act.busy(candidates)
    base=bundle/'execution'
    base.mkdir(mode=0o700)
    created=[]
    for code,report,plan,ah in jobs:
        part=base/code;part.mkdir(mode=0o700)
        for name in ('audit.json','tested.json'):shutil.copyfile(report/name,part/name)
        require(digest(part/'audit.json')==ah and load(part/'tested.json')==plan['tested'],'复核失败')
        write(part/'plan.json',plan)
        created.append(dict(code=code,token=digest(part/'plan.json'),audit=ah,
                            hold=recovery.PREFIX+act.uuid.uuid4().hex))
    ticket=dict(review=token,once=once,bundle=str(bundle),groups=codes,projects=created,start=act.time_now(),before=space(roots))
    write(base/'selection.json',ticket)
    authorization=digest(base/'selection.json')
    print('本次子清单摘要（中断后恢复核对）',authorization,flush=True)
    receipts={}
    print('中断时运行 batch inspect，核对原始摘要和文件位置，不要重跑 move。',flush=True)
    for job in created:
        code=job['code'];part=base/code
        try:
            act.move(part,job['token'],authorization)
            receipts[code]=digest(part/'receipt.json')
        except Exception as e:
            print('本批停在',code,'请核对该组 batch.json 和移动日志，已完成',list(receipts),file=sys.stderr)
            raise
    act.pin(base/'selection.json',authorization)
    rec=dict(selection=authorization,receipts=receipts,finish=act.time_now(),after=space(roots))
    rec['holds']=[str(Path(load(base/j['code']/'plan.json')['root']).parent / load(base/j['code']/'batch.json')['directory']) for j in created]
    rec['free_delta_bytes']={k:v-ticket['before'][k] for k,v in rec['after'].items()}
    write(bundle/'receipt.json',rec)
    print('同盘暂存不释放空间。各卷可用空间实测变化（含其他写入）',rec['free_delta_bytes'])

    print('本批回执目录实测逻辑字节',act.capacity.usage(bundle),'。同盘移动释放 0 B。')
    print('本次结束，默认只读。仅移入同盘撤回区，可撤回本批。回执摘要',digest(bundle/'receipt.json'))

def verify_receipt(bundle,token,undo=False):
    win.checked(bundle)
    if undo:
        status,_=recovery.examine(bundle,receipt=token)
        if any(v['state'] in ('冲突','待人工核对','另存') or v.get('missing_directory') for v in status['items']):
            print(json.dumps(status,ensure_ascii=False,indent=2))
            raise ValueError('恢复位置冲突或资料不全，整批未动。检查全部冲突并确认分项恢复。')
    receipt=act.pin(bundle/'receipt.json',token)
    base=bundle/'execution'
    require(base.resolve(strict=True)==base,'执行目录异常')
    ticket=act.pin(base/'selection.json',receipt['selection'])
    act.pin(bundle/'review.json',ticket['review'])
    require(set(receipt['receipts'])=={e['code'] for e in ticket['projects']},'项目数量变化')
    ready=[];restore_jobs=[]
    for job in ticket['projects']:
        code=job['code']
        require(re.fullmatch('P[1-9][0-9]*',code),'无效项目编号')
        part=base/code;require(part.resolve(strict=True)==part,'子目录异常')
        rec=act.pin(part/'receipt.json',receipt['receipts'][code])
        plan=act.pin(part/'plan.json',job['token'])
        audit=act.pin(part/'audit.json',job['audit'])
        batch=rec['batch']
        require(batch==load(part/'batch.json') and batch['plan']==job['token'] and
                re.fullmatch('Arilien-Recovery-[0-9a-f]{32}',batch['directory']),'批次不符')
        trash=act.hold_parent(Path(plan['root']))/batch['directory']
        require(trash.resolve(strict=True)==trash,'目标异常')
        require(digest(part/'move.jsonl')==rec['log'],'移动日志已改变')
        names=[j['path'] for j in plan['items']]
        require(rec['count']==len(set(names))==len(names) and
                [json.loads(l)[1] for l in (part/'move.jsonl').read_text().splitlines()]==names,'实际移动明细不符')
        root=Path(plan['root'])
        require(root.resolve(strict=True)==root and audit['root']==plan['root'],'源路径改变')
        if undo:
            # A later unrelated edit or missing verification copy must not prevent recovery.
            tasks=act.restore_tasks(part,job['token'])
            ready.extend(p for p,q,z in tasks)
            if tasks:restore_jobs.append((part,job['token']))
            continue
        act.check_package(audit,root,Path(plan['tested']['package']))
        require(set(names)==set(act.subset(audit,plan['review']['ids'])),'快照不符')
        removed=set(names)
        kept={k:v['stamp'] for k,v in audit['files'].items() if k not in removed}
        require({n:stamp(p) for n,p,t in walk(root)}==kept,'移入后工程有变动，先复核')
        for z in plan['items']:
            require(not os.path.lexists(root/relative(z['path'])),'同名文件已出现')
            ready.append(act.check_item(trash,z,False))
    if ready:act.busy(ready)
    if undo:
        count=0
        for part,pin in reversed(restore_jobs):
            count+=act.restore(part,pin)
        print('撤回核对完成，本次恢复',count,'项。未覆盖现有文件。')
        return count
    print('回执逐项核验通过',len(ready),'项，未永久删除。需另行核对业务验收并取得明确授权。')
    return len(ready)

def main():
    ap=argparse.ArgumentParser(description='项目分组选择、同盘移入与只读回执复核')
    sub=ap.add_subparsers(dest='cmd',required=True)
    r=sub.add_parser('review');r.add_argument('bundle',type=Path);r.add_argument('reports',type=Path,nargs='+')
    r.add_argument('--view-only',action='store_true',help='锁定为只读清单')
    m=sub.add_parser('move',allow_abbrev=False);m.add_argument('bundle',type=Path)
    m.add_argument('--once',required=True,help='仅限当前清单。recommended 或本次明确同意的组号')
    m.add_argument('--confirmed-review-sha256',required=True)
    c=sub.add_parser('recheck');c.add_argument('bundle',type=Path);c.add_argument('--receipt-sha256',required=True)
    u=sub.add_parser('undo');u.add_argument('bundle',type=Path);u.add_argument('--receipt-sha256',required=True)
    recovery.parsers(sub)
    x=ap.parse_args()
    bundle=win.checked(x.bundle.absolute(),missing=True)
    require(bundle.resolve()==bundle,'清单目录路径不得含重定向')
    if x.cmd in ('inspect','recover'):return recovery.dispatch(bundle,x)
    if x.cmd=='review':review(bundle,x.reports,x.view_only)
    elif x.cmd=='move':apply(bundle,x.confirmed_review_sha256,once=x.once)
    else:verify_receipt(bundle,x.receipt_sha256,undo=x.cmd=='undo')

if __name__=='__main__':main()
