# 九蓮聖經朗讀（資料與工具）

- `tools/`：經文抓取、字表、錄音、資料打包工具（說明見 `tools/README.md`）。
  - `voice_dict.json`：朗讀字表（原文 → 朗讀用文字）。**字音審核後要修改的就是這個檔案。**
  - `variants.json`：內文圖片（異體字、先天母字）的對照與讀音。
  - `fixes.json`：人工修正（網站斷行等）。
  - `scripture.json`、`images/`：從網站抓下來的經文與圖片。
- `data/`：給 APP 下載的資料包（由 `tools/build_app_data.py` 產生），透過 GitHub Pages 發佈。
  目前放的是**示範資料（假語音）**，正式錄音後請整個換掉。
- 網址：https://qw990012-beep.github.io/3319jl/data/index.json

## 處理字音回報
1. APP 長按任一句 →「回報字音」→ 會在本 repo 開一個 Issue（品別、句子、目前朗讀文字都已填好）。
2. 審核：確認正確讀音後，在 `tools/voice_dict.json` 新增一筆 `{"text": "原文", "speak": "朗讀用字", "zhuyin": "注音"}`。
3. 在 Windows 電腦上重新錄音與打包（`record_windows.py` 只會重錄有變動的句子）：
   `python record_windows.py --voice Hanhan --out audio` → `python build_app_data.py --out ../data`
4. 提交並推送，GitHub Pages 更新後，APP 會在受影響的章節顯示「有更新」。
