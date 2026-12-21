# 지점 사이트 검사 — 부원장님 클로드 코드가 올리기 전에, GitHub가 확인 요청마다 돌린다.
# 사용: python tools/check.py            (내 컴퓨터: 아직 안 올린 것까지)
#       CHECK_BASE=origin/main python tools/check.py   (GitHub)
# 실패: 내 지점 폴더 밖 수정 · 25MiB 넘는 파일(사이트 한도) · 새로 깨진 사진/링크 경로
# 주의: 20MB 넘는 파일
# 주의: 가격 · 국비 · 「보장」류 표현 (실패는 아님, 본사가 보고 판단)
# ALLOW_HQ=1: 본사가 보낸 요청(본사 파일 수정 허용) — GitHub에서는 요청 보낸 사람 아이디로 정함
import os, re, subprocess, sys
from urllib.parse import unquote

sys.stdout.reconfigure(encoding='utf-8')
# CHECK_ROOT: GitHub에서 본사판 검사 도구로 지점이 올린 폴더를 검사할 때
ROOT = os.environ.get('CHECK_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BR = ['gangnam', 'hongdae', 'busan', 'daegu', 'daejeon', 'gwangju', 'suwon', 'ilsan', 'ulsan', 'nowon', 'bundang', 'ansan', 'anyang', 'cheonan', 'cheongju']
MAX = 25 * 1024 * 1024   # Cloudflare 파일 하나 한도
BIG = 20 * 1024 * 1024
WARN = [(r'\d[\d,]*\s*만?\s*원(?![가-힣])', '가격·금액'), (r'수강료|할인|무료', '가격·할인'), (r'국비', '국비 지원'),
        (r'보장|100\s*%|무조건|반드시\s*합격', '보장·단정 표현')]


def git(*a, ok=False):
    r = subprocess.run(['git', '-c', 'core.quotepath=false', *a], cwd=ROOT, capture_output=True, text=True, encoding='utf-8')
    if r.returncode and not ok:
        print('git 오류:', ' '.join(a), r.stderr.strip()); sys.exit(2)
    return r.stdout


def base_ref():
    b = os.environ.get('CHECK_BASE')
    if b:
        return b
    for c in ('origin/main', 'main'):
        if git('rev-parse', '--verify', '-q', c, ok=True).strip():
            return c
    print('기준(main)을 찾지 못했어요.'); sys.exit(2)


BASE = git('merge-base', base_ref(), 'HEAD').strip()
changed = set(x for x in git('diff', '--name-only', BASE).splitlines() if x)
if not os.environ.get('CI'):
    for line in git('status', '--porcelain', '-uall').splitlines():
        p = line[3:].strip().strip('"')
        if ' -> ' in p:
            p = p.split(' -> ')[1]
        if p:
            changed.add(p)
changed = sorted(changed)
fail, warn = [], []

# 1) 어디를 고쳤나
def area(p):
    m = re.match(r'site/([^/]+)/', p)
    return m.group(1) if m and m.group(1) in BR else '본사'

areas = sorted(set(area(p) for p in changed))
mine = None
f = os.path.join(ROOT, '.내지점')
if os.path.exists(f):
    mine = open(f, encoding='utf-8').read().strip()
if os.environ.get('ALLOW_HQ') != '1':
    if '본사' in areas:
        fail.append('본사 전용 파일을 고쳤어요: ' + ', '.join(p for p in changed if area(p) == '본사'))
    if len([a for a in areas if a != '본사']) > 1:
        fail.append('여러 지점 폴더를 한 번에 고쳤어요: ' + ', '.join(areas))
    if mine and any(a not in (mine, '본사') for a in areas):
        fail.append(f'내 지점({mine}) 말고 다른 지점 폴더를 고쳤어요: ' + ', '.join(a for a in areas if a != mine))

# 2) 파일 크기
for p in changed:
    fp = os.path.join(ROOT, p)
    if not os.path.isfile(fp):
        continue
    n = os.path.getsize(fp)
    if n > MAX:
        fail.append(f'파일이 너무 커서 사이트에 안 올라가요({n / 1048576:.1f}MB, 25MB 넘음): {p}')
    elif n > BIG:
        warn.append(f'{p}: 파일이 커요({n / 1048576:.1f}MB). 사진이면 줄여 주세요')

# 3) 새로 깨진 사진·링크 경로 (원래 깨져 있던 건 빼고)
REF = re.compile(r'''(?:src|href|poster)\s*=\s*["']([^"'#?]+)''', re.I)
SKIP = re.compile(r'^(?:[a-z]+:|//|#|\$\{|\{)', re.I)

def broken(html, path):
    out = set()
    d = os.path.dirname(path)
    for u in REF.findall(html):
        u = unquote(u.strip())
        if not u or SKIP.match(u):
            continue
        t = os.path.normpath(os.path.join(ROOT, 'site', u.lstrip('/')) if u.startswith('/') else os.path.join(ROOT, d, u))
        if os.path.isdir(t):
            t = os.path.join(t, 'index.html')
        if not os.path.exists(t):
            out.add(u)
    return out

for p in changed:
    if not p.endswith('.html') or not os.path.isfile(os.path.join(ROOT, p)):
        continue
    now = open(os.path.join(ROOT, p), encoding='utf-8', errors='replace').read()
    old = git('show', f'{BASE}:{p}', ok=True)
    new_b = broken(now, p) - broken(old, p)
    if new_b:
        fail.append(f'{p}: 없는 파일을 가리켜요 → ' + ', '.join(sorted(new_b)[:8]))
    # 4) 새로 들어간 문장에서 주의 표현
    if old:
        added = [ln[1:] for ln in git('diff', BASE, '--', p, ok=True).splitlines() if ln.startswith('+') and not ln.startswith('+++')]
    else:
        added = [now]
    text = re.sub(r'<script.*?</script>|<style.*?</style>|<[^>]+>', ' ', '\n'.join(added), flags=re.S)
    for pat, nm in WARN:
        for m in re.finditer(pat, text):
            s = text[max(0, m.start() - 20):m.end() + 20].replace('\n', ' ').strip()
            warn.append(f'{p}: {nm} — 「…{s}…」')

print(f'바뀐 파일 {len(changed)}개 · 지점: {", ".join(areas) or "없음"}')
for x in warn[:30]:
    print('주의 ·', x)
for x in fail:
    print('실패 ·', x)
print('결과:', '실패' if fail else ('통과 (주의 ' + str(len(warn)) + '건)' if warn else '통과'))
sys.exit(1 if fail else 0)
