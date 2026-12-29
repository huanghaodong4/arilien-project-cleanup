"""Conservative evidence for a cleanup review. No file moves, no app control."""
import os, re, stat
from pathlib import Path

VERSION=5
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
      'sessions','archived_sessions','.git','.codex','.agents','.trash','id_rsa','id_ed25519'}
OTHER=set('sqlite sqlite3 sqlite-wal db db-wal pem key p12 pfx jsonl'.split())
NO_ROOT={'/','/Users','/Applications','/Library','/System','/Volumes','/private','/private/tmp'}

def suffix(n):
    return Path(n).suffix.lower().lstrip('.')

def validate_root(root):
    h=Path.home().resolve()
    broad=[h,h/'Documents',h/'Desktop',h/'Downloads',h/'Library',h/'Movies',h/'Pictures',
           h/'Documents/Codex',h/'Music',h/'Library/Application Support']
    if str(root) in NO_ROOT or root in broad or any(p in root.parents or p==root for p in
         (h/'.codex',h/'.agents',h/'.Trash',h/'Library/CloudStorage',h/'Library/Mobile Documents')):
        raise ValueError('此范围只能只读盘点，请选择独立项目子目录')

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
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):return True
        b=os.read(fd,32)
    finally:os.close(fd)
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
        if r['kind']=='link':
            target=Path(os.path.normpath((root/n).parent/os.readlink(root/n)))
            if not target.is_relative_to(root):
                related.add((n,str(target),'外部链接，仅列出'))
                if suffix(n) in MEDIA or suffix(target) in MEDIA:
                    blocks.add('媒体链接指向工程外，需收集到可独立验证的工程')
    return blocks,related

def collect(root,n,v,records,graph,blocks,related):
    if v.startswith(('data:','blob:')):return
    if not v or '\x00' in v or '\n' in v or len(v)>4096:return
    p=Path(v)
    if '://' in v or re.match(r'^[A-Za-z]:[\\/]',v):
        if suffix(v) in MEDIA:
            blocks.add('存在远程或其他平台素材引用，需复核')
        return
    if re.search(r'(^|[/_. -])(proxy|proxies|代理)([/_. -]|$)',v,re.I) and suffix(v) in MEDIA and timeline(n):
        blocks.add('时间线含代理路径，需切回原件建立无代理验证包')
    if not ('/' in v or suffix(v) in MEDIA):return
    parent=(root/n).parent
    local=[Path(os.path.normpath(x/p)) for x in (parent,root)]
    for q in local[:1] if v.startswith(('../','./')) else local:
        if q.is_relative_to(root) and str(q.relative_to(root)) in records:
            graph[n].add(str(q.relative_to(root)))
            return
    q=local[0]
    external=not q.is_relative_to(root)
    media=suffix(v) in MEDIA
    if external and (media or p.is_absolute() or v.startswith('../')):
        related.add((n,str(q),'工程外引用，只列出'))
    if media and (external or suffix(n) in ('fcpxml','xml','otio','edl','ffconcat','json','html','htm')):
        blocks.add('外部或未解析的媒体引用，需先收集原件并复核')
        if not external:related.add((n,str(q),'缺失或动态媒体路径'))
