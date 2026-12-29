"""Offline per-user installation. No shelling out, no trust changes."""
import os,sys,json,shutil,uuid,hashlib,tempfile
from pathlib import Path
SOURCE=Path(__file__).resolve().parent/'arilien-project-cleanup'
sys.path.insert(0,str(SOURCE/'scripts'))
import winio as win
from winio import must
import selftest

def files(folder):
    result={}
    for d,ds,fs in os.walk(folder,onerror=lambda e: (_ for _ in ()).throw(e)):
        for n in ds+fs:
            p=Path(d)/n
            must(not win.unsafe(p.lstat()),'安装目录中发现重定向')
            if p.is_file():result[p.relative_to(folder).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    return result

def merge(doc,cmd,enabled):
    hooks=doc.setdefault('hooks',{})
    must(isinstance(hooks,dict),'hooks 格式不兼容')
    changed=False
    for event in ('UserPromptSubmit','Stop'):
        rows=hooks.setdefault(event,[]) if enabled else hooks.get(event,[])
        must(isinstance(rows,list),'事件配置格式不兼容')
        mine={'hooks':[{'type':'command','command':cmd,'timeout':5}]}
        variants=[{'hooks':[dict(mine['hooks'][0],command=prefix+cmd[cmd.index(' -I '):])]} for prefix in ('py.exe -3','python.exe')]
        if enabled:
            if any(item in rows for item in variants):continue
            existing=[v for row in rows for v in row.get('hooks',[]) if v.get('command')==cmd]
            if not existing:
                rows.append(mine);changed=True
        else:
            for item in variants:
                if item in rows:rows.remove(item);changed=True
    return changed

def hooks(base,target,enabled):
    runner=win.checked(target/'scripts/run.py')
    must(not any(c in str(runner) for c in '&|%!"$^\r\n`<>'),'安装路径含命令行特殊字符，监控未改动')
    prefix='py.exe -3' if shutil.which('py.exe') else 'python.exe'
    cmd=prefix+' -I -B -S -X utf8 "'+str(runner)+'" monitor hook'
    path=win.checked(base/'hooks.json',missing=True)
    if path.exists():must(path.is_file() and path.stat().st_nlink==1,'拒绝写入链接配置')
    old=path.read_bytes() if path.exists() else None
    doc=json.loads(old.decode('utf-8-sig')) if old is not None else {}
    must(isinstance(doc,dict),'hooks.json 格式错误')
    if not merge(doc,cmd,enabled):
        print('无须修改监控配置。');return
    if old is not None:
        copy=base/('hooks.before-arilien-'+uuid.uuid4().hex[:12]+'.json.bak')
        with copy.open('xb') as f:f.write(old)
        print('原配置备份',copy)
    with tempfile.NamedTemporaryFile('w',dir=base,delete=False,encoding='utf-8') as f:
        json.dump(doc,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
    must((path.read_bytes() if path.exists() else None)==old,'配置已变动，请复核')
    if old is None:os.rename(f.name,path)
    else:os.replace(f.name,path)
    print('已添加两个可选触发器。请自行在 Codex 审核，信任后再看实际记录。' if enabled else '已移走本工具的两条触发器，历史台账保留。')

def install(base,op):
    base=win.checked(base,missing=True)
    target=win.checked(base/'skills'/SOURCE.name,missing=True)
    if op in ('enable','disable'):
        must(target.is_dir(),'请先完成安装')
        if op=='enable':
            left,right=files(SOURCE),files(target)
            for table in (left,right):table.pop('settings.json',None)
            must(left==right,'已安装版本与此包不同，请先核对')
        hooks(base,target,op=='enable')
        return
    must(op=='install','未知操作')
    print('开始本机隔离自测。测试文件仅写入用户目录下新建的临时项目。')
    selftest.main()
    if target.exists():
        must(files(target)==files(SOURCE),'已有同名 Skill，未覆盖。请先核对已有版本。')
        print('已安装同一版本。');return
    target.parent.mkdir(parents=True,exist_ok=True)
    temp=target.parent/('arilien-install-'+uuid.uuid4().hex)
    original=files(SOURCE)
    shutil.copytree(SOURCE,temp)
    must(files(temp)==original,'复制验证失败')
    os.rename(temp,target)
    print('安装完成',target,'。新开 Codex 会话使用。监控默认未开启。')

if __name__=='__main__':
    try:
        win.windows()
        install(Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex'),sys.argv[1])
    except Exception as exc:
        print('已停止，未继续覆盖配置。',exc,file=sys.stderr);sys.exit(1)
