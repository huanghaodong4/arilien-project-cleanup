"""Entry point. Launch with -I -B -S -X utf8, no dependencies."""
import sys,os
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import winio as win

def preview(source,prepare=False):
    import datetime,uuid
    import actions as act, batch,monitor
    from audit import scan,walk,write,load,digest,separate
    root=win.guard_project(Path(source))
    if prepare:win.fixed(root,ntfs=True)
    state=win.checked(monitor.STATE/'reports',missing=True)
    separate(root,state)
    lab=state/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    lab.mkdir(mode=0o700,parents=True)
    r=lab/'report';pol=lab/'policy.json';b=lab/'review';pack=lab/'independent'
    rules=dict(level='L3',entries={},rebuildable={})
    for n,p,t in walk(root):
        if p.parent.name!='__pycache__' or p.suffix!='.pyc' or win.unsafe(t) or t.st_nlink!=1:continue
        src=act.source_for(p)
        if src and src.is_relative_to(root):
            rules['entries'][src.relative_to(root).as_posix()]='保留与字节码对应的 Python 源码'
            rules['rebuildable'][n]='同版本可重建的 Python 缓存'
    write(pol,rules)
    scan(root,r,pol,False)
    audit=load(r/'audit.json')
    files=audit['files']
    top=sorted(files,key=lambda n:-files[n]['stamp'][2])[:12]
    ids=[v['id'] for v in files.values() if v['state']=='可再生候选']
    show=['# 项目空间预览','','所有项目文件仍在原位。没有执行移动。',str(root),'',
          f"盘点 {len(files)} 项，逻辑大小合计 {sum(v['stamp'][2] for v in files.values() if v['kind']=='file')/1e9:.3f} GB。",
          f'初筛可重建缓存 {len(ids)} 项。其他文件保留，继续编辑所需的原片和资料不自动移走。',
          '','占用较大的文件仅供了解容量，不能凭大小清理。','']
    show.extend('- %.2f MB　%s'%(files[n]['stamp'][2]/1e6,batch.line(n)) for n in top)
    show+=['','[逐项清单](report/inventory.csv) · [关联线索](report/related.csv)']
    if audit['safety']['blocked']:show+=['','本次暂缓。'+'。'.join(audit['safety']['blocked'])]
    if audit['notes']:show+=['',f"有 {len(audit['notes'])} 条警告需要先核对。"]
    outfile=lab/'预览.md'
    outfile.write_text('\n'.join(show),encoding='utf-8')
    print('\n'.join(show));print('报告',outfile)
    if prepare and ids and not audit['notes'] and not audit['safety']['blocked']:
        act.package(r,pack)
        act.verify(r,pack,['cache'])
        choice=lab/'selection.json'
        write(choice,dict(ids=ids,impact='下次加载可能重建缓存，仅限匹配源码的 Python 字节码',
            recovery='保留撤回区和回执，按批次恢复',external_review='仅限源码仍在的运行时缓存。执行前须另行核对跨项目调用。',
            test_result='独立源码已通过内存编译，未运行项目程序',warnings={},unresolved=[]))
        act.prep(r,choice)
        batch.review(b,[r])
        print('本次可确认清单',b/'review.md')
    elif not prepare:print('此预览不能执行移动。')
    else:print('没有可直接确认的推荐组。')
    return lab

def main():
    win.windows()
    if len(sys.argv)<2:raise ValueError('请选择 preview、ready、project、batch、monitor 或 selftest')
    action=sys.argv.pop(1)
    if action in ('preview','ready'):
        if len(sys.argv)!=2:raise ValueError('请提供一个项目绝对路径。')
        source=sys.argv[1]
        if source=='--ask' and action=='preview':source=input('项目完整路径 > ').strip().strip('"')
        preview(source,action=='ready')
    elif action=='selftest':
        import selftest
        selftest.main()
    elif action=='monitor':
        import monitor
        monitor.entry()
    elif action=='project':
        import project
        project.main()
    elif action=='batch':
        import batch
        batch.main()
    else:raise ValueError('不支持该操作')

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,RuntimeError,SyntaxError) as e:
        print('已停止。若移动曾开始，请先核查执行日志。',e,file=sys.stderr)
        sys.exit(1)
