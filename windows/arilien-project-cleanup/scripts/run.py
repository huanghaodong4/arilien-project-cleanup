"""Entry point. Launch with -I -B -S -X utf8, no dependencies."""
import sys,os
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import winio as win

from cacheflow import preview

def main():
    win.windows()
    if len(sys.argv)<2:raise ValueError('请选择 preview、ready、project、batch、monitor、slim、vault 或 selftest')
    action=sys.argv.pop(1)
    if action in ('preview','ready'):
        import project
        if action=='preview' and sys.argv[1:2]==['--ask']:
            source=input('项目完整路径 > ').strip().strip('"')
            if not Path(source).is_absolute():raise ValueError('请提供项目绝对路径')
            sys.argv[1]=source
        sys.argv.insert(1,action)
        project.main()
    elif action=='vault':
        import vault
        vault.main()
    elif action=='slim':
        import slim
        slim.main()
    elif action=='selftest':
        import selftest
        selftest.main()
    elif action=='monitor':
        import monitor
        monitor.entry()
    elif action=='project':
        import project
        project.main()
    elif action=='batch':
        import batch
        batch.main()
    else:raise ValueError('不支持该操作')

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,RuntimeError,SyntaxError) as e:
        print('已停止。若移动曾开始，请先核查执行日志。',e,file=sys.stderr)
        sys.exit(1)
