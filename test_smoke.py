"""Self-contained smoke tests: python test_smoke.py

Generates its own sample book in a temp folder, so it runs anywhere
(no sample files needed) and never touches real books.
"""
from pathlib import Path
import importlib.util, tempfile, zipfile
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('basic_ebook_convertor', HERE / 'Basic_Ebook_Convertor.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)

# --- Heading detection: real headings vs. prose false positives ---
assert app.is_heading('第五卷 第一章 复活之人，归来之人')
assert app.is_heading('第一章 复活之人，归来之人')
assert not app.is_heading('第五十三部隊的一員，在「落陽海灘」做事後調查。」')
assert not app.is_heading('我们在第五十三部队的一员中找到了线索。')
print('PASS heading false-positive/positive cases')

SAMPLE = """前言
這是前言的內容。

第一章 開始
這是第一章的第一段。

第五十三部隊的一員，在「落陽海灘」做事後調查。

第二章 繼續
這是第二章的內容，包含繁體中文與標點符號。
"""

with tempfile.TemporaryDirectory() as td:
    td = Path(td)

    # --- TXT -> EPUB -> TXT round trip ---
    source = td / 'sample.txt'
    source.write_text(SAMPLE, encoding='utf-8')
    sections = app.split_sections(app.decode_text(source))
    assert len(sections) >= 3, sections
    assert all(title.strip() and body.strip() for title, body in sections), sections
    output = td / 'sample.epub'
    app.write_epub(source, output)
    with zipfile.ZipFile(output) as z:
        assert z.testzip() is None
        assert z.namelist()[0] == 'mimetype'
        for member in z.namelist():
            if member.endswith(('.xml', '.opf', '.ncx', '.xhtml')):
                ET.fromstring(z.read(member))
    text_out = td / 'roundtrip.txt'
    app.epub_to_txt(output, text_out)
    roundtrip = text_out.read_text(encoding='utf-8-sig')
    assert '第一章' in roundtrip and '落陽海灘' in roundtrip, roundtrip
    print(f'PASS TXT->EPUB->TXT round trip ({len(sections)} sections, XML valid)')

    # --- Encoding: Big5/GB18030/Shift-JIS/UTF-16 auto-detect + explicit ---
    big5_file = td / 'big5.txt'
    big5_file.write_bytes(SAMPLE.encode('big5'))
    assert '第一章' in app.decode_text(big5_file)
    gb_file = td / 'gb.txt'
    gb_file.write_bytes('第一章 开始\n这是简体中文测试，我们在这里阅读小说。\n'.encode('gb18030'))
    assert '简体中文' in app.decode_text(gb_file)
    sjis_file = td / 'sjis.txt'
    sjis_file.write_bytes('これはテストです。電子書籍を変換します。私たちは本を読みます。\n'.encode('cp932') * 5)
    assert '電子書籍' in app.decode_text(sjis_file)
    utf16_file = td / 'utf16.txt'
    utf16_file.write_bytes(SAMPLE.encode('utf-16le'))  # no BOM
    assert '第一章' in app.decode_text(utf16_file)
    assert '第一章' in app.decode_text(big5_file, 'big5')
    try:
        app.decode_text(big5_file, 'utf-8')
        raise AssertionError('explicit wrong encoding should fail')
    except RuntimeError:
        pass
    print('PASS encoding auto-detection and explicit encoding')

    # --- EPUB 3 output: nav, language tag, author, cover ---
    epub3 = td / 'book3.epub'
    app.write_epub(source, epub3, author='測試作者', cover_path=HERE / 'assets' / 'BasicEbook.png')
    with zipfile.ZipFile(epub3) as z:
        names = z.namelist()
        assert 'OEBPS/nav.xhtml' in names and 'OEBPS/cover.png' in names
        opf = z.read('OEBPS/content.opf').decode('utf-8')
        assert 'version="3.0"' in opf and 'properties="nav"' in opf
        assert 'properties="cover-image"' in opf and 'dcterms:modified' in opf
        assert '<dc:creator>測試作者</dc:creator>' in opf
        assert '<dc:language>zh-Hant</dc:language>' in opf, opf
        nav = z.read('OEBPS/nav.xhtml').decode('utf-8')
        assert 'epub:type="toc"' in nav and '第一章' in nav
    assert app.detect_language('我们在大陆阅读电子书，这是简体中文。' * 3) == 'zh-Hans'
    assert app.detect_language('x', 's2tw') == 'zh-Hant-TW'
    assert app.detect_language('x', 't2s') == 'zh-Hans'
    print('PASS EPUB 3 nav/language/author/cover')

    # --- EPUB->TXT: div/h2/blockquote/li/table markup, nav skipped ---
    div_epub = td / 'div.epub'
    with zipfile.ZipFile(div_epub, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip', compress_type=zipfile.ZIP_STORED)
        z.writestr('META-INF/container.xml', '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr('OEBPS/content.opf', '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="BookId"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="BookId">x</dc:identifier><dc:title>t</dc:title><dc:language>zh-Hant</dc:language><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="nav"/><itemref idref="c1"/></spine></package>')
        z.writestr('OEBPS/nav.xhtml', '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol><li><a href="c1.xhtml">目錄不該出現</a></li></ol></nav></body></html>')
        z.writestr('OEBPS/c1.xhtml', '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body><div class="chapter"><h2>小節標題</h2><div>第一段在 div 裡。</div><blockquote>引言文字。</blockquote><ul><li>清單一</li><li>清單二</li></ul><table><tr><td>甲</td><td>乙</td></tr></table><div><p>巢狀段落只出現一次。</p></div></div></body></html>')
    div_out = td / 'div.txt'
    app.epub_to_txt(div_epub, div_out)
    div_text = div_out.read_text(encoding='utf-8-sig')
    assert '目錄不該出現' not in div_text
    assert div_text.count('巢狀段落只出現一次') == 1
    for expected in ('小節標題', '第一段在 div 裡', '引言文字', '清單一', '甲\t乙'):
        assert expected in div_text, (expected, div_text)
    print('PASS EPUB->TXT block extraction')

    # --- Cancellation: preset cancel event stops before any output ---
    import threading as _threading
    cancel_src = td / 'cancel.txt'; cancel_src.write_text(SAMPLE, encoding='utf-8')
    cancel_dst = td / 'cancel.epub'
    event = _threading.Event(); event.set()
    try:
        app.convert_one(cancel_src, cancel_dst, 'txt2epub', 'none', '', cancel_event=event)
        raise AssertionError('cancelled conversion should raise')
    except app.ConversionCancelled:
        pass
    assert cancel_src.exists() and not cancel_dst.exists()
    print('PASS cancellation keeps source, writes nothing')

    # --- Destination planning: per-source folders, no batch collisions ---
    a = td / 'a' / 'book.txt'; b = td / 'b' / 'book.txt'
    a.parent.mkdir(); b.parent.mkdir()
    planned = app.plan_destinations([str(a), str(b)], None, 'txt2epub', '')
    assert planned[0][1] == a.with_suffix('.epub'), planned
    assert planned[1][1] == b.with_suffix('.epub'), planned
    planned = app.plan_destinations([str(a), str(b)], str(td / 'out'), 'txt2epub', '')
    assert planned[0][1].name == 'book.epub' and planned[1][1].name == 'book (2).epub', planned
    print('PASS destination planning')

    # --- Delete-original: only after a verified output exists ---
    src = td / 'delete-me.txt'; src.write_text(SAMPLE, encoding='utf-8')
    dst = td / 'delete-me.epub'
    deleted, error = app.delete_original(src, dst)  # no output yet
    assert not deleted and error and src.exists()
    app.convert_one(src, dst, 'txt2epub', 'none', '')
    assert dst.exists() and dst.stat().st_size > 0
    assert not list(td.glob('*.tmp')), 'temp file left behind'
    deleted, error = app.delete_original(src, dst)
    assert deleted and error is None and not src.exists() and dst.exists()
    # Refuse to delete when output == source.
    same = td / 'same.epub'; same.write_bytes(dst.read_bytes())
    deleted, error = app.delete_original(same, same)
    assert not deleted and error and same.exists()
    print('PASS delete-original guards')

    # --- A failed conversion leaves no partial output and keeps the source ---
    bad = td / 'bad.epub'; bad.write_bytes(b'not a zip')
    bad_out = td / 'bad.txt'
    try:
        app.convert_one(bad, bad_out, 'epub2txt', 'none', '')
        raise AssertionError('converting a corrupt EPUB should fail')
    except Exception:
        pass
    assert bad.exists() and not bad_out.exists()
    print('PASS failed conversion keeps source, no partial output')

# --- 繁化姬 API integration uses a fake HTTP response (no network) ---
import io, json as _json
original_urlopen = app.urllib.request.urlopen
class _FakeResponse:
    def __init__(self, data): self.data = data
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return self.data
def _fake_urlopen(request, timeout=60):
    from urllib.parse import parse_qs
    params = parse_qs(request.data.decode('utf-8'))
    sent = params['text'][0]
    converter = params['converter'][0]
    # Mock transformation so we can verify the selected converter and return handling.
    return _FakeResponse(_json.dumps({'code': 0, 'data': {'text': '[' + converter + ']' + sent}}).encode('utf-8'))
app.urllib.request.urlopen = _fake_urlopen
try:
    assert app.maybe_convert_chinese('測試', 'fanhuaji_traditional') == '[Traditional]測試'
    assert app.maybe_convert_chinese('測試', 'fanhuaji_taiwan') == '[Taiwan]測試'
    sample = '甲' * 100_005 + '\n' + '乙' * 20
    chunks = app._split_api_chunks(sample)
    assert ''.join(chunks) == sample and len(chunks) > 1
finally:
    app.urllib.request.urlopen = original_urlopen
print('PASS 繁化姬 API integration mock and long-text chunking')
# --- Themes: complete palettes, saved choice round-trips ---
import os as _os
required = {'bg','surface','surface2','sidebar','sidebar_text','sidebar_muted','text','muted',
            'accent','accent2','on_accent','on_success','border','input','select','select_fg',
            'success','font','disabled_fg'}
for name in app.App.THEME_ORDER:
    assert required <= set(app.App.THEMES[name]), name
    assert name in app.App.THEME_LABELS and name in app.App.THEME_DESCRIPTIONS
with tempfile.TemporaryDirectory() as td:
    _os.environ['BASIC_EBOOK_CONFIG_DIR'] = td
    try:
        assert app.load_saved_theme(app.App.THEME_ORDER) == 'light'
        app.save_theme('dmg')
        assert app.load_saved_theme(app.App.THEME_ORDER) == 'dmg'
        app.save_theme('not-a-theme')
        assert app.load_saved_theme(app.App.THEME_ORDER) == 'light'
    finally:
        del _os.environ['BASIC_EBOOK_CONFIG_DIR']
print('PASS themes and saved-theme config')
print('ALL PASS')
