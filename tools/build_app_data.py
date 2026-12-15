#!/usr/bin/env python3
"""把 record_windows.py 的輸出整理成 APP 用的資料包（可直接放到網站或 GitHub Pages）。

用法：
  python build_app_data.py --audio audio --images images --variants variants.json --out app_data

輸出（--out 資料夾）：
  index.json        目錄（章節、版本代碼、罕用字對照）
  chNNN.json        每章的文字與逐句時間軸
  chNNN.mp3         每章的音檔（沒有安裝 ffmpeg 時會是很大的 wav，建議先裝 ffmpeg 再錄音）
  images/           內文用到的圖片（先天母字、罕用字的圖片版等）
每章的 rev 是內容指紋；重錄後內容有變，APP 就會顯示「有更新」。
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil

from common import IMG_RE, load_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--audio', default='audio')
    ap.add_argument('--images', default='images')
    ap.add_argument('--variants', default='variants.json')
    ap.add_argument('--out', default='app_data')
    a = ap.parse_args()

    # 不依賴 audio/index.json（它只記最後一次錄音的章節，中途中斷或分次錄音都會漏）；
    # 直接掃描資料夾裡每一章的 chNNN.json，所有錄好的章節都會收進來。
    idx = []
    for fn in sorted(os.listdir(a.audio)):
        if re.fullmatch(r'ch\d{3}\.json', fn):
            m = load_json(os.path.join(a.audio, fn))
            if os.path.exists(os.path.join(a.audio, m['audio'])):
                idx.append({k: m[k] for k in ('order', 'id', 'title', 'audio', 'duration')})
            else:
                print('  [略過] %s：找不到音檔 %s' % (fn, m['audio']))
    idx.sort(key=lambda c: c['order'])
    if not idx:
        raise SystemExit('在 %s 找不到錄好的章節（chNNN.json）' % a.audio)
    os.makedirs(os.path.join(a.out, 'images'), exist_ok=True)
    variants = {k: v for k, v in load_json(a.variants).items() if not k.startswith('_')}

    rare = {v['char']: k for k, v in variants.items() if v.get('kind') == 'char' and v.get('char')}
    need_images = set(rare.values())
    chapters, total = [], 0
    for c in idx:
        fid = 'ch%03d' % c['id']
        mp = os.path.join(a.audio, fid + '.json')
        ap_ = os.path.join(a.audio, c['audio'])
        manifest = load_json(mp)
        for b in manifest['blocks']:
            if b['type'] == 'image':
                need_images.add(b['file'])
            else:
                for s in b['sentences']:
                    need_images.update(IMG_RE.findall(s['text']))
        shutil.copy(mp, os.path.join(a.out, fid + '.json'))
        shutil.copy(ap_, os.path.join(a.out, c['audio']))
        h = hashlib.md5()
        for p in (mp, ap_):
            with open(p, 'rb') as f:
                for chunk in iter(lambda: f.read(1 << 20), b''):
                    h.update(chunk)
        size = os.path.getsize(mp) + os.path.getsize(ap_)
        total += size
        chapters.append({'order': c['order'], 'id': c['id'], 'title': c['title'], 'audio': c['audio'],
                         'manifest': fid + '.json', 'duration': c['duration'], 'size': size, 'rev': h.hexdigest()[:12]})
        if c['audio'].endswith('.wav'):
            print('  [提醒] %s 是 wav（檔案很大），建議安裝 ffmpeg 後重錄成 mp3' % c['title'])

    missing = []
    for name in sorted(need_images):
        src = os.path.join(a.images, name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(a.out, 'images', name))
        else:
            missing.append(name)
    rare_ok = {ch: f for ch, f in rare.items() if f not in missing}
    out = {'version': datetime.datetime.now().isoformat(timespec='seconds'),
           'chapters': sorted(chapters, key=lambda x: x['order']), 'rareChars': rare_ok}
    with open(os.path.join(a.out, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('完成：%d 章、%d 張圖、合計 %.1f MB → %s' % (len(chapters), len(need_images) - len(missing), total / 1048576, a.out))
    if missing:
        print('[警告] 找不到這些圖片（請確認 --images 資料夾）：', missing)


if __name__ == '__main__':
    main()
