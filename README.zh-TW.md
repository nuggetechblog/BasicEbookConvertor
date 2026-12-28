# Basic ebook convertor（基本電子書轉換器）

[English](README.md)

一個小巧友善的 Windows 電子書轉換程式，可在 TXT 與 EPUB 之間互轉，
支援章節辨識、簡繁轉換，還有幾款復古掌機風格的皮膚。以 Python
標準函式庫（Tkinter）打造——不用帳號、沒有遙測，除了選用的線上
轉換模式之外完全離線運作。

![Basic ebook convertor](docs/screenshot.png)

## 靈感來源

本專案的靈感來自 [danleetw](https://github.com/danleetw/ebook) 的
**TenGo（天狗電子書檔轉換器）**——一款功能豐富、長期維護的電子書
轉換工具。Basic ebook convertor 是從零獨立實作的程式，並非 TenGo
的複製品，也不追求功能對等。不過其中一項功能確實是向它致意：
EPUB 修復模式可以修復部分 TenGo 風格的 EPUB 章節辨識問題
（錯誤的章節切分、重複的標題頁）。感謝 danleetw 的靈感。

## 功能

- **TXT → EPUB 3**：章節辨識與目錄（EPUB 3 nav 文件加上供舊閱讀器
  使用的 NCX）、選填作者與封面圖片，語言標籤會配合轉換結果
  （例如 `zh-Hant-TW`）。
- **EPUB → TXT**：能處理真實世界的 EPUB 排版——標題、
  `div`／`section` 段落、引言、清單與表格，不只是 `<p>`。
- **EPUB 章節修復**：處理錯誤的章節切分與重複的純標題頁。
- **簡繁轉換**，兩種方式：
  - 本機 OpenCC（選用安裝，完全離線），或
  - [繁化姬](https://zhconvert.org/) 線上轉換（會將文字傳送至其
    服務，使用前請先確認其條款）。
- **文字編碼自動偵測**（UTF-8、Big5、GB18030、Shift-JIS、UTF-16），
  也可在選項面板手動指定。
- **批次轉換**：逐檔進度顯示、取消按鈕，以及選用的「轉換成功後
  刪除原始檔案」（預設關閉、執行前會確認、只刪除成功轉換的檔案；
  刪除是永久的，不會移到回收筒）。
- **五種主題**，包含三款復古掌機風皮膚（雙螢幕藍、午夜波浪、
  口袋綠——僅以配色與字體致意，沒有主機商標或圖案）。主題選擇
  會在下次啟動時記住。
- Windows per-monitor DPI aware，在 125%／150% 顯示縮放下依然
  清晰。鍵盤快捷鍵：F5 開始、Ctrl+O 新增檔案、Delete 移除選取、
  Esc 清空清單。

![復古皮膚](docs/skins.png)

## 從原始碼執行

需求：Windows + Python 3.10+（從
[python.org](https://www.python.org/) 安裝時請啟用 Python
launcher／PATH）。

1. 下載或 clone 本專案。
2. 雙擊 `Run_Basic_Ebook_Convertor.bat`。
3. 選用：若要使用本機 OpenCC 轉換，先雙擊 `Install_OpenCC.bat`
   安裝一次。

核心程式不需要任何第三方套件；OpenCC 是唯一的選用相依套件。

## 建置 Windows EXE

1. 雙擊 `Build_Basic_Ebook_Convertor.bat`。
2. 腳本會安裝固定版本的建置相依套件（PyInstaller 與 OpenCC），
   並產生 `dist\BasicEbookConvertor\BasicEbookConvertor.exe`。
3. 發布時請複製整個 `dist\BasicEbookConvertor` 資料夾，不要只拿
   EXE——修復模組與圖示檔案都在旁邊。

## 測試

```
py -3 test_smoke.py
```

測試是自給自足的：會在暫存資料夾產生自己的範例書，涵蓋章節辨識、
編碼偵測、EPUB 3 輸出、EPUB→TXT 擷取、取消、刪除原始檔案的
保護機制與主題。

## 限制

- 這是一個小型的獨立工具，並非 TenGo 的完整功能複製品
  （見[靈感來源](#靈感來源)）。
- TXT → EPUB 不會保留來源 EPUB 的插圖或複雜排版。
- 編碼自動偵測是啟發式的；如果轉出來的書是亂碼，請手動指定編碼
  後再轉一次。
- 繁化姬線上模式需要網路，並會將全文分段傳送至其 API。
- EXE 建置腳本必須在 Windows 上執行才能產生 Windows 執行檔。

## 作者說明

本程式由 ChatGPT 與 Muse 撰寫，作者僅提供方向與指導——決定功能、
檢視行為，並決定最終發布的內容。

## 授權

[GPL-3.0](LICENSE) © 2026 Mike (Tech Nugget)

你可以在 GNU 通用公共授權 v3.0 的條款下使用、修改與再散布本
程式；衍生作品必須以相同授權保持開源。
