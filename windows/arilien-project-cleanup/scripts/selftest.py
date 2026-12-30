"""Synthetic files only. Never accepts project paths or raw user input."""
import contextlib,io,json,os,sys,tempfile,py_compile,shutil
from pathlib import Path
import winio as win
import batch as bt, actions as act, monitor
from audit import load,write,digest,require,relative,scan
checks=[]
def check(value,label):
    require(value,'失败 '+label)
    checks.append(label)

def fails(label,fn,*args,**kw):
    try:fn(*args,**kw)
    except (OSError,ValueError):
        checks.append(label);return
    raise RuntimeError('缺少拦截 '+label)

def new(root,rep,pack):
    root.mkdir()
    src=root/'课堂 笔记.py'
    src.write_text("title = '不会执行的样例'\n",encoding='utf-8')
    cache=Path(py_compile.compile(str(src),doraise=True,invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP))
    raw=root/'素材';raw.mkdir()
    (raw/'镜头.mov').write_bytes(b'\0\0\0\x18ftyp'+b'x'*64)
    (root/'改名.dat').write_bytes(b'RIFF'+b'x'*40)
    (root/'记录.txt').write_text('"素材\\\\镜头.mov"',encoding='utf-8')
    name=cache.relative_to(root).as_posix()
    policy=rep.with_suffix('.policy.json')
    write(policy,dict(level='L3',entries={src.name:'源码','记录.txt':'引用入口'},
          rebuildable={name:'Python 缓存','改名.dat':'文件头保护测试','素材':'源件保护测试'}))
    scan(root,rep,policy,False)
    audit=load(rep/'audit.json')
    check(not audit['safety']['blocked'] and audit['files']['改名.dat']['state']=='保护'
          and audit['files']['素材/镜头.mov']['state']=='实需','引用、原片、改扩展名的音频受保护')
    act.package(rep,pack)
    act.verify(rep,pack,['cache'])
    select=rep.with_suffix('.selection.json')
    write(select,dict(ids=[audit['files'][name]['id']],impact='仅合成缓存',
        recovery='凭回执撤回',external_review='隔离样例',test_result='源码重新编译通过',
        unresolved=[],warnings={str(i):'已检查样例' for i in range(len(audit['notes']))}))
    act.prep(rep,select)
    return cache,digest(cache)

def scenario(lab):
    p,q=lab/'工程 甲',lab/'工程 乙'
    r,s=lab/'报告一',lab/'报告二'
    x,dx=new(p,r,lab/'包一');y,dy=new(q,s,lab/'包二')
    for part in ['../x','C:relative','NUL.txt','bad:stream','name.','x\\..\\y','//server/a']:
        fails('拒绝路径 '+part,relative,part)
    cfg=monitor.config()
    info=dict(hook_event_name='UserPromptSubmit',cwd=str(p),prompt='TEST-DATA-NOT-TO-LOG')
    state=lab/'test-state'
    monitor.record(info,cfg,state)
    info['hook_event_name']='Stop'
    monitor.record(info,cfg,state)
    data=monitor.load_state(state/'ledger.json')
    check(data['projects'] and 'TEST-DATA-NOT-TO-LOG' not in str(data),'监控能记录项目且不记提示词')
    tmpstate=dict(version=1,projects={},sessions={},alerts={})
    cfg['notify']=True
    first=monitor.observe(tmpstate,cfg,info,1800000000,None,1,1,None)
    later=monitor.observe(tmpstate,cfg,info,1800000001,None,1,1,None)
    check(first and not later,'连续低空间提醒去重')
    lock=lab/'只看';bt.review(lock,[r,s],True)
    fails('只读清单不能移入',bt.apply,lock,digest(lock/'review.json'),once='recommended')
    bundle=lab/'操作';bt.review(bundle,[r,s])
    h=digest(bundle/'review.json')
    fails('无本次选择',bt.apply,bundle,h)
    fails('清单摘要错误',bt.apply,bundle,'1'*64,once='recommended')
    with y.open('rb'):fails('第二组在用，整批不动',bt.apply,bundle,h,once='recommended')
    check(x.is_file() and y.is_file() and not (bundle/'execution').exists(),'占用时未移动')
    bt.apply(bundle,h,once='recommended')
    receipt=digest(bundle/'receipt.json')
    check(not x.exists() and not y.exists() and bt.verify_receipt(bundle,receipt)==2,'整批移入，回执核验')
    fails('阻止重放',bt.apply,bundle,h,once='recommended')
    y.write_bytes(b'new work')
    fails('同名文件阻止整批恢复',bt.verify_receipt,bundle,receipt,True)
    check(not x.exists() and y.read_bytes()==b'new work','无覆盖无部分恢复')
    y.rename(lab/'模拟新文件')
    check(bt.verify_receipt(bundle,receipt,True)==2 and digest(x)==dx and digest(y)==dy,'恢复后内容一致')
    check(bt.verify_receipt(bundle,receipt,True)==0,'再次撤回保持原状')
    extra=lab/'有疑问的项目';extra.mkdir()
    (extra/'draft_content.json').write_text('{"clip":"Z:/Missing/old.mov"}',encoding='utf-8')
    write(lab/'other.policy',{'level':'L3'})
    scan(extra,lab/'extra-report',lab/'other.policy',False)
    check(load(lab/'extra-report/summary.json')['blocked'],'不透明工程或断链时暂缓')

def run(parent):
    checks.clear()
    with tempfile.TemporaryDirectory(dir=parent,prefix='Arilien-Test-') as tmp:
        with contextlib.redirect_stdout(io.StringIO()):scenario(Path(tmp).resolve())
    import checks101, checks110, checks120, checks130
    return list(checks)+checks101.run()+checks110.run()+checks120.run()+checks130.run()

def main():
    win.windows()
    result=run(Path.home())
    print('通过',len(result),'项临时测试。未操作现有项目。')
    for label in result:print('  OK',label)
