"""Regression checks for media, path identity and active snapshots. Temporary data only."""
import csv
from pathlib import Path
import unicodedata
from unittest.mock import patch
import audit as au
import html_media
import screening
import notices

def run(home):
    tests=[]
    def ok(value,name):
        au.require(value,name)
        tests.append(name)
    def rejected(fn,label):
        try:fn()
        except (ValueError,OSError):tests.append(label)
        else:raise AssertionError(label)
    def folder(name):
        d=home/name;d.mkdir()
        return d
    def inspect(root,policy=None):
        lab=screening.preview(root,policy=policy,deep=True)
        doc=au.load(lab/'report/audit.json')
        view=au.load(lab/'review/review.json')
        au.require(view['view_only'] and not view['recommended'] and
                   not (lab/'report/plan.json').exists(),'预览必须只读')
        return lab,doc

    # Local HTML attributes must resolve to the intended file, not a namesake.
    site=folder('HTML clips')
    film=site/'film.html'
    policy=home/'entry103.json'
    au.write(policy,{'level':'L3','entries':{'film.html':'测试入口'}})
    film.write_text('<video src="missing.mov"></video><audio src="assets/sound.wav"></audio>'
                    '<source src="assets/clip.mov#t=1,2"><video src=plain.mp4></video>'
                    '<audio src="音频%20甲.wav?x=2#t=3"></audio>',encoding='utf-8')
    lab,a=inspect(site,policy)
    risks=a['safety']['related']
    for name in ('missing.mov','assets/sound.wav','assets/clip.mov','plain.mp4','音频 甲.wav'):
        ok(a['safety']['blocked'] and any(src=='film.html' and target.replace('\\','/').endswith(name)
                                           for src,target,_ in risks),'缺失媒体暂缓 '+name)
    ok(len(risks)==5,'同一缺失引用只列一次')
    ok(au.load(lab/'report/summary.json')['notice_index']['html_media']['单列']==[0,5],
       '缺失媒体计数不混入历史')
    examples=au.load(lab/'report/summary.json')['notice_index']['html_examples']
    ok(len(examples)==3 and all(src=='film.html' for src,_,_ in examples),'单列路径示例有上限')
    film_before=film.read_bytes()
    film.write_text('<video src="missing.mov"></video>',encoding='utf-8')
    bare_lab,bare=inspect(site,policy)
    ok(bare['safety']['blocked'] and len(bare['safety']['related'])==1,'仅有裸文件名也应暂缓')
    ok('missing.mov' in (bare_lab/'预览.md').read_text(encoding='utf-8'),'缺失文件在摘要可见')
    film.write_bytes(film_before)
    # The real directory contains a matching clip elsewhere.
    nested=site/'sub';nested.mkdir()
    (nested/'other.htm').write_text('<video src="missing.mov"></video>',encoding='utf-8')
    for n in ('missing.mov','assets/sound.wav','assets/clip.mov','plain.mp4','音频 甲.wav'):
        path=site/n;path.parent.mkdir(exist_ok=True);path.write_bytes(b'ftyp')
    lab,a=inspect(site,policy)
    ok(a['safety']['blocked'] and any(s=='sub/other.htm' for s,_,_ in a['safety']['related']),
       '别处同名文件不掩盖缺失素材')
    ok(any(reason==html_media.OTHER_COPY for _,_,reason in a['safety']['related']),
       '同路径文件只作定位线索')
    (nested/'missing.mov').write_bytes(b'clip')
    lab,a=inspect(site,policy)
    ok(not a['safety']['blocked'] and not a['safety']['related'] and len(a['files']['film.html']['deps'])==5
       and a['files']['音频 甲.wav']['state']=='实需','补回后识别带空格、中文和时间片的引用')

    source=folder('Pilot-Café')
    (source/'entry.txt').write_text('hello',encoding='utf-8')
    clean=home/'plain103.json'
    au.write(clean,{'level':'L3'})
    snapshot={p.name for p in source.iterdir()}
    for alias in ('pilot-café',unicodedata.normalize('NFD',source.name)):
        alt=home/alias
        # Check on real case/normalization-insensitive volumes. Simulate an alias
        # via its filesystem identity elsewhere without creating a second folder.
        if alt.is_dir() and alt.samefile(source):
            rejected(lambda:screening.preview(source,report=alt/'a'/'b',deep=True),'拒绝实际目录别名 '+alias)
            rejected(lambda:au.scan(source,alt/'scan',clean,False),'直接盘点拒绝别名 '+alias)
        else:
            orig=Path.stat
            def stat(p,*args,**kwargs):
                if str(p)==str(alt):return orig(source,*args,**kwargs)
                return orig(p,*args,**kwargs)
            with patch.object(Path,'stat',stat):
                rejected(lambda:au.separate(source,alt/'a'/'b'),'拒绝同标识的父目录 '+alias)
                rejected(lambda:au.separate(alt/'scan',source),'反向比较同标识父目录 '+alias)
    rejected(lambda:au.scan(source,source/'inventory',clean,False),'拒绝工程内直接盘点')
    ok({p.name for p in source.iterdir()}==snapshot,'别名拒绝前未创建任何目录')
    sibling=home/'Pilot-Café-extra'
    screening.preview(source,report=sibling)
    ok((sibling/'预览.md').is_file(),'相似名称的同级目录可用')

    # Only one historical subtree is linked from the main page. Check two
    # independent snapshots remain grouped, including the transitive case.
    root=folder('History dependencies')
    (root/'film.html').write_text('<a href=".film-backups/t1/index.json">current</a>',encoding='utf-8')
    for tag in ('t1','t2','t3'):
        d=root/'.film-backups'/tag;d.mkdir(parents=True)
        au.write(d/'index.json',{'src':'a.mov','more':'child.json'})
        au.write(d/'child.json',{'src':'b.wav','cycle':'index.json'})
    for rules in (None,policy):
        lab,a=inspect(root,rules)
        main,old=notices.partition(a,'related')
        ok(len(main)==2 and all(x[0].startswith('.film-backups/t1/') for x in main)
           and len(old)==2 and sorted(len(x[3]) for x in old)==[2,2],
           '备份直接与传递引用单列 '+('指定入口' if rules else '自动识别'))
        with (lab/'report/notice-index.csv').open(encoding='utf-8-sig',newline='') as f:
            groups=[r for r in list(csv.reader(f))[1:] if r[0]=='关联线索']
        ok(sorted(int(n) for r in groups for n in r[-1].split(','))==list(range(1,7))
           and a['safety']['blocked'],'完整序号和暂缓条件 '+('指定入口' if rules else '自动识别'))
        if rules is None:
            for channel in ('notes','blocked'):
                values=['.film-backups/'+t+'/child.json 二进制待核' for t in ('t1','t2','t3')]
                if channel=='notes':a['notes']=values
                else:a['safety']['blocked']=values
                main,old=notices.partition(a,channel)
                ok(len(main)==1 and main[0][0].startswith('.film-backups/t1/') and
                   len(old)==1 and old[0][3]==[2,3],'活动备份单列 '+channel)
    (root/'film.html').write_text('empty',encoding='utf-8')
    _,a=inspect(root)
    main,old=notices.partition(a,'related')
    ok(not main and sorted(len(x[3]) for x in old)==[3,3],'断开后孤立循环仍可归组')
    return tests
