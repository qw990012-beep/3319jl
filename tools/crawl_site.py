#!/usr/bin/env python3
"""抓取九蓮聖道網站（jl319.com）的《九蓮聖經》，輸出 scripture.json。

用法：
  pip install requests beautifulsoup4
  python crawl_site.py --out scripture.json --save-raw raw_html --download-images images
  python crawl_site.py --limit 3 --save-raw raw_html     # 先試抓 3 章

重要：這支程式是在無法連上網站的環境寫的，只用模擬頁面測過解析邏輯，
沒有對真實網頁測過。第一次請先用 --limit 3 試跑，如果章節內容抓得不對，
把 raw_html 裡任一個 .html 檔傳給我，我就能對著真實結構修正。

內文圖片會變成 [[IMG:檔名]] 占位符（站台自己的圖示不會）。
"""
import argparse
import datetime
import difflib
import html as html_lib
import json
import os
import re
import sys
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, NavigableString

from common import is_junk

BASE = 'https://jl319.com/'
PARAMS = {'bigclass': '九蓮聖經', 'smallclass': '經典寶藏'}
FOOTER = '九蓮聖道白陽三盤民主辦道'
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$')
HEADERS = {'User-Agent': 'Mozilla/5.0 (scripture-reader-tools; personal use)'}


def get(session, url, params=None):
    r = session.get(url, params=params, headers=HEADERS, timeout=30)
    r.raise_for_status()
    r.encoding = 'utf-8'
    return r.text


def list_chapters(session, delay):
    """走完目錄所有分頁，回傳 [(id, 標題)]（保持網站順序）。"""
    rows, seen = [], set()

    def collect(html):
        soup = BeautifulSoup(html, 'html.parser')
        for a in soup.find_all('a', href=True):
            m = re.search(r'shu_page\.php\?.*?\bid=(\d+)', a['href'])
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                rows.append((int(m.group(1)), a.get_text(strip=True)))
        return soup

    first = get(session, urljoin(BASE, 'shu.php'), PARAMS)
    soup = collect(first)
    m = re.search(r'頁數[:：]\s*\d+\s*/\s*(\d+)', soup.get_text())
    pages = int(m.group(1)) if m else 1
    for p in range(1, pages + 1):
        time.sleep(delay)
        collect(get(session, urljoin(BASE, 'shu.php'), dict(PARAMS, page=p)))
    return rows


def parse_chapter(html, features='html.parser'):
    """回傳 (標題, 日期, 段落清單, 內文圖片網址清單)。"""
    soup = BeautifulSoup(html, features)
    for t in soup(['script', 'style']):
        t.decompose()
    # HTML 原始碼的換行不算換行，先拿掉；真正的換行靠 <br> 與區塊標籤
    for node in soup.find_all(string=True):
        node.replace_with(NavigableString(re.sub(r'[\r\n\t]+', '', str(node))))
    for br in soup.find_all('br'):
        br.replace_with(NavigableString('\n'))
    img_urls = []
    for img in soup.find_all('img'):
        src = img.get('src', '')
        if '/kind/attached/' in src:
            img_urls.append(urljoin(BASE, src))
            img.insert_before(NavigableString('[[IMG:%s]]' % src.rsplit('/', 1)[-1]))
            img.unwrap()  # 保留 img 底下可能被誤包進去的文字
    for tag in soup.find_all(['p', 'div', 'table', 'tr', 'td', 'li', 'h1', 'h2', 'h3', 'h4']):
        tag.insert_before(NavigableString('\n'))
        tag.append(NavigableString('\n'))
    h3 = soup.find('h3')
    if not h3:
        raise ValueError('找不到章名（h3）')
    title = h3.get_text(strip=True)
    lines = [ln.strip() for ln in soup.get_text('').split('\n')]
    try:
        start = lines.index(title)
    except ValueError:
        raise ValueError('找不到章名所在行：%s' % title)
    end = len(lines)
    for i in range(len(lines) - 1, start, -1):  # 經文本身可能也含有這句話，所以取「最後一次」出現當結尾
        if FOOTER in lines[i]:
            end = i
            break
    date, paras = '', []
    for ln in lines[start + 1:end]:
        if not ln or set(ln) <= set('-—'):
            continue
        if DATE_RE.match(ln) and not date:
            date = ln
            continue
        if not is_junk(ln):
            paras.append(ln)
    return title, date, paras, img_urls


def parse_chapter_regex(html_text):
    """第二套抽取：不靠 HTML 解析器，用寬鬆的正規表示式。
    用來和 parse_chapter 互相比對：網頁標籤寫壞時，解析器可能把標籤後面的字吞掉。"""
    m = re.search(r'<h3[^<>]*>(.*?)</h3>', html_text, re.S | re.I)
    if not m:
        raise ValueError('找不到章名（h3）')
    title = html_lib.unescape(re.sub(r'<[^<>]*>', '', m.group(1))).strip()
    body = html_text[m.end():]
    cut = body.rfind(FOOTER)  # 取最後一次出現（經文本身可能也含有這句話）
    if cut >= 0:
        body = body[:cut]
    body = re.sub(r'<(script|style)\b.*?</\1>', '', body, flags=re.S | re.I)
    body = re.sub(r'<!--.*?-->', '', body, flags=re.S)
    body = re.sub(r'[\r\n\t]+', '', body)
    urls = []

    def img(mm):
        s = re.search(r'src\s*=\s*["\']?([^"\'\s<>]+)', mm.group(0))
        if s and '/kind/attached/' in s.group(1):
            urls.append(urljoin(BASE, s.group(1)))
            return '[[IMG:%s]]' % s.group(1).rsplit('/', 1)[-1]
        return ''

    body = re.sub(r'<img\b[^<>]*>?', img, body, flags=re.I)
    body = re.sub(r'<br\s*/?>?|</?(?:p|div|table|tr|td|li|h\d)\b[^<>]*>?', '\n', body, flags=re.I)
    body = re.sub(r'<[A-Za-z/!][^<>]*>?', '', body)
    lines = [ln.strip() for ln in html_lib.unescape(body).split('\n')]
    date, paras = '', []
    for ln in lines:
        if not ln or set(ln) <= set('-—'):
            continue
        if DATE_RE.match(ln) and not date:
            date = ln
            continue
        if not is_junk(ln):
            paras.append(ln)
    return title, date, paras, urls


def _norm(paras):
    return re.sub(r'[\s\u00a0\u3000]', '', ''.join(paras))


def parse_chapter_checked(html_text):
    """兩套抽取都跑；一致就用原本的，不一致就挑字數較多的（通常是另一套被吞字）並提醒。"""
    t1, d1, p1, u1 = parse_chapter(html_text)
    try:
        t2, d2, p2, u2 = parse_chapter_regex(html_text)
    except ValueError:
        return t1, d1, p1, u1, None
    if _norm(p1) == _norm(p2):
        return t1, d1, p1, u1 or u2, None
    a, b = _norm(p1), _norm(p2)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    notes = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != 'equal':
            notes.append('解析器「%s」／正規式「%s」　…%s…' % (a[i1:i2][:30], b[j1:j2][:30], a[max(0, i1 - 6):i1]))
    pick = (t2, d2 or d1, p2, u2) if len(b) > len(a) else (t1, d1, p1, u1 or u2)
    return pick + (notes[:5],)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='scripture.json')
    ap.add_argument('--save-raw', help='把每章原始 HTML 存到這個資料夾')
    ap.add_argument('--download-images', help='把內文圖片下載到這個資料夾')
    ap.add_argument('--limit', type=int, help='只抓前 N 章（試跑用）')
    ap.add_argument('--ids', help='只抓這些網站 id（逗號分隔），例如 3,34,89')
    ap.add_argument('--delay', type=float, default=0.6, help='每次請求間隔秒數')
    a = ap.parse_args()

    s = requests.Session()
    rows = list_chapters(s, a.delay)
    print('目錄共 %d 筆' % len(rows))
    if a.ids:
        want = {int(x) for x in a.ids.split(',')}
        rows = [r for r in rows if r[0] in want]
    if a.limit:
        rows = rows[:a.limit]
    for d in (a.save_raw, a.download_images):
        if d:
            os.makedirs(d, exist_ok=True)

    chapters = []
    for n, (cid, list_title) in enumerate(rows, 1):
        time.sleep(a.delay)
        html = get(s, urljoin(BASE, 'shu_page.php'), dict(PARAMS, id=cid))
        if a.save_raw:
            with open(os.path.join(a.save_raw, '%d.html' % cid), 'w', encoding='utf-8') as f:
                f.write(html)
        try:
            title, date, paras, imgs, notes = parse_chapter_checked(html)
            if notes:
                print('[%d/%d] id=%d「%s」兩種抽取結果不同（已採用字數較多的）：' % (n, len(rows), cid, list_title), file=sys.stderr)
                for x in notes:
                    print('      ' + x, file=sys.stderr)
        except ValueError as e:
            print('[%d/%d] id=%d 解析失敗：%s（原始碼請看 --save-raw）' % (n, len(rows), cid, e), file=sys.stderr)
            continue
        if not paras:
            print('[%d/%d] id=%d「%s」內文是空的，請檢查' % (n, len(rows), cid, title), file=sys.stderr)
        for p in paras:
            if re.search(r'\[\[IMG:[^\]]+\]\]$', p) and re.search(r'[^\]]\[\[IMG:', p):
                print('   [注意] 「%s」的句子結尾是圖片，圖片後面可能少了字：%s' % (title, p[-30:]), file=sys.stderr)
        names = list(dict.fromkeys(u.rsplit('/', 1)[-1] for u in imgs))
        imgs = list(dict.fromkeys(imgs))
        if a.download_images:
            for u, nm in zip(imgs, names):
                path = os.path.join(a.download_images, nm)
                if not os.path.exists(path):
                    time.sleep(a.delay)
                    r = s.get(u, headers=HEADERS, timeout=30)
                    r.raise_for_status()
                    with open(path, 'wb') as f:
                        f.write(r.content)
        chapters.append({'id': cid, 'title': title, 'date': date,
                         'paragraphs': paras, 'images': names})
        print('[%d/%d] %s（%d 段%s）' % (n, len(rows), title, len(paras),
                                       '，%d 張圖' % len(names) if names else ''))

    out = {'source': BASE, 'fetched': datetime.datetime.now().isoformat(timespec='seconds'),
           'chapters': chapters}
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('已輸出 %s（%d 章）' % (a.out, len(chapters)))


if __name__ == '__main__':
    main()
