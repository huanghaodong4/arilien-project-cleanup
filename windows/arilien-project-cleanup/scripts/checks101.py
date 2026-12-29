"""Synthetic 1.0.1 recovery fixtures. No project argument or real Trash."""
import contextlib, io, os, py_compile, tempfile, sys
from pathlib import Path
from unittest.mock import patch
import actions as act, batch, monitor, cacheflow, recovery, capacity
from audit import digest, require, write, load, scan

def run():
    with tempfile.TemporaryDirectory(prefix='Arilien-ChecksTest-',
            dir=Path.home() if recovery.WINDOWS else None) as tmp:
        lab=Path(tmp).resolve()
        home=lab/'local-user';home.mkdir()
        trash=home/'.Trash';trash.mkdir()
        with contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            stack.enter_context(patch.object(monitor,'STATE',home/'data'))
            stack.enter_context(patch.object(monitor,'HOME',home))
            if not recovery.WINDOWS:
                stack.enter_context(patch.dict(os.environ,{'HOME':str(home),'CFFIXED_USER_HOME':str(home)}))
                require(act.trash_root()==trash,'测试废纸篓没有隔离')
            import quickchecks, checks103
            return scenario(home)+quickchecks.run(home)+checks103.run(home)

def scenario(home):
    checks=[]
    def ok(status,label):
        require(status,label)
        checks.append(label)
    def denied(label,fn,*args,**kwargs):
        try:fn(*args,**kwargs)
        except (OSError,ValueError):
            checks.append(label)
            return
        raise ValueError(label+' 未阻止')
    def build(name,large=False):
        root=home/name;root.mkdir()
        assets=root/'assets';assets.mkdir()
        (assets/'demo.mp4').write_bytes(b'\0\0\0\x18ftyp'+b'x'*(2**21 if large else 24))
        sources=[];caches=[]
        for i in range(3):
            d=root/str(i);d.mkdir()
            src=d/'sample.py'
            src.write_text('clip = "assets/demo.mp4"\nraise Exception("must not run")\n',encoding='utf-8')
            cache=Path(py_compile.compile(str(src),doraise=True,invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP))
            sources.append(src);caches.append(cache)
        if large:
            (root/'普通.txt').write_bytes(b'x'*(5*1024**2))
            (root/'编码.txt').write_bytes('旧编码 "assets/demo.mp4"'.encode('gb18030'))
        return root,sources,caches
    def ready(root):
        folder=cacheflow.preview(root,True)
        b=folder/'review'
        require((b/'review.json').exists(),'未生成可确认清单')
        return b
    def go(b):
        batch.apply(b,digest(b/'review.json'),once='recommended')
    root,sources,caches=build('项目 A',True)
    size=sum(p.stat().st_size for p in sources)
    b=ready(root)
    c=ready(root)
    for test in [b,c]:
        a=load(test.parent/'report/audit.json')
        ok(a['files']['assets/demo.mp4']['state']=='实需' and
           capacity.usage(test.parent/'independent')==size,'保留媒体依赖，验证副本只有匹配源码')
    ok(not a['safety']['blocked'] and not a['notes'],'5 MiB 普通文本和 GB18030 能核对')
    with patch.object(capacity.shutil,'disk_usage',return_value=type('D',(),{'free':1})()):
        denied('余量不足停止打包',act.package,b.parent/'report',home/'no-space')
    ok(not (home/'no-space').exists(),'未创建超预算副本')
    checksums=[digest(p) for p in caches]
    go(b)
    token=digest(b/'receipt.json')
    x,y,z=caches
    py_compile.compile(str(sources[0]),doraise=True,invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    y.write_bytes(b'new data')
    z.parent.rename(home/'saved-empty-cache-directory')
    info=recovery.inspect(b,receipt=token)
    ok(info['summary']=={'冲突':2,'已移':1} and
       sum(r.get('same',False) for r in info['items'])==1,'同内容新缓存、不同内容冲突及缺失目录一次展示')
    denied('默认撤回不部分执行',batch.verify_receipt,b,token,True)
    key=info['inspection_sha256']
    ok(recovery.recover(b,key,token,clear=True)==0 and not z.parent.exists(),'未选择补目录时保持原状')
    denied('错误检查摘要不能恢复',recovery.recover,b,'0'*64,token,clear=True,recreate=True)
    ok(recovery.recover(b,key,token,clear=True,recreate=True,aside=True)==2,'补建并恢复一项、另存一项')
    final=recovery.inspect(b,receipt=token)
    saved=Path(next(r['saved'] for r in final['items'] if r['state']=='另存'))
    ok(y.read_bytes()==b'new data' and digest(saved)==checksums[1] and digest(z)==checksums[2]
       and digest(x)==checksums[0] and final['summary']['冲突']==1,'新旧内容保留，余项可查')
    denied('旧检查摘要失效',recovery.recover,b,key,token,clear=True)
    ok(recovery.recover(b,final['inspection_sha256'],token,clear=True,aside=True)==0,'重复分项撤回不再移动')
    root2,_,original=build('中断样例')
    b2=ready(root2)
    with patch.object(act,'log_event',side_effect=OSError('simulate interrupted write')):
        denied('首个移动后日志写入中断',go,b2)
    sel=digest(b2/'execution/selection.json')
    before=capacity.usage(b2)
    status=recovery.inspect(b2,selection=sel)
    ok(status['summary']=={'已移':1,'未移或已恢复':2} and not (b2/'receipt.json').exists()
       and capacity.usage(b2)==before,'无总回执仍可只读核对')
    denied('不能用错误的执行前摘要恢复',recovery.recover,b2,status['inspection_sha256'],selection='f'*64,clear=True)
    ok(recovery.recover(b2,status['inspection_sha256'],selection=sel,clear=True)==1
       and all(x.is_file() for x in original),'中断后按原始摘要恢复')
    (b2/'execution/P1/plan.json').rename(home/'plan-backup.json')
    ok(recovery.inspect(b2,selection=sel)['summary']=={'待人工核对':1},'缺失原始分组计划仅报告')
    denied('中断后原批不得重放',go,b2)
    for n in ['剪辑.prproj','draft_content.json','unreadable.txt']:
        p=root2/n
        p.write_bytes(b'\0\xff')
        lab=cacheflow.preview(root2,True)
        ok(n in (lab/'预览.md').read_text(encoding='utf-8') and not (lab/'review').exists(),n+' 保护并标明文件')
        p.rename(home/n)
    ok(len(capacity.history(monitor.STATE/'reports'))>=6,'历史清单和未结批次可查')
    cfg=monitor.config()
    cfg['max_entries']=1
    ok(monitor.measure(root2,cfg)[1]=='entry_limit' and monitor.full_scan(root2)['status']=='complete',
       '限额导致扫描不完整，手动完整扫描可用')
    return checks
