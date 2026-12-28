# Changelog

## 1.4.0 — 2026-12-25

- Renamed from "Mike's Ebook convertor" to **Basic ebook convertor**
  (existing theme choice is carried over from the old config location).
- First public release preparation: English and Traditional Chinese
  READMEs, GPL-3.0 license, pinned build dependencies, screenshots.
- Inspired by TenGo by danleetw: https://github.com/danleetw/ebook

## 1.3.0 — 2026-12-25

- Three retro-handheld-inspired skins (Dual Screen blue, Midnight Wave,
  Pocket Green) alongside light/dark themes; header button cycles themes,
  Settings page picks, choice is remembered between launches.

## 1.2.0 — 2026-12-25

- EPUB → TXT extraction now handles div/heading/blockquote/list/table
  markup without double-counting; EPUB 3 nav documents are skipped.
- Encoding auto-detection scores candidate decodings (Big5, GB18030,
  Shift-JIS, UTF-16) with a manual encoding picker.
- Generated EPUBs are EPUB 3 with nav document, accurate language tags,
  and optional author/cover fields.
- Batch progress (per file and per online-conversion chunk), cancel
  button, thread-safe UI updates, close-while-running guard.

## 1.1.0 — 2026-12-25

- Optional "delete original file after converting" checkbox.
- Windows per-monitor DPI awareness (fixes blurry UI at 125%/150%).
- Big5 decoding fix, per-source output folders, atomic outputs,
  self-contained smoke tests.

## 1.0.1

- Initial version: TXT ⇄ EPUB conversion with chapter detection,
  EPUB chapter repair, OpenCC and 繁化姬 Chinese conversion,
  light/dark themes.
