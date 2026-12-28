#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (C) 2026 Mike (Tech Nugget)
# SPDX-License-Identifier: GPL-3.0-only
"""Basic ebook convertor — independent ebook conversion utility.

Standard-library GUI and EPUB/TXT handling. Optional Chinese conversion uses OpenCC locally or the official 繁化姬 online API.
"""
from __future__ import annotations
import html, os, posixpath, queue, re, sys, uuid, zipfile, tempfile, threading, json, urllib.parse, urllib.request, urllib.error, webbrowser
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET
from tkinter import Tk, StringVar, BooleanVar, filedialog, messagebox, ttk

APP_NAME = "Basic ebook convertor"
VERSION = "1.4.0"


class ConversionCancelled(Exception):
    """Raised when the user cancels a running job."""


def enable_windows_dpi_awareness() -> None:
    """Opt in to per-monitor DPI awareness before any window exists.

    Without this, Windows renders the Tk window at 96 DPI and bitmap-scales
    it on 125%/150% displays, which is what made the whole app look blurry.
    Must run before Tk() is created; a manifest may already have set it, in
    which case these calls simply fail and are ignored.
    """
    if sys.platform != 'win32':
        return
    import ctypes
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == -4
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE == 2 (Windows 8.1+)
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass
NS = {'opf': 'http://www.idpf.org/2007/opf', 'dc':'http://purl.org/dc/elements/1.1/', 'ncx':'http://www.daisy.org/z3986/2005/ncx/'}
ET.register_namespace('', NS['opf']); ET.register_namespace('dc', NS['dc']); ET.register_namespace('ncx', NS['ncx'])

# Only standalone, heading-like lines are considered. The chapter number must
# be followed by a plausible separator/title, preventing 部隊/部分 prose false positives.
CHAPTER_PATTERNS = [
    re.compile(r'^第\s*[零〇一二三四五六七八九十百千兩两\d]+\s*(?:卷|冊|册)\s*(?:第\s*[零〇一二三四五六七八九十百千兩两\d]+\s*(?:章|節|节|話|话|回|幕|篇|部)\s*)?.+$'),
    re.compile(r'^第\s*[零〇一二三四五六七八九十百千兩两\d]+\s*(?:章|節|节|話|话|回|幕|篇)\s*[^。！？!?；;]{0,70}$'),
    re.compile(r'^(?:序章|終章|终章|序幕|終幕|终幕|前言|後記|后记|尾聲|尾声|插圖|插图|特典(?:小冊子|小册子)?|番外篇|外傳|外传)(?:\s+|[：:：、—–-].*)?.*$'),
    re.compile(r'^第\s*[零〇一二三四五六七八九十百千兩两\d]+\s*(?:卷|冊|册)\s*(?:序章|終章|终章|後記|后记|插圖|插图|特典|番外篇).*$'),
]

# Characters that are common in real Chinese/Japanese prose. Used to score
# candidate decodings: the correct one is full of these, mojibake is not.
_COMMON_CHARS = set(
    '的一是在不了有和人這中大為上個國我以要他時來用們生到作地於出就分對成會可主發年動同工也能下過子說產種面而方後多定行學法所民得經十三之進著等部度家電力裡如水化高自二理起小物現實加量都兩體制機當使點從業本去把性好應開它合還因由其些然前外天命政四日那社義事平形相全表間樣與關各重新線內數正心反你明看原又麼利比或但質氣第向道命此變條只沒結解問意建月公無系軍很情者最立代想已通並提直題黨程展五果料象員革位入常文總次品式活設及管特件長求老頭基資邊流路級少圖山統接知較將組見計別她手角期根論運農指幾九區強放決'
    '们国这为个来时过还进远运边达选适遗邓郑邮邻释里针钉钮钱铁铃铅银铜铝铭镇镜钟钢录锦键锻镀'
    'はがをにのへとでもあるいるするなることものためようからまでより'
)

def _decoding_score(text: str) -> float:
    score = 0.0
    for ch in text:
        code = ord(ch)
        if ch in _COMMON_CHARS:
            score += 3
        elif 0x3040 <= code <= 0x30FF:      # hiragana / katakana
            score += 2
        elif 0xE000 <= code <= 0xF8FF:      # private use: classic mojibake
            score -= 10
        elif 0xFF61 <= code <= 0xFF9F:      # halfwidth katakana: mojibake
            score -= 3
        elif code == 0xFFFD or (code < 0x20 and ch not in '\n\r\t'):
            score -= 5
    return score

def decode_text(path: Path, encoding: str = 'auto') -> str:
    """Decode a TXT file. encoding='auto' detects; anything else is exact."""
    data = path.read_bytes()
    if encoding and encoding != 'auto':
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError) as exc:
            raise RuntimeError(f'無法用 {encoding} 編碼讀取這個檔案，請換一個編碼或選「自動偵測」。') from exc
    if data.startswith(b'\xef\xbb\xbf'): return data.decode('utf-8-sig')
    if data.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')): return data.decode('utf-32')
    if data.startswith((b'\xff\xfe', b'\xfe\xff')): return data.decode('utf-16')
    # BOM-less UTF-16 with mostly-ASCII text: a NUL in every second byte.
    # (CJK UTF-16 has no such pattern; it is scored as a candidate below.)
    sample = data[:4096]
    if len(sample) >= 100:
        even_nuls = sample[0::2].count(0) / max(1, len(sample[0::2]))
        odd_nuls = sample[1::2].count(0) / max(1, len(sample[1::2]))
        try:
            if odd_nuls > 0.3 and even_nuls < 0.05: return data.decode('utf-16le')
            if even_nuls > 0.3 and odd_nuls < 0.05: return data.decode('utf-16be')
        except UnicodeDecodeError:
            pass
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        pass
    # GB18030 "decodes" almost any byte sequence, so try-in-order can never
    # reach Big5 or Shift-JIS. Score every candidate that decodes strictly
    # and keep the one that reads like real prose.
    best = None
    for order, enc in enumerate(('gb18030', 'big5', 'cp932', 'utf-16le', 'utf-16be')):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        score = _decoding_score(text) - order * 0.5  # tie-break: earlier wins
        if best is None or score > best[0]:
            best = (score, text)
    if best is not None:
        return best[1]
    return data.decode('utf-8', errors='replace')

def _split_api_chunks(text: str, max_chars: int = 100_000):
    """Split long text without losing characters; prefer newline boundaries."""
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            boundary = text.rfind('\n', start + max_chars // 2, end)
            if boundary > start:
                end = boundary + 1
        chunks.append(text[start:end])
        start = end
    return chunks

def convert_with_fanhuaji(text: str, converter: str, progress=None, cancel_event=None) -> str:
    """Convert through 繁化姬's official API. Requires an internet connection.

    progress(done_chunks, total_chunks) is called after each chunk;
    cancel_event is checked between chunks (a chunk already sent cannot
    be recalled, but no further text is sent after cancelling).
    """
    if not text:
        return text
    endpoint = 'https://api.zhconvert.org/convert'
    converted = []
    chunks = _split_api_chunks(text)
    for index, chunk in enumerate(chunks, 1):
        if cancel_event is not None and cancel_event.is_set():
            raise ConversionCancelled()
        if progress is not None:
            progress(index - 1, len(chunks))
        payload = urllib.parse.urlencode({
            'text': chunk,
            'converter': converter,
            'outputFormat': 'json',
        }).encode('utf-8')
        request = urllib.request.Request(
            endpoint, data=payload,
            headers={'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                     'User-Agent': f"Basic-Ebook-convertor/{VERSION}"},
            method='POST')
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode('utf-8'))
        except Exception as exc:
            raise RuntimeError(
                '無法連線至繁化姬 API。請檢查網路連線，或改用 OpenCC／不轉換。原始錯誤：' + str(exc)
            ) from exc
        if result.get('code') != 0:
            raise RuntimeError('繁化姬 API 回報錯誤：' + str(result.get('msg') or '未知錯誤'))
        data = result.get('data') or {}
        if not isinstance(data.get('text'), str):
            raise RuntimeError('繁化姬 API 回應格式不符合預期。')
        converted.append(data['text'])
        if progress is not None:
            progress(index, len(chunks))
    return ''.join(converted)

def maybe_convert_chinese(text: str, mode: str, progress=None, cancel_event=None) -> str:
    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelled()
    if mode == 'none': return text
    if mode in ('fanhuaji_traditional', 'fanhuaji_taiwan'):
        return convert_with_fanhuaji(text, 'Traditional' if mode == 'fanhuaji_traditional' else 'Taiwan', progress, cancel_event)
    try:
        from opencc import OpenCC
    except Exception:
        raise RuntimeError('尚未安裝 OpenCC。若要使用 OpenCC，請執行 Install_OpenCC.bat；也可以選擇「繁化姬」線上模式或「不轉換」。')
    configs = {'s2t':'s2t', 's2tw':'s2tw', 's2hk':'s2hk', 't2s':'t2s', 't2tw':'t2tw', 't2hk':'t2hk'}
    return OpenCC(configs[mode]).convert(text)


_TRAD_ONLY = set('這裡們國書讀寫聽說話語認讓過還進遠運邊達選適遺鄧鄭郵鄰釋針釘鈕錢鐵鈴鉛銀銅鋁銘鎮鏡鐘鋼錄錦鍵鍛鍍臺灣灣麼麼為麼麼')
_SIMP_ONLY = set('这里们国书读写听说语认让过还进远运边达选适遗邓郑邮邻释针钉钮钱铁铃铅银铜铝铭镇镜钟钢录锦键锻镀台湾么为')

def detect_language(text: str, conversion: str = 'none') -> str:
    """BCP-47 language tag for the EPUB metadata.

    The conversion mode already knows the result's script/region; with no
    conversion, count script-distinctive characters in the text itself.
    """
    by_conversion = {
        's2t': 'zh-Hant', 's2tw': 'zh-Hant-TW', 's2hk': 'zh-Hant-HK',
        't2s': 'zh-Hans', 't2tw': 'zh-Hant-TW', 't2hk': 'zh-Hant-HK',
        'fanhuaji_traditional': 'zh-Hant', 'fanhuaji_taiwan': 'zh-Hant-TW',
    }
    if conversion in by_conversion:
        return by_conversion[conversion]
    sample = text[:200_000]
    kana = sum(0x3040 <= ord(ch) <= 0x30FF for ch in sample)
    hangul = sum(0xAC00 <= ord(ch) <= 0xD7A3 for ch in sample)
    trad = sum(ch in _TRAD_ONLY for ch in sample)
    simp = sum(ch in _SIMP_ONLY for ch in sample)
    latin = sum(ch.isascii() and ch.isalpha() for ch in sample)
    cjk = sum(0x4E00 <= ord(ch) <= 0x9FFF for ch in sample)
    if kana > 50 and kana > cjk * 0.1:
        return 'ja'
    if hangul > 50 and hangul > cjk:
        return 'ko'
    if trad or simp:
        return 'zh-Hant' if trad >= simp else 'zh-Hans'
    if cjk:
        return 'zh'
    if latin:
        return 'en'
    return 'zh'

def is_heading(line: str) -> bool:
    s = re.sub(r'^[\s\u3000★☆※◆◇●○■□▶▷]+|[\s\u3000★☆※◆◇●○■□▶▷]+$', '', line)
    if not s or len(s) > 100: return False
    # Avoid prose lines and likely dialogue, including Japanese-style quotes.
    if s.startswith(('「','『','“','"','‘','（','(')): return False
    if re.search(r'[。！？!?；;]$', s):
        # A few backmatter labels may be punctuated; ordinary sentences are not headings.
        if not re.match(r'^(?:後記|后记|序章|終章|终章|特典|插圖|插图)', s): return False
    return any(p.match(s) for p in CHAPTER_PATTERNS)

def split_sections(text: str):
    lines = text.replace('\r\n','\n').replace('\r','\n').split('\n')
    headings = [(i, re.sub(r'^[\s\u3000]+|[\s\u3000]+$', '', line)) for i,line in enumerate(lines) if is_heading(line)]
    # If no structural headings are found, make one section from the full text.
    if not headings: return [('正文', '\n'.join(lines))]
    # Merge adjacent duplicate titles and ignore title-only splits where the next
    # section starts with the same title after an optional volume prefix.
    compact=[]
    for idx,title in headings:
        if compact and compact[-1][1] == title: continue
        compact.append((idx,title))
    sections=[]
    pre='\n'.join(lines[:compact[0][0]]).strip()
    if pre: sections.append(('前言', pre))
    for j,(start,title) in enumerate(compact):
        end = compact[j+1][0] if j+1<len(compact) else len(lines)
        body='\n'.join(lines[start+1:end]).strip()
        # Filter obvious short duplicate title lines at the top of the body.
        body_lines=body.splitlines()
        while body_lines and not body_lines[0].strip(): body_lines.pop(0)
        if body_lines:
            first=re.sub(r'^[\s\u3000]+|[\s\u3000]+$', '', body_lines[0])
            norm=lambda x: re.sub(r'^第\s*[零〇一二三四五六七八九十百千兩两\d]+\s*(?:卷|冊|册)\s*', '', x)
            if first == title or norm(first) == norm(title): body_lines.pop(0)
        sections.append((title, '\n'.join(body_lines).strip()))
    # Drop repeated empty/title-only sections; retain legitimate empty chapter only if not duplicated.
    cleaned=[]
    for title,body in sections:
        if cleaned and title == cleaned[-1][0] and not body: continue
        cleaned.append((title,body))
    return cleaned

def safe_name(s: str) -> str:
    s=re.sub(r'[\\/:*?"<>|]+','_',s).strip(' .')
    return s[:100] or 'book'

COVER_MEDIA_TYPES = {
    '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
    '.gif': 'image/gif', '.webp': 'image/webp',
}

def write_epub(txt_path: Path, out_path: Path, conversion='none', title_override='',
               encoding='auto', author='', cover_path=None, progress=None, cancel_event=None):
    """Write an EPUB 3 book (with NCX kept for older readers)."""
    raw = decode_text(txt_path, encoding)
    converted = maybe_convert_chinese(raw, conversion, progress, cancel_event)
    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelled()
    sections = split_sections(converted)
    book_title = title_override.strip() or txt_path.stem
    book_author = (author or '').strip()
    language = detect_language(converted, conversion)
    uid = 'urn:uuid:' + str(uuid.uuid4())
    modified = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    cover_bytes = None
    cover_name = cover_media = None
    if cover_path:
        cover_file = Path(cover_path)
        cover_media = COVER_MEDIA_TYPES.get(cover_file.suffix.lower())
        if cover_media is None:
            raise RuntimeError('封面圖片只支援 JPG、PNG、GIF 或 WebP。')
        if not cover_file.is_file():
            raise RuntimeError('找不到封面圖片：' + str(cover_file))
        cover_bytes = cover_file.read_bytes()
        if not cover_bytes:
            raise RuntimeError('封面圖片是空的：' + str(cover_file))
        cover_name = 'cover' + cover_file.suffix.lower()

    with tempfile.TemporaryDirectory() as td:
        root = Path(td); (root/'META-INF').mkdir(); (root/'OEBPS').mkdir()
        (root/'mimetype').write_bytes(b'application/epub+zip')
        (root/'META-INF/container.xml').write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" '
            'media-type="application/oebps-package+xml"/></rootfiles></container>',
            encoding='utf-8')
        manifest = []; spine = []; navpoints = []; nav_items = []

        if cover_bytes is not None:
            (root/'OEBPS'/cover_name).write_bytes(cover_bytes)
            cover_xhtml = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
                f'xml:lang="{language}" lang="{language}"><head><title>{html.escape(book_title)}</title>'
                '<meta charset="utf-8"/><style>body{margin:0;text-align:center;}'
                'img{max-width:100%;max-height:100%;}</style></head>'
                f'<body><section epub:type="cover"><img src="{cover_name}" '
                f'alt="{html.escape(book_title)}"/></section></body></html>')
            (root/'OEBPS/cover.xhtml').write_text(cover_xhtml, encoding='utf-8')
            manifest.append(f'<item id="cover-image" href="{cover_name}" media-type="{cover_media}" properties="cover-image"/>')
            manifest.append('<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>')
            spine.append('<itemref idref="cover"/>')

        for i, (heading, body) in enumerate(sections, 1):
            fname = f'chapter{i:04d}.xhtml'; itemid = f'chap{i}'
            paras = []
            for para in re.split(r'\n\s*\n+', body):
                para = para.strip()
                if para:
                    paras.append('<p>' + html.escape(para).replace('\n', '<br/>') + '</p>')
            xhtml = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
                f'xml:lang="{language}" lang="{language}"><head><title>{html.escape(heading)}</title>'
                '<meta charset="utf-8"/><style>body{line-height:1.8;margin:5%;}'
                'h1{text-align:center;font-size:1.4em;margin:2em 0;}'
                'p{text-indent:2em;margin:.5em 0;}</style></head><body>'
                f'<h1>{html.escape(heading)}</h1>' + ''.join(paras) + '</body></html>')
            (root/'OEBPS'/fname).write_text(xhtml, encoding='utf-8')
            manifest.append(f'<item id="{itemid}" href="{fname}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="{itemid}"/>')
            navpoints.append(
                f'<navPoint id="nav{i}" playOrder="{i}"><navLabel>'
                f'<text>{html.escape(heading)}</text></navLabel>'
                f'<content src="{fname}"/></navPoint>')
            nav_items.append(f'<li><a href="{fname}">{html.escape(heading)}</a></li>')

        landmarks = ''
        if cover_bytes is not None:
            landmarks = ('<nav epub:type="landmarks"><ol>'
                         '<li><a epub:type="cover" href="cover.xhtml">Cover</a></li>'
                         '<li><a epub:type="bodymatter" href="chapter0001.xhtml">Start</a></li>'
                         '</ol></nav>')
        nav_xhtml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
            f'xml:lang="{language}" lang="{language}"><head><title>{html.escape(book_title)}</title>'
            '<meta charset="utf-8"/></head><body>'
            f'<nav epub:type="toc"><h1>{html.escape(book_title)}</h1><ol>'
            + ''.join(nav_items) + '</ol></nav>' + landmarks + '</body></html>')
        (root/'OEBPS/nav.xhtml').write_text(nav_xhtml, encoding='utf-8')
        manifest.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
        manifest.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')

        (root/'OEBPS/toc.ncx').write_text(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
            f'<head><meta name="dtb:uid" content="{html.escape(uid)}"/></head>'
            f'<docTitle><text>{html.escape(book_title)}</text></docTitle>'
            '<navMap>' + ''.join(navpoints) + '</navMap></ncx>',
            encoding='utf-8')

        creator = f'<dc:creator>{html.escape(book_author)}</dc:creator>' if book_author else ''
        cover_meta = '<meta name="cover" content="cover-image"/>' if cover_bytes is not None else ''
        opf = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
            f'unique-identifier="BookId" xml:lang="{language}">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:identifier id="BookId">{html.escape(uid)}</dc:identifier>'
            f'<dc:title>{html.escape(book_title)}</dc:title>'
            f'{creator}<dc:language>{language}</dc:language>'
            f'<meta property="dcterms:modified">{modified}</meta>{cover_meta}'
            '</metadata><manifest>' + ''.join(manifest) + '</manifest>'
            '<spine toc="ncx">' + ''.join(spine) + '</spine></package>')
        (root/'OEBPS/content.opf').write_text(opf, encoding='utf-8')

        with zipfile.ZipFile(out_path, 'w') as z:
            z.write(root/'mimetype', 'mimetype', compress_type=zipfile.ZIP_STORED)
            for p in sorted(root.rglob('*')):
                if p.is_file() and p.name != 'mimetype':
                    z.write(p, p.relative_to(root).as_posix(), compress_type=zipfile.ZIP_DEFLATED)

def _local_name(tag: str) -> str:
    return tag.rsplit('}', 1)[-1].lower() if isinstance(tag, str) else ''

_BLOCK_TAGS = {
    'address', 'article', 'aside', 'blockquote', 'caption', 'dd', 'div', 'dt',
    'figcaption', 'figure', 'footer', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'dl', 'header', 'li', 'main', 'ol', 'p', 'pre', 'section', 'summary',
    'table', 'tbody', 'td', 'tfoot', 'th', 'thead', 'tr', 'ul',
}
_SKIP_TAGS = {'head', 'script', 'style', 'nav', 'rt', 'rp'}

def _inline_text(node) -> str:
    """Text of an inline subtree: <br> becomes a newline, ruby readings drop."""
    chunks = [node.text or '']
    for child in list(node):
        tag = _local_name(child.tag)
        if tag == 'br':
            chunks.append('\n')
        elif tag in _SKIP_TAGS or tag == 'img':
            pass
        else:
            chunks.append(_inline_text(child))
        chunks.append(child.tail or '')
    return ''.join(chunks)

def _clean_block_text(text: str) -> str:
    lines = [re.sub(r'[ \t\u3000]+', ' ', line).strip() for line in text.split('\n')]
    return '\n'.join(line for line in lines if line)

def _extract_blocks(node, out: list) -> None:
    """Append (indent, text) blocks in reading order, each exactly once.

    Publisher/Calibre EPUBs mark paragraphs up with div/section/blockquote
    as often as p, so walk every block element. A block that contains other
    blocks contributes only its own inline text; the nested blocks speak for
    themselves, which avoids double-counting.
    """
    tag = _local_name(node.tag)
    if tag in _SKIP_TAGS:
        return
    epub_type = node.attrib.get('{http://www.idpf.org/2007/ops}type', '')
    if any(kind in epub_type.split() for kind in ('toc', 'landmarks', 'page-list')):
        return
    if tag == 'tr':
        cells = [_clean_block_text(_inline_text(c)) for c in list(node)
                 if _local_name(c.tag) in ('td', 'th')]
        cells = [c for c in cells if c]
        if cells:
            out.append(('    ', '\t'.join(cells)))
        return
    children = list(node)
    block_children = [c for c in children if _local_name(c.tag) in _BLOCK_TAGS]
    if tag in _BLOCK_TAGS and not block_children:
        text = _clean_block_text(_inline_text(node))
        if text:
            if tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
                out.append(('  ', text))
            elif tag == 'li':
                out.append(('  - ', text))
            elif tag == 'blockquote':
                out.append(('      ', text))
            else:
                out.append(('    ', text))
        return
    # Container (body/div/section/li with nested blocks...): emit inline
    # runs between block children in order, then recurse into the blocks.
    inline_run = [node.text or '']
    def flush():
        text = _clean_block_text(''.join(inline_run))
        if text:
            out.append(('    ', text))
        inline_run.clear()
    for child in children:
        if _local_name(child.tag) in _BLOCK_TAGS:
            flush()
            _extract_blocks(child, out)
        elif _local_name(child.tag) in _SKIP_TAGS or _local_name(child.tag) == 'img':
            pass
        elif _local_name(child.tag) == 'br':
            inline_run.append('\n')
        else:
            inline_run.append(_inline_text(child))
        if child.tail:
            inline_run.append(child.tail)
    flush()

def epub_to_txt(epub_path: Path, out_path: Path):
    with zipfile.ZipFile(epub_path) as z:
        bad = z.testzip()
        if bad: raise RuntimeError('EPUB 壓縮檔損壞：' + bad)
        container = ET.fromstring(z.read('META-INF/container.xml'))
        rootfile = container.find('.//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile')
        if rootfile is None: raise RuntimeError('找不到 EPUB 的 OPF 索引。')
        opf_name = rootfile.attrib['full-path']
        base = posixpath.dirname(opf_name)
        opf = ET.fromstring(z.read(opf_name)); ns = {'opf': 'http://www.idpf.org/2007/opf'}
        items = {x.attrib['id']: x for x in opf.findall('.//opf:manifest/opf:item', ns)}
        texts = []
        for ref in opf.findall('.//opf:spine/opf:itemref', ns):
            item = items.get(ref.attrib.get('idref'))
            if item is None: continue
            # The EPUB 3 nav document is a table of contents, not content.
            if 'nav' in item.attrib.get('properties', '').split():
                continue
            href = item.attrib.get('href')
            if not href: continue
            # Manifest hrefs are URIs: they may be percent-encoded and may
            # carry a fragment, neither of which is part of the zip member.
            href = urllib.parse.unquote(href.split('#', 1)[0])
            member = posixpath.normpath(posixpath.join(base, href)) if base not in ('', '.', '/') else posixpath.normpath(href)
            try:
                doc = ET.fromstring(z.read(member))
            except KeyError:
                continue
            body = next((e for e in doc.iter() if _local_name(e.tag) == 'body'), doc)
            blocks = []
            _extract_blocks(body, blocks)
            for indent, text in blocks:
                for line in text.split('\n'):
                    texts.append(indent + line)
            if blocks:
                texts.append('')
    if not any(line.strip() for line in texts):
        # Never report success (or let the original be deleted) for an
        # extraction that produced nothing.
        raise RuntimeError('無法從這個 EPUB 擷取到文字內容。')
    out_path.write_text('\n'.join(texts), encoding='utf-8-sig')

def repair_epub(input_path: Path, output_path: Path):
    # Reuse the proven sample-oriented repairer shipped alongside this app.
    candidate=Path(__file__).with_name('repair_epub.py')
    if not candidate.exists(): raise RuntimeError('找不到 repair_epub.py。請將它放在程式旁邊，或重新下載完整套件。')
    import importlib.util
    spec=importlib.util.spec_from_file_location('repair_epub',candidate)
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    mod.repair(input_path, output_path)


def plan_destinations(files, outdir, mode, title):
    """Pair each input with its output path.

    outdir=None means "next to each source file" (not all in the first
    file's folder). Two inputs in one batch that would land on the same
    output get " (2)", " (3)", ... so the second cannot silently overwrite
    the first -- which matters doubly when originals are being deleted.
    """
    planned=[]; used=set()
    for f in files:
        src=Path(f)
        folder=Path(outdir) if outdir else src.parent
        if mode=='txt2epub':
            stem=safe_name(title) if title and len(files)==1 else src.stem
            dst=folder/(stem+'.epub')
        elif mode=='epub2txt':
            dst=folder/(src.stem+'.txt')
        else:
            dst=folder/(src.stem+'_repaired.epub')
        candidate=dst; n=2
        while os.path.normcase(str(candidate)) in used:
            candidate=dst.with_name(f'{dst.stem} ({n}){dst.suffix}'); n+=1
        used.add(os.path.normcase(str(candidate)))
        planned.append((src,candidate))
    return planned


def verify_output(dst: Path, mode: str) -> None:
    """Raise unless dst looks like a complete result for this mode."""
    if not dst.is_file() or dst.stat().st_size==0:
        raise RuntimeError('輸出檔案不存在或是空的。')
    if mode in ('txt2epub','repair'):
        with zipfile.ZipFile(dst) as z:
            bad=z.testzip()
            if bad: raise RuntimeError('產生的 EPUB 損壞：'+bad)


def convert_one(src: Path, dst: Path, mode: str, conv: str, title: str,
                options=None, progress=None, cancel_event=None) -> None:
    """Convert src to dst via a temp file in the same folder.

    The real output only appears (atomically replacing any previous one)
    once conversion and verification have both succeeded, so a failed or
    cancelled run never leaves a partial file behind or clobbers a good
    earlier result. options carries encoding/author/cover for txt2epub.
    """
    options = options or {}
    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelled()
    dst.parent.mkdir(parents=True,exist_ok=True)
    tmp=dst.with_name(f'.{dst.name}.{uuid.uuid4().hex}.tmp')
    try:
        if mode=='txt2epub':
            write_epub(src,tmp,conv,title,
                       encoding=options.get('encoding','auto'),
                       author=options.get('author',''),
                       cover_path=options.get('cover') or None,
                       progress=progress,cancel_event=cancel_event)
        elif mode=='epub2txt': epub_to_txt(src,tmp)
        else: repair_epub(src,tmp)
        if cancel_event is not None and cancel_event.is_set():
            raise ConversionCancelled()
        verify_output(tmp,mode)
        os.replace(tmp,dst)
    finally:
        try: tmp.unlink()
        except OSError: pass


def delete_original(src: Path, dst: Path):
    """Delete src after a verified conversion. Returns (deleted, error).

    Permanent deletion, not the recycle bin -- the UI confirms first.
    Refuses when the output is missing/empty or is the source itself.
    """
    try:
        if os.path.normcase(str(src.resolve()))==os.path.normcase(str(dst.resolve())):
            return False,'輸出檔案與原始檔案相同，已保留原始檔案。'
    except OSError:
        pass
    if not dst.is_file() or dst.stat().st_size==0:
        return False,'輸出檔案不存在或是空的，已保留原始檔案。'
    try:
        src.unlink()
        return True,None
    except OSError as e:
        return False,f'無法刪除原始檔案：{e}'

def _config_path() -> Path:
    override = os.environ.get('BASIC_EBOOK_CONFIG_DIR') or os.environ.get('MIKES_EBOOK_CONFIG_DIR')
    if override:
        return Path(override) / 'config.json'
    if sys.platform == 'win32' and os.environ.get('APPDATA'):
        return Path(os.environ['APPDATA']) / 'BasicEbookConvertor' / 'config.json'
    base = os.environ.get('XDG_CONFIG_HOME') or str(Path.home() / '.config')
    return Path(base) / 'basic-ebook-convertor' / 'config.json'

def load_saved_theme(valid_names, default='light') -> str:
    # Also check the pre-rename config location so an existing theme
    # choice survives the rename to Basic ebook convertor.
    candidates = [_config_path()]
    legacy = Path(str(candidates[0]).replace('BasicEbookConvertor', 'MikesEbookConvertor')
                                   .replace('basic-ebook-convertor', 'mikes-ebook-convertor'))
    if legacy != candidates[0]:
        candidates.append(legacy)
    for path in candidates:
        try:
            name = json.loads(path.read_text(encoding='utf-8')).get('theme')
            if name in valid_names:
                return name
        except Exception:
            continue
    return default

def save_theme(name: str) -> None:
    try:
        path = _config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'theme': name}), encoding='utf-8')
    except Exception:
        pass  # remembering the theme is a nicety, never a failure

class App:
    """Responsive ebook-conversion UI with retro-inspired themes."""
    # Retro skins are colour/font evocations only -- no console logos,
    # artwork, or trademarked names in the UI.
    THEME_ORDER = ['light', 'dark', 'dual', 'wave', 'dmg']
    THEME_LABELS = {
        'light': '☀ 白色', 'dark': '☾ 深色', 'dual': '▦ 雙螢幕藍',
        'wave': '🌊 午夜波浪', 'dmg': '🟩 口袋綠',
    }
    THEME_DESCRIPTIONS = {
        'light': '乾淨明亮的預設主題。',
        'dark': '深藍底色，晚上看書不刺眼。',
        'dual': '雙螢幕掌機風：淺灰藍選單、白卡片、亮藍強調色。',
        'wave': '寬螢幕掌機風：深邃午夜藍、波浪感亮藍、玻璃質感。',
        'dmg': '經典四色綠螢幕風：只用四種綠，配等寬字體。',
    }
    THEMES = {
        'light': {
            'bg':'#edf3ff', 'surface':'#ffffff', 'surface2':'#e2ecff', 'sidebar':'#dbe8ff',
            'sidebar_text':'#172b4d', 'sidebar_muted':'#526887',
            'text':'#172b4d', 'muted':'#526887', 'accent':'#1687f8', 'accent2':'#075fc6',
            'on_accent':'#ffffff', 'on_success':'#ffffff',
            'border':'#c5d5f0', 'input':'#ffffff', 'select':'#1687f8', 'select_fg':'#ffffff',
            'success':'#138a52', 'shadow':'#d6e3fa', 'font':'Segoe UI', 'disabled_fg':'#526887',
        },
        'dark': {
            'bg':'#111a2b', 'surface':'#1b2940', 'surface2':'#263b59', 'sidebar':'#152238',
            'sidebar_text':'#eef5ff', 'sidebar_muted':'#a8bad4',
            'text':'#eef5ff', 'muted':'#a8bad4', 'accent':'#31a4ff', 'accent2':'#0878d2',
            'on_accent':'#ffffff', 'on_success':'#0c1422',
            'border':'#3a5273', 'input':'#101b2d', 'select':'#0878d2', 'select_fg':'#ffffff',
            'success':'#4bd59b', 'shadow':'#0c1422', 'font':'Segoe UI', 'disabled_fg':'#a8bad4',
        },
        # Dual-screen handheld: pale menu screens, white cards, bright blue.
        'dual': {
            'bg':'#d7e3f0', 'surface':'#ffffff', 'surface2':'#eef4fb', 'sidebar':'#b8cfe8',
            'sidebar_text':'#1c2f45', 'sidebar_muted':'#4a637f',
            'text':'#1c2f45', 'muted':'#58718c', 'accent':'#2b7cd3', 'accent2':'#175d9e',
            'on_accent':'#ffffff', 'on_success':'#ffffff',
            'border':'#9db9d6', 'input':'#ffffff', 'select':'#2b7cd3', 'select_fg':'#ffffff',
            'success':'#2e9e5b', 'shadow':'#b9cddd', 'font':'Segoe UI', 'disabled_fg':'#4a637f',
        },
        # Widescreen handheld XMB mood: midnight navy, luminous wave blue.
        'wave': {
            'bg':'#070d1a', 'surface':'#101d33', 'surface2':'#1a2f52', 'sidebar':'#0a1526',
            'sidebar_text':'#eaf2ff', 'sidebar_muted':'#8fa8c8',
            'text':'#eaf2ff', 'muted':'#9db4d6', 'accent':'#4da3ff', 'accent2':'#8fc6ff',
            'on_accent':'#06101f', 'on_success':'#06101f',
            'border':'#2c4a73', 'input':'#0a1526', 'select':'#2563eb', 'select_fg':'#ffffff',
            'success':'#39d98a', 'shadow':'#04070f', 'font':'Segoe UI', 'disabled_fg':'#9db4d6',
        },
        # Classic four-shade green screen: only the four DMG greens.
        'dmg': {
            'bg':'#8bac0f', 'surface':'#9bbc0f', 'surface2':'#8bac0f', 'sidebar':'#306230',
            'sidebar_text':'#9bbc0f', 'sidebar_muted':'#8bac0f',
            'text':'#0f380f', 'muted':'#306230', 'accent':'#0f380f', 'accent2':'#306230',
            'on_accent':'#9bbc0f', 'on_success':'#9bbc0f',
            'border':'#306230', 'input':'#9bbc0f', 'select':'#0f380f', 'select_fg':'#9bbc0f',
            'success':'#306230', 'shadow':'#306230', 'font':'Consolas', 'disabled_fg':'#9bbc0f',
        },
    }

    def __init__(self, root):
        self.root=root
        self.theme_name=load_saved_theme(self.THEME_ORDER)
        self.style=ttk.Style(root)
        self.files=[]
        self.mode=StringVar(value='txt2epub')
        self.conv=StringVar(value='none')
        self.title=StringVar()
        self.author=StringVar()
        self.cover=StringVar()
        self.encoding=StringVar(value='auto')
        self.outdir=StringVar()
        # Job state: the worker thread only talks to the UI through this
        # queue, which the UI polls -- Tkinter is not thread-safe.
        self.job_queue=queue.Queue()
        self.cancel_event=None
        self.running=False
        self.close_after_job=False
        # Off by default on every launch: deleting originals is opt-in
        # per session, never a remembered preference.
        self.delete_originals=BooleanVar(value=False)
        self.status=StringVar(value='就緒 — 請選擇要處理的檔案')
        self.theme_var=StringVar(value=self.theme_name)
        self.current_page='home'
        self.root.title(f'{APP_NAME} {VERSION}')
        # With DPI awareness on, font sizes (in points) scale with the
        # display but pixel geometry does not, so scale the window to
        # match -- capped so it still fits the screen at 150%/200%.
        try:
            dpi=self.root.winfo_fpixels('1i')
        except Exception:
            dpi=96.0
        if sys.platform=='win32':
            try: self.root.tk.call('tk','scaling',dpi/72.0)
            except Exception: pass
        self.ui_scale=min(max(dpi/96.0,1.0),2.5)
        screen_w=self.root.winfo_screenwidth(); screen_h=self.root.winfo_screenheight()
        width=min(int(1100*self.ui_scale),int(screen_w*0.94))
        height=min(int(760*self.ui_scale),int(screen_h*0.92))
        self.root.geometry(f'{width}x{height}')
        self.root.minsize(min(int(820*self.ui_scale),width),min(int(620*self.ui_scale),height))
        self.root.configure(bg=self.THEMES[self.theme_name]['bg'])
        self._set_icon()
        self._build_ui()
        self.apply_theme(self.theme_name, save=False)
        self.update_options()
        self.root.bind('<F5>', lambda e: self.start())
        self.root.bind('<Control-o>', lambda e: self.add_files())
        self.root.bind('<Delete>', self._on_delete_key)
        self.root.bind('<Escape>', self._on_escape_key)
        self.root.protocol('WM_DELETE_WINDOW', self.on_close)
        self.root.after(100, self._poll_job_queue)

    def _editing_text(self):
        """True when focus is in a text field, where Delete/Escape are editing keys."""
        widget=self.root.focus_get()
        return widget is not None and widget.winfo_class() in ('Entry','TEntry','TCombobox','Text')

    def _on_delete_key(self, event=None):
        if not self._editing_text(): self.remove_files()

    def _on_escape_key(self, event=None):
        if not self._editing_text(): self.clear_files()

    def _set_icon(self):
        try:
            icon_path=Path(__file__).with_name('assets')/'BasicEbook.png'
            if icon_path.exists():
                self._icon_img=__import__('tkinter').PhotoImage(file=str(icon_path))
                self.root.iconphoto(True,self._icon_img)
        except Exception:
            pass

    def _build_ui(self):
        self.root.columnconfigure(0,weight=1); self.root.rowconfigure(0,weight=1)
        shell=ttk.Frame(self.root,style='App.TFrame',padding=14); shell.grid(row=0,column=0,sticky='nsew')
        shell.columnconfigure(1,weight=1); shell.rowconfigure(1,weight=1)

        # Header remains separate from the resizable work area.
        header=ttk.Frame(shell,style='Header.TFrame',padding=(18,13)); header.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,12))
        header.columnconfigure(1,weight=1)
        self.logo=ttk.Label(header,text='▣',style='Logo.TLabel',width=3,anchor='center')
        self.logo.grid(row=0,column=0,rowspan=2,sticky='w',padx=(0,12))
        ttk.Label(header,text=APP_NAME,style='Hero.TLabel').grid(row=0,column=1,sticky='w')
        ttk.Label(header,text='CONVERT  •  READ  •  ENJOY',style='Subtitle.TLabel').grid(row=1,column=1,sticky='w',pady=(2,0))
        self.theme_btn=ttk.Button(header,text='🎨 主題',style='Theme.TButton',command=self.toggle_theme)
        self.theme_btn.grid(row=0,column=2,rowspan=2,sticky='e',padx=(12,0))

        # Left navigation/identity panel.
        self.sidebar=ttk.Frame(shell,style='Sidebar.TFrame',padding=14,width=int(205*self.ui_scale)); self.sidebar.grid(row=1,column=0,sticky='nsw',padx=(0,12)); self.sidebar.grid_propagate(False)
        ttk.Label(self.sidebar,text='📚',style='BookMark.TLabel',anchor='center').pack(fill='x',pady=(10,2))
        ttk.Label(self.sidebar,text='BASIC EBOOK',style='Brand.TLabel',anchor='center').pack(fill='x')
        ttk.Label(self.sidebar,text='CONVERTOR',style='BrandSub.TLabel',anchor='center').pack(fill='x',pady=(0,20))
        self.nav_home=ttk.Button(self.sidebar,text='⌂   工作台',style='NavActive.TButton',command=lambda:self.show_page('home')); self.nav_home.pack(fill='x',pady=4)
        self.nav_settings=ttk.Button(self.sidebar,text='⚙   轉換設定',style='Nav.TButton',command=lambda:self.show_page('settings')); self.nav_settings.pack(fill='x',pady=4)
        self.nav_about=ttk.Button(self.sidebar,text='ⓘ   關於本程式',style='Nav.TButton',command=lambda:self.show_page('about')); self.nav_about.pack(fill='x',pady=4)
        ttk.Frame(self.sidebar,style='Sidebar.TFrame').pack(fill='both',expand=True)
        ttk.Label(self.sidebar,text='TXT  ⇄  EPUB',style='Controller.TLabel',anchor='center').pack(fill='x',pady=(10,4))
        ttk.Label(self.sidebar,text=f'Version {VERSION}',style='Small.TLabel',anchor='center').pack(fill='x')

        self.content=ttk.Frame(shell,style='App.TFrame'); self.content.grid(row=1,column=1,sticky='nsew'); self.content.columnconfigure(0,weight=1); self.content.rowconfigure(0,weight=1)
        self._build_home()
        self._build_settings_page()
        self._build_about_page()

        # Sticky bottom action/status bar: never placed in the scrolling area.
        footer=ttk.Frame(shell,style='Footer.TFrame',padding=(14,10)); footer.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(12,0))
        footer.columnconfigure(0,weight=1)
        statusline=ttk.Frame(footer,style='Footer.TFrame'); statusline.grid(row=0,column=0,sticky='ew')
        self.status_dot=ttk.Label(statusline,text='●',style='ReadyDot.TLabel'); self.status_dot.pack(side='left',padx=(0,8))
        ttk.Label(statusline,textvariable=self.status,style='Status.TLabel').pack(side='left',fill='x',expand=True)
        self.progress=ttk.Progressbar(footer,mode='determinate',length=140,maximum=1,value=0)
        self.progress.grid(row=0,column=1,sticky='e',padx=(12,12))
        self.cancelbtn=ttk.Button(footer,text='■  取消',command=self.cancel_job,state='disabled')
        self.cancelbtn.grid(row=0,column=2,sticky='e',padx=(0,8))
        self.runbtn=ttk.Button(footer,text='▶  開始轉換',style='Primary.TButton',command=self.start)
        self.runbtn.grid(row=0,column=3,sticky='e')

    def _build_home(self):
        self.home=ttk.Frame(self.content,style='App.TFrame')
        self.home.grid(row=0,column=0,sticky='nsew'); self.home.columnconfigure(0,weight=1); self.home.rowconfigure(2,weight=1)
        hero=ttk.Frame(self.home,style='HeroPanel.TFrame',padding=(16,10)); hero.grid(row=0,column=0,sticky='ew',pady=(0,8)); hero.columnconfigure(0,weight=1)
        ttk.Label(hero,text='你的電子書工作台',style='PanelTitle.TLabel').grid(row=0,column=0,sticky='w')
        ttk.Label(hero,text='選擇工作模式、加入檔案，然後按下開始。主要操作固定在視窗底部。',style='Muted.TLabel',wraplength=680).grid(row=1,column=0,sticky='w',pady=(4,0))
        modes=ttk.Frame(self.home,style='App.TFrame'); modes.grid(row=1,column=0,sticky='ew',pady=(0,8))
        ttk.Label(modes,text='工作模式',style='Section.TLabel').pack(side='left',padx=(2,14))
        for val,label in [('txt2epub','TXT  →  EPUB'),('epub2txt','EPUB  →  TXT'),('repair','修復 EPUB 章節')]:
            ttk.Radiobutton(modes,text=label,variable=self.mode,value=val,command=self.update_options,style='Mode.TRadiobutton').pack(side='left',padx=(0,10))
        body=ttk.Frame(self.home,style='App.TFrame'); body.grid(row=2,column=0,sticky='nsew'); body.columnconfigure(0,weight=3); body.columnconfigure(1,weight=2); body.rowconfigure(0,weight=1)
        filecard=ttk.Frame(body,style='Card.TFrame',padding=14); filecard.grid(row=0,column=0,sticky='nsew',padx=(0,10)); filecard.columnconfigure(0,weight=1); filecard.rowconfigure(1,weight=1)
        fhead=ttk.Frame(filecard,style='Card.TFrame'); fhead.grid(row=0,column=0,sticky='ew',pady=(0,10)); fhead.columnconfigure(0,weight=1)
        ttk.Label(fhead,text='輸入檔案',style='CardTitle.TLabel').grid(row=0,column=0,sticky='w')
        self.count_label=ttk.Label(fhead,text='0 個檔案',style='Pill.TLabel'); self.count_label.grid(row=0,column=1,sticky='e')
        listwrap=ttk.Frame(filecard,style='Card.TFrame'); listwrap.grid(row=1,column=0,sticky='nsew'); listwrap.columnconfigure(0,weight=1); listwrap.rowconfigure(0,weight=1)
        self.listbox=__import__('tkinter').Listbox(listwrap,height=8,selectmode='extended',borderwidth=0,highlightthickness=1,activestyle='dotbox',font=('Segoe UI',10),exportselection=False)
        self.listbox.grid(row=0,column=0,sticky='nsew')
        self.list_scroll=ttk.Scrollbar(listwrap,orient='vertical',command=self.listbox.yview); self.list_scroll.grid(row=0,column=1,sticky='ns'); self.listbox.configure(yscrollcommand=self.list_scroll.set)
        ttk.Label(filecard,text='支援多選；Ctrl+O 新增、Delete 移除、Esc 清空。',style='Hint.TLabel',wraplength=460).grid(row=2,column=0,sticky='w',pady=(8,10))
        filebuttons=ttk.Frame(filecard,style='Card.TFrame'); filebuttons.grid(row=3,column=0,sticky='ew')
        ttk.Button(filebuttons,text='＋ 新增檔案',command=self.add_files).pack(side='left')
        ttk.Button(filebuttons,text='－ 移除選取',command=self.remove_files).pack(side='left',padx=6)
        ttk.Button(filebuttons,text='清空',command=self.clear_files).pack(side='left')

        options=ttk.Frame(body,style='Card.TFrame',padding=12); options.grid(row=0,column=1,sticky='nsew'); options.columnconfigure(1,weight=1)
        ttk.Label(options,text='轉換選項',style='CardTitle.TLabel').grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,6))
        ttk.Label(options,text='簡繁轉換',style='Field.TLabel').grid(row=1,column=0,columnspan=2,sticky='w')
        self.conv_labels={'不轉換':'none','OpenCC：簡體→繁體':'s2t','OpenCC：簡體→臺灣繁體':'s2tw','OpenCC：簡體→香港繁體':'s2hk','OpenCC：繁體→簡體':'t2s','繁化姬：繁體化（線上）':'fanhuaji_traditional','繁化姬：台灣化（線上）':'fanhuaji_taiwan'}
        self.convbox=ttk.Combobox(options,state='readonly',values=list(self.conv_labels),width=24); self.convbox.set('不轉換'); self.convbox.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(4,6))
        self.convbox.bind('<<ComboboxSelected>>',lambda e:self.conv.set(self.conv_labels[self.convbox.get()]))
        self.conversion_note=ttk.Label(options,text='OpenCC 本機轉換；繁化姬會傳送文字至線上服務。',style='Hint.TLabel',wraplength=340,justify='left'); self.conversion_note.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(0,8))
        ttk.Label(options,text='文字編碼',style='Field.TLabel').grid(row=4,column=0,sticky='w')
        self.encoding_labels={'自動偵測':'auto','UTF-8':'utf-8','Big5（繁體）':'big5','GB18030（簡體）':'gb18030','Shift-JIS（日文）':'cp932','UTF-16':'utf-16'}
        self.encodingbox=ttk.Combobox(options,state='readonly',values=list(self.encoding_labels),width=18); self.encodingbox.set('自動偵測'); self.encodingbox.grid(row=4,column=1,sticky='ew',padx=(8,0))
        self.encodingbox.bind('<<ComboboxSelected>>',lambda e:self.encoding.set(self.encoding_labels[self.encodingbox.get()]))
        ttk.Separator(options).grid(row=5,column=0,columnspan=2,sticky='ew',pady=(8,2))
        ttk.Label(options,text='自訂書名（選填）',style='Field.TLabel').grid(row=6,column=0,sticky='w',pady=(6,0))
        ttk.Label(options,text='作者（選填）',style='Field.TLabel').grid(row=6,column=1,sticky='w',padx=(8,0),pady=(6,0))
        self.title_entry=ttk.Entry(options,textvariable=self.title); self.title_entry.grid(row=7,column=0,sticky='ew',pady=(3,6))
        self.author_entry=ttk.Entry(options,textvariable=self.author); self.author_entry.grid(row=7,column=1,sticky='ew',padx=(8,0),pady=(3,6))
        ttk.Label(options,text='封面圖片（選填）',style='Field.TLabel').grid(row=8,column=0,columnspan=2,sticky='w')
        self.cover_entry=ttk.Entry(options,textvariable=self.cover); self.cover_entry.grid(row=9,column=0,sticky='ew',pady=(3,6))
        self.cover_btn=ttk.Button(options,text='瀏覽…',command=self.pick_cover); self.cover_btn.grid(row=9,column=1,sticky='e',padx=(6,0),pady=(3,6))
        ttk.Label(options,text='輸出資料夾（預設與來源相同）',style='Field.TLabel',wraplength=300).grid(row=10,column=0,columnspan=2,sticky='w')
        ttk.Entry(options,textvariable=self.outdir).grid(row=11,column=0,sticky='ew',pady=(3,0))
        ttk.Button(options,text='瀏覽…',command=self.pick_outdir).grid(row=11,column=1,sticky='e',padx=(6,0),pady=(3,0))
        ttk.Separator(options).grid(row=12,column=0,columnspan=2,sticky='ew',pady=(10,2))
        self.delete_check=ttk.Checkbutton(options,text='轉換成功後刪除原始檔案',variable=self.delete_originals,style='Card.TCheckbutton')
        self.delete_check.grid(row=13,column=0,columnspan=2,sticky='w',pady=(6,0))
        ttk.Label(options,text='只刪除成功轉換的檔案；永久刪除，不進回收筒。',style='Hint.TLabel',wraplength=340,justify='left').grid(row=14,column=0,columnspan=2,sticky='ew',pady=(2,0))

    def _build_settings_page(self):
        self.settings=ttk.Frame(self.content,style='App.TFrame',padding=4)
        card=ttk.Frame(self.settings,style='Card.TFrame',padding=22); card.pack(fill='both',expand=True)
        ttk.Label(card,text='偏好設定',style='CardPanelTitle.TLabel').pack(anchor='w')
        ttk.Label(card,text='主題',style='CardSection.TLabel').pack(anchor='w',pady=(20,6))
        row=ttk.Frame(card,style='Card.TFrame'); row.pack(anchor='w')
        for i,name in enumerate(self.THEME_ORDER):
            ttk.Radiobutton(row,text=self.THEME_LABELS[name],variable=self.theme_var,value=name,
                            command=lambda n=name:self.apply_theme(n)).grid(row=i//3,column=i%3,sticky='w',padx=(0,18),pady=3)
        self.theme_desc=ttk.Label(card,text='',style='Hint.TLabel',wraplength=640)
        self.theme_desc.pack(anchor='w',pady=(8,0))
        ttk.Label(card,text='鍵盤快捷鍵',style='CardSection.TLabel').pack(anchor='w',pady=(24,6))
        for line in ['F5：開始目前工作','Ctrl + O：新增輸入檔案','Delete：移除選取檔案','Esc：清空檔案清單']:
            ttk.Label(card,text='•  '+line,style='Body.TLabel').pack(anchor='w',pady=2)
        ttk.Label(card,text='版面採用固定底部操作列與可伸縮檔案清單，避免視窗較矮時主要按鈕被擠出畫面。',style='Hint.TLabel',wraplength=640).pack(anchor='w',pady=(22,0))

    def _build_about_page(self):
        self.about=ttk.Frame(self.content,style='App.TFrame',padding=4)
        card=ttk.Frame(self.about,style='Card.TFrame',padding=22); card.pack(fill='both',expand=True)
        ttk.Label(card,text=APP_NAME,style='CardPanelTitle.TLabel').pack(anchor='w')
        ttk.Label(card,text=f'版本 {VERSION}  •  獨立實作的電子書轉換工具',style='Hint.TLabel').pack(anchor='w',pady=(4,18))
        ttk.Label(card,text='目前功能',style='CardSection.TLabel').pack(anchor='w')
        for line in ['TXT → EPUB 3，含章節辨識、目錄、作者與封面','EPUB → TXT，支援 div／標題／清單／表格等版面','修復部分 EPUB 章節目錄問題','文字編碼自動偵測（Big5／GB18030／Shift-JIS／UTF-16），也可手動指定','OpenCC 本機簡繁轉換（需安裝 OpenCC）','繁化姬線上轉換（需網路）','批次進度顯示與取消','可選擇在轉換成功後刪除原始檔案','五種主題（含復古掌機風）與鍵盤快捷鍵']:
            ttk.Label(card,text='✓  '+line,style='Body.TLabel').pack(anchor='w',pady=3)
        ttk.Label(card,text='注意：繁化姬線上模式會將文字傳送至其服務，請先確認其使用條款。刪除原始檔案是永久刪除，不會移到回收筒。',style='Hint.TLabel',wraplength=680,justify='left').pack(anchor='w',pady=(20,0))
        link=ttk.Label(card,text='開啟繁化姬官方網站 ↗',style='Link.TLabel',cursor='hand2'); link.pack(anchor='w',pady=(10,0)); link.bind('<Button-1>',lambda e:webbrowser.open('https://zhconvert.org/'))

    def show_page(self, page):
        self.current_page=page
        for widget in (self.home,self.settings,self.about): widget.grid_forget()
        {'home':self.home,'settings':self.settings,'about':self.about}[page].grid(row=0,column=0,sticky='nsew')
        self.nav_home.configure(style='NavActive.TButton' if page=='home' else 'Nav.TButton')
        self.nav_settings.configure(style='NavActive.TButton' if page=='settings' else 'Nav.TButton')
        self.nav_about.configure(style='NavActive.TButton' if page=='about' else 'Nav.TButton')
        self.runbtn.configure(state='normal' if page=='home' and not self.running else 'disabled')
        if not self.running:
            if page=='home': self.status.set('就緒 — 請選擇要處理的檔案')
            elif page=='settings': self.status.set('偏好設定 — 可隨時切換主題')
            else: self.status.set(f'關於 {APP_NAME}')

    def toggle_theme(self):
        index=self.THEME_ORDER.index(self.theme_name) if self.theme_name in self.THEME_ORDER else 0
        self.apply_theme(self.THEME_ORDER[(index+1)%len(self.THEME_ORDER)])

    def apply_theme(self, name, save=True):
        if name not in self.THEMES: name='light'
        self.theme_name=name; self.theme_var.set(name); c=self.THEMES[name]
        f=c.get('font','Segoe UI')
        if save: save_theme(name)
        self.root.configure(bg=c['bg'])
        self.style.theme_use('clam')
        self.style.configure('.',font=(f,10),background=c['bg'],foreground=c['text'])
        self.style.configure('App.TFrame',background=c['bg'])
        self.style.configure('Header.TFrame',background=c['surface2'],relief='flat')
        self.style.configure('Sidebar.TFrame',background=c['sidebar'])
        self.style.configure('Footer.TFrame',background=c['surface2'])
        self.style.configure('Card.TFrame',background=c['surface'],relief='flat')
        self.style.configure('HeroPanel.TFrame',background=c['surface2'],relief='flat')
        self.style.configure('Hero.TLabel',background=c['surface2'],foreground=c['text'],font=(f,20,'bold'))
        self.style.configure('Subtitle.TLabel',background=c['surface2'],foreground=c['muted'],font=(f,9,'bold'))
        self.style.configure('Logo.TLabel',background=c['accent'],foreground=c['on_accent'],font=('Segoe UI Symbol',24,'bold'))
        self.style.configure('BookMark.TLabel',background=c['sidebar'],foreground=c['sidebar_text'],font=('Segoe UI Emoji',44))
        self.style.configure('Brand.TLabel',background=c['sidebar'],foreground=c['sidebar_text'],font=(f,19,'bold'))
        self.style.configure('BrandSub.TLabel',background=c['sidebar'],foreground=c['sidebar_muted'],font=(f,8,'bold'))
        self.style.configure('Controller.TLabel',background=c['sidebar'],foreground=c['sidebar_muted'],font=(f,9,'bold'))
        self.style.configure('Small.TLabel',background=c['sidebar'],foreground=c['sidebar_muted'],font=(f,8))
        self.style.configure('PanelTitle.TLabel',background=c['surface2'],foreground=c['text'],font=(f,16,'bold'))
        self.style.configure('CardPanelTitle.TLabel',background=c['surface'],foreground=c['text'],font=(f,16,'bold'))
        self.style.configure('Muted.TLabel',background=c['surface2'],foreground=c['muted'],font=(f,10))
        self.style.configure('Section.TLabel',background=c['bg'],foreground=c['text'],font=(f,11,'bold'))
        self.style.configure('CardSection.TLabel',background=c['surface'],foreground=c['text'],font=(f,11,'bold'))
        self.style.configure('Hint.TLabel',background=c['surface'],foreground=c['muted'],font=(f,9))
        self.style.configure('Card.TCheckbutton',background=c['surface'],foreground=c['text'],font=(f,10,'bold'))
        self.style.map('Card.TCheckbutton',background=[('active',c['surface'])])
        self.style.configure('CardTitle.TLabel',background=c['surface'],foreground=c['text'],font=(f,13,'bold'))
        self.style.configure('Field.TLabel',background=c['surface'],foreground=c['muted'],font=(f,9,'bold'))
        self.style.configure('Body.TLabel',background=c['surface'],foreground=c['text'],font=(f,10))
        self.style.configure('Pill.TLabel',background=c['surface2'],foreground=c['accent2'],font=(f,9,'bold'),padding=(8,3))
        self.style.configure('Status.TLabel',background=c['surface2'],foreground=c['text'],font=(f,9))
        self.style.configure('ReadyDot.TLabel',background=c['surface2'],foreground=c['success'],font=(f,12))
        self.style.configure('Link.TLabel',background=c['surface'],foreground=c['accent'],font=(f,10,'underline'))
        self.style.configure('TButton',background=c['surface2'],foreground=c['text'],bordercolor=c['border'],lightcolor=c['border'],darkcolor=c['border'],padding=(10,7),focuscolor=c['accent'])
        self.style.map('TButton',background=[('active',c['border']),('disabled',c['surface'])],foreground=[('disabled',c['muted'])])
        self.style.configure('Theme.TButton',background=c['surface'],foreground=c['text'],font=(f,10,'bold'),padding=(12,8))
        self.style.configure('Nav.TButton',background=c['sidebar'],foreground=c['sidebar_text'],anchor='w',font=(f,10,'bold'),padding=(12,11),borderwidth=0)
        self.style.map('Nav.TButton',background=[('active',c['surface2'])])
        self.style.configure('NavActive.TButton',background=c['accent'],foreground=c['on_accent'],anchor='w',font=(f,10,'bold'),padding=(12,11),borderwidth=0)
        self.style.map('NavActive.TButton',background=[('active',c['accent2'])],foreground=[('active',c['on_accent'])])
        self.style.configure('Primary.TButton',background=c['success'],foreground=c['on_success'],font=(f,11,'bold'),padding=(20,10),borderwidth=0)
        self.style.map('Primary.TButton',background=[('active',c['accent2']),('disabled',c['border'])],foreground=[('active',c['on_accent']),('disabled',c['disabled_fg'])])
        self.style.configure('Mode.TRadiobutton',background=c['bg'],foreground=c['text'],font=(f,10,'bold'),padding=(8,6))
        self.style.map('Mode.TRadiobutton',background=[('active',c['bg'])],foreground=[('selected',c['accent'])])
        self.style.configure('TRadiobutton',background=c['surface'],foreground=c['text'])
        self.style.map('TRadiobutton',background=[('active',c['surface'])])
        self.style.configure('TEntry',fieldbackground=c['input'],foreground=c['text'],insertcolor=c['text'],bordercolor=c['border'],padding=5)
        self.style.configure('TCombobox',fieldbackground=c['input'],background=c['surface2'],foreground=c['text'],arrowcolor=c['text'],bordercolor=c['border'],padding=5)
        self.style.map('TCombobox',fieldbackground=[('readonly',c['input'])],foreground=[('readonly',c['text'])])
        self.style.configure('TSeparator',background=c['border'])
        self.style.configure('Horizontal.TProgressbar',background=c['accent'],troughcolor=c['bg'],bordercolor=c['border'])
        self.style.configure('TScrollbar',background=c['surface2'],troughcolor=c['bg'],bordercolor=c['border'],arrowcolor=c['text'])
        self.style.map('TScrollbar',background=[('active',c['border'])])
        try:
            self.listbox.configure(bg=c['input'],fg=c['text'],selectbackground=c['select'],selectforeground=c['select_fg'],highlightbackground=c['border'],highlightcolor=c['accent'],font=(f,10))
        except Exception: pass
        self.theme_btn.configure(text='🎨 '+self.THEME_LABELS[name])
        if hasattr(self,'theme_desc'): self.theme_desc.configure(text=self.THEME_DESCRIPTIONS[name])
        if hasattr(self,'conversion_note'):
            if self.conv.get().startswith('fanhuaji'): self.conversion_note.configure(text='線上模式會傳送文字至繁化姬；請確認其條款。')
            else: self.conversion_note.configure(text='OpenCC 本機轉換；繁化姬會傳送文字至線上服務。')

    def update_options(self):
        mode=self.mode.get()
        self.runbtn.configure(text={'txt2epub':'▶  轉換成 EPUB','epub2txt':'▶  轉換成 TXT','repair':'▶  修復 EPUB'}[mode])
        txt_mode = mode=='txt2epub'
        self.convbox.configure(state='readonly' if txt_mode else 'disabled')
        self.encodingbox.configure(state='readonly' if txt_mode else 'disabled')
        for widget in (self.title_entry,self.author_entry,self.cover_entry,self.cover_btn):
            widget.configure(state='normal' if txt_mode else 'disabled')
        if not self.running:
            self.status.set({'txt2epub':'TXT → EPUB：可批次轉換並建立目錄','epub2txt':'EPUB → TXT：擷取文字內容','repair':'修復 EPUB：調整部分章節辨識錯誤'}[mode])

    def _refresh_count(self):
        self.count_label.configure(text=f'{len(self.files)} 個檔案')
        if self.running:
            return
        if self.files: self.status.set(f'已加入 {len(self.files)} 個檔案 — 按 F5 或底部按鈕開始')
        else: self.status.set('就緒 — 請選擇要處理的檔案')

    def add_files(self):
        mode=self.mode.get()
        typ=([('TXT files','*.txt'),('All files','*.*')] if mode=='txt2epub' else
             [('EPUB files','*.epub'),('All files','*.*')])
        chosen=filedialog.askopenfilenames(title='選擇輸入檔案',filetypes=typ)
        for f in chosen:
            if f not in self.files: self.files.append(f); self.listbox.insert('end',f)
        self._refresh_count()

    def remove_files(self):
        if self.running: return
        for i in reversed(self.listbox.curselection()): self.listbox.delete(i); self.files.pop(i)
        self._refresh_count()

    def clear_files(self):
        if self.running: return
        self.files=[]; self.listbox.delete(0,'end'); self._refresh_count()

    def pick_outdir(self):
        d=filedialog.askdirectory(title='選擇輸出資料夾')
        if d: self.outdir.set(d)

    def pick_cover(self):
        f=filedialog.askopenfilename(title='選擇封面圖片',
            filetypes=[('圖片','*.jpg *.jpeg *.png *.gif *.webp'),('All files','*.*')])
        if f: self.cover.set(f)

    def start(self):
        if self.running:
            return
        if not self.files:
            messagebox.showwarning('尚未選擇檔案','請先使用「新增檔案」選擇要處理的檔案。',parent=self.root); return
        mode=self.mode.get()
        cover=self.cover.get().strip()
        if mode=='txt2epub' and cover and not Path(cover).is_file():
            messagebox.showwarning('找不到封面圖片',f'封面圖片不存在：\n{cover}',parent=self.root); return
        delete_after=self.delete_originals.get()
        if delete_after:
            ok=messagebox.askyesno(
                '確認刪除原始檔案',
                f'轉換成功後將永久刪除 {len(self.files)} 個原始檔案（不會移到回收筒）。\n'
                '轉換失敗的檔案會保留。\n\n確定要繼續嗎？',
                parent=self.root)
            if not ok: return
        out=self.outdir.get().strip() or None
        options={'encoding':self.encoding.get(),'author':self.author.get().strip(),'cover':cover}
        self.running=True
        self.close_after_job=False
        self.cancel_event=threading.Event()
        self.runbtn.configure(state='disabled')
        self.cancelbtn.configure(state='normal')
        self.progress.configure(maximum=len(self.files),value=0)
        self.status.set(f'正在處理 0 / {len(self.files)}…')
        threading.Thread(
            target=self.worker,
            args=(list(self.files),out,mode,self.conv.get(),self.title.get().strip(),delete_after,options,self.cancel_event),
            daemon=True).start()

    def cancel_job(self):
        if self.running and self.cancel_event is not None:
            self.cancel_event.set()
            self.cancelbtn.configure(state='disabled')
            self.status.set('正在取消… 目前的檔案處理完或到下一個檢查點就會停下')

    def on_close(self):
        if not self.running:
            self.root.destroy()
            return
        ok=messagebox.askyesno(
            '工作進行中',
            '轉換還在進行。確定要取消並關閉嗎？\n\n'
            '已經完成並刪除的原始檔案無法復原；尚未處理的檔案會保留。',
            parent=self.root)
        if ok:
            self.close_after_job=True
            self.cancel_job()

    def _poll_job_queue(self):
        """UI-thread side of the worker queue; the only place widgets change."""
        try:
            while True:
                message=self.job_queue.get_nowait()
                kind=message[0]
                if kind=='progress':
                    _,done,total,name,detail=message
                    self.progress.configure(maximum=total,value=done)
                    suffix=f'（{detail}）' if detail else ''
                    self.status.set(f'正在處理 {done:g} / {total}：{name}{suffix}')
                elif kind=='done':
                    _,results,errors,cancelled=message
                    self.finish(results,errors,cancelled)
        except queue.Empty:
            pass
        self.root.after(100,self._poll_job_queue)

    def worker(self, files, outdir, mode, conv, title, delete_after=False, options=None, cancel_event=None):
        # Runs on a background thread: never touch widgets here, only the queue.
        # results: (src, dst, deleted); errors: message strings.
        results=[]; errors=[]; cancelled=False
        planned=plan_destinations(files,outdir,mode,title)
        total=len(planned)
        for index,(src,dst) in enumerate(planned,1):
            if cancel_event is not None and cancel_event.is_set():
                cancelled=True; break
            self.job_queue.put(('progress',index-1,total,src.name,''))
            def chunk_progress(done_chunks,total_chunks,index=index,src=src):
                fraction=done_chunks/total_chunks if total_chunks else 0
                self.job_queue.put(('progress',index-1+fraction,total,src.name,
                                    f'繁化姬 {done_chunks} / {total_chunks} 段'))
            try:
                convert_one(src,dst,mode,conv,title if len(files)==1 else '',
                            options=options,progress=chunk_progress,cancel_event=cancel_event)
            except ConversionCancelled:
                cancelled=True; break
            except Exception as e:
                errors.append(f'{src.name}: {e}')
                self.job_queue.put(('progress',index,total,src.name,'失敗'))
                continue
            deleted=False
            if delete_after:
                deleted,delete_error=delete_original(src,dst)
                if delete_error: errors.append(f'{src.name}: {delete_error}')
            results.append((str(src),str(dst),deleted))
            self.job_queue.put(('progress',index,total,src.name,'完成'))
        self.job_queue.put(('done',results,errors,cancelled))

    def finish(self,results,errors,cancelled=False):
        self.running=False
        self.cancelbtn.configure(state='disabled')
        self.runbtn.configure(state='normal' if self.current_page=='home' else 'disabled')
        deleted=[src for src,dst,was_deleted in results if was_deleted]
        if deleted:
            # Deleted originals leave the list so F5 cannot retry missing files.
            gone={os.path.normcase(src) for src in deleted}
            self.files=[f for f in self.files if os.path.normcase(f) not in gone]
            self.listbox.delete(0,'end')
            for f in self.files: self.listbox.insert('end',f)
            self.count_label.configure(text=f'{len(self.files)} 個檔案')
        headline='已取消' if cancelled else '完成'
        self.status.set(f'{headline}：成功 {len(results)} 個；失敗：{len(errors)} 個'+(f'；已刪除原始檔案：{len(deleted)} 個' if deleted else ''))
        msg=('成功產生的檔案：\n'+'\n'.join(dst for src,dst,was_deleted in results[:10])) if results else '沒有成功產生檔案。'
        if cancelled: msg='工作已取消，未處理的檔案已保留。\n\n'+msg
        if deleted: msg+=f'\n\n已刪除 {len(deleted)} 個原始檔案。'
        if errors: msg+='\n\n錯誤：\n'+'\n'.join(errors[:10])
        if self.close_after_job:
            self.root.destroy()
            return
        messagebox.showinfo('工作結果',msg,parent=self.root)

def main():
    enable_windows_dpi_awareness()
    root=Tk(); App(root); root.mainloop()
if __name__=='__main__': main()
