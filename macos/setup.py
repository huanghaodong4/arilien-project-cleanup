"""Offline macOS installer for the current user only. No access to real project files."""
import argparse, datetime, hashlib, json, os, shlex, shutil, stat, subprocess, sys, tempfile, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'arilien-project-cleanup'
BASE = Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex').expanduser()
TARGET = BASE/'skills'/SOURCE.name

def check(ok, reason):
    if not ok:
        raise ValueError(reason)

def local(path):
    check(path.is_absolute() and path.resolve()==path and not path.is_symlink(), '目录不能通过链接重定向')
    return path

def manifest(folder):
    local(folder)
    files={}
    for path in folder.rglob('*'):
        if '__pycache__' in path.parts or path.name=='.DS_Store':
            continue
        check(not path.is_symlink(), '不读取链接 '+str(path))
        if not path.is_dir():
            check(path.is_file(), '存在特殊文件')
            files[path.relative_to(folder).as_posix()]=hashlib.sha256(path.read_bytes()).hexdigest()
    return files

def test():
    print('正在临时目录测试，使用模拟废纸篓。',flush=True)
    subprocess.run([sys.executable,'-I','-B','-S',str(HERE/'selftest.py')],check=True,timeout=120)

def install():
    local(TARGET)
    src=manifest(SOURCE)
    if TARGET.exists():
        check(TARGET.is_dir() and manifest(TARGET)==src, '已有不同版本，已保留原文件。请先核对版本和设置。')
        print('已是相同版本，保留当前设置。')
        return
    test()
    TARGET.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.arilien-',dir=TARGET.parent) as tmp:
        stage=Path(tmp)/SOURCE.name
        shutil.copytree(SOURCE,stage,ignore=shutil.ignore_patterns('__pycache__','.DS_Store'))
        check(manifest(stage)==src,'副本核验未通过')
        import ctypes
        lib=ctypes.CDLL(None,use_errno=True)
        if lib.renamex_np(os.fsencode(stage),os.fsencode(TARGET),4):
            raise OSError(ctypes.get_errno(),'无法安装，保留原目录')
    print('已安装到',TARGET)
    print('请新开 Codex 会话。空间监控仍需单独开启。')

def configure(enable):
    local(BASE)
    path=local(BASE/'hooks.json')
    monitor=local(TARGET/'scripts/monitor.py')
    if enable:
        check(TARGET.is_dir(),'请先安装')
        a,b=manifest(SOURCE),manifest(TARGET)
        for d in (a,b):d.pop('settings.json',None)
        check(a==b,'已安装的程序与此包不一致，请先核对')
    marker=shlex.quote(str(monitor))
    command=shlex.quote(sys.executable)+' -I -B -S '+marker+' hook'
    item={'hooks':[{'type':'command','command':command,'timeout':4}]}
    if path.exists():
        st=path.lstat()
        check(st.st_uid==os.getuid() and st.st_nlink==1 and stat.S_ISREG(st.st_mode),'拒绝修改非本人、链接或特殊配置')
        raw=path.read_bytes()
    else:raw=None
    obj=json.loads(raw.decode('utf-8-sig')) if raw is not None else {}
    check(isinstance(obj,dict),'配置格式无效')
    hooks=obj.setdefault('hooks',{})
    check(isinstance(hooks,dict),'hooks 格式无效')
    changed=False
    for ev in ['UserPromptSubmit','Stop']:
        rows=hooks.setdefault(ev,[]) if enable else hooks.get(ev,[])
        check(isinstance(rows,list),'事件格式无效')
        if enable:
            if any(str(monitor) in h.get('command','') for row in rows for h in row.get('hooks',[])):
                continue
            rows.append(item)
            changed=True
        elif item in rows:
            rows.remove(item)
            changed=True
    if not changed:
        print('未修改配置。若已有不同命令或更换过 Python，请在 Codex 的 Hooks 设置中核对。')
        return
    if raw is not None:
        copy=BASE/('hooks.before-arilien-'+uuid.uuid4().hex[:12]+'.json.bak')
        with copy.open('xb') as f:f.write(raw)
        print('原配置已备份',copy)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=BASE,delete=False) as out:
        json.dump(obj,out,ensure_ascii=False,indent=2)
        out.flush()
        os.fsync(out.fileno())
    local(path)
    check((path.read_bytes() if path.exists() else None)==raw,'配置正被修改，已停止')
    os.replace(out.name,path)
    print('已写入两类事件。请本人在 Codex 审核本工具的触发器。' if enable else '已移除匹配的两条监控命令，历史记录保留。')

def preview(source):
    sys.path.insert(0,str(SOURCE/'scripts'))
    import audit
    value=source if source else input('请输入一个项目文件夹绝对路径并回车 > ').strip()
    check(value and Path(value).expanduser().is_absolute(),'需要明确一个项目目录')
    path=audit.rootdir(local(Path(value).expanduser().absolute()))
    audit.mg.validate_root(path)
    lab=local(BASE/'arilien-space'/'previews'/uuid.uuid4().hex[:12])
    audit.separate(path,lab)
    lab.mkdir(mode=0o700,parents=True)
    audit.write(lab/'policy.json',{'level':'L3'})
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        audit.scan(path,lab/'report',lab/'policy.json',False)
    data=audit.load(lab/'report'/'audit.json')
    rows=list(data['files'].items())
    print('已只读盘点',len(rows),'项。源文件没有移动。')
    print('按逻辑大小排列，以下是占用较多的文件，不能据此判定可清理。')
    for n,r in sorted(rows,key=lambda z:-z[1]['stamp'][2])[:8]:
        print('%.2f MB  %s'%(r['stamp'][2]/1e6,n))
    print('报告',lab/'report'/'inventory.csv')
    if data['safety']['blocked']:print('暂缓原因','、'.join(data['safety']['blocked']))

def main():
    os.umask(0o077)
    check(sys.platform=='darwin' and sys.version_info>=(3,9),'需要 macOS 和 Python 3.9 或以上版本')
    check(os.geteuid()!=0,'请以普通用户身份启动，无需 sudo')
    ap=argparse.ArgumentParser()
    ap.add_argument('action',choices=['install','test','enable','disable','status','preview'])
    ap.add_argument('directory',nargs='?')
    opt=ap.parse_args()
    if opt.action=='install':install()
    elif opt.action=='test':test()
    elif opt.action=='preview':preview(opt.directory)
    elif opt.action=='status':
        check((TARGET/'scripts/monitor.py').is_file(),'请先安装')
        subprocess.run([sys.executable,'-I','-B','-S',str(local(TARGET/'scripts/monitor.py')),'status','--all'],check=True)
    else:configure(opt.action=='enable')

if __name__=='__main__':
    try:main()
    except (Exception,KeyboardInterrupt) as exc:
        print('已停止',str(exc),file=sys.stderr)
        sys.exit(1)
