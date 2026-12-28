#!/usr/bin/env python3
# Copyright (C) 2026 Mike (Tech Nugget)
# SPDX-License-Identifier: GPL-3.0-only
# Repair common TXT->EPUB chapter-detection errors in an existing EPUB.
# Standard library only. Run: python repair_epub.py input.epub [output.epub]
import posixpath, re, sys, zipfile, tempfile, os, urllib.parse
from pathlib import Path
from xml.etree import ElementTree as ET

OPF = 'http://www.idpf.org/2007/opf'
NCX = 'http://www.daisy.org/z3986/2005/ncx/'
XHTML = 'http://www.w3.org/1999/xhtml'
CONTAINER = 'urn:oasis:names:tc:opendocument:xmlns:container'
ET.register_namespace('', OPF)
ET.register_namespace('dc', 'http://purl.org/dc/elements/1.1/')
ET.register_namespace('opf', OPF)
ET.register_namespace('', NCX)
ET.register_namespace('', XHTML)

# Valid headings need a real heading delimiter after the chapter/volume unit.
NUM = r'0-9〇零一二三四五六七八九十百千万两兩０１２３４５６７８９'
VALID_HEAD = re.compile(rf'^\s*(?:第[{NUM}]+(?:卷|章|回|节|節|集|部|篇|幕)(?=$|[\s　:：、。．·・—-])|序章|序言|楔子|引子|前言|後記|后记|終章|终章|尾聲|尾声|番外|插圖|插图|特典)', re.I)


def local(tag): return tag.rsplit('}', 1)[-1]
def get_text(root):
    return re.sub(r'\s+', ' ', ''.join(root.itertext())).strip()
def norm_heading(s):
    s = re.sub(r'^\s*未知\s*', '', s)
    s = re.sub(r'^\s*第['+NUM+r']+卷\s*', '', s)
    return re.sub(r'[\s　]+', '', s).strip('　 \t\r\n')
def first_body_text(root):
    body = next((e for e in root.iter() if local(e.tag) == 'body'), root)
    return get_text(body)
def parse_xml(data):
    return ET.fromstring(data)

def repair(src, dst):
    with zipfile.ZipFile(src, 'r') as zin:
        files = {i.filename: (i, zin.read(i.filename)) for i in zin.infolist()}
    container_path = 'META-INF/container.xml'
    container = parse_xml(files[container_path][1])
    rootfile = next(e for e in container.iter() if local(e.tag) == 'rootfile')
    opf_path = rootfile.attrib['full-path']
    opf = parse_xml(files[opf_path][1])
    base = str(Path(opf_path).parent).replace('.', '')
    def resolve(href):
        # Manifest hrefs are URIs: strip any fragment and percent-decoding
        # before using one as a zip member name.
        href = urllib.parse.unquote(href.split('#', 1)[0])
        parent = posixpath.dirname(opf_path)
        return posixpath.normpath(posixpath.join(parent, href)) if parent else posixpath.normpath(href)
    manifest = next(e for e in opf.iter() if local(e.tag) == 'manifest')
    spine = next(e for e in opf.iter() if local(e.tag) == 'spine')
    items = {e.attrib.get('id'): e for e in list(manifest) if local(e.tag) == 'item'}
    id_to_path = {i: resolve(e.attrib['href']) for i,e in items.items() if 'href' in e.attrib}
    spine_refs = [e for e in list(spine) if local(e.tag) == 'itemref']
    spine_ids = [e.attrib.get('idref') for e in spine_refs]
    ncx_id = spine.attrib.get('toc')
    ncx_path = id_to_path.get(ncx_id)
    ncx = parse_xml(files[ncx_path][1]) if ncx_path and ncx_path in files else None
    navpoints = []
    if ncx is not None:
        for e in ncx.iter():
            if local(e.tag) == 'navPoint':
                label = next((get_text(x) for x in e.iter() if local(x.tag) == 'text'), '')
                content = next((x.attrib.get('src') for x in e.iter() if local(x.tag) == 'content'), None)
                target = content.split('#',1)[0] if content else None
                target = urllib.parse.unquote(target) if target else target
                ncx_dir = posixpath.dirname(ncx_path)
                target_path = posixpath.normpath(posixpath.join(ncx_dir, target)) if target and ncx_dir else target
                navpoints.append((e,label,target_path))
    removed_ids, merged = set(), []
    # Parse XHTML documents in spine order.
    docs = {}
    for iid in spine_ids:
        p = id_to_path.get(iid)
        if p and p in files and p.endswith(('.xhtml','.html')):
            try: docs[iid] = parse_xml(files[p][1])
            except ET.ParseError: pass
    # 1) Remove false chapter splits: e.g. "第五十三部隊的一員，在..." was mistaken for "第...部".
    for idx, (node,label,path) in enumerate(navpoints):
        if not label or VALID_HEAD.match(label):
            continue
        # Only treat it as a false split when the label is the beginning of the target's body text.
        target_id = next((iid for iid,p in id_to_path.items() if p == path), None)
        if target_id not in spine_ids or target_id not in docs or target_id in removed_ids: continue
        bodytxt = first_body_text(docs[target_id])
        if not bodytxt.startswith(label[:min(24,len(label))]): continue
        pos = spine_ids.index(target_id)
        if pos == 0: continue
        prev_pos = pos - 1
        while prev_pos >= 0 and spine_ids[prev_pos] in removed_ids: prev_pos -= 1
        if prev_pos < 0: continue
        prev_id = spine_ids[prev_pos]
        if prev_id not in docs: continue
        prev_body = next((e for e in docs[prev_id].iter() if local(e.tag) == 'body'), None)
        cur_body = next((e for e in docs[target_id].iter() if local(e.tag) == 'body'), None)
        if prev_body is None or cur_body is None: continue
        for child in list(cur_body):
            prev_body.append(child)
        files[id_to_path[prev_id]] = (files[id_to_path[prev_id]][0], ET.tostring(docs[prev_id], encoding='utf-8', xml_declaration=True))
        removed_ids.add(target_id); merged.append((label, prev_id, target_id))
    # 2) Remove title-only pages duplicated by the immediately following chapter body.
    # A title page must be very short and the next document must begin with the same heading sans volume prefix.
    for pos in range(len(spine_ids)-1):
        iid, nextid = spine_ids[pos], spine_ids[pos+1]
        if iid in removed_ids or nextid in removed_ids or iid not in docs or nextid not in docs: continue
        title = first_body_text(docs[iid])
        nxt = first_body_text(docs[nextid])
        if len(title) > 80 or not VALID_HEAD.match(title): continue
        title_n = norm_heading(title)
        next_n = norm_heading(nxt[:max(100,len(title)*2)])
        if title_n and (next_n.startswith(title_n) or title_n in next_n[:len(title_n)+20]):
            removed_ids.add(iid); merged.append(('duplicate title page: '+title, None, iid))
    # Update spine and manifest.
    for e in list(spine):
        if local(e.tag) == 'itemref' and e.attrib.get('idref') in removed_ids: spine.remove(e)
    for iid in removed_ids:
        item = items.get(iid)
        if item is not None: manifest.remove(item)
    # Remove NCX navpoints targeting removed documents, then renumber playOrder.
    if ncx is not None:
        removed_paths = {id_to_path[i] for i in removed_ids if i in id_to_path}
        for parent in ncx.iter():
            for child in list(parent):
                if local(child.tag) == 'navPoint':
                    content = next((x.attrib.get('src') for x in child.iter() if local(x.tag) == 'content'), None)
                    if content:
                        href = urllib.parse.unquote(content.split('#',1)[0])
                        ncx_dir = posixpath.dirname(ncx_path)
                        path = posixpath.normpath(posixpath.join(ncx_dir, href)) if ncx_dir else posixpath.normpath(href)
                        if path in removed_paths: parent.remove(child)
        order=0
        for e in ncx.iter():
            if local(e.tag)=='navPoint':
                e.attrib['playOrder']=str(order); order+=1
        files[ncx_path] = (files[ncx_path][0], ET.tostring(ncx, encoding='utf-8', xml_declaration=True))
    # Save updated OPF.
    files[opf_path] = (files[opf_path][0], ET.tostring(opf, encoding='utf-8', xml_declaration=True))
    # Write EPUB with mimetype first and uncompressed as required.
    with zipfile.ZipFile(dst, 'w') as zout:
        names = list(files)
        if 'mimetype' in names:
            info,data=files['mimetype']; zout.writestr(info, data, compress_type=zipfile.ZIP_STORED); names.remove('mimetype')
        for name in names:
            if name in {id_to_path[i] for i in removed_ids if i in id_to_path}: continue
            info,data=files[name]
            # Ensure updated XML files use deflate while retaining original metadata where practical.
            zout.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return merged, sorted(removed_ids)

if __name__ == '__main__':
    if len(sys.argv) not in (2,3):
        print('Usage: python repair_epub.py input.epub [output.epub]'); sys.exit(2)
    src=Path(sys.argv[1])
    dst=Path(sys.argv[2]) if len(sys.argv)==3 else src.with_name(src.stem+'_repaired.epub')
    changes, removed = repair(src,dst)
    print(f'Wrote: {dst}')
    print(f'Removed split/title-only spine documents: {len(removed)}')
    for label,prev,cur in changes: print(f' - {label} (merged into {prev or "following chapter body"}; removed {cur})')
