"""Read actual files first. Never resume a move. Recovery requires fresh, scoped consent."""
import json, os, re, hashlib, stat, uuid
from pathlib import Path
from collections import Counter
import actions as act
from audit import require, relative, digest, load, stamp, rootdir, write
import capacity

WINDOWS=hasattr(act,'win')
PREFIX='Arilien-Recovery-' if WINDOWS else 'ProjectCleanup-'
ERRORS=(ValueError, KeyError, OSError, TypeError, RuntimeError, IndexError)

def safe(path,missing=False):
    if WINDOWS:
        act.win.checked(path,missing=missing,recovery=True)
    if path.resolve(strict=not missing)!=path:
        raise ValueError('路径发生重定向')
    return path

def regular(path):
    safe(path)
    s=path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink==1,'记录不是独立文件')
    return path

def ident(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def dest_path(root,name):
    require(re.fullmatch(PREFIX+'[0-9a-f]{32}',name),'暂存区名称异常')
    base=act.hold_parent(root) if WINDOWS else act.trash_root()
    folder=safe(base/name,True)
    require(root.stat().st_dev==base.stat().st_dev,'暂存区不在同一卷')
    if os.path.lexists(folder):
        require(folder.is_dir() and folder.stat().st_dev==base.stat().st_dev,'暂存区异常')
    return folder

def parent_valid(base,p):
    safe(p,True)
    q=base
    for part in p.parent.relative_to(base).parts:
        q=q/part
        if not os.path.lexists(q):
            return False
        require(q.is_dir() and not capacity.unsafe(q) and q.stat().st_dev==base.stat().st_dev,
                '目录跨盘、重定向或被替换')
    return True

def classify(root,dest,z,short):
    n=relative(z['path'])
    src=root/n
    held=dest/n
    aside=src.with_name('arilien-'+short+'-'+str(z['id'])+'.recovered')
    exists=parent_valid(root,src)
    parent_valid(dest,held)
    # Do not read a same-name symlink, junction or placeholder.
    if not os.path.lexists(held):
        if os.path.lexists(aside):
            regular(aside)
            if stamp(aside)[:6]==z['stamp'][:6] and digest(aside)==z['sha']:
                return dict(state='另存',saved=str(aside))
        act.check_item(root,z,False)
        return dict(state='未移或已恢复')
    act.check_item(dest,z,False)
    if os.path.lexists(src):
        regular(src)
        current=stamp(src)
        same=current[2]==z['bytes'] and digest(src)==z['sha']
        require(stamp(src)==current,'同名文件发生变化')
        return dict(state='冲突',same=same,new_stamp=current,
                    suggestion='保留原位新文件和暂存旧件' if same else '保留新文件，可将旧件另存',
                    alternate=str(aside),occupied=os.path.lexists(aside))
    return dict(state='已移',missing_directory=not exists)

def examine(bundle,receipt=None,selection=None):
    """A missing or untrusted record never grants permission to move a file."""
    rows=[];work=[];warnings=[]
    def add(code,why):
        rows.append(dict(group=code,state='待人工核对',reason=str(why)[:420]))
    trusted=False
    try:
        safe(bundle)
        base=safe(bundle/'execution')
        require(not (receipt and selection),'只能指定一种原始摘要')
        all_receipts=None
        if receipt:
            rec=act.pin(regular(bundle/'receipt.json'),receipt)
            selection=rec['selection']
            all_receipts=rec['receipts']
        f=regular(base/'selection.json')
        ticket=act.pin(f,selection) if selection else load(f)
        require(ticket['bundle']==str(bundle) and ticket['once'],'批次路径异常')
        review=act.pin(regular(bundle/'review.json'),ticket['review'])
        require(review['bundle']==str(bundle) and review['view_only'] is False,'原始清单不符')
        codes=[j['code'] for j in ticket['projects']]
        require(codes and len(codes)==len(set(codes)),'重复项目')
        if all_receipts is not None:require(set(codes)==set(all_receipts),'回执项目不符')
        trusted=bool(selection)
        for job in ticket['projects']:
            code=job['code']
            try:
                require(re.fullmatch('P[1-9][0-9]*',code),'项目编号异常')
                part=safe(base/code)
                plan=act.pin(regular(part/'plan.json'),job['token'])
                audit=act.pin(regular(part/'audit.json'),job['audit'])
                require(audit['root']==plan['root'],'源目录不符')
                root=rootdir(plan['root'])
                require(str(root)==plan['root'],'源路径变动')
                name=job.get('hold')
                if all_receipts is not None:
                    sub=act.pin(regular(part/'receipt.json'),all_receipts[code])
                    require(sub['batch']==load(regular(part/'batch.json')) and
                            sub['log']==digest(regular(part/'move.jsonl')),'分组记录不符')
                    if name is None:name=sub['batch']['directory']
                if name is None and os.path.lexists(part/'batch.json'):
                    name=load(regular(part/'batch.json'))['directory']
                    if not receipt:
                        trusted=False
                        warnings.append('旧版本中断记录缺少已绑定的暂存位置，只能只读核对')
                require(name,'缺少可核对的暂存位置')
                dest=dest_path(root,name)
                if os.path.lexists(part/'batch.json'):
                    block=load(regular(part/'batch.json'))
                    require(block['plan']==job['token'] and block['directory']==name,'暂存位置不符')
                elif dest.exists():
                    raise ValueError('已建立暂存区却缺少批次记录')
                for z in plan['items']:
                    row=dict(group=code,path=z['path'],root=str(root),hold=str(dest))
                    try:
                        row.update(classify(root,dest,z,job['token'][:16]))
                        work.append((row,root,dest,z))
                    except ERRORS as exc:
                        row.update(state='待人工核对',reason=str(exc)[:420])
                    rows.append(row)
            except ERRORS as exc:
                add(code,exc)
    except ERRORS as exc:
        trusted=False
        add('批次',exc)
    complete=os.path.lexists(bundle/'receipt.json')
    if not trusted:warnings.append('只读检查。请保留原始资料，缺少可信回执或执行前摘要时不能自动恢复。')
    data=dict(bundle=str(bundle),receipt_present=complete,verified_receipt=bool(trusted and receipt),
              summary=dict(Counter(x['state'] for x in rows)),items=rows,warnings=warnings,
              authorized_evidence=trusted,selection=selection)
    data['inspection_sha256']=ident(data)
    return data,work

def inspect(bundle,receipt=None,selection=None):
    data,_=examine(bundle,receipt,selection)
    print(json.dumps(data,ensure_ascii=False,indent=2))
    return data

def recover(bundle,inspection,receipt=None,selection=None,*,clear=False,recreate=False,aside=False):
    data,work=examine(bundle,receipt,selection)
    require(data['authorized_evidence'] and inspection==data['inspection_sha256'],
            '缺少原始摘要或文件状态已改变，请重新只读检查')
    require(clear or aside,'请明确是否恢复无冲突项或另存不同内容的旧件')
    require(not recreate or clear,'补建目录只能随无冲突项恢复')
    jobs=[]
    for row,root,dest,z in work:
        path=root/relative(z['path'])
        if row['state']=='已移' and clear and (recreate or not row['missing_directory']):
            jobs.append((row,root,dest,z,path))
        elif row['state']=='冲突' and aside and not row['same'] and not row['occupied']:
            jobs.append((row,root,dest,z,Path(row['alternate'])))
    if not jobs:
        print('没有符合本次条件的文件，未移动。')
        return 0
    act.busy([dest/z['path'] for _,root,dest,z,q in jobs])
    # A durable intent exists before the first rename, even if the drive fills mid-batch.
    journal=bundle/('recovery-'+uuid.uuid4().hex)
    journal.mkdir(mode=0o700)
    write(journal/'before.json',dict(inspection=data,targets=[str(q) for _,_,_,_,q in jobs]))
    count=0
    with (journal/'log.jsonl').open('x',encoding='utf-8') as log:
        for row,root,dest,z,q in jobs:
            p=act.check_item(dest,z,False)
            present=parent_valid(root,q)
            require(present or (recreate and row.get('missing_directory')),'需要确认补建目录')
            require(not os.path.lexists(q),'恢复位置冲突')
            if row['state']=='冲突':
                require(stamp(regular(root/z['path']))==row['new_stamp'],'原位文件发生变化')
            act.relocate(p,q,z,False)
            require(digest(regular(q))==z['sha'] and stamp(q)[:6]==z['stamp'][:6],'恢复后内容异常')
            act.log_event(log,str(q))
            count+=1
    result,_=examine(bundle,receipt,selection)
    write(journal/'after.json',result)
    print('本次恢复或另存',count,'项。复核结果',result['summary'],'详细记录',journal)
    return count

def parsers(sub):
    for name in ('inspect','recover'):
        p=sub.add_parser(name,allow_abbrev=False)
        p.add_argument('bundle',type=Path)
        g=p.add_mutually_exclusive_group(required=name=='recover')
        g.add_argument('--receipt-sha256')
        g.add_argument('--selection-sha256')
        if name=='recover':
            p.add_argument('--inspection-sha256',required=True)
            p.add_argument('--restore-clear',action='store_true')
            p.add_argument('--recreate-dirs',action='store_true')
            p.add_argument('--save-conflicts-aside',action='store_true')

def dispatch(bundle,x):
    if x.cmd=='inspect':
        return inspect(bundle,x.receipt_sha256,x.selection_sha256)
    return recover(bundle,x.inspection_sha256,x.receipt_sha256,x.selection_sha256,
                   clear=x.restore_clear,recreate=x.recreate_dirs,aside=x.save_conflicts_aside)
