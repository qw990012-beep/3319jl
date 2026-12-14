# 九蓮聖經 朗讀 APP — 資料與錄音工具

## 流程
```
crawl_site.py ──► scripture.json ──┬─► check_dict.py   檢查字表
(網站為正本)                        ├─► diff_epub.py    和 epub 比對，找出缺漏與你當初的朗讀調整
voice_dict.json ───────────────────┤
variants.json（異體字圖片對照）─────┴─► record_windows.py ──► audio/（每章音檔＋逐句時間軸）──► APP
```

## 步驟
1. `pip install requests beautifulsoup4 pywin32`
2. 抓全站（會同時存原始網頁和圖片）：
   `python crawl_site.py --out scripture.json --save-raw raw_html --download-images images`
   抓取時會用兩套方法抽取內文並互相比對，不一致時會在畫面上提醒（表示某處可能被吞字）。
   只重抓特定章節：`--ids 3,34,89`（數字是 scripture.json 裡的 id）。
   想看某頁原始網頁碼長怎樣：`python debug_page.py 3 同報 回上頁`
3. 檢查經文：`python lint_scripture.py scripture.json --suggest fixes_suggested.json`
   把確認過的建議貼進 `fixes.json`（要和 scripture.json 放同一個資料夾；人工修正不會被重抓覆蓋）。
4. 圖片：`python make_variants.py scripture.json variants.json`
   會把所有內文圖片補進 `variants.json`：kind=char 是 Unicode 字、kind=glyph 是句中小圖（如先天母字）、kind=image 是獨立圖片。
   請填 glyph 的 `speak`（朗讀用字），或標上 `glyph`（例如 "先天母字"，朗讀用字由 `_glyph_speak` 統一規定，目前先天母字一律念「母」）；有對應 Unicode 字的，改成 kind=char 並填 `char`。
5. 和 epub 比對：`python diff_epub.py --epub 九蓮聖經.epub --scripture scripture.json`
   看 `epub_vs_site.md`（epub 缺漏的章、你當初的換字與空格），確認後把需要的併入 `voice_dict.json`。
6. `python check_dict.py --dict voice_dict.json --scripture scripture.json`
7. `python record_windows.py --list-voices`，再 `--selftest` 確認語音可用，最後正式錄音：
   `python record_windows.py --voice 語音名稱 --chapters 1-3 --out audio`

## 直接指定讀音（SAPI pron）
同音字替換讀不對時（例如「得」ㄉㄟˇ），可在 `variants.json` 的圖片字加 `"pron_zhuyin": "ㄉㄟˇ"`（單一音節的注音，程式會轉成 `<pron sym="ㄉ ㄟ ˇ"/>`），
或自己寫完整的 `"pron": "<pron sym=...>"`。用 `try_pron.py` 可以試驗你的語音接受哪種寫法；Hanhan 上以「注音、聲調符號分開」效果最佳。

## 字表規則（voice_dict.json）
- `text` 是經文原文，`speak` 是朗讀時的替換文字；**只影響朗讀，顯示的經文不改**。
- 最長詞優先：「聖域佛土」會先於「佛土」。從左到右，每處只替換一次。
- `rules` 用正規表示式，目前有一條：「第N行」→「第N航」。
- 可替條目加上 `zhuyin`（正確注音）欄位，日後換語音引擎時用。
- 原字表的「曾翊嘉」（人名）和 18 條「第N行」已移出；人名不建議放進公開的 repo。

## 已知問題與修正
- 某些 Python／bs4 版本會把 `<img>` 誤判成「裡面包著後面的字」，舊版抓取腳本會把這些字連同圖片一起丟掉（第一品的「情。」、無字品大半章都是這樣掉的）。新版已修正，並用 `diagnose_page.py` 在使用者電腦上驗證過。
- 經文本身可能含有「九蓮聖道白陽三盤民主辦道」這句，新版改用網頁裡「最後一次」出現的位置當結尾。

## 尚未驗證的部分
- `crawl_site.py`：用真實網站跑過一次（102 章），但「圖片後面的字被吞掉」的真正原因還沒查到；新版加了雙重抽取比對來偵測，需要重抓驗證。
- `record_windows.py` 的 Windows 語音（SAPI）部分：沒有在 Windows 上測過；流程本身用 `--engine fake` 測過。
