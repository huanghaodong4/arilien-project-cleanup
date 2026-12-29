"""Conservative evidence for a cleanup review. No file moves, no app control."""
import os, re, stat
import winio as win
from pathlib import Path

VERSION=6
MEDIA=set(("""
mov mp4 m4v mkv avi flv webm mxf r3d braw ari mts m2ts ts mpg mpeg vob insv lrv
crm dng raf cr2 cr3 nef arw orf heic heif avif jpg jpeg tif tiff exr psd psb dpx
bmp gif jpg png apng webp svg tga jp2 hdr yuv rgb rgba raw y4m
aac mp3 wav wave aif aiff caf flac opus ogg ac3 m4a m4b mka pcm bwf mid
otf ttf ttc woff woff2 cube look 3dl lut icc icm srt vtt ass ssa lrc scc
fcpxml xml edl otio otioz prproj aep aepx mogrt drp dra fcp drt aaf omf cpr
blend blend1 psd ai indd gltf glb fbx usd usdz skp unity movpkg zip 7z rar
""").split())
# Opaque libraries need a native collection/offline check, not a filename guess.
NATIVE=set('aep aepx prproj fcp fcpbundle fcpxmld drp dra drt aaf omf otioz'.split())
DRAFT={'draft_content.json','draft_info.json','draft_meta_info.json','currentversion.fcpevent','currentversion.fcpproject'}
SOURCE={'raw','source','sources','original','originals','original media','camera','dcim',
        'original footage','footage','rushes','master','masters','assets','proxy','proxies',
        'proxy media','素材','源素材','原片','原始素材','口播','原始录音','字幕','工程','母版','成片','代理'}
PRIV={'credentials','secrets','keychains','cookies','login data','local state','auth.json',
      'sessions','archived_sessions','.git','.codex','.trash','id_rsa','id_ed25519'}
OTHER=set('sqlite sqlite3 sqlite-wal db db-wal pem key p12 pfx jsonl'.split())
OTHER.update('exe dll pyd sys vhd vhdx ps1 msi lnk reg pfx pst ost accdb xlsx docx pptx kdbx'.split())
PRIV.update({'appdata','$recycle.bin','system volume information','.agents','.ssh','.aws'})
NATIVE.update({'veg','vegproj','vsp','wfp','kdenlive','xmp','psq'})
SOURCE.update({'原素材','音频原件','视频原件','源文件','录音原件','raw footage','camera originals'})

def suffix(n):
    return Path(n).suffix.lower().lstrip('.')

validate_root=win.guard_project

def timeline(n):
    p=Path(n)
    return (suffix(n) in ('fcpxml','otio','edl','ffconcat','xml') or
        (suffix(n)=='json' and any(t in p.stem.casefold() for t in
        ('draft','timeline','edit','project','sequence','剪辑','时间线','草稿'))))

def static_guard(n):
    parts=[x.casefold() for x in Path(n).parts]
    base=parts[-1]
    if set(parts)&PRIV or base.startswith('.env') or suffix(base) in OTHER:
        return '账号、历史、私有数据或状态文件'
    if set(parts)&SOURCE or base in DRAFT or any(suffix(t) in NATIVE for t in parts):
        return '原件、母版、代理或剪辑工程'
    if timeline(n):return '剪辑描述或时间线'
    if suffix(n) in MEDIA:
        return '媒体、可编辑资产或辅助文件'
    if re.search(r'(原片|母版|原始素材|原始录音|正式成片|工程源|唯一原件)',n):
        return '原件标识'
    return None

def media_header(p):
    # Called only for explicitly labelled candidates, never open a link or pipe.
    win.checked(p)
    with p.open('rb') as file:b=file.read(32)
    return b[4:8] in (b'ftyp',b'moov',b'mdat',b'wide',b'free') or b.startswith(
        (b'RIFF',b'RF64',b'FORM',b'ID3',b'fLaC',b'OggS',b'\x1aE\xdf\xa3',b'\x89PNG',
         b'\xff\xd8\xff',b'GIF8',b'8BPS',b'SQLite format 3',b'\x06\x0e\x2b\x34'))

def inspect(root, records, labels):
    blocks=set(); related=set()
    for part in root.parts:
        if suffix(part) in NATIVE:blocks.add(part+' 属于原生剪辑资料库，请在原软件收集素材')
    for n,r in records.items():
        p=Path(n); base=p.name.lower()
        if any(suffix(part) in NATIVE for part in p.parts) or base in DRAFT:
            blocks.add(n+' 需在原剪辑软件内收集并核对离线媒体')
        reason=static_guard(n)
        if not reason and r['kind']=='file' and {'retired','rebuildable'}&labels[n].keys():
            if media_header(root/n):reason='文件头为媒体或数据库，禁止按缓存处理'
        if reason:
            labels[n]['protected_asset']=reason
        if r['kind']!='file':
            blocks.add('项目内含联接、云占位或特殊文件，避免沿外链操作')
            related.add((n,'','跳过且不读取'))
    return blocks,related

def collect(root,n,v,index,graph,blocks,related,web):
    # Interpret Windows text lexically. Never stat paths supplied by a project.
    if not v or any(ord(c)<32 for c in v) or len(v)>4096 or v.startswith(('data:','blob:')):return
    v=v.replace(chr(92),'/')
    if v.startswith('/') and re.match('^/[A-Za-z]:/',v):v=v[1:]
    is_media=suffix(v) in MEDIA
    if '://' in v or v.startswith('//'):
        if is_media:blocks.add('存在网络或远程素材引用，需复核')
        return
    if re.search(r'(^|[/_. -])(proxy|proxies|代理)([/_. -]|$)',v,re.I) and is_media and timeline(n):
        blocks.add('含代理路径，需验证原件')
    absolute=bool(re.match('^[A-Za-z]:/',v))
    if absolute and os.name!='nt':
        related.add((n,v,'Windows 绝对路径，仅记录'))
        if is_media:blocks.add('外部素材')
        return
    if not absolute and ':' in v:return
    base=(root/n).parent
    bases=[web] if v.startswith('/') else [base,root]
    if v.startswith('/') and not absolute:v=v.lstrip('/')
    options=[Path(os.path.normpath(b/v)) for b in bases]
    for q in options:
        if q.is_relative_to(root):
            key=q.relative_to(root).as_posix().casefold()
            if key in index:
                if n!=index[key]:graph[n].add(index[key])
                if absolute and timeline(n):blocks.add('时间线使用固定路径，请先收集为相对路径')
                return
    q=options[0]
    if absolute or not q.is_relative_to(root):
        related.add((n,str(q),'工程外路径，不读取'))
        if is_media:blocks.add('存在工程外媒体')
    elif is_media:
        related.add((n,v,'未解析的素材引用'))
        if timeline(n) or suffix(n) in ('json','html','htm'):blocks.add('媒体缺失或路径无法解析')
