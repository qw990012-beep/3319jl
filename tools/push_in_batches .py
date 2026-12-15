#!/usr/bin/env python3
"""把 data/ 的變更分成小批，一批一批提交並推送到 GitHub（避免一次推太多而斷線）。

用法（在 repo 資料夾裡的命令提示字元執行；GitHub Desktop：Repository → Open in Command Prompt）：
    python tools\\push_in_batches.py
    python tools\\push_in_batches.py --batch-mb 20     # 網路不穩就改小一點

做法：
  1. 先把本機已提交、但還沒推上去的東西推上去（上次失敗留下的）。
  2. 刪除的舊檔放第一批；音檔與圖片依大小分批；index.json 最後才推，
     這樣 APP 要等全部檔案都到齊了才會看到新目錄。
  3. 每批推送失敗會自動重試；還是失敗就停下來，修好網路後重新執行即可接著做。
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import time

GIT = ['git', '-c', 'http.postBuffer=524288000', '-c', 'http.lowSpeedLimit=0', '-c', 'http.lowSpeedTime=999999']


def find_git():
    """找 git：先找 PATH，再找 Git for Windows 的預設位置，最後找 GitHub Desktop 內建的。"""
    p = shutil.which('git')
    if p:
        return p
    cands = [r'C:\Program Files\Git\cmd\git.exe', r'C:\Program Files (x86)\Git\cmd\git.exe']
    local = os.environ.get('LOCALAPPDATA', '')
    cands += sorted(glob.glob(os.path.join(local, 'GitHubDesktop', 'app-*', 'resources', 'app', 'git', 'cmd', 'git.exe')), reverse=True)
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def run(*args, check=True):
    r = subprocess.run(GIT + list(args), capture_output=True)
    if check and r.returncode != 0:
        sys.exit('git %s 失敗：\n%s' % (' '.join(args), (r.stderr or r.stdout).decode('utf-8', 'replace')))
    return r


def remote_has_head():
    """遠端的同名分支是否已經是我們目前的提交（推送回傳錯誤碼，但其實已經上傳成功的情況）。"""
    try:
        br = run('rev-parse', '--abbrev-ref', 'HEAD').stdout.decode().strip()
        head = run('rev-parse', 'HEAD').stdout.decode().strip()
        r = run('ls-remote', 'origin', 'refs/heads/' + br, check=False)
        return r.returncode == 0 and r.stdout.decode().split()[:1] == [head]
    except SystemExit:
        return False


def push(retries, wait):
    """推送；不攔截輸出，讓 git 的進度（Writing objects…）直接顯示在畫面上。"""
    for i in range(1, retries + 1):
        print('   推送中…（依網速可能要幾分鐘，下面會顯示進度；請不要關閉視窗）', flush=True)
        r = subprocess.run(GIT + ['push', '--progress', 'origin', 'HEAD'])
        if r.returncode == 0:
            return True
        if remote_has_head():
            print('   GitHub 上已經有這個提交了（先前其實已經上傳成功），繼續下一步。', flush=True)
            run('fetch', 'origin', check=False)
            return True
        print('   推送失敗（第 %d/%d 次），上面是 git 回報的原因' % (i, retries), flush=True)
        if i < retries:
            time.sleep(wait)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', default='data', help='要分批推送的資料夾（相對於 repo 根目錄）')
    ap.add_argument('--batch-mb', type=float, default=30)
    ap.add_argument('--max-pending-mb', type=float, default=300, help='本機未上傳的提交超過這個大小就先停下來檢查')
    ap.add_argument('--retries', type=int, default=3)
    ap.add_argument('--wait', type=float, default=8)
    a = ap.parse_args()

    g = find_git()
    if not g:
        sys.exit('找不到 git。請先安裝 Git for Windows（命令提示字元執行：winget install --id Git.Git -e），\n'
                 '裝好後「關掉再重新開啟」命令提示字元，再執行本程式。')
    GIT[0] = g
    print('使用 git：%s' % g)
    top = run('rev-parse', '--show-toplevel').stdout.decode().strip()
    os.chdir(top)

    # 1. 上次失敗留下的本機提交，先推
    ahead = run('rev-list', '--count', '@{u}..HEAD', check=False)
    if ahead.returncode == 0 and int(ahead.stdout.decode().strip() or 0) > 0:
        names = run('diff', '--name-only', '-z', '@{u}..HEAD', check=False).stdout.decode('utf-8', 'replace').split('\0')
        by_dir, total = {}, 0
        for nm in names:
            if nm and os.path.exists(nm):
                sz = os.path.getsize(nm)
                total += sz
                key = '/'.join(nm.split('/')[:3])
                by_dir[key] = by_dir.get(key, 0) + sz
        if total > a.max_pending_mb * 1048576:
            print('本機有一個尚未上傳的提交，內容高達 %.0f MB，推不上去的原因多半在這裡。最大的是：' % (total / 1048576))
            for k, v in sorted(by_dir.items(), key=lambda kv: -kv[1])[:5]:
                print('   %8.0f MB  %s' % (v / 1048576, k))
            sys.exit('\n這些通常是不該放進 git 的暫存檔（例如錄音快取）。請先加上 .gitignore，\n'
                     '再執行：git reset @{u}（或在 GitHub Desktop 按 Undo Commit），然後重新執行本程式。')
        print('先推送本機已提交、尚未上傳的 %s 個提交…' % ahead.stdout.decode().strip())
        if not push(a.retries, a.wait):
            sys.exit('還是推不上去。請檢查網路，或在 GitHub Desktop 對那個提交按 Undo Commit 後重新執行本程式。')

    # 2. 找出 data/ 的變更
    st = run('status', '--porcelain', '-z', '--untracked-files=all', '--', a.path).stdout.decode('utf-8', 'replace')
    deleted, changed = [], []
    for ent in st.split('\0'):
        if len(ent) < 4:
            continue
        code, path = ent[:2], ent[3:]
        (deleted if 'D' in code else changed).append(path)
    index_name = a.path.rstrip('/') + '/index.json'
    last = [p for p in changed if p == index_name]
    rest = sorted(p for p in changed if p != index_name)
    if not (deleted or changed):
        print('%s 沒有需要推送的變更。' % a.path)
        return

    batches = []
    if deleted:
        batches.append(('刪除舊檔', deleted))
    cur, size = [], 0
    for p in rest:
        s = os.path.getsize(p)
        if cur and size + s > a.batch_mb * 1048576:
            batches.append(('', cur)); cur, size = [], 0
        cur.append(p); size += s
    if cur:
        batches.append(('', cur))
    if last:
        batches.append(('目錄 index.json（最後一批）', last))

    n = len(batches)
    for i, (label, files) in enumerate(batches, 1):
        mb = sum(os.path.getsize(f) for f in files if os.path.exists(f)) / 1048576
        print('[%d/%d] %s%d 個檔案，%.1f MB' % (i, n, (label + '：') if label else '', len(files), mb))
        if label == '刪除舊檔':
            run('rm', '-r', '-q', '--cached', '--ignore-unmatch', '--', *files)  # 檔案已不存在，只要把「刪除」記進去
        else:
            run('add', '-A', '--', *files)
        print('   提交中…', flush=True)
        run('commit', '-q', '-m', '資料更新 %d/%d' % (i, n))
        if not push(a.retries, a.wait):
            sys.exit('第 %d 批推不上去。請檢查網路後重新執行本程式，會從這一批接著做。' % i)
    print('全部完成。GitHub Pages 大約一兩分鐘後會更新。')


if __name__ == '__main__':
    main()
