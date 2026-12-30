"""Explicit self-check for the local Codex client and opt-in upgrade of known releases."""
import os, sys, json, uuid, hashlib, threading, tempfile, subprocess, shutil
from pathlib import Path
import integration as ui

LEGACY='e8a30a7a3f2834856bae386493bb67b21be8f56eef2a03aca300a6f8b49ed924'

V101=('15701f43b0fc4d4f7f272b7a06573a40dee5014982316af64677b8fb9497e718', '2878fff70d9286571739f5fe695eb2a9683f85d48b324cdb9ed1628912b8702f')

V102='dd733b9abd9c127c945beba5c5cbdd28093ac76dadd1ad946a33983df65b3176'

V103='1f39b18ddc60647769fd985aeac8d0e08a94542e8bf7767ce5391cafc7c8167f'

V110='c9df688d925363b20646da4334e7b244868f3168136bddff0a11fb42bd8dfae8'

V120='f202ac1e6252e5837f93a5c44308571a459248e47642694acb58368413debff6'

def fingerprint(files):
    keep={k:v for k,v in files.items() if k!='settings.json'}
    return hashlib.sha256(json.dumps(keep,sort_keys=True).encode()).hexdigest()

def rename(source,dest):
    if ui.WIN:
        os.rename(source,dest)
    else:
        import ctypes
        lib=ctypes.CDLL(None,use_errno=True)
        if lib.renamex_np(os.fsencode(source),os.fsencode(dest),4):
            raise OSError(ctypes.get_errno(),'目标冲突，未覆盖')

def upgrade(target,source,files,test):
    original=files(target) if target.is_dir() else {}
    key=fingerprint(original)
    if key not in (LEGACY,*V101,V102,V103,V110,V120):
        raise ValueError('仅支持从未改动程序文件的官方 1.0.0、1.0.1、1.0.2、1.0.3、1.1.0 或 1.2.0 升级，其他版本保持原样')
    settings=ui.guard(target/'settings.json')
    ui.read(settings)
    version='1.2.0' if key==V120 else '1.1.0' if key==V110 else '1.0.3' if key==V103 else '1.0.0' if key==LEGACY else '1.0.2' if key==V102 else '1.0.1'
    test()
    parent=target.parent.parent
    backup=ui.guard(parent/('arilien-backup-'+version+'-'+uuid.uuid4().hex[:12]))
    with tempfile.TemporaryDirectory(dir=parent,prefix='.arilien-upgrade-') as tmp:
        stage=Path(tmp)/target.name
        shutil.copytree(source,stage,ignore=shutil.ignore_patterns('__pycache__','.DS_Store'))
        shutil.copyfile(settings,stage/'settings.json')
        if fingerprint(files(stage))!=fingerprint(files(source)) or files(target)!=original:
            raise ValueError('版本或设置变化，取消升级')
        print('原安装备份路径',backup,flush=True)
        rename(target,backup)
        try:
            rename(stage,target)
        except Exception:
            if not os.path.lexists(target):rename(backup,target)
            raise
    print('程序已升级，沿用原设置。未修改触发器和历史报告。请重开客户端核对技能和触发器。')

def discover(base,target):
    """Request only skills/list over stdio, no turn or model invocation."""
    if not ui.guard(target/'SKILL.md').is_file():
        raise ValueError('没有找到安装文件')
    paths=[p for p in os.get_exec_path() if p and Path(p).is_absolute() and Path(p)!=Path.cwd()]
    exe=shutil.which('codex',path=os.pathsep.join(paths))
    if not exe or Path(exe).parent==Path.cwd():
        raise ValueError('未找到 Codex CLI。请重开目标客户端，在技能列表检查名称和路径。')
    env=dict(os.environ,CODEX_HOME=str(base))
    # An empty working directory keeps unrelated project skills out of this check.
    with tempfile.TemporaryDirectory() as tmp:
        directory=str(Path(tmp).resolve())
        child=subprocess.Popen([exe,'app-server'],cwd=directory,env=env,stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        timer=threading.Timer(15,child.kill)
        timer.daemon=True
        def send(**msg):
            child.stdin.write((json.dumps(msg)+'\n').encode())
            child.stdin.flush()
        try:
            timer.start()
            send(id=1,method='initialize',params=dict(clientInfo=dict(name='arilien_check',version='1.3.0')))
            for raw in child.stdout:
                msg=json.loads(raw)
                if msg.get('id')==1:
                    send(method='initialized',params={})
                    send(id=2,method='skills/list',params=dict(cwds=[directory],forceReload=True))
                if msg.get('id')!=2:continue
                found=[v for entry in msg.get('result',{}).get('data',[]) for v in entry['skills'] if v['name']==ui.NAME]
                if len(found)!=1 or not found[0]['enabled'] or Path(found[0]['path']).resolve()!=(target/'SKILL.md').resolve():
                    raise ValueError('新 CLI 会话未发现唯一且已启用的目标 Skill，请检查重复安装、路径和启用状态')
                print('Codex CLI 已发现并启用',found[0]['path'],'。未发送模型请求。桌面端请另开会话核对。')
                return
            raise ValueError('客户端未完成检查，技能加载状态未知')
        finally:
            timer.cancel()
            child.stdin.close()
            try:child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child.stdout.close()
