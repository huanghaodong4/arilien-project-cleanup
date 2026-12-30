"""Produce platform archives with source, instructions and the MIT license."""
from pathlib import Path
import hashlib, stat, zipfile, sys
ROOT=Path(__file__).resolve().parent.parent
OUT=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/'dist'
OUT.mkdir(exist_ok=True,parents=True)
for system,label in [('macos','macOS'),('windows','Windows')]:
    folder=ROOT/system
    prefix='Arilien-Cleanup-'+label
    dest=OUT/(prefix+'-1.3.0.zip')
    allowed={'.json','.md','.txt','.py','.yaml','.cmd','.command'}
    with zipfile.ZipFile(dest,'w') as z:
        for path in [ROOT/'LICENSE',*sorted(folder.rglob('*'))]:
            if path.is_symlink():raise ValueError('unexpected link '+str(path))
            if path.is_dir() or path.name=='.DS_Store' or '__pycache__' in path.parts:continue
            name='LICENSE' if path==ROOT/'LICENSE' else path.relative_to(folder).as_posix()
            if name!='LICENSE' and (path.suffix not in allowed or path.suffix=='.json' and name!='arilien-project-cleanup/settings.json'):
                raise ValueError('unexpected file '+name)
            body=path.read_bytes()
            if path.suffix=='.py':compile(body,name,'exec')
            if path.suffix=='.cmd':body=body.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
            item=zipfile.ZipInfo(prefix+'/'+name,(2026,1,1,0,0,0))
            item.create_system=3
            item.external_attr=(stat.S_IFREG|(0o755 if name.endswith('.command') else 0o644))<<16
            z.writestr(item,body,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(dest) as z:
        if z.testzip():raise ValueError(dest)
    print(dest.name)
with (OUT/'SHA256SUMS.txt').open('w',encoding='ascii',newline='\n') as fp:
    for path in sorted(OUT.glob('Arilien-Cleanup-*-1.3.0.*')):
        if path.suffix in ('.dmg','.zip'):
            fp.write(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.name+'\n')
