"""Read LF-DATA-1 archives without extracting ZIP paths or executing bundled code."""
import base64
import contextlib
import hashlib
import json
import os
import re
import stat
import zipfile
from collections import OrderedDict

import slim
from slim import must, reader, safe, MIB, LIMIT

FORMAT = 'LF-DATA-1'
PAYLOAD = 'payload.zip'
MAX_INDEX = 64 * MIB
MAX_PARTS = 500000
MAX_STEPS = 2000000
HEX = re.compile(r'[0-9a-f]{64}')
NAME = re.compile(r'index\.json|b/[0-9]{7}|t/[0-9]{6}')
CACHE = 96 * MIB


def number(v, limit):
    return type(v) is int and 0 <= v <= limit


def pin(text):
    must(isinstance(text, str) and HEX.fullmatch(text), '校验码格式错误')
    return text


def small(path, limit=MIB):
    with reader(path) as f:
        data = f.read(limit+1)
        must(len(data) <= limit, '元数据超过上限')
        return data


def stamp(path):
    t = safe(path).lstat()
    return t.st_dev, t.st_ino, t.st_size, t.st_mtime_ns, t.st_ctime_ns


def unpack_json(data):
    obj = json.loads(data, object_pairs_hook=slim.unique)
    must(isinstance(obj, dict), '元数据类型错误')
    return obj


def load_index(z, info):
    entries = z.infolist()
    must(len(entries) <= MAX_PARTS+1 and len(z.NameToInfo) == len(entries), 'ZIP 条目重复或过多')
    for e in entries:
        must(NAME.fullmatch(e.filename) and e.orig_filename == e.filename and
             not stat.S_ISLNK(e.external_attr >> 16) and not e.flag_bits & 1 and
             e.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
             0 < e.file_size <= (MAX_INDEX if e.filename == 'index.json' else LIMIT+4*MIB),
             '未知或过大的归档条目')
    index = unpack_json(z.read('index.json'))
    s, items, steps = index['summary'], index['items'], index['steps']
    must(isinstance(s, dict) and s['version'] == FORMAT and
         all(info.get(k) == v for k,v in s.items()), '索引与回执不一致')
    pin(s['sha256'])
    must(number(s['prefix_bytes'], 2**63-1) and s['prefix_bytes'] and
         number(s['rows'], s['prefix_bytes']) and s['rows'] and
         number(s['text_blocks'], MAX_PARTS) and number(s['blocks'], MAX_PARTS) and
         isinstance(items, list) and len(items) == s['blocks'] and
         len(entries) == len(items)+s['text_blocks']+1 and
         isinstance(steps, list) and 0 < len(steps) <= MAX_STEPS, '索引数量错误')
    sizes = []
    for i, (h,codec,n,kind) in enumerate(items):
        pin(h)
        must(number(codec,1) and number(n,LIMIT) and n and kind in ('img','wav','sound','other'),
             '数据块描述错误')
        size = z.getinfo('b/%07d'%i).file_size
        must((4*((size+2)//3) if codec else size) == n, '数据块长度异常')
        sizes.append(n)
    text_bytes = sum(z.getinfo('t/%06d'%i).file_size for i in range(s['text_blocks']))
    demand = total = 0
    for step in steps:
        must(type(step) is int and -s['prefix_bytes'] <= step < len(items), '块序号越界')
        if step < 0:
            demand -= step
            total -= step
        else:
            total += sizes[step]
    must(demand == text_bytes and total == s['prefix_bytes'], '还原长度与索引不符')
    return index


def pieces(z, meta):
    """Only a fully consumed iterator has been verified."""
    s, items = meta['summary'], meta['items']
    cache = OrderedDict()
    visited = bytearray(len(items))
    held = tn = at = 0
    text = b''
    for step in meta['steps']:
        if step < 0:
            need = -step
            while need:
                if at == len(text):
                    text = z.read('t/%06d'%tn)
                    tn += 1
                    at = 0
                    must(text, '正文数据缺失')
                end = min(at+need,len(text))
                yield text[at:end]
                need -= end-at
                at = end
        elif step in cache:
            cache.move_to_end(step)
            yield cache[step]
        else:
            h, codec, n, _ = items[step]
            b = z.read('b/%07d'%step)
            if codec:
                b = base64.b64encode(b)
            must(len(b)==n and hashlib.sha256(b).hexdigest()==h, '归档数据块校验失败')
            visited[step] = 1
            while cache and held+len(b)>CACHE:
                held -= len(cache.popitem(last=False)[1])
            if len(b)<=CACHE:
                cache[step] = b
                held += len(b)
            yield b
    must(tn==s['text_blocks'] and at==len(text) and all(visited), '归档中存在遗漏或未使用的数据块')


def checked(z, meta):
    s = meta['summary']
    h = hashlib.sha256()
    length = lines = 0
    for data in pieces(z,meta):
        h.update(data)
        length += len(data)
        lines += data.count(b'\n')
        yield data
    must(length==s['prefix_bytes'] and lines==s['rows'] and h.hexdigest()==s['sha256'],
         '完整还原流的长度、行数或 SHA-256 不符')


@contextlib.contextmanager
def archive(folder, expected=None):
    root = safe(folder)
    paths = [root/PAYLOAD, root/'info.json', root/'payload.sha256']
    before = [stamp(p) for p in paths]
    info = unpack_json(small(paths[1]))
    tokens = small(paths[2],512).decode('ascii').split()
    must(len(tokens)==2 and tokens[1]==PAYLOAD, '需要 payload.sha256 和匹配的归档')
    checksum = pin(tokens[0])
    if expected is not None:
        must(pin(expected)==info['sha256'], '原件回执不匹配')
    with reader(paths[0]) as handle:
        must(os.fstat(handle.fileno()).st_size==info['archive_bytes'], '归档大小不符')
        h = hashlib.sha256()
        for buf in iter(lambda:handle.read(4*MIB),b''):
            h.update(buf)
        must(h.hexdigest()==checksum, '压缩包校验失败')
        handle.seek(0)
        with zipfile.ZipFile(handle) as z:
            index = load_index(z,info)
            stream = checked(z,index)
            yield info, stream, checksum
            must(next(stream,None) is None, '还原流未完整读取')
    must(before==[stamp(p) for p in paths], '验证期间归档被更改')


def rows(stream):
    buf = bytearray()
    for piece in stream:
        pos = 0
        while pos < len(piece):
            end = piece.find(b'\n', pos)+1
            cut = end or len(piece)
            must(len(buf)+cut-pos <= LIMIT, '单行超过 128 MiB')
            buf.extend(memoryview(piece)[pos:cut])
            if end:
                yield bytes(buf)
                buf.clear()
            pos = cut
    must(not buf, '最后一行不完整')
