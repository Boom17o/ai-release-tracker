# M365 Copilot & AI 推廣情報看板

專為 **M365 Copilot 推廣單位** 整理的 AI 官方更新情報看板。透過 Python 腳本自動抓取 Microsoft、OpenAI、Google Gemini 與 Anthropic Claude 的官方發布頁面與 RSS，並選用 Gemini API 將英文條目翻譯摘要為台灣繁體中文，最後在 Medium 風格三欄式網頁看板中依推廣價值排序呈現。

## 功能特色

- **涵蓋四大廠商、13 個官方來源**（繁中來源會自動略過翻譯，節省 API 額度）。
- **AI 繁中重點摘要**：透過 `GEMINI_API_KEY` 將英文條目整理為 `zh_title`、`zh_highlights`、`tags` 與 `priority`，聚焦「功能變化、企業應用價值、管理員/合規限制」。
- **推廣窗口推薦排序**：預設「為你推薦」頁籤會依 **M365 Copilot 主場優先、辦公應用關鍵字（Teams / Outlook / Excel / Word / PPT / SharePoint / Cowork / Agents / Purview）、重要度與新近度** 綜合排序，並將純底層開發者細節往後排。
- **Medium 風格三欄介面**（北歐「深海暖沙」深淺色雙主題）：
  - 左欄：分區導覽（`全部情報` / `M365 Copilot` / `FAQ / 討論` / `其他 AI 動態` / `未讀清單` / `已收藏`）與獨立捲動的追蹤來源清單。
  - 中欄：`為你推薦` / `最新時間軸` 雙頁籤，直接顯示完整中文摘要、應用標籤、可折疊英文原文與底部官方原文連結。
  - 右欄：**本週推廣精選**（Top 5）與「依應用與主題」快速篩選。
- **容錯與增量更新**：單一來源失敗會保留上次成功資料；已翻譯條目不會重複呼叫 API。
- **每日自動更新**：透過 GitHub Actions（`.github/workflows/update.yml`）每天台灣時間早上 08:00 自動執行並更新 `data.json`。

## 追蹤來源清單

| 廠商 | 來源名稱 | 語言 / 是否翻譯 | 抓取方式 |
| --- | --- | --- | --- |
| Microsoft 365 Copilot | `Release Notes (zh-TW)` | `zh-TW`（免翻譯） | `changelog_html` |
| Microsoft 365 Copilot | `Cowork What's New (zh-TW)` | `zh-TW`（免翻譯） | `changelog_html` |
| Microsoft 365 Copilot | `M365 Roadmap (Copilot)` | `en`（會翻譯） | 官方 JSON API（僅篩選 Copilot） |
| Microsoft 365 Copilot | `Copilot Blog (Tech Community)` | `en`（會翻譯） | `rss` |
| Microsoft 365 Copilot | `Copilot FAQ / Discussions` | `en`（會翻譯） | `rss` |
| Microsoft 365 Copilot | `Copilot Studio FAQ / Discussions` | `en`（會翻譯） | `rss` |
| OpenAI | `Release Notes (zh-TW)` | `zh-TW`（免翻譯） | `openai_rn` |
| OpenAI | `ChatGPT Release Notes` | `en`（會翻譯） | `changelog_html` |
| Google (Gemini) | `Gemini App Release Notes (zh-TW)` | `zh-TW`（免翻譯） | `changelog_html` |
| Google (Gemini) | `AI Studio Changelog` | `en`（會翻譯） | `changelog_md` |
| Google (Gemini) | `Gemini Blog` | `en`（會翻譯） | `rss` |
| Anthropic (Claude) | `API Release Notes` | `en`（會翻譯） | `changelog_html` |
| Anthropic (Claude) | `Announcements` | `en`（會翻譯） | `anthropic_news` |

> 註：看板左欄會將同名的 `Release Notes (zh-TW)` 自動區分顯示為 `M365 Release Notes` 與 `OpenAI Release Notes`。

## 專案檔案

| 檔案 | 說明 |
| --- | --- |
| `index.html` | Medium 風格三欄靜態看板（原生 HTML/CSS/JS），讀取同目錄的 `data.json`。 |
| `fetch_updates.py` | 抓取官方來源、合併歷史資料，並選用 Gemini API 產出繁中摘要。 |
| `data.json` | 看板資料檔，由更新腳本產生或更新。 |
| `.github/workflows/update.yml` | GitHub Actions 每日自動更新排程。 |

## 本機執行

```powershell
python -m pip install requests beautifulsoup4
```

設定 Gemini API Key（選填，未設定則略過翻譯）並執行抓取：

```powershell
$env:GEMINI_API_KEY = "你的_GEMINI_API_KEY"
python fetch_updates.py
```

啟動本機伺服器預覽看板（請勿直接以 `file://` 開啟）：

```powershell
python -m http.server 8000
```

接著開啟 <http://localhost:8000>。

### 選用環境變數

| 變數 | 預設值 | 說明 |
| --- | --- | --- |
| `GEMINI_API_KEY` | （空） | Gemini API 金鑰；免費層即可使用，未設定則略過翻譯。 |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | 使用的 Gemini 模型名稱。 |
| `GEMINI_THINKING_LEVEL` | （空） | 選填：`minimal` / `low` / `medium` / `high`。 |
| `AI_BATCH_SIZE` | `5` | 每批送交模型的條目數。 |
| `MAX_AI_ITEMS` | `25` | 單次執行最多翻譯的條目數（避免超過配額）。 |
| `AI_SLEEP_SECONDS` | `2.0` | 批次之間的間隔秒數。 |
| `AI_FORCE_REFRESH` | `0` | 設為 `1` 時，會用最新版 prompt（`AI_PROMPT_VERSION`）重跑舊的英文條目。 |

## GitHub Actions 自動更新

在 GitHub Repository 的 **Settings → Secrets and variables → Actions** 新增 Secret：

- `GEMINI_API_KEY`：填入你的 Gemini API 金鑰。

設定完成後，`.github/workflows/update.yml` 會每天台灣時間 08:00 自動執行 `fetch_updates.py` 並將更新後的 `data.json` commit 回 repo；也可在 Actions 頁面手動按 `Run workflow` 補跑。
