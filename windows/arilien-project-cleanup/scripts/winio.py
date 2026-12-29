"""Windows 10/11, native CPython. No elevated rights, shell or file deletion."""
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
import ctypes as C, os, stat, re, sys, ntpath, hashlib

def must(ok,msg):
    if not ok:raise ValueError(msg)

def windows():
    must(sys.platform=='win32' and sys.version_info>=(3,12),'需要 Windows 原生 Python 3.12 或以上版本')

def api(name,ret,*args):
    windows()
    f=getattr(C.WinDLL('kernel32',use_last_error=True),name)
    f.argtypes=args; f.restype=ret
    return f

P=C.c_void_p; W=C.c_wchar_p; D=C.c_uint32; B=C.c_int

def fixed(path,ntfs=False):
    windows()
    p=PureWindowsPath(path)
    must(p.is_absolute() and re.fullmatch('[a-zA-Z]:',p.drive) and
         api('GetDriveTypeW',D,W)(p.anchor)==3,'仅支持本地固定磁盘，不扫描网络盘或可移动盘')
    if ntfs:
        fs=C.create_unicode_buffer(48)
        ok=api('GetVolumeInformationW',B,W,P,D,P,P,P,P,D)(p.anchor,None,0,None,None,None,fs,len(fs))
        must(ok and fs.value.upper()=='NTFS','移动和恢复需要本地 NTFS 卷')

def valid_part(part):
    return (part not in ('','.','..') and not re.search(r'[\x00-\x1f<>:"/\\|?*]',part)
            and not part.endswith((' ','.')) and not (ntpath.isreserved(part) if hasattr(ntpath,'isreserved') else PureWindowsPath(part).is_reserved()))

def unsafe(t):
    # Reparse point, offline, recall-on-open or recall-on-data-access.
    return stat.S_ISLNK(t.st_mode) or bool(getattr(t,'st_file_attributes',0)&0x441400)

def cloud(part):
    return part.casefold().startswith(('onedrive','dropbox','icloud drive','google drive','arilien-recovery-'))

def checked(path,missing=False,recovery=False):
    p=Path(path)
    fixed(p)
    q=Path(p.anchor)
    for part in p.parts[1:]:
        must(valid_part(part),'路径包含设备名、数据流或无效字符')
        if not recovery:must(not cloud(part),'跳过同步区和撤回区')
        q=q/part
        try:t=q.lstat()
        except FileNotFoundError:
            if missing:continue
            raise
        must(not unsafe(t),'拒绝联接、软链接或云端占位文件 '+str(q))
    return p

def guard_project(path):
    p=checked(path); home=Path.home()
    must(len(p.parts)>=2 and p.is_dir() and p!=home and p not in home.parents,
         '请选择具体项目文件夹')
    must(not any(s.casefold() in {'windows','program files','program files (x86)','programdata','appdata',
        'recovery','system volume information','$recycle.bin','.codex','.agents','.git'} for s in p.parts[1:]),
        '系统、账户和管理目录受保护')
    must(not (len(p.parts)==2 and p.name.casefold() in {'users','documents','downloads','desktop','music','pictures','videos','public','temp','projects'}),'请选择具体项目子目录')
    must(not (len(p.parts)==3 and p.parts[1].casefold()=='users'),'不能选择完整账户')
    must(p not in {home/n for n in ('Videos','Desktop','Documents','Downloads','Pictures','Music','Documents/Codex')},
         '不能选择整个用户资料目录')
    return p

def allocated(p):
    fn=api('GetCompressedFileSizeW',D,W,P)
    high=D()
    C.set_last_error(0)
    low=fn(str(p),C.byref(high))
    return None if low==0xffffffff and C.get_last_error()!=0 else (high.value<<32)+low

@contextmanager
def exclusive(path):
    import msvcrt
    checked(path,recovery=True)
    # DELETE access permits renaming. No delete-on-close. Zero share mode.
    fn=api('CreateFileW',P,W,D,D,P,D,D,P)
    h=fn(str(path),0x80010000,0,None,3,0x00200000,None)
    if h in (None,P(-1).value):
        raise ValueError('文件在用或没有移动权限 '+str(path)+' '+str(C.WinError(C.get_last_error())))
    try:fd=msvcrt.open_osfhandle(h,os.O_RDONLY|os.O_BINARY)
    except BaseException:
        api('CloseHandle',B,P)(h)
        raise
    with os.fdopen(fd,'rb',buffering=0) as f:
        yield h,f

def busy(paths):
    for p in paths:
        with exclusive(p):pass

def rename(p,q,z):
    # Bind the read and rename to the same opened file. Never overwrite a name.
    class Rename(C.Structure):
        _fields_=[('flags',D),('root',P),('length',D),('name',C.c_wchar)]
    checked(q.parent,recovery=True)
    with exclusive(p) as (h,f):
        t=os.fstat(f.fileno())
        must(stat.S_ISREG(t.st_mode) and t.st_nlink==1 and t.st_ino==z['stamp'][1] and t.st_size==z['bytes'],
             '文件标识变动')
        sha=hashlib.sha256()
        for block in iter(lambda:f.read(1048576),b''):sha.update(block)
        must(sha.hexdigest()==z['sha'],'文件内容变动')
        name=str(q).encode('utf-16-le')
        buf=C.create_string_buffer(C.sizeof(Rename)+len(name)+2)
        header=Rename.from_buffer(buf)
        header.flags=0;header.root=None;header.length=len(name)
        C.memmove(C.addressof(buf)+Rename.name.offset,name,len(name))
        if not api('SetFileInformationByHandle',B,P,D,P,D)(h,3,buf,len(buf)):
            raise C.WinError(C.get_last_error())

def lock(fh):
    import msvcrt
    fh.seek(0)
    try:msvcrt.locking(fh.fileno(),msvcrt.LK_NBLCK,1)
    except OSError as exc:raise BlockingIOError(str(exc)) from exc

def pressure():
    buf=(D*16)();buf[0]=C.sizeof(buf)
    if not api('GlobalMemoryStatusEx',B,P)(buf):return None
    return 4 if buf[1]>=95 else 2 if buf[1]>=85 else 1
