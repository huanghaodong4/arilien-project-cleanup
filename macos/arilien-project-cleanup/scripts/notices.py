"""Group presentation only. The original graph, warnings and hold conditions are authoritative."""
import os,re
import html_media

def history(source,files):
    parts=source.split('/')
    # A backup promoted to a live entry, or reached by one, is live evidence.
    item=files.get(source)
    if not item or item['state']=='实需' or 'entries' in item.get('reasons',{}):
        return None
    if len(parts)>=3 and parts[0]=='.film-backups' and parts[1] not in ('','.','..'):
        return '/'.join(parts[:2]),'/'.join(parts[2:])
    if len(parts)==2 and parts[0]=='.film-backups' and parts[1].lower().endswith(('.html','.htm')):
        return parts[0],parts[1]
    if re.fullmatch(r'\.openfilm/history/objects/[0-9a-f]{2}/[0-9a-f]{38,62}',source):
        return ('.openfilm/history/objects','history-object')
    return None

def normalized(root,h,target):
    # Replace only the exact snapshot component of this source, never basename-match.
    path=target.replace('\\','/') if os.name=='nt' else target
    base=(str(root).replace('\\','/') if os.name=='nt' else str(root)).rstrip('/')+'/'+h[0]+'/'
    if path.startswith(base) and not {'..','.'}.intersection(path[len(base):].split('/')):
        return ('same-snapshot',path[len(base):])
    return ('literal',target)

def warning_source(text,files):
    # Scan messages have a known path prefix, including possible spaces.
    for pos in range(len(text)-1,-1,-1):
        if text[pos]==' ' and text[:pos] in files:
            return text[:pos],text[pos+1:]
    return '',text

def referenced_history(files):
    """A normal file can use a snapshot even without a declared entry.
    Propagate through referenced backups, leaving isolated cycles grouped.
    No change to the underlying graph, states or action guards.
    """
    archived={name for name in files if history(name,files)}
    if not archived:return set()
    todo=[name for name in files if name not in archived]
    active=set()
    while todo:
        for child in files[todo.pop()].get('deps',()):
            if child in archived and child not in active:
                active.add(child)
                todo.append(child)
    return active

def partition(a,channel):
    files=a['files']
    related=channel=='related'
    raw=a['notes'] if channel=='notes' else a['safety'][channel]
    active=referenced_history(files) if raw else set()
    live=[];groups={}
    for i,item in enumerate(raw,1):
        if related:source,target,reason=item
        else:
            source,target=warning_source(item,files)
            reason='暂缓原因' if channel=='blocked' else '扫描提示'
        h=None if source in active else history(source,files)
        if not h or (related and h[1]=='history-object'):
            live.append((source,target,reason,[i]))
            continue
        if related:
            key=(h[1],reason,normalized(a['root'],h,target))
        else:
            # Free-text warnings can contain truncated paths. Group only identical
            # displayed messages in the same snapshot-relative source, retaining all IDs.
            key=(h[1],target)
        if key not in groups:groups[key]=(source,target,reason,[])
        groups[key][3].append(i)
    return live,list(groups.values())

def stats(live,groups):
    return dict(live=len(live),historical=sum(len(g[3]) for g in groups),
                groups=len(groups),display=len(live)+len(groups))

def describe(label,data):
    return ('%s　单列 %d 条，历史 %d 条归为 %d 组。'%
            (label,data['live'],data['historical'],data['groups']))

def index(a,report,table):
    result={'summary':[]}
    rows=[]
    for key,label in [('related','关联线索'),('notes','扫描提示'),('blocked','暂缓原因')]:
        live,groups=partition(a,key)
        result[key]=stats(live,groups)
        result['summary'].append(describe(label,result[key]))
        for kind,items in [('单列','live'),('历史','group')]:
            for src,target,reason,ids in (live if items=='live' else groups):
                rows.append((label,kind,src,target,reason,len(ids),','.join(map(str,ids))))
    # Distinguish a broken relative path from an absent asset. Count source
    # references, not unique media, and keep active and historical totals apart.
    media={}
    for src,target,reason in a['safety']['related']:
        if reason not in (html_media.OTHER_COPY,html_media.MISSING):continue
        counts=media.setdefault(src,[0,0])
        counts[0 if reason==html_media.OTHER_COPY else 1]+=1
    if media:
        active=referenced_history(a['files'])
        tally={'单列':[0,0],'历史':[0,0]}
        examples=[]
        for src,(found,missing) in media.items():
            kind='历史' if src not in active and history(src,a['files']) else '单列'
            tally[kind][0]+=found
            tally[kind][1]+=missing
        for src,target,reason in a['safety']['related']:
            if reason not in (html_media.OTHER_COPY,html_media.MISSING):continue
            if src not in active and history(src,a['files']):continue
            examples.append([src,os.path.relpath(target,a['root']),reason])
            if len(examples)==3:break
        result['html_examples']=examples
        result['html_media']=tally
        for name,(found,missing) in tally.items():
            if found+missing:
                result['summary'].append('%s HTML 中 %d 条媒体路径未解析。根目录有同路径文件 %d 条，未匹配 %d 条。按引用计数，不能据此判断原片丢失。'%(name,found+missing,found,missing))
    table(report/'notice-index.csv','来源|范围|示例入口|路径或提示示例|类型|出现次数|原始序号（从1起）',rows)
    return result

def holds(a):
    # Show global media risks before long filename lists. Never change blocked.
    raw=a['safety']['blocked']
    live,old=partition(a,'blocked')
    result=[raw[ids[0]-1] for src,_,_,ids in sorted(live,key=lambda r:bool(r[0]))]
    for src,text,reason,ids in old:
        result.append('历史记录 %d 项，示例 %s　%s'%(len(ids),src,text))
    return result
