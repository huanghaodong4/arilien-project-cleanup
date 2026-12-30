"""Portable, synthetic export tests. Never read a real user session."""
import base64, json, gzip, os, tempfile, io, contextlib
from pathlib import Path
from unittest.mock import patch
import slim as sl

def run():
    passed=[]
    def ok(x,label):
        if not x:raise AssertionError(label)
        passed.append(label)
    def reject(label,fn,*args):
        try:fn(*args)
        except (OSError,ValueError,EOFError):passed.append(label);return
        raise AssertionError(label)
    with tempfile.TemporaryDirectory(prefix='arilien-slim-qa-',dir=Path.home() if sl.ui.WIN else None) as d:
        base=Path(d).resolve()
        src=base/'原始.jsonl'
        out=base/'副本'
        def record(typ,p):return sl.encode(dict(type=typ,payload=p,timestamp='2026-01-01T00:00:00Z'))
        audio=base64.b64encode(b'RIFFabcdWAVEfmt '+b'\0'*200).decode()
        image=base64.b64encode(b'\xff\xd8\xff\xe0'+b'J'*200+b'\xff\xd9').decode()
        au='data:audio/wav;base64,'+audio
        im='data:image/jpeg;base64,'+image
        example='代码示例 data:audio/wav;base64, 不能删'
        initial=[record('session_meta',dict(id='00000000-0000-4000-8000-000000001200')),
                record('response_item',dict(type='message',role='user',content=[dict(type='input_text',text='要保留这句话')])),
                record('response_item',dict(type='function_call_output',output=[dict(type='input_audio',audio_url=au),
                    dict(type='input_image',image_url=im,detail='auto'),dict(type='input_text',text=example)])),
                record('event_msg',dict(type='item_completed',item={'aggregated_output':audio+'\n尾注','text':json.dumps({'url':im})})),
                record('compacted',dict(message='保留结论',replacement_history=[dict(type='input_image',image_url=im)])),
                record('response_item',dict(type='message',role='assistant',content=[dict(type='output_text',text='声画对照 🎧')])),
                record('response_item',dict(type='reasoning',encrypted_content='opaque'+audio))]
        body=b''.join(initial)
        src.write_bytes(body+b'{"unfinished"')
        with contextlib.redirect_stdout(io.StringIO()):
            result=sl.export(src,out)
            ok(result['ignored_incomplete_bytes']==len(b'{"unfinished"'),'截断尾行留在源文件')
            ok(src.read_bytes()==body+b'{"unfinished"','源字节完全未改')
            ok(sl.inspect(out)['verified'],'压缩包 CRC 与逐行校验')
            with gzip.open(out/sl.ARCHIVE) as f:rows=[sl.parse(b) for b in f]
            ok(len(rows)==len(initial),'行序一一对应')
            items=rows[2]['payload']['output']
            ok([v['type'] for v in items]==['input_text']*3 and 'auto' in items[1]['text'],'保留工具顺序与图像细节属性')
            ok(items[2]['text']==example and rows[1]['payload']['content'][0]['text']=='要保留这句话','保留正常文本和代码示例')
            obj=rows[3]['payload']['item']
            ok(audio not in obj['aggregated_output'] and obj['aggregated_output'].endswith('尾注'),'工具裸音频与邻接文字')
            ok(im not in obj['text'] and 'omitted' in json.loads(obj['text'])['url'],'嵌套截图不破坏内层 JSON')
            ok('omitted' in rows[4]['payload']['replacement_history'][0]['text'],'压缩历史内媒体处理')
            ok(rows[-1]['payload']['encrypted_content']=='opaque'+audio,'不解释加密字段')
            ok(sl.unpack(out,base/'extract')['rows']==7,'全量解压')
            ok(sl.unpack(out,base/'cut',True)['rows']==4,'最近检查点保留元信息和后文')
            reject('不覆盖已有目录',sl.export,src,out)
            forbidden=base/'.codex'/'sessions';forbidden.mkdir(parents=True)
            reject('拒绝写回会话库',sl.export,src,forbidden/'new')
            with patch.object(sl,'RESERVE',2**63):
                reject('低空间暂停',sl.export,src,base/'low')
            if not sl.ui.WIN:
                linked=base/'link.jsonl';linked.symlink_to(src)
                reject('拒绝源链接',sl.export,linked,base/'ref')
            complete=body+record('event_msg',dict(type='task_complete'))
            src.write_bytes(complete)
            ok(sl.verify_pair(src,out,result)==len(complete)-len(body),'追加尾部与快照单独计量')
            src.write_bytes(complete.replace(b'opaque',b'OPAQUE'))
            reject('拒绝快照中段变化',sl.verify_pair,src,out,result)
            src.write_bytes(initial[0]+b'{bad}\n')
            reject('损坏行停止',sl.export,src,base/'broken')
            ok(not (base/'broken').exists(),'未通过核验不发布副本')
            with (out/sl.ARCHIVE).open('ab') as f:f.write(b'x')
            reject('副本损坏可检出',sl.inspect,out)
        from collections import Counter
        for sep in ('…12680 chars truncated…','\n... command output truncated for persistence ...\n'):
            raw=audio+sep+('A'*32742)+'\n'
            c=Counter()
            projected=sl.visit(raw,c,'aggregated_output')
            ok(sep in projected and 'A'*256 not in projected and c['truncated_tails']==1,'已识别的截断媒体首尾均消除')
        unknown='x…2468 chars truncated…'+'A'*1024
        ok(sl.visit(unknown,Counter(),'text')==unknown,'保留无媒体证据的长文本')
    return passed
