"""Offline HTML attributes. Resolve local media at the referring document, never by basename."""
from html import unescape
from html.parser import HTMLParser
import os
from pathlib import Path
import re
from urllib.parse import unquote
import media_guard as mg

OTHER_COPY='HTML 相对路径未解析，项目根目录有同路径文件，需核实'
MISSING='HTML 相对路径未解析，未找到匹配文件'

class Sources(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values=set()
        self.base=False

    def handle_starttag(self,tag,attrs):
        for key,value in attrs:
            if not value:continue
            if tag=='base' and key=='href':self.base=True
            if key=='src' or (key=='poster' and tag=='video') or key=='href' and tag in ('a','link'):
                self.values.add(value.strip())

def path_value(value):
    return unquote(value.split('#',1)[0].split('?',1)[0].strip())

def inspect(root,web,n,text,files,graph,blocks,related,index=None):
    if not n.lower().endswith(('.html','.htm')):return set()
    parser=Sources()
    try:
        parser.feed(text)
        parser.close()
    except (ValueError,AssertionError,RecursionError):
        blocks.add(n+' HTML 结构待核，请检查原始媒体引用')
        return set()
    done=set()
    for raw in sorted(parser.values):
        if not raw or raw.lower().startswith(('data:','blob:')):continue
        if len(raw)>4096 or any(ord(c)<32 for c in raw):
            blocks.add(n+' HTML 路径异常，请复核')
            continue
        value=path_value(raw)
        if not value:continue
        v=value.replace(chr(92),'/')
        media=mg.suffix(v) in mg.MEDIA
        if '\x00' in v or len(v)>4096:
            blocks.add(n+' HTML 路径异常，请复核')
            continue
        # Retain the existing platform-specific absolute file and remote guards.
        if re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:',v) or v.startswith('//'):
            if media:blocks.add('HTML 使用固定或远程媒体路径，请复核')
            continue
        if parser.base and media:
            blocks.add(n+' HTML 指定了基准地址，请在原页面核对媒体')
            continue
        base=web if v.startswith('/') else (root/n).parent
        q=Path(os.path.normpath(base/v.lstrip('/')))
        if not q.is_relative_to(root):
            if media:
                related.add((n,str(q),'工程外媒体引用'))
                blocks.add(n+' HTML 引用工程外媒体，请复核')
                done.add(value)
            continue
        key=q.relative_to(root).as_posix()
        name=index.get(key.casefold()) if index is not None else key
        if name in files and name!=n:
            graph[n].add(name)
            if media and files[name].get('kind')!='file':
                blocks.add(n+' HTML 媒体不是可直接核验的普通文件')
                related.add((n,str(q),'链接或特殊文件'))
        elif media:
            # A document in a subfolder cannot borrow a namesake from the root.
            # Still protect that possible source if this snapshot will be restored.
            fallback=index.get(v.casefold()) if index is not None else v
            found=fallback in files and fallback!=n and files[fallback]['kind']=='file'
            if found:graph[n].add(fallback)
            related.add((n,str(q),OTHER_COPY if found else MISSING))
            blocks.add(n+' HTML 媒体路径未解析，请核对关联线索')
        if media:done.add(value)
    return done

def handled(raw,done):
    return bool(done) and path_value(unescape(raw.strip())) in done

