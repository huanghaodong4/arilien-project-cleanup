"""Python 3.9+. See references/operations.md for the review and authorization workflow."""
import argparse,sys
sys.dont_write_bytecode=True
from actions import *

def main():
    p=argparse.ArgumentParser(description='项目精简与归档。scan 只盘点，move 仅按已授权计划同卷移入。')
    sub=p.add_subparsers(dest='action',required=True)
    for name,fields in [('scan','root policy report'),('package','report out'),('verify','report out'),
            ('prepare','report selection'),('move','report'),('restore','report')]:
        q=sub.add_parser(name)
        for field in fields.split():q.add_argument(field,type=Path)
        if name=='scan':
            q.add_argument('--duplicates',action='store_true')
            q.add_argument('--previous',type=Path,help='上次同根报告，复用指纹未变的扫描摘要')
        if name=='verify':q.add_argument('cmd',nargs=argparse.REMAINDER)
        if name in ('move','restore'):q.add_argument('--confirmed-plan-sha256',required=True)
    a=p.parse_args();r=win.checked(a.report.absolute(),missing=True)
    if a.action=='scan':scan(a.root,r,a.policy,a.duplicates,a.previous)
    elif a.action=='package':package(r,a.out)
    elif a.action=='verify':verify(r,a.out,a.cmd[1:] if a.cmd[:1]==['--'] else a.cmd)
    elif a.action=='prepare':prep(r,a.selection)
    elif a.action=='move':p.error('旧版直移入口已停用。单项目也请通过 batch.py review 预览并单次确认。')
    elif a.action=='restore':restore(r,a.confirmed_plan_sha256)

if __name__=='__main__':main()
