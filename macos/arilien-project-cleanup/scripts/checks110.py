"""Synthetic lifecycle, attribution and ranking tests. No real project or user ledger."""
import json, os, tempfile, time
from pathlib import Path
from unittest.mock import patch
import journal as jr
import monitor, recommend as rec

def run():
    results=[]
    def check(ok,name):
        if not ok:raise AssertionError(name)
        results.append(name)
    def reject(name,fn,*args):
        try:fn(*args)
        except (OSError,ValueError):
            results.append(name)
            return
        raise AssertionError(name)
    with tempfile.TemporaryDirectory(prefix='Arilien-Files-',dir=Path.home() if jr.ui.WIN else None) as tmp:
        lab=Path(tmp).resolve()
        root=lab/'中文 项目';root.mkdir()
        state=lab/'state'
        cfg=monitor.config().copy()
        cfg.update(enabled=True,notify=False,track_outputs=True,suggest_receipt=True,scan_budget_ms=1000,max_entries=40000)
        def write(rel,body='data'):
            f=root/rel
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_text(body,encoding='utf-8')
            return f
        def hook(event,sid='test-session',settings=None):
            extras={}
            info=dict(cwd=str(root),session_id=sid,hook_event_name=event,prompt='private-message')
            with patch.object(monitor,'project_path',return_value=root), patch.object(monitor,'HOME',lab):
                monitor.record(info,settings or cfg,state,extra=extras)
            return extras
        def rows():
            return {i['path']:i for i in rec.inspect(root,state=state,inventory=True)['items']}
        def turn_start(*a,**kw):return hook('UserPromptSubmit',*a,**kw)
        def stop(*a,**kw):return hook('Stop',*a,**kw)
        def recs(refs=False,policy=None):
            return {g['path']:g for g in rec.inspect(root,policy,refs,state)['groups']}
        original=write('assets/source.mov','secret-content')
        write('run.py','pass')
        write('work/already.bin')
        turn_start(settings=dict(cfg,enabled=False))
        check(not state.exists(),'关闭不写入')
        extra=turn_start()
        check(extra.get('hookSpecificOutput',{}).get('hookEventName')=='UserPromptSubmit','开始时记录基线')
        write('work/generated.bin','result')
        write('work/preview/foo.png','preview-bytes')
        write('.env','NEVER_RECORD')
        write('work/already.bin','changed')
        reject('拒绝把旧件声明为新增',jr.declare,root,state,['work/already.bin'],'cache',None,[])
        reject('拒绝越界',jr.declare,root,state,['../state/ledger.json'],'cache',None,[])
        reject('拒绝跨会话',jr.declare,root,state,['work/generated.bin'],'working',None,[],'other')
        jr.declare(root,state,['work/generated.bin'],'working','run.py',['assets/source.mov'])
        stop()
        r=rows()
        check(set(r)=={'work/generated.bin','work/already.bin','work/preview/foo.png'},'只记变化，不读私密文件')
        check(r['work/generated.bin']['evidence'] and r['work/generated.bin']['recipe']=='run.py','关联声明和重建输入')
        check(not r['work/preview/foo.png']['declared'] and r['work/preview/foo.png']['role']=='preview','同轮新增不冒充生成声明')
        check(r['work/already.bin']['changed'],'已有文件修改保护')
        data=jr.location(root,state).read_text(encoding='utf-8')
        check(not any(s in data for s in ('private-message','secret-content','NEVER_RECORD','generated.bin','test-session')),'文件台账不存原始路径或内容')
        check(recs()['work/generated.bin']['tier']=='standard','重建依据仅供复核')
        write('run.py','print(1)')
        check(not rows()['work/generated.bin']['evidence'] and 'work/generated.bin' not in recs(),'重建脚本改动即失效')
        write('work/generated.bin','user replacement')
        check(rows()['work/generated.bin']['changed'] and not rows()['work/generated.bin']['declared'],'外部修改不沿用旧声明')
        stop()
        check(jr.read(root,state)['status']=='unpaired','重复结束不会制造事件')
        turn_start('a');turn_start('b');write('work/race.dat');stop('b');stop('a')
        check('work/race.dat' not in rows(),'交叉会话不归因')
        turn_start(settings=dict(cfg,max_entries=1));write('work/no-baseline.dat');stop()
        check('work/no-baseline.dat' not in rows(),'超限不当空基线')
        write('work/pet-video-assets/wake/001.png')
        write('work/qa/site-only.zip')
        write('work/temp/quit.blend')
        write('outputs/node_modules/.cache/webpack/should.pack')
        write('assets/__pycache__/guard.pyc')
        write('node_modules/.cache/webpack/foo/raw.mov')
        write('node_modules/.cache/webpack/foo/0.pack','w'*8192)
        write('work/tool/_cacache/content-v2/sha512/00/11/'+'a'*64,'x'*100)
        write('node_modules/lib/readme.txt')
        for i in range(10):
            write('work/guide/frames/wish/%03d.png'%i)
            write('work/reel/orbit/%03d.png'%i)
        write('work/run.cjs','const a="frames/"; const b="orbit";')
        before={p:p.stat().st_mtime_ns for p in root.rglob('*')}
        g=recs(True)
        check(g['node_modules/.cache/webpack']['count']==1 and g['work/tool/_cacache']['tier']=='light','缓存格式和排除范围')
        check(g['work/pet-video-assets']['tier']=='hold' and g['work/qa/site-only.zip']['tier']=='hold' and
              g['work/temp/quit.blend']['tier']=='hold','动作原画、归档及恢复件不推荐')
        check(all(g[n]['tier']=='hold' and g[n]['references'] for n in ['work/reel/orbit','work/guide/frames/wish']),'直接与父目录脚本引用')
        check(g['node_modules']['tier']=='hold','未归档保留工具依赖')
        policy=lab/'rules.json'
        policy.write_text(json.dumps({'level':'L3','protect':{'node_modules':'user'}}))
        check(recs(policy=policy)['node_modules/.cache/webpack']['tier']=='hold','已有保护规则优先')
        with jr.edit(root,state) as d:d['stage']='archived'
        check(recs()['node_modules']['tier']=='deep','归档只进入深度复核')
        check(before=={p:p.stat().st_mtime_ns for p in root.rglob('*')} and original.read_text()=='secret-content','推荐无项目写入')
        turn_start()
        check(all(i['tier']=='hold' for i in recs().values()),'活跃任务全部暂缓')
        write('outputs/new.txt')
        stop()
        check(jr.read(root,state)['stage']=='working','新增产物回到制作中')
        with jr.edit(root,state) as d:
            for row in d['items'].values():row['time']=0
        check(not rows(),'过期记录不复用')
        reject('台账目录拒绝作为项目',rec.inspect,Path.home()/'.codex')
    return results
