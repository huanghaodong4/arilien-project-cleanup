"""A test fixture only. Does not accept project paths, approvals or real trash."""
import time,os,sys,tempfile,json,hashlib,pathlib,io,contextlib,subprocess,random
from pathlib import Path
from collections import Counter
from time import perf_counter as clock
orig=Path.home().resolve()
source=Path(__file__).resolve().parent/'arilien-project-cleanup/scripts'
sys.path.insert(0,str(source))
import actions as a
import batch as bt
assert __debug__ and Path(a.__file__).resolve()==source/'actions.py'
def write(p,x):p.write_text(json.dumps(x))
def files(r):
 return {n.relative_to(r).as_posix(): (('link',os.readlink(n)) if n.is_symlink() else (n.lstat().st_ino,a.digest(n))) for n in r.rglob('*') if n.is_file() or n.is_symlink()}
def expect(why,fn,*args):
 try:fn(*args)
 except ValueError as e:
  if why in str(e):return
  raise
 raise RuntimeError('missing guard '+why)
def appcheck(r):
 subprocess.run([sys.executable,'-I','-B','reader.py'],cwd=r,check=True)
def trial(folder,split):
 root=folder/'fixture'; folder.mkdir(); root.mkdir()
 for name in ('render','outdated','cache','raw','output','shared'):(root/name).mkdir()
 gen=random.Random(72);manifest={}
 for group in ('render','outdated','cache'):
  for n in range(32):
   path=group+'/'+str(n)+'.bin';content=gen.randbytes(65536)
   (root/path).write_bytes(content);manifest[path]=hashlib.sha256(content).hexdigest()
 (root/'raw/take.bin').write_bytes(gen.randbytes(4096))
 (root/'render/current.bin').write_bytes(b'CURRENT INPUT')
 (root/'output/master.bin').write_bytes((root/'raw/take.bin').read_bytes()+(root/'render/current.bin').read_bytes())
 (root/'reader.py').write_text("from pathlib import Path\nassert Path('raw/take.bin').read_bytes()+Path('render/current.bin').read_bytes()==Path('output/master.bin').read_bytes()\n")
 (root/'draft.notes').write_bytes(b'undecided')
 (root/'shared/original.bin').write_bytes(b'hardlink')
 os.link(root/'shared/original.bin',root/'cache/alias.bin')
 (folder/'external-source').write_bytes(b'external-original')
 (root/'cache/shortcut').symlink_to(folder/'external-source')
 origs=files(root)
 policy={'level':'L3','entries':{'reader.py':'test user entry'},'retired':{'outdated':'old preview set'},'rebuildable':{'render':'seeded demo','cache':'seeded demo'},'protect':{'raw':'test master'}}
 write(folder/'policy.json',policy)
 steps=Counter();stats=Counter();guard=[]
 def op(label,f,*args):
  t=clock()
  with contextlib.redirect_stdout(io.StringIO()):res=f(*args)
  steps[label]+=clock()-t;return res
 batches=[['render'],['outdated'],['cache']] if split else [['render','outdated','cache']]
 todo=[];approved=set()
 for step,dirs in enumerate(batches):
  rep=folder/('report-'+str(step));pkg=folder/('independent-'+str(step));sel=folder/('selection-'+str(step)+'.json')
  op('scan',a.scan,root,rep,folder/'policy.json',False,todo[-1][0] if todo else None)
  if step==2:assert 'outdated' in a.load(rep/'audit.json')['safety']['empty_rules']
  audit=a.load(rep/'audit.json');items=audit['files']
  picked={n for n,r in items.items() if r['state'].endswith('候选') and n.split('/')[0] in dirs}
  expected={n for n in manifest if n.split('/')[0] in dirs}
  assert picked==expected
  if step==0:
   assert items['render/current.bin']['state']=='实需'
   assert all(not items[n]['state'].endswith('候选') for n in set(origs)-set(manifest))
   stats.update({r['state']:sum(1 for v in items.values() if v['state']==r['state']) for r in items.values()})
   for n in ('render/current.bin','raw/take.bin','draft.notes','cache/alias.bin','cache/shortcut'):
    expect('受保护',a.subset,audit,[items[n]['id']]);guard.append(n)
  op('package',a.package,rep,pkg)
  op('verify',a.verify,rep,pkg,[sys.executable,'-I','-B','reader.py'])
  assert all('cache/shortcut' in warning for warning in audit['notes']),audit['notes']
  write(sel,dict(ids=sorted(items[n]['id'] for n in picked),impact='simulation only',recovery='regenerate deterministic test data',external_review='synthetic fixture; links explicitly excluded',test_result='reader.py reproduced master',warnings={str(i):'isolated external shortcut excluded' for i in range(len(audit['notes']))},unresolved=[]))
  if not split:
   with (root/'cache/0.bin').open('rb') as held:expect('在用',a.prep,rep,sel)
   guard.append('busy')
  op('prepare',a.prep,rep,sel)
  plan=a.load(rep/'plan.json')
  assert Path(plan['root'])==root and {z['path']:z['sha'] for z in plan['items']}=={n:manifest[n] for n in expected}
  assert a.trash_root()==folder.parent/'test-home/.Trash'
  bundle=folder/('bundle-'+str(step))
  op('review',bt.review,bundle,[rep])
  token=a.digest(bundle/'review.json')
  groups=','.join(a.load(bundle/'review.json')['projects'][0]['groups'])
  def once(h):bt.apply(bundle,h,once=groups)
  if not split:
   expect('清单摘要不符',once,'0'*64);guard.append('wrong plan')
   (root/'new-edit.bin').write_bytes(b'new unrelated project edit')
   expect('目录已变化',once,token);guard.append('changed after review')
   (root/'new-edit.bin').rename(folder/'new-edit.bin')
  op('move',once,token)
  assert bt.verify_receipt(bundle,a.digest(bundle/'receipt.json'))==len(expected)
  rep=bundle/'execution/P1';token=a.digest(rep/'plan.json')
  receipt=a.load(rep/'receipt.json')
  assert receipt['count']==len(expected) and receipt['log']==a.digest(rep/'move.jsonl')
  approved.update(expected)
  assert files(root)=={k:v for k,v in origs.items() if k not in approved}
  op('retained_test',appcheck,root)
  todo.append((rep,token))
 if not split:
  conflict=root/'cache/0.bin';conflict.write_bytes(b'local edit')
  expect('恢复位置冲突',a.restore,*todo[0]);assert conflict.read_bytes()==b'local edit'
  guard.append('restore conflict');conflict.rename(folder/'local-edit.bin')
 assert bt.verify_receipt(bundle,a.digest(bundle/'receipt.json'),True)==96
 assert files(root)==origs and (folder/'external-source').read_bytes()==b'external-original'
 appcheck(root)
 return dict(batches=len(batches),originals=len(origs),moved=len(approved),restored=len(approved),timings={k:round(v,4) for k,v in steps.items()},before_restore=round(sum(steps.values())-steps['restore'],3),protected=dict(stats),checks=guard)
with tempfile.TemporaryDirectory(prefix='space-skill-lab-') as temp:
 lab=Path(temp).resolve()
 home=lab/'test-home';(home/'.Trash').mkdir(parents=True)
 os.environ.update(HOME=str(home),CFFIXED_USER_HOME=str(home),TMPDIR=str(lab))
 assert Path.home().resolve()==home and home!=orig and a.trash_root()==home/'.Trash' and a.trash_root().resolve()==home/'.Trash'
 with contextlib.redirect_stdout(io.StringIO()):
  result=trial(lab/'check',False)
 assert result['moved']==result['restored']==96 and result['originals']==104
 print('自测通过。104 项样例中，96 项已移入测试废纸篓并恢复，8 项留在原位。')

import checks101
print('1.0.1–1.0.3 扩展自测通过',len(checks101.run()),'项。')

import checks110
print('1.1.0 文件记录与推荐通过',len(checks110.run()),'项。')

import checks120
print('1.2.0 会话副本核验通过',len(checks120.run()),'项。')

import checks130
print('1.3.0 无损归档与恢复通过',len(checks130.run()),'项。')
