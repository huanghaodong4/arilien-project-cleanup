"""The shortcut checks cache provenance and compiles source. It never runs the project."""
from pathlib import Path
import datetime, uuid, importlib.util, struct, os
import audit as au
import capacity
from audit import require

def source_for(cache):
    if cache.parent.name!='__pycache__' or cache.suffix!='.pyc':
        return None
    try:
        src=Path(importlib.util.source_from_cache(str(cache)))
        if capacity.unsafe(src) or not src.is_file() or capacity.unsafe(cache):
            return None
        t=src.stat()
        with cache.open('rb') as f:
            head=f.read(16)
        if head[:4]!=importlib.util.MAGIC_NUMBER or len(head)!=16:
            return None
        flags,mtime,size=struct.unpack('<III',head[4:])
        if flags or mtime!=int(t.st_mtime)&0xffffffff or size!=t.st_size:
            return None
        return src
    except (OSError,ValueError,NotImplementedError):
        return None

def members(a):
    result={n:r for n,r in a['files'].items() if r['state']=='实需'}
    if not a['policy'].get('cache_only'):
        return result
    entries=set(a['policy']['entries'])
    require(entries and entries<=result.keys() and all(
        n.endswith('.py') and result[n]['kind']=='file' for n in entries),'缓存验证只能收集匹配的源码')
    return {n:result[n] for n in entries}

def compile_only(a,root,out):
    candidates=[n for n,r in a['files'].items() if r['state'].endswith('候选')]
    require(candidates and not a['safety']['blocked'],'工程存在未核实依赖或没有匹配缓存')
    for n in candidates:
        source=source_for(root/n)
        require(source and a['files'][n]['state']=='可再生候选','仅支持匹配的字节码 '+n)
        rel=source.relative_to(root).as_posix()
        require(rel in a['policy']['entries'] and a['files'][rel]['state']=='实需','源码入口不匹配')
        compile((out/rel).read_bytes(),rel,'exec',dont_inherit=True)
    return {'type':'cache','checks':len(candidates)}

def preview(source,prepare=False):
    import notices, screening
    if not prepare:return screening.preview(source)
    import actions as act, batch, monitor
    root=au.rootdir(Path(source))
    au.mg.validate_root(root)
    state=monitor.STATE/'reports'
    if hasattr(au,'win'):
        au.win.checked(state,missing=True)
        if prepare:au.win.fixed(root,ntfs=True)
    require(state.is_absolute() and state.resolve()==state,'报告目录不可重定向')
    au.separate(root,state)
    lab=state/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:10])
    lab.mkdir(mode=0o700,parents=True)
    r=lab/'report'; pol=lab/'policy.json'; b=lab/'review'; pack=lab/'independent'
    rules=dict(level='L3',entries={},rebuildable={},cache_only=True)
    for n,p,t in au.walk(root):
        if p.suffix!='.pyc' or t.st_nlink!=1 or not au.stat.S_ISREG(t.st_mode) or capacity.unsafe(p):continue
        src=source_for(p)
        if src and src.is_relative_to(root):
            rules['entries'][src.relative_to(root).as_posix()]='保留与字节码对应的 Python 源码'
            rules['rebuildable'][n]='同版本可重建的 Python 缓存'
    au.write(pol,rules)
    au.scan(root,r,pol,False)
    audit=au.load(r/'audit.json')
    files=audit['files']
    ids=[v['id'] for v in files.values() if v['state']=='可再生候选']
    show=['# 项目空间预览','','项目文件仍在原位。只读盘点会在项目外写报告。',str(root),'',
          '盘点 %d 项，初筛可重建缓存 %d 项。'%(len(files),len(ids)),
          capacity.rules(audit),capacity.description(audit,r),'','大文件仅供参考，不能凭大小清理。','']
    for n in sorted(files,key=lambda n:-files[n]['stamp'][2])[:12]:
        show.append('- %.2f MB　%s'%(files[n]['stamp'][2]/1e6,batch.line(n)))
    show+=['','[逐项清单](report/inventory.csv) · [关联线索](report/related.csv)']
    show+=['暂缓　'+batch.line(v) for v in notices.holds(audit)]
    current,old=notices.partition(audit,'notes')
    show.append(notices.describe('扫描提示',notices.stats(current,old)))
    show+=['核对　'+batch.line(audit['notes'][ids[0]-1]) for _,_,_,ids in current[:15]]
    if old or len(current)>15:show.append('[查看全部待核项](report/warnings.json)')
    outfile=lab/'预览.md'
    outfile.write_text('\n'.join(show),encoding='utf-8')
    print('\n'.join(show));print('报告',outfile)
    if prepare and ids and not audit['notes'] and not audit['safety']['blocked']:
        act.package(r,pack)
        act.verify(r,pack,['cache'])
        choice=lab/'selection.json'
        au.write(choice,dict(ids=ids,impact='下次加载可能重建缓存，仅限匹配源码的 Python 字节码',
            recovery='保留暂存文件和回执，按批次恢复',external_review='仅限匹配缓存，执行前另行核对跨项目依赖',
            test_result='独立源码已通过内存编译，未运行项目程序，不代表完整工程验收通过',warnings={},unresolved=[]))
        act.prep(r,choice)
        batch.review(b,[r])
        print('本次可确认清单',b/'review.md')
    else:
        print('没有可执行清单。')
    print('本次报告及副本实测逻辑字节',capacity.usage(lab),'。同盘移入预计释放 0 B。')
    return lab
