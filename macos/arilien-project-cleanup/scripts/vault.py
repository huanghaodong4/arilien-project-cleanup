"""User interface for the lossless session workflow."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import argparse
import json
import os
import lossless as lf


def size(n):
    return ('%.2f GB'%(n/1e9) if abs(n)>=1e9 else
            '%.2f MB'%(n/1e6) if abs(n)>=1e6 else '{:,} B'.format(n))


def display(r):
    mode = r['mode']
    if mode=='restore':
        print('完整还原并回读校验通过，写入',size(r['verified_bytes']),'。没有导入客户端。')
    else:
        if mode=='read_only':
            print('只读分析，共',r['rows'],'行。截止',r['cutoff'] or '时间未记录')
            print('基准后增量' if r['baseline_bytes'] else '完整快照',
                  size(r['snapshot_bytes']-r['baseline_bytes']))
            a = r['growth']
        else:
            print('无损还原核验通过，共',r['rows'],'行。')
            print('快照',size(r['verified_bytes']),'　目录',size(r['package_bytes']),
                  '　逻辑差额',size(r['logical_difference_bytes']))
            print('检查点',{'legacy':'旧版独立保管','verified':'已核对','over_limit':'超限，未生成'}[r['checkpoint']])
            a = r['stats']
        if 'new_media_bytes' in a:
            print('首见音画',size(a['new_media_bytes']),'　重复音画',size(a['reused_media_bytes']),
                  '　其他编码',size(a['other_encoded_bytes']),'　文字及其他',size(a['literal_bytes']))
            print('上下文压缩节点中的重复编码',size(a['compacted_reused_bytes']),'，已计入上面的统计。')
        print('相同编码块可复用',size(a['reused_bytes']),'，不能与逻辑差额相加。')
    if r.get('after_cutoff_bytes'):
        print('注意，快照外仍有',size(r['after_cutoff_bytes']),'，含末尾不完整行与新增内容。保留原件。')
    if r.get('reconstructed_sha256'):
        print('还原流 SHA-256',r['reconstructed_sha256'])
    print('原记录未改动，释放 0 B。存档含隐私，未经加密。')


def question(prompt):
    raw = input(prompt+' > ').strip().strip('"')
    if not raw:
        raise ValueError('未提供路径')
    return Path(raw)


def ask():
    print('AI 会话管理 · 原记录只读')
    print('1 只读分析    2 无损去重    3 核验档案    4 恢复到全新目录')
    choice = input('选择操作，直接回车退出 > ').strip()
    if not choice:
        return None
    if choice=='1':
        return lf.diagnose(question('原会话 JSONL 绝对路径'))
    if choice=='2':
        return lf.pack(question('原会话 JSONL 绝对路径'),question('全新私有目录绝对路径'))
    if choice=='3':
        return lf.verify(question('无损档案目录绝对路径'))
    if choice=='4':
        return lf.restore(question('无损档案目录绝对路径'),question('还原目录绝对路径，不能已存在'))
    raise ValueError('请选择 1 至 4')


def cli():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description='本地 Codex 会话诊断、无损去重与还原核验')
    commands = ap.add_subparsers(dest='action',required=True)
    commands.add_parser('ask')
    for name in ('diagnose','pack','verify','restore','repack'):
        sub = commands.add_parser(name)
        sub.add_argument('source',type=Path)
        if name in ('pack','restore','repack'):
            sub.add_argument('out',type=Path)
        if name in ('verify','restore','repack'):
            sub.add_argument('--expect-sha256',help='来自独立原件回执的 SHA-256')
        if name=='diagnose':
            sub.add_argument('--baseline',type=Path)
        if name=='verify':
            sub.add_argument('--compare',type=Path)
        sub.add_argument('--json',action='store_true')
    x = ap.parse_args()
    if x.action=='diagnose':
        r = lf.diagnose(x.source,x.baseline)
    elif x.action=='pack':
        r = lf.pack(x.source,x.out)
    elif x.action=='verify':
        r = lf.verify(x.source,x.compare,x.expect_sha256)
    elif x.action=='restore':
        r = lf.restore(x.source,x.out,x.expect_sha256)
    elif x.action=='repack':
        r = lf.repack(x.source,x.out,x.expect_sha256)
    else:
        r = ask()
    if r is not None:
        if getattr(x,'json',False):
            print(json.dumps(r,ensure_ascii=True))
        else:
            display(r)


def main():
    try:
        cli()
    except lf.ERRORS as e:
        # Parse errors may themselves contain private fragments. Suppress their content.
        reason = str(e) if type(e) is ValueError and len(str(e))<100 else type(e).__name__
        print('已停止，未替换原记录。',reason,file=sys.stderr)
        raise SystemExit(1)


if __name__=='__main__':
    main()
