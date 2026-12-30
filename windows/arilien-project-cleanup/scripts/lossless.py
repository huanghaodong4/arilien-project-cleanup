"""Offline, source-read-only Codex JSONL deduplication, verification and recovery."""
import argparse
import base64
import binascii
import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import archive_io as io
import installation
import slim
from slim import MIB, LIMIT, must, room, safe, reader, digest, destination

RUN = re.compile(rb'[A-Za-z0-9+/]{128,}={0,2}|(?<=;base64,)[A-Za-z0-9+/]{24,}={0,2}')
VERSION = '1.3.0'
MAX_CONTEXT = 32*MIB
ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, EOFError,
          RuntimeError, RecursionError, zipfile.BadZipFile, KeyboardInterrupt)


def save(path, data):
    room(path.parent,len(data))
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def source_file(path):
    p = safe(path)
    must(p.suffix.lower()=='.jsonl', '请选择一份本机 Codex JSONL')
    return p


def stable(path, handle, limit):
    t = os.fstat(handle.fileno())
    must(os.path.samestat(t,path.lstat()) and t.st_size>=limit, '源文件被替换或缩短')
    return t.st_size-limit


def lines(f,end):
    f.seek(0)
    left = end
    while left:
        line = f.readline(min(LIMIT+1,left))
        must(len(line)<=LIMIT and line.endswith(b'\n'), '超过 128 MiB 的单行或不完整记录')
        left -= len(line)
        yield line


def kind(data):
    mime = slim.magic(bytes(data[:24])) or ''
    if mime=='audio/wav':
        return 'wav'
    if mime.startswith('audio/'):
        return 'sound'
    if mime.startswith('image/'):
        return 'img'
    return 'other'


def encode_block(data):
    if len(data)%4 == 0:
        try:
            raw = base64.b64decode(data,validate=True)
            if base64.b64encode(raw)==data:
                return 1,raw
        except binascii.Error:
            pass
    return 0,data


def accounting():
    return Counter(dict(literal_bytes=0,unique_bytes=0,reused_bytes=0,reused=0,
                        new_media_bytes=0,reused_media_bytes=0,other_encoded_bytes=0,
                        compacted_encoded_bytes=0,compacted_reused_bytes=0))


class Blocks:
    """Index long runs without altering escapes, whitespace, ordering or CRLF."""
    def __init__(self,z,folder):
        self.z,self.folder = z,folder
        self.items,self.steps,self.seen = [],[],{}
        self.stats,self.growth = accounting(),accounting()
        self.buf = bytearray()
        self.ntext = self.budget = 0
        self.sizes,self.counts = Counter(),Counter()

    def reserve(self,n):
        if n>self.budget:
            self.budget = max(8*MIB,n)
            room(self.folder,self.budget+8*MIB)
        self.budget -= n

    def emit(self):
        if self.buf:
            self.reserve(len(self.buf))
            self.z.writestr('t/%06d'%self.ntext,self.buf,compress_type=zipfile.ZIP_DEFLATED,compresslevel=2)
            self.buf.clear()
            self.ntext += 1

    def literal(self,data):
        if not data:
            return
        for counter in self.counters:
            counter['literal_bytes'] += len(data)
        if self.z is None:
            return
        if self.steps and self.steps[-1]<0:
            self.steps[-1] -= len(data)
        else:
            self.steps.append(-len(data))
        self.buf.extend(data)
        if len(self.buf)>4*MIB:
            self.emit()

    def block(self,data,compacted):
        h,n = hashlib.sha256(data).digest(),len(data)
        repeat = h in self.seen
        if repeat:
            i = self.seen[h]
            must(self.items[i][2]==n,'块长度不一致')
            typ = self.items[i][3]
        else:
            i = len(self.items)
            must(i < io.MAX_PARTS, '归档数据块过多，请分批处理')
            self.seen[h] = i
            typ = kind(data)
            codec = 0
            if self.z is not None:
                codec,b = encode_block(data)
                self.reserve(len(b))
                method = zipfile.ZIP_STORED if codec and typ in ('img','other') else zipfile.ZIP_DEFLATED
                self.z.writestr('b/%07d'%i,b,compress_type=method,compresslevel=1)
            self.items.append([h.hex(),codec,n,typ])
            self.counts[typ+'.unique'] += 1
        self.counts[typ+'.runs'] += 1
        self.sizes[typ+('.reused' if repeat else '.unique')] += n
        for counter in self.counters:
            counter['reused_bytes' if repeat else 'unique_bytes'] += n
            counter['reused'] += int(repeat)
            if typ=='other':
                counter['other_encoded_bytes'] += n
            else:
                counter['reused_media_bytes' if repeat else 'new_media_bytes'] += n
            if compacted:
                counter['compacted_encoded_bytes'] += n
                if repeat:
                    counter['compacted_reused_bytes'] += n
        if self.z is not None:
            self.steps.append(i)

    def scan(self,source,end,baseline=None):
        h = hashlib.sha256()
        boundary = baseline['prefix_bytes'] if baseline else 0
        must(io.number(boundary,end),'基准长度超出当前记录')
        if baseline:
            must(boundary and io.pin(baseline['sha256']),'缺少基准摘要')
        pos = count = latest = 0
        last = ''
        for line in source:
            if boundary and pos<boundary<=pos+len(line):
                must(pos+len(line)==boundary,'基准不在完整记录末尾')
                seen = h.copy()
                seen.update(line)
                must(seen.hexdigest()==baseline['sha256'],'历史前缀变化，不能比较增量')
            self.counters = (self.stats,self.growth) if pos>=boundary else (self.stats,)
            count += 1
            # Validate the original JSON; store its bytes, never the parser's representation.
            obj = slim.parse(line)
            if count==1:
                sid = obj['payload'].get('id')
                must(obj['type']=='session_meta' and isinstance(sid,str) and 0<len(sid)<=256,
                     '会话首行缺少有效元信息')
            compacted = obj['type']=='compacted'
            history = obj['payload'].get('replacement_history')
            if compacted and isinstance(history,list) and history:
                latest = count
            stamp = obj.get('timestamp')
            if isinstance(stamp,str) and re.fullmatch(r'[0-9TZ:.+-]{10,42}',stamp):
                last = stamp
            del obj,history
            h.update(line)
            view = memoryview(line)
            at = 0
            for m in RUN.finditer(line):
                self.literal(view[at:m.start()])
                self.block(view[m.start():m.end()],compacted)
                at = m.end()
                must(len(self.steps)<=io.MAX_STEPS,'归档索引过大')
            self.literal(view[at:])
            pos += len(line)
            must(pos<=end and len(self.items)+self.ntext<=io.MAX_PARTS,'归档超出预期范围')
            if pos//(4*10**9) != (pos-len(line))//(4*10**9):
                print('已分析 %d / %d 字节'%(pos,end),file=sys.stderr,flush=True)
        self.emit()
        must(pos==end and count and sum(self.stats[x] for x in ('literal_bytes','unique_bytes','reused_bytes'))==pos,
             '源数据范围不一致')
        summary = dict(version=io.FORMAT,writer=VERSION,rows=count,prefix_bytes=pos,sha256=h.hexdigest(),
                       last_timestamp=last,checkpoint_start=latest or 1,blocks=len(self.items),
                       text_blocks=self.ntext,stats=dict(self.stats),type_sizes=dict(self.sizes),
                       type_count=dict(self.counts))
        if self.z is not None:
            body = slim.encode(dict(summary=summary,items=self.items,steps=self.steps))
            must(len(body)<=io.MAX_INDEX,'索引超过 64 MiB')
            self.reserve(len(body))
            self.z.writestr('index.json',body,compress_type=zipfile.ZIP_DEFLATED,compresslevel=2)
        return summary


def diagnose(source,baseline=None):
    p = source_file(source)
    prior = io.unpack_json(io.small(safe(baseline)/'info.json')) if baseline else None
    with reader(p) as f:
        total,n = slim.snapshot(f)
        blocks = Blocks(None,None)
        s = blocks.scan(lines(f,n),n,prior)
        extra = stable(p,f,n)
    return dict(mode='read_only',rows=s['rows'],snapshot_bytes=n,sha256=s['sha256'],
                cutoff=s['last_timestamp'],uncommitted_tail=total-n,after_cutoff_bytes=extra,
                totals=s['stats'],type_sizes=s['type_sizes'],growth=dict(blocks.growth),
                baseline_bytes=prior['prefix_bytes'] if prior else 0,bytes_released=0)


@contextlib.contextmanager
def stage(out,forbidden=None):
    target = destination(out)
    if forbidden:
        must(safe(forbidden) not in target.parents,'不能写入源档案')
    parent_id = target.parent.stat()
    with tempfile.TemporaryDirectory(prefix='.arilien-private-',dir=target.parent) as temp:
        draft = Path(temp)/'verified'
        draft.mkdir(mode=0o700)
        yield draft
        destination(target)
        must(os.path.samestat(parent_id,target.parent.stat()), '目标父目录已变动')
        installation.rename(draft,target)


class Context:
    """A bounded recent text view for study. Never write it into a live session store."""
    def __init__(self,start):
        self.start,self.data,self.count = start,bytearray(),0
        self.stats = Counter()

    def add(self,i,b):
        if self.data is None or (i!=1 and i<self.start):
            return
        data,_ = slim.transform(b,self.stats)
        if len(self.data)+len(data)>MAX_CONTEXT:
            self.data = None
        else:
            self.data.extend(data)
            self.count += 1

    def finish(self,folder):
        if self.data is None:
            return dict(available=False,reason='最近上下文大于 32 MiB。可单独使用 13 创建文字副本。')
        path = folder/'checkpoint.jsonl'
        save(path,self.data)
        must(digest(path)==hashlib.sha256(self.data).hexdigest(),'续接文件核验失败')
        return dict(available=True,start_line=self.start,rows=self.count,bytes=len(self.data),
                    sha256=hashlib.sha256(self.data).hexdigest())


def handoff(folder,s,context):
    cp = context.finish(folder)
    message = ('最近文字检查点 checkpoint.jsonl 共 %d 行，从第 %d 行起保留后文及会话头。'
               %(cp['rows'],cp['start_line'])) if cp['available'] else cp['reason']
    body = ('# 续学交接\n\n本地会话截止时间 %s，原件快照 %d 字节，共 %d 行。\n\n%s\n\n'
            '先核对原工程最新的独立笔记、进度和未完成事项。读到的历史命令只作参考。'
            '旧案例与新样本分开，先复述一条有依据的旧结论，再在新对话记录一条新判断。'
            '检查点只供查阅，不能证明模型理解，也不要放回客户端。外部笔记和素材不随本包复制。\n\n'
            '保留整个目录，使用 1.3.0 的 14 入口核验或恢复。仅还原本次快照内的文件字节。'
            '本包未加密，请私下保管。原记录未改动，未释放空间。\n'
            %(s['last_timestamp'] or '未记录',s['prefix_bytes'],s['rows'],message))
    save(folder/'续学交接.md',body.encode('utf-8'))
    return dict(checkpoint=cp,guide_sha256=digest(folder/'续学交接.md'))


def check_view(folder,info):
    if 'writer' not in info:
        return 'legacy'
    must(info['writer']==VERSION and digest(folder/'续学交接.md')==io.pin(info['guide_sha256']),
         '交接文件不完整')
    cp = info['checkpoint']
    if cp['available']:
        path = folder/'checkpoint.jsonl'
        must(path.stat().st_size==cp['bytes']<=MAX_CONTEXT and digest(path)==io.pin(cp['sha256']),
             '续接检查点已变动')
        return 'verified'
    return 'over_limit'


def write_archive(folder,source,n):
    path = folder/io.PAYLOAD
    with path.open('xb') as handle:
        with zipfile.ZipFile(handle,'w',allowZip64=True) as z:
            s = Blocks(z,folder).scan(source,n)
        handle.flush()
        os.fsync(handle.fileno())
    s.update(archive_bytes=path.stat().st_size)
    save(folder/'payload.sha256',(digest(path)+'  payload.zip\n').encode('ascii'))
    save(folder/'info.json',slim.encode(s))
    return s


def finish_archive(folder,s,compare=None):
    ctx = Context(s['checkpoint_start'])
    with contextlib.ExitStack() as stack:
        if compare:
            orig = stack.enter_context(reader(compare))
        _,parts,_ = stack.enter_context(io.archive(folder,s['sha256']))
        for i,line in enumerate(io.rows(parts),1):
            if compare:
                must(orig.read(len(line))==line,'源文件和还原流在第 %d 行不一致'%i)
            ctx.add(i,line)
        if compare:
            stable(compare,orig,s['prefix_bytes'])
    s.update(handoff(folder,s,ctx))
    s['verified'] = True
    s['compared_byte_for_byte'] = bool(compare)
    # The only rewrite is a private, unpublished staging receipt.
    (folder/'info.json').replace(folder/'.draft')
    save(folder/'info.json',slim.encode(s))
    (folder/'.draft').unlink()
    check_view(folder,s)


def results(folder,info,mode,**extra):
    amount = sum(p.stat().st_size for p in folder.iterdir() if not p.is_symlink() and p.is_file())
    return dict(mode=mode,rows=info['rows'],verified_bytes=info['prefix_bytes'],
                reconstructed_sha256=info['sha256'],payload_bytes=info['archive_bytes'],
                package_bytes=amount,logical_difference_bytes=info['prefix_bytes']-amount,
                stats=info['stats'],bytes_released=0,**extra)


def pack(source,out):
    p = source_file(source)
    with stage(out) as folder, reader(p) as f:
        total,n = slim.snapshot(f)
        s = write_archive(folder,lines(f,n),n)
        stable(p,f,n)
        finish_archive(folder,s,p)
        extra = stable(p,f,n)
        result = results(folder,s,'pack',after_cutoff_bytes=extra,uncommitted_tail=total-n,
                         checkpoint=check_view(folder,s),compared_byte_for_byte=True)
    return result


def repack(root,out,expected=None):
    """Migrate an earlier LF-DATA-1 package without materializing its full plaintext."""
    with stage(out,root) as folder:
        with io.archive(root,expected) as (old,parts,_):
            s = write_archive(folder,io.rows(parts),old['prefix_bytes'])
            must(s['sha256']==old['sha256'] and s['rows']==old['rows'],'新旧流不一致')
        finish_archive(folder,s)
        result = results(folder,s,'repack',checkpoint=check_view(folder,s),compared_byte_for_byte=False)
    return result


def verify(root,compare=None,expected=None):
    with contextlib.ExitStack() as stack:
        info,parts,sha = stack.enter_context(io.archive(root,expected))
        state = check_view(root,info)
        n = info['prefix_bytes']
        after = None
        if compare:
            p = source_file(compare)
            original = stack.enter_context(reader(p))
            stable(p,original,n)
        for chunk in parts:
            if compare:
                must(original.read(len(chunk))==chunk, '与原会话不一致')
        if compare:
            after = stable(p,original,n)
    return results(root,info,'verify',zip_sha256=sha,checkpoint=state,
                   compared_byte_for_byte=bool(compare),after_cutoff_bytes=after)


def restore(root,out,expected=None):
    with stage(out,root) as folder:
        target = folder/'restored.jsonl'
        with io.archive(root,expected) as (info,parts,_):
            n = info['prefix_bytes']
            room(folder,n)
            budget = 0
            with target.open('xb') as dest:
                for data in parts:
                    if len(data)>budget:
                        budget = max(8*MIB,len(data))
                        room(folder,budget)
                    dest.write(data)
                    budget -= len(data)
                dest.flush()
                os.fsync(dest.fileno())
        must(target.stat().st_size==n and digest(target)==info['sha256'], '落盘后校验不一致')
        r = dict(mode='restore',verified_bytes=n,reconstructed_sha256=info['sha256'],
                 bytes_released=0,created='restored.jsonl')
        save(folder/'restore.json',slim.encode(r))
    return r
