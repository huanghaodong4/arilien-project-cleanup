"""Exercise only newly created local fixtures. Never open a real rollout."""
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
import zipfile

import lossless as lf
import slim


def run():
    passed = []
    def ok(cond,name):
        if not cond:
            raise AssertionError(name)
        passed.append(name)
    def reject(label,fn,*args):
        try:
            fn(*args)
        except lf.ERRORS:
            passed.append(label)
        else:
            raise AssertionError(label)
    def row(t,**payload):
        return slim.encode(dict(type=t,payload=payload,timestamp='2026-01-01T00:00:00Z'))[:-1]+b'\r\n'
    with tempfile.TemporaryDirectory(dir=Path.home() if slim.ui.WIN else None) as temp:
        base = Path(temp).resolve()
        src = base/'会话 测试.jsonl'
        out = base/'零 损失'
        first = row('session_meta',id='offline-test')
        wav = base64.b64encode(b'RIFFabcdWAVE'+b'\x11'*321).decode('ascii')
        png = base64.b64encode(b'\x89PNG\r\n\x1a\n'+b'\xee'*211).decode('ascii')
        pair = [{'type':'input_audio','audio_url':'data:audio/wav;base64,'+wav},
                {'type':'input_image','image_url':'data:image/png;base64,'+png}]
        note = dict(type='message',role='assistant',content=[dict(type='output_text',text='先预测观众留言')])
        second = row('response_item',type='message',role='user',content=pair)
        compact = row('compacted',replacement_history=[note,dict(type='message',role='user',content=pair)])
        tail = row('response_item',type='function_call_output',output='汉字 🎬 '+'A'*129+' '+'Z'*432)
        raw = first+second+compact+tail
        pin = hashlib.sha256(raw).hexdigest()
        src.write_bytes(raw)
        diag = lf.diagnose(src)
        ok(diag['snapshot_bytes']==len(raw) and list(base.iterdir())==[src],'只读诊断不写文件')
        amount = len(wav)+len(png)
        stats = diag['totals']
        ok(stats['new_media_bytes']==amount and stats['reused_media_bytes']==amount,'首见与复用音画')
        ok(stats['compacted_reused_bytes']==amount and stats['other_encoded_bytes']>0,'上下文重复与未知编码分开')
        result = lf.pack(src,out)
        ok(result['verified_bytes']==len(raw) and result['compared_byte_for_byte'],'逐字节与原件比对')
        ok(result['bytes_released']==0 and result['logical_difference_bytes']==len(raw)-sum(x.stat().st_size for x in out.iterdir()),'计入小文件开销')
        ok(lf.verify(out,src,pin)['reconstructed_sha256']==pin,'独立摘要和原件双重核验')
        cp = (out/'checkpoint.jsonl').read_bytes()
        ok('先预测观众留言'.encode() in cp and wav.encode() not in cp and cp.count(b'\n')==3,'交接保留最近有效文字')
        restored = base/'另存'
        lf.restore(out,restored,pin)
        ok((restored/'restored.jsonl').read_bytes()==raw,'还原 CRLF、中文、非标准编码和空白')
        reject('禁止覆盖恢复结果',lf.restore,out,restored)
        reject('禁止在原档案内恢复',lf.restore,out,out/'bad')
        reject('禁止覆盖档案',lf.pack,src,out)
        reject('错误回执不放行',lf.restore,out,base/'failed','0'*64)
        ok(not (base/'failed').exists(),'失败不留下恢复目标')
        for name in ('.codex','sessions','archived_sessions','OneDrive','CloudStorage'):
            d = base/name
            d.mkdir()
            reject('阻止写入 '+name,lf.restore,out,d/'bad')
        src.write_bytes(raw+second+b'{"incomplete"')
        ok(lf.verify(out,src)['after_cutoff_bytes']==len(second)+13,'后续追加可辨认')
        inc = lf.diagnose(src,out)
        ok(inc['growth']['reused_media_bytes']==amount and inc['growth']['new_media_bytes']==0,'增量复用已有音画')
        partial = lf.pack(src,base/'partial')
        ok(partial['uncommitted_tail']==13 and partial['rows']==5,'不纳入末尾半条')
        src.write_bytes(raw.replace(b'offline',b'testing'))
        reject('旧内容变化拒绝增量',lf.diagnose,src,out)
        reject('原始内容不匹配',lf.verify,out,src)
        src.write_bytes(first)
        reject('源记录截短',lf.verify,out,src)
        src.write_bytes(first+b'invalid\n')
        reject('坏行不能建档',lf.pack,src,base/'failed')
        src.write_bytes(raw)
        again = lf.repack(out,base/'迁移',pin)
        ok(again['reconstructed_sha256']==pin,'再归档不产生原件明文')
        with patch.object(lf,'MAX_CONTEXT',1):
            ok(lf.pack(src,base/'限额')['checkpoint']=='over_limit','检查点超限明确降级')
        with patch.object(slim.shutil,'disk_usage',return_value=type('Capacity',(),dict(free=1))()):
            reject('低空间不恢复',lf.restore,out,base/'low')
            reject('低空间不建档',lf.pack,src,base/'low')
        if not slim.ui.WIN:
            link = base/'link.jsonl'
            link.symlink_to(src)
            reject('拒绝链接来源',lf.pack,link,base/'bad')
        before = (out/'info.json').read_bytes()
        meta = json.loads(before)
        meta['rows'] += 1
        (out/'info.json').write_bytes(slim.encode(meta))
        reject('回执字段不一致',lf.verify,out)
        (out/'info.json').write_bytes(before)
        (out/'checkpoint.jsonl').write_bytes(cp+b' ')
        reject('检查点改动可见',lf.verify,out)
        (out/'checkpoint.jsonl').write_bytes(cp)
        side = out/'payload.sha256'
        payload = out/'payload.zip'
        data = payload.read_bytes()
        payload.write_bytes(data[:-30])
        reject('损坏的档案不恢复',lf.restore,out,base/'bad')
        # Forge a self-consistent ZIP checksum, leaving an invalid internal index.
        def corrupt(change):
            payload.write_bytes(data)
            with zipfile.ZipFile(payload) as z:
                items = {name:z.read(name) for name in z.namelist()}
            index = json.loads(items['index.json'])
            change(index,items)
            items['index.json'] = slim.encode(index)
            with zipfile.ZipFile(payload,'w') as z:
                for name,body in items.items():
                    z.writestr(name,body)
            meta = json.loads(before)
            meta['archive_bytes'] = payload.stat().st_size
            (out/'info.json').write_bytes(slim.encode(meta))
            side.write_text(slim.digest(payload)+'  payload.zip\n',encoding='ascii')
        corrupt(lambda m,b:m['steps'].append(1<<30))
        reject('索引越界',lf.verify,out)
        corrupt(lambda m,b:b.update({'../bad':b'bad'}))
        reject('错误归档路径',lf.restore,out,base/'bad')
        corrupt(lambda m,b:b.update({'b/0000000':b'A'*len(b['b/0000000'])}))
        reject('数据块被改写',lf.restore,out,base/'bad')
        ok(not (base/'bad').exists() and (restored/'restored.jsonl').read_bytes()==raw and
           not list(base.glob('.arilien-*')) and src.read_bytes()==raw,'原件不变且失败无残留')
        src.write_bytes(first)
        textonly = lf.pack(src,base/'纯文字')
        ok(textonly['stats']['unique_bytes']==0 and lf.verify(base/'纯文字')['rows']==1,'无媒体记录')
    return passed
