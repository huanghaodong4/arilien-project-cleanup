"""Only runs inside the isolated self-test home."""
from pathlib import Path
from unittest.mock import patch
import audit, screening, notices

def run(home):
    tests=[]
    def ok(value,name):
        audit.require(value,name)
        tests.append(name)
    root=home/'轻筛 工程'
    cache=root/'.openfilm/cache/probe/data.bin'
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b'1')
    with patch.object(audit,'scan',side_effect=AssertionError('轻筛不应盘点内容')):
        a=screening.preview(root)
        ok([i.name for i in a.iterdir()]==['预览.md'],'低于门槛只写摘要')
        cache.write_bytes(b'x'*140000)
        s=screening.quick(root,{},0.1)
        ok(s['hits']==1 and s['auto_deep'],'跨过阈值和报告开销')
        ok(not screening.quick(root,{'protect':{'.openfilm':'受保护'}},0.1)['auto_deep'],'显式保护覆盖路径猜测')
        b=screening.preview(root,threshold_mib=0.1,light=True)
        ok(not (b/'report').exists(),'强制轻筛')
        for args,label in [({'threshold_mib':float('nan')},'拒绝无效阈值'),
                           ({'report':root/'report'},'拒绝写入工程'),({'report':a},'拒绝覆盖旧报告')]:
            try:screening.preview(root,**args)
            except ValueError:tests.append(label)
            else:raise AssertionError(label)
    for args,label in [({'threshold_mib':0.1},'自动深查'),({'deep':True},'主动深查')]:
        b=screening.preview(root,**args)
        ok(audit.load(b/'review/review.json')['view_only'] and not (b/'report/plan.json').exists()
           and not (b/'independent').exists() and cache.read_bytes()==b'x'*140000,label+'只读')
    src=['.film-backups/'+t+'/file name.html' for t in ['a','b','live']]
    live='film.html'
    files={n:dict(state='保护') for n in src+[live]}
    files[src[-1]]['state']='实需'
    paths=[str(root/Path(n).parent/'a.mov') for n in src]
    rel=[[n,p,'媒体待核'] for n,p in zip(src,paths)]
    rel.extend([[live,paths[0],'媒体待核'],[src[0],paths[0],'另一风险'],
                [src[1],str(root/'other/a.mov'),'媒体待核'],[live,paths[0],'媒体待核']])
    sample=dict(files=files,root=str(root),safety=dict(related=rel,blocked=[]),
                notes=[n+' 核验原片' for n in src])
    current,old=notices.partition(sample,'related')
    ok(len(current)==3 and len(old)==3 and old[0][3]==[1,2],'保留同名异址、不同风险、当前重复和启用的旧入口')
    ok(sorted(i for r in current+old for i in r[3])==list(range(1,8)),'原始序号完整')
    current,old=notices.partition(sample,'notes')
    ok(len(current)==1 and len(old)==1 and old[0][3]==[1,2],'含空格源路径和提示归组')
    for t in ('a','b'):
        n='.openfilm/history/objects/00/'+t*38
        sample['files'][n]=dict(state='待核')
        sample['safety']['blocked'].append(n+' 二进制')
    sample['safety']['blocked'].append('复核媒体')
    visible=notices.holds(sample)
    ok(len(visible)==2 and visible[0]=='复核媒体' and len(sample['safety']['blocked'])==3,'暂缓原因保留，媒体风险优先')
    return tests
