"""Python 3.9+. See references/operations.md for the review and authorization workflow."""
import argparse,sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from actions import *
import screening

def main():
    p=argparse.ArgumentParser(description='项目精简与归档。scan 只盘点，move 仅按已授权计划同卷移入。')
    sub=p.add_subparsers(dest='action',required=True)
    for name,fields in [('scan','root policy report'),('package','report out'),('budget','report out'),('verify','report out'),
            ('prepare','report selection'),('move','report'),('restore','report')]:
        q=sub.add_parser(name)
        for field in fields.split():q.add_argument(field,type=Path)
        if name=='package':q.add_argument('--copy-budget',type=int,default=None,help='本次核定副本逻辑字节上限')
        if name=='scan':
            q.add_argument('--duplicates',action='store_true')
            q.add_argument('--previous',type=Path,help='上次同根报告，复用指纹未变的扫描摘要')
        if name=='verify':q.add_argument('cmd',nargs=argparse.REMAINDER)
        if name in ('move','restore'):q.add_argument('--confirmed-plan-sha256',required=True)
    for command in ('preview','ready','history'):
        q=sub.add_parser(command)
        q.add_argument('folder',type=Path)
        if command=='preview':screening.add_options(q)
    import recommend
    recommend.options(sub)
    a=p.parse_args()
    if a.action in ('note','stage','recommend','inventory'):
        return recommend.command(a)
    if a.action=='preview':
        return screening.preview(a.folder,a.policy,a.report,a.threshold_mib,a.deep,a.light,a.previous)
    if a.action=='ready':return cacheflow.preview(a.folder,True)
    if a.action=='history':return capacity.history(a.folder.absolute())
    r=win.checked(a.report.absolute(),missing=True)
    if a.action=='scan':scan(a.root,r,a.policy,a.duplicates,a.previous)
    elif a.action=='package':package(r,a.out,a.copy_budget)
    elif a.action=='budget':capacity.preview(read_audit(r)[0],r,a.out.absolute())
    elif a.action=='verify':verify(r,a.out,a.cmd[1:] if a.cmd[:1]==['--'] else a.cmd)
    elif a.action=='prepare':prep(r,a.selection)
    elif a.action=='move':p.error('旧版直移入口已停用。单项目也请通过 batch.py review 预览并单次确认。')
    elif a.action=='restore':restore(r,a.confirmed_plan_sha256)

if __name__=='__main__':main()
