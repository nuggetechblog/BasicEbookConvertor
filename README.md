# Basic ebook convertor

[繁體中文](README.zh-TW.md)

A small, friendly Windows app for converting ebooks between TXT and EPUB,
with chapter detection, Simplified/Traditional Chinese conversion, and a
few retro skins. Built with Python's standard library (Tkinter) — no
account, no telemetry, works offline except for the optional online
conversion mode.

![Basic ebook convertor](docs/screenshot.png)

## Inspiration

This project was inspired by **TenGo （天狗電子書檔轉換器）** by
[danleetw](https://github.com/danleetw/ebook) — a long-running, much more
feature-rich ebook conversion tool. Basic ebook convertor is an independent
implementation written from scratch: it is not a clone of TenGo and does
not aim for feature parity. One feature does nod directly to it, though:
the EPUB repair mode fixes selected TenGo-style EPUB chapter-recognition
issues (false chapter splits and duplicated title pages) in books produced
by TXT-to-EPUB conversion. Thank you to danleetw for the inspiration.

## Features

- **TXT → EPUB 3** with chapter detection and table of contents
  (EPUB 3 nav document plus NCX for older readers), optional author and
  cover image, and a language tag that matches the conversion
  (e.g. `zh-Hant-TW`).
- **EPUB → TXT** text extraction that understands real-world markup —
  headings, `div`/`section` paragraphs, blockquotes, lists, and tables,
  not just `<p>`.
- **EPUB chapter repair** for false chapter splits and duplicated
  title-only pages.
- **Chinese conversion**, two ways:
  - OpenCC locally (optional install, fully offline), or
  - [繁化姬](https://zhconvert.org/) online conversion (sends your text to
    their service — check their terms before use).
- **Encoding auto-detection** for TXT input (UTF-8, Big5, GB18030,
  Shift-JIS, UTF-16) with a manual override in the options panel.
- **Batch conversion** with per-file progress, a cancel button, and an
  optional "delete original file after converting" checkbox (off by
  default, asks for confirmation, only deletes files that converted
  successfully; deletion is permanent, not the recycle bin).
- **Five themes**, including three retro-handheld-inspired skins
  (Dual Screen blue, Midnight Wave, and Pocket Green — colour/font
  evocations only, no console logos or artwork). Your theme choice is
  remembered between launches.
- Per-monitor DPI aware on Windows, so the window stays sharp at
  125%/150% display scaling. Keyboard shortcuts: F5 start, Ctrl+O add
  files, Delete remove selected, Esc clear list.

![Retro skins](docs/skins.png)

## Run from source

Requirements: Windows with Python 3.10+ (enable the Python launcher/PATH
when installing from [python.org](https://www.python.org/)).

1. Download or clone this repository.
2. Double-click `Run_Basic_Ebook_Convertor.bat`.
3. Optional, for local OpenCC conversion: double-click
   `Install_OpenCC.bat` once.

No third-party packages are needed for the core app; OpenCC is the only
optional dependency.

## Build a Windows EXE

1. Double-click `Build_Basic_Ebook_Convertor.bat`.
2. It installs the pinned build dependencies (PyInstaller and OpenCC) and
   creates `dist\BasicEbookConvertor\BasicEbookConvertor.exe`.
3. Distribute the whole `dist\BasicEbookConvertor` folder, not only the
   EXE — the repair module and icon assets live alongside it.

## Tests

```
py -3 test_smoke.py
```

Self-contained: it generates its own sample book in a temp folder and
covers heading detection, encoding detection, EPUB 3 output,
EPUB→TXT extraction, cancellation, delete-original guards, and themes.

## Limitations

- This is a small independent tool, not a complete feature-for-feature
  TenGo clone (see [Inspiration](#inspiration)).
- TXT → EPUB does not preserve illustrations or complex layout from a
  source EPUB.
- Encoding auto-detection is heuristic; if a book comes out as mojibake,
  pick its encoding manually and convert again.
- The 繁化姬 online mode requires internet access and sends the full text
  to their API in chunks.
- The EXE build script must be run on Windows to create a Windows
  executable.

## Authorship

This program was written by ChatGPT and Muse. The author merely gave
direction and guidance — choosing features, reviewing behaviour, and
deciding what shipped.

## License

[GPL-3.0](LICENSE) © 2026 Mike (Tech Nugget)

You may use, modify, and redistribute this program under the terms of the
GNU General Public License v3.0. Derivatives must remain open source
under the same license.
