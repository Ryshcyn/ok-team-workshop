# Windows 候選版驗收

狀態：待 HH 手動驗收。**本文件不是正式宿主測試通過紀錄。**
候選版保留 manifest `1.1.4`，以 `candidate` 檔名與來源 commit 區別；不發布上游 release。

## 安裝

1. 完全退出 OK-WW，確認托盤也已結束。腳本遇到可能仍在執行的宿主／無法識別的 Python 程序會停止；不會終止程序。
2. 把候選 ZIP、`SHA256SUMS.txt`、三個操作腳本與 `LocalCandidate.Common.ps1` 放在同一目錄。
3. 在該目錄開啟 PowerShell 7，先檢視再安裝：

```powershell
.\Install-LocalCandidate.ps1 -WhatIf
.\Install-LocalCandidate.ps1
```

預設定位 `%LOCALAPPDATA%\ok-ww\data\apps\ok-ww\working`。
不同安裝位置請明確加 `-WorkingRoot 'E:\OK-WW\working'`。
腳本核對候選 SHA-256、拒絕壓縮包路徑穿越，建立完整備份與逐檔 SHA-256 inventory，
記錄時間戳，再替換插件；失敗會嘗試還原舊插件。舊檔與失敗產物均保留。
備份預設位於 `%LOCALAPPDATA%\ok-team-workshop\candidate-backups\<時間戳>`。
不清空或修改 `working\configs\custom_teams`。
SHA-256 只用於完整性檢查，請先確認此交付包來源。

## 首次離線資料

以人工方式下載信任的鏡像快照並解壓。不要執行其中的 `.py`。
完全退出宿主後執行：

```powershell
.\Import-OfflineSnapshot.ps1 -SnapshotDirectory 'E:\WorkshopSnapshot'
```

根目錄需有 `teams.json`，可包含 `teams\` 與 `codes\`。
只會將經大小、來源與結構檢查的資料寫入使用者快取；不直接匯入隊伍或執行程式碼。
如 Python 路徑不同可指定 `-Python 'E:\Python\python.exe'`。

## 驗收矩陣

開啟繁體中文介面，1920×1080、WGC/PostMessage 設定保留。
記錄宿主／插件版本、候選 SHA-256、來源 commit、時間、結果與錯誤；分享前移除私人資訊。
以下「自動化」均為 fake transport／離屏 Qt／隔離檔案系統的結果，不能替代本機互動驗收。

| ID | 場景 | 已有自動化證據 | HH 宿主驗收 |
|---|---|---|---|
| A01 | 無快取、連線正常 | PASS：fake HTTP，54 隊／82 份 | 待測 |
| A02 | 無快取、離線 | PASS：明確失敗與重試文字 | 待測 |
| A03 | 有快取、連線正常 | PASS：先讀快取、手動刷新 | 待測 |
| A04 | 有快取、離線 | PASS：無網路也能讀取 | 待測 |
| A05 | 過期快取、離線 | PASS：先舊資料、失敗不取代 | 待測 |
| A06 | 主源失敗、備援成功 | PASS：timeout／DNS／refused／404／429／500 | 待測 |
| A07 | 全鏡像 timeout | PASS：有限嘗試、硬期限停止 | 待測 |
| A08 | 快取損毀 | PASS：摘要、schema、JSON 等損毀復原 | 待測 |
| A09 | 下載 JSON 無效 | PASS：不取代最後有效資料 | 待測 |
| A10 | 原子寫入中斷 | PASS：模擬 replace 失敗，舊資料保留 | 待測 |
| A11 | 重複刷新 | PASS：來源去重、兩個 worker 上限 | 待測 |
| A12 | 請求途中關閉視窗 | PASS：QObject 銷毀取消與停止 worker | 待測 |
| A13 | 請求途中退出應用 | PASS：真實 Qt aboutToQuit 與 worker 結束訊號 | 待測 |
| A14 | 快取 ZIP 預覽匯入 | PASS：原 inspector／預覽／拒絕與確認邊界；不執行 fixture | 待測，只選擇信任的程式碼 |
| A15 | 無效 ZIP | PASS：非法路徑、損毀 ZIP 拒絕 | 待測 |
| A16 | 既有設定保留 | PASS：隔離安裝／回復，設定內容相同 | 待測 |
| A17 | 既有隊伍程式碼保留 | PASS：隔離安裝／回復，程式碼內容相同 | 待測 |
| A18 | timeout 中 UI heartbeat | PASS：真實 Qt timer 持續觸發 | 待測，拖曳／切換／關閉 |
| A19 | 打包及更新相容性 | PASS：模組收錄、拒絕缺模組更新包 | 待測，不必為驗收下載不信任版本 |
| A20 | 非 ASCII／繁中路徑 | PASS：快取與離線快照 | 待測 |

真實網路完全中斷測試可由使用者自行暫時中斷網路；不用修改 hosts、DNS、防火牆或安全軟體。
切勿以實際網路恰好成功作為唯一通過依據。正式環境若無法直接製造錯誤，可保留 mock 證據並標記宿主項目未驗證。

有快取時目標 <300 ms。用螢幕錄影／時間量測記錄從點擊到資料列顯示的時間，
同時確認 UI 可操作；不要把離屏測試數字直接當作宿主實測結果。
確認面板在足夠空間下維持 1100 邏輯像素，縮小父視窗及跨不同縮放螢幕後仍能搜尋、預覽及關閉。

## 還原

完全退出宿主，使用安裝腳本顯示的完整備份路徑：

```powershell
.\Restore-OriginalPlugin.ps1 -BackupDirectory 'E:\完整備份路徑'
```

若指定過 `-WorkingRoot`，還原時也指定相同值。還原前會驗證原始檔案 inventory，
目前候選會移入備份目錄保留；還原不清除使用者隊伍與設定，也不刪除快取。
驗收失敗請保存候選、備份、雜湊與去識別化錯誤；不要直接覆蓋或刪除備份。

Windows PowerShell scripts require PowerShell 7.0+ (pwsh). The working root must contain config.py, src/char/CharFactory.py and ok/ui/qt/kit/dialogs.py. Existing plugins must identify as ok_team_workshop in manifest.json.
