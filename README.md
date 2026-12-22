# AI Release Notes 追蹤看板

彙整 AI 產品官方更新頁面的標題，並以網頁看板提供搜尋與廠商篩選。資料由 Python 腳本抓取並寫入 `data.json`；目前需手動執行更新腳本。

## 功能

- 抓取 Microsoft 365 Copilot、Google Gemini 與 Anthropic Claude 的官方更新頁面。
- 顯示來源、標題與抓取日期，並提供關鍵字搜尋和廠商篩選。
- 單一來源抓取失敗時，保留該來源上次成功的資料。

## 專案檔案

| 檔案 | 說明 |
| --- | --- |
| `index.html` | 靜態看板介面，讀取同目錄的 `data.json`。 |
| `fetch_updates.py` | 抓取設定來源的頁面標題並更新資料。 |
| `data.json` | 看板使用的資料檔，由更新腳本產生或更新。 |

## 環境需求

- Python 3
- Python 套件：`requests`、`beautifulsoup4`
- 瀏覽器與網路連線

## 安裝與執行

在專案根目錄開啟 PowerShell：

```powershell
python -m pip install requests beautifulsoup4
python fetch_updates.py
```

腳本會抓取每個來源頁面符合選擇器的前 8 個標題，並將結果寫入 `data.json`。抓取來源清單、頁面網址及選擇器可在 `fetch_updates.py` 的 `SOURCES` 設定中調整。若某來源抓取失敗，腳本會在終端機輸出警告，並沿用 `data.json` 中該來源的既有項目。

使用本機 HTTP 伺服器開啟看板（不要直接以 `file://` 開啟，因為頁面需要透過 `fetch` 讀取 JSON）：

```powershell
python -m http.server 8000
```

接著在瀏覽器開啟 <http://localhost:8000>。看板會在載入時讀取 `data.json`；更新資料後重新整理頁面即可看到新內容。

## 資料格式

`data.json` 的頂層包含更新時間與項目陣列：

```json
{
  "updated_at": "2026-12-22 21:27",
  "items": [
    {
      "vendor": "Microsoft 365 Copilot",
      "source": "Release Notes (zh-TW)",
      "title": "更新標題",
      "url": "https://example.com/release-notes",
      "fetched_at": "2026-12-22"
    }
  ]
}
```

`url` 目前連結至來源頁面，而非頁面中的個別更新項目。由於抓取器是依照頁面標題結構擷取前幾筆標題，結果可能包含導覽標題，且不保證代表最新的產品更新。

## 備註

- 來源網站的頁面結構變更時，可能需要更新 `fetch_updates.py` 的選擇器或抓取邏輯。
- 看板使用 Tailwind CSS CDN，載入樣式需要網路連線。
- 腳本目前設定 Microsoft 365 Copilot 的兩個來源、Google AI Studio Changelog、Gemini Blog，以及 Anthropic API Release Notes；各來源是否成功抓取會依執行時網站回應而定。
