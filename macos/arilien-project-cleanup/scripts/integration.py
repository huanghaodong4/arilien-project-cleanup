"""Locate a single skill and recognize only exact hook rows written by this package."""
import os,sys,shlex,json,stat,shutil,datetime,tempfile
from pathlib import Path

WIN=Path(__file__).with_name('winio.py').is_file()
NAME='arilien-project-cleanup'
EVENTS=('UserPromptSubmit','Stop')
if WIN:
    import winio

def guard(p):
    if WIN:winio.checked(p,missing=True)
    if not p.is_absolute() or p.resolve()!=p or p.is_symlink():
        raise ValueError('配置或安装位置被重定向')
    return p

def sites(base):
    default=Path.home()/'.codex'
    modern=Path.home()/'.agents/skills'/NAME
    local=base/'skills'/NAME
    order=[modern,local] if base==default else [local,modern]
    return list(dict.fromkeys(order))

def choose(base):
    options=sites(base)
    found=[p for p in options if os.path.lexists(p)]
    if len(found)>1:
        raise ValueError('发现多份 Skill，请先核对，未重复安装 '+str(found))
    return guard((found or options)[0])

def row(target):
    if WIN:
        runner=target/'scripts/run.py'
        if any(x in str(runner) for x in '&|%!"$^\r\n' + chr(96) + '<>'):
            raise ValueError('安装路径含命令行特殊字符')
        prefix='py.exe -3' if shutil.which('py.exe') else 'python.exe'
        cmd=prefix+' -I -B -S -X utf8 "'+str(runner)+'" monitor hook'
    else:
        cmd=shlex.quote(sys.executable)+' -I -B -S '+shlex.quote(str(target/'scripts/monitor.py'))+' hook'
    return {'hooks':[{'type':'command','command':cmd,'timeout':5 if WIN else 4}]}

def matches(item,base):
    # Do not delete user-edited rows, custom matchers or neighbouring hooks.
    if not isinstance(item,dict) or set(item)!={'hooks'} or not isinstance(item['hooks'],list) or len(item['hooks'])!=1:
        return False
    h=item['hooks'][0]
    if not isinstance(h,dict) or set(h)!={'type','command','timeout'} or h['type']!='command' or h['timeout']!=(5 if WIN else 4):
        return False
    cmd=h['command']
    if not isinstance(cmd,str):return False
    for site in sites(base):
        if WIN:
            tail=' -I -B -S -X utf8 "'+str(site/'scripts/run.py')+'" monitor hook'
            if any(cmd==p+tail for p in ('py.exe -3','python.exe')):return True
        else:
            try:argv=shlex.split(cmd)
            except ValueError:continue
            if len(argv)!=6:continue
            python=Path(argv[0])
            if not python.is_absolute() or not python.name.lower().startswith('python'):continue
            if cmd==shlex.quote(str(python))+' -I -B -S '+shlex.quote(str(site/'scripts/monitor.py'))+' hook':return True
    return False

def edit(doc,base,target,enable):
    hooks=doc.setdefault('hooks',{})
    if not isinstance(hooks,dict):raise ValueError('hooks 配置格式无效')
    count=0
    for event in EVENTS:
        rows=hooks.setdefault(event,[]) if enable else hooks.get(event,[])
        if not isinstance(rows,list):raise ValueError('事件配置格式无效')
        owned=[r for r in rows if matches(r,base)]
        if enable:
            if owned:
                if len(owned)!=1 or owned[0]!=row(target):
                    raise ValueError('存在其他路径或解释器的旧监控，请预览后关闭旧配置')
                continue
            if any(NAME in json.dumps(r,ensure_ascii=False) for r in rows):
                raise ValueError('存在自定义同名触发器，请先核对。未改动。')
            rows.append(row(target));count+=1
        elif owned:
            rows[:]=[r for r in rows if not matches(r,base)]
            count+=len(owned)
    return count

def read(path):
    guard(path)
    if not path.exists():return {}
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>8*1024*1024:
        raise ValueError('非普通配置文件或超过读取限制')
    return json.loads(path.read_text(encoding='utf-8-sig'))

def preview_off(base):
    doc=read(base/'hooks.json')
    rows={key:[r for r in doc.get('hooks',{}).get(key,[]) if matches(r,base)] for key in EVENTS}
    print('只读预览。关闭时仅移除以下匹配项，保留其他配置和历史记录。')
    print(json.dumps(rows,ensure_ascii=False,indent=2))

def when(t):
    return datetime.datetime.fromtimestamp(t).isoformat(timespec='seconds') if t else None

def status(base,folder,last):
    cfg=base/'hooks.json'
    result=dict(history_present=(folder/'ledger.json').is_file(),last_success=when(last),
                trust='脚本无法判断客户端是否已信任，请本人在 Codex 核对',
                discovery='文件存在不代表已被客户端加载。用新会话的技能列表核对。')
    try:
        target=choose(base)
        result.update(target=str(target),installed=guard(target/'SKILL.md').is_file())
        rows=read(cfg).get('hooks',{})
        counts={e:sum(matches(r,base) for r in rows.get(e,[])) for e in EVENTS}
        result['configured_events']=counts
        settings=read(target/'settings.json') if result['installed'] else {}
        expected=all(row(target) in rows.get(e,[]) for e in EVENTS) if result['installed'] else False
        if not any(counts.values()):state='未配置或已关闭，历史记录不代表正在运行'
        elif not result['installed']:state='安装目录缺失，仍有残留触发器'
        elif not settings:state='缺少有效设置，请核对安装'
        elif settings.get('enabled') is False:state='设置已关闭'
        elif not all(v==1 for v in counts.values()):state='配置不完整或重复'
        elif not expected:state='触发器命令或解释器路径不同，请核查当前安装和执行环境'
        elif not last or last < int(cfg.stat().st_mtime):state='已配置，等待新事件。请核查信任和执行权限'
        else:state='已配置，最近收到过事件。请核对最后时间'
        result['state']=state
    except Exception as exc:
        result['state']='配置或安装异常 '+type(exc).__name__
    try:result['last_failure']=read(folder/'last-failure.json') or None
    except Exception:result['last_failure']='错误记录不可读'
    return result

def store(folder,name,data):
    guard(folder)
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    target=guard(folder/name)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=folder,delete=False) as f:
        json.dump(data,f,ensure_ascii=False)
        f.flush();os.fsync(f.fileno())
    os.replace(f.name,target)

