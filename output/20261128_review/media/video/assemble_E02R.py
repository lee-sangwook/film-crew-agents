"""2화 리메이크 편집 (E02R). assemble_E01R.py 구조를 따른다.
추가: crop(부분 확대 — 펀치인·로고 가리기), still(콘티 스틸 푸시인), 카운터 D-90 → D-89(B3), 메모·캡션·시계 글자.
실행: python3 media/video/assemble_E02R.py [이름]  → media/video/rough/<이름>.mp4 (+ _edl.json)"""
import os, sys, json, subprocess
sys.path.insert(0, os.path.dirname(__file__))
import assemble_v06 as A

R = A.R; V = A.V; S = A.S
M = R + '/music/remake'
IMG = R + '/images/remake'
rm = lambda n: f'{V}/remake/E02R_{n}.mp4'
v5 = lambda n: f'{V}/v05/{n}.mp4'
mm = lambda n: f'{V}/mm_{n}.mp4'
GRADE = 'colorbalance=rs=-0.05:bs=0.07:rm=-0.04:bm=0.05,eq=saturation=0.88:brightness=-0.02'  # 재사용 v05·mm 컷을 새 컷의 차가운 청색 톤에 맞춤
VO = R + '/voice/remake'
DIM = 'eq=brightness=-0.09:contrast=0.93,colorbalance=bs=0.04:bm=0.03'   # v3: 노트북 화면 컷 밝기 튐 완화
COOL = 'colorbalance=rs=-0.03:bs=0.04:rm=-0.02:bm=0.03'  # v3: Marcus 사무실 컷 색온도 통일
B1B = rm('B1b2') if os.path.exists(rm('B1b2')) else rm('B1b')

# crop = (너비, 높이, x, y) 원본 대비 비율. 9:16 유지하려면 너비·높이 비율을 같게.
PLAN = [
 # A. 훅 + 팀 해산 (0~)
 ('G',    mm('E02_c09'), dict(dur=1.0, pre=DIM, sfx=[('sfx_error_beep', 0.05, -6), (f'{VO}/E02R_nora_tellme.wav', 0.35, 0)],
                               subs_at=[('Tell me—', 0.35, 1.0)],                       # v3: 대본 J컷 복원 (c00b 원음 재사용)
                               txt=[('caption', 'FILE CORRUPTED — 38 slides', 0.0, -0.01)])),
 ('c00b', rm('c00b'), dict(ss=2.5, dur=1.6, crop=(0.70, 0.70, 0.15, 0.02), sub=['...this is a joke.'])),
 ('c01',  rm('c01'),  dict(ss=0.6, dur=2.6, crop=(0.70, 0.70, 0.18, 0.29), sub=["Everyone, go home.\nI'll handle it."])),
 ('B1',   rm('B1'),   dict(ss=0.0, dur=2.4, crop=(0.62, 0.62, 0.0, 0.20), sub=["You can't fix\nthirty-eight slides alone."])),
 ('B1p',  rm('B1'),   dict(ss=2.95, dur=0.9, crop=(0.50, 0.50, 0.50, 0.20), sub=['Watch me.'])),   # v3: Tess 반쪽 얼굴 제외
 ('B1b',  B1B,        dict(ss=0.0, dur=3.0, sub=['That includes you, Warren.', 'Going.'])),
 # B. Marcus
 ('c02',  None,       dict(still=f'{IMG}/E02R_c02_ui.png', dur=1.5, sfx=[('sfx_phone_vibrate', 0.1, -14)])),  # v3: 문자는 폰 화면 안(커서 없음)
 ('c03',  rm('c03'),  dict(ss=0.6, dur=3.55, sub=['Corrupted files...', 'Unfortunate.'])),
 ('c04',  rm('c04'),  dict(ss=0.95, dur=3.85, pre=COOL, sub=['Unfortunate?', 'Is that your word for sabotage?'])),
 ('c05',  mm('E02_c05') if os.path.exists(mm('E02_c05')) else f'{V}/E02_c05.mp4',
                      dict(dur=1.3, speed=1.2, sfx=[(f'{VO}/E02R_marcus_careful.wav', 0.45, 2)],
                           subs_at=[('Careful.', 0.45, 1.3)])),                            # v3: 빠진 위협 대사 복원 (v05 c04 원음)
 ('c04b', rm('c04b'), dict(ss=1.2, dur=1.5, pre='eq=brightness=0.04,' + COOL, sub=["That's a serious word."])),
 ('c04c', rm('c04'),  dict(ss=0.1, dur=0.85, hold=0.35, pre='eq=brightness=-0.05,' + COOL, crop=(0.72, 0.72, 0.18, 0.05),
                           txt=[('memo', 'Note — Marcus: hostile (likely)', 0.05, -0.01)])),   # v3: 눈 감김 전 정지
 ('B2',   v5('N_E02_B2'), dict(ss=2.0, dur=1.7, sfx=[(f'{VO}/E02R_eli_ruth.wav', 1.25, 0)],
                               sub=["It's done."], subs_at=[('Ruth.', 1.25, 1.7)])),       # v3: "Ruth."를 B2 끝에 선행(J컷)
 # C. 밤샘
 ('c06',  v5('E02_c06'), dict(ss=2.5, dur=3.3, pre=GRADE, sub=['I need the archive restored.', 'By morning.'])),
 ('c07',  None,       dict(still=f'{IMG}/E02R_c07b.png', dur=1.4, push=0.03, sfx=[(f'{VO}/E02R_ruth_authority.wav', 0, 0)],
                           sub=['On whose authority?'])),
 ('c07b', rm('c07b'), dict(ss=0.2, dur=3.9, hold=0.5, sub=["Anyone's but mine.", 'Please.'])),   # v3: Please 뒤 0.5초 숨
 ('B3',   mm('N_E02_B3'), dict(dur=3.0, speed=1.15, sfx=[('sfx_phone_typing_send', 0.15, -10)],
                               txt=[('phone', 'Nothing to report.', 0.3, -0.01), ('clock', '11:59 PM', 0.0, 1.2), ('clock', '12:00 AM', 1.2, -0.01)])),
 ('c09',  mm('E02_c09'), dict(ss=3.0, dur=2.0, hold=1.5, pre=DIM,   # v3: 밝기 튐 완화, 출처 없는 펜 딸칵 삭제
                              sfx=[('sfx_mouse_complete', 1.2, -10)],
                              txt=[('clock', '3:00 AM', 0.0, 1.4), ('memo', 'Judgment 8/10 — Note: slide 12 wrong.', 0.1, -1.55),
                                   ('memo', "Judgment 8/10 — Note: she's tired.", -1.5, -0.01)])),
 ('c10',  mm('E02_c10'), dict(dur=2.0, speed=1.2,
                              sfx=[('sfx_mouse_complete', 0.3, -13), ('sfx_distant_elevator_steps', 0.9, -18)],
                              txt=[('clock', '4:02 AM', 0.0, -0.01)])),
 ('c10b', rm('c12'),  dict(ss=0.0, dur=1.6, crop=(0.38, 0.38, 0.31, 0.36))),
 # D. 들킴
 ('c11',  v5('E02_c11'), dict(ss=1.6, dur=1.45, pre=GRADE, sub=['Mr. Ashcombe,'])),          # v3: 이름 직후 컷 → 나머지는 Nora 위로(L컷)
 ('c12',  rm('c12'),  dict(ss=1.8, dur=3.0, pre='eq=brightness=0.03', sfx=[(f'{VO}/E02R_c11_tail.wav', 0, 0)],
                           subs_at=[('the archive is complete.', 0.1, 1.9)])),
 ('c13b', rm('c13b'), dict(ss=0.4, dur=1.5)),
 ('c13',  mm('E02_c13'), dict(dur=1.4, speed=1.2, pre=GRADE, sfx=[('sfx_palm_slap', 0.7, -4)])),
 ('c14',  rm('c14'),  dict(ss=1.6, dur=2.2, hold=3.0, crop=(0.66, 0.66, 0.20, 0.06), sub=['...Mr. who?'],
                           txt=[('memo', 'Day 2 — Observed:\nsubject caught me.', -3.0, -0.01)])),
]


def precrop(src, c, k):
    w, h, x, y = c
    out = f'{A.T}/crop_{k:03d}.mp4'
    vf = f"crop=iw*{w}:ih*{h}:iw*{x}:ih*{y}"
    a = ['ffmpeg', '-v', 'error', '-y', '-i', src, '-vf', vf, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16']
    a += ['-c:a', 'copy'] if A.has_audio(src) else []
    subprocess.run(a + [out], check=True)
    return out


def prefilter(src, vf, k):
    out = f'{A.T}/pre_{k:03d}.mp4'
    a = ['ffmpeg', '-v', 'error', '-y', '-i', src, '-vf', vf, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16']
    a += ['-c:a', 'copy'] if A.has_audio(src) else []
    subprocess.run(a + [out], check=True)
    return out


def still_push(png, d, k, z=0.06):
    out = f'{A.T}/still_{k:03d}.mp4'
    n = int(d * 24)
    vf = (f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
          f"zoompan=z='1+{z}*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=1080x1920:fps=24,setsar=1")
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-loop', '1', '-i', png, '-vf', vf, '-frames:v', str(n),
                    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', out], check=True)
    return out


def build(name):
    os.makedirs(A.T, exist_ok=True)
    parts = []; starts = []; t = 0; vf = []; sfx = []; subs = []; txt = []
    for i, (cid, src, o) in enumerate(PLAN):
        o = dict(o); meta = {k: o.pop(k) for k in ['sub', 'sfx', 'txt', 'amb', 'subs_at'] if k in o}
        if 'still' in o:
            src = still_push(o.pop('still'), o['dur'], i, o.pop('push', 0.06)); o.pop('dur')
        if 'pre' in o: src = prefilter(src, o.pop('pre'), i)
        if 'crop' in o: src = precrop(src, o.pop('crop'), i)
        if 'dur' in o: o['dur_'] = o.pop('dur')
        out = A.seg(i, src, **o); d = A.dur(out); parts.append(out)
        hold = o.get('hold', 0)
        if meta.get('sub'):
            iv = A.voiced(out, d - hold) if A.has_audio(src) else []
            for l, a, b in A.place_subs(meta['sub'], iv, d - hold): subs.append((l, t + a, t + b))
        for l, a, b in meta.get('subs_at', []): subs.append((l, t + a, t + b))
        for nm, off, db in meta.get('sfx', []):
            sfx.append((nm if nm.startswith('/') else f'{S}/{nm}.mp3', t + (off if off >= 0 else d + off), db, None, True, True))
        for k, text, a, b in meta.get('txt', []):
            txt.append((k, text, t + (a if a >= 0 else d + a), t + (b if b > 0 else d + b)))
        if meta.get('amb'): sfx.append((f'{S}/amb_office_night.mp3', t, meta['amb'], d, True, True))
        starts.append((t, d, cid, os.path.basename(src))); t += d
    total = t
    subs.sort(key=lambda x: x[1])
    for k in range(len(subs) - 1):   # v3: 수동 자막(subs_at)과 겹치지 않게
        if subs[k][2] > subs[k + 1][1] - 0.02: subs[k] = (subs[k][0], subs[k][1], subs[k + 1][1] - 0.02)
    st = {c: (a, d) for a, d, c, _ in starts}
    end = lambda c: st[c][0] + st[c][1]
    # ---- 음악 (경로, 시작, dB, 길이, 페이드인, 페이드아웃)
    m1a, m1b = st['c05'][0], end('B2')
    m2a, m2b = st['B3'][0], end('c10b')
    m3a, m3b = st['c11'][0], st['c13'][0] + 0.25
    music = [
        (f'{M}/E01R_M2.mp3', m1a, -19, m1b - m1a, True, True),     # 1화 펄스 재사용: Gavin 복선
        (f'{M}/E02R_M2.mp3', m2a + 0.5, -15, m2b - m2a - 0.8, True, True),     # 밤샘 피아노
        (f'{M}/E02R_M3.mp3', m3a, -14, m3b - m3a, True, True),     # 들킴 — v3: c13 손바닥 직전에 빠짐(침묵 위에 착지)
    ]
    # ---- v3: 룸톤 한 줄(컷마다 끊기지 않게) + c14 홀드는 살짝 올렸다 페이드
    sfx.append((f'{S}/amb_office_night.mp3', 0, 3, st['c14'][0] + 0.4, True, True))
    sfx.append((f'{S}/amb_office_night.mp3', st['c14'][0], 6, st['c14'][1], True, True))
    # ---- 이어 붙이기
    lst = f'{A.T}/{name}.txt'
    open(lst, 'w').write(''.join(f"file '{p}'\n" for p in parts))
    cat = f'{A.T}/{name}_cat.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', cat], check=True)
    # ---- 화면 위 요소
    for l, a, b in subs:
        for k, line in enumerate((l if '\n' in l else A.wrap(l)).split('\n')):
            vf.append(A.dt(line, a, b, A.SANS, 52, '(w-text_w)/2', f'h*0.70+{k*70}', border=4))
    for k, text, a, b in txt:
        if k == 'memo': vf += A.typewriter(text, a, b, 40, 80, 'h*0.82', cps=24)
        elif k == 'phone': vf += A.typewriter(text, a, b, 40, 80, 'h*0.30', cps=20, box='0x101418@0.80')
        elif k == 'caption': vf.append(A.dt(text, a, b, A.SANS, 58, '(w-text_w)/2', 'h*0.16', border=4))
        elif k == 'clock': vf.append(A.dt(text, a, b, A.MONO, 40, 'w-text_w-60', 'h*0.62', color='white@0.9', box='black@0.45'))
    flip = st['B3'][0] + 1.2
    vf.append(A.dt('D-90', 0, flip, A.MONOB, 40, 'w-text_w-56', 150, color='white@0.92', border=2))
    vf.append(A.dt('D-89', flip, total, A.MONOB, 40, 'w-text_w-56', 150, color='white@0.92', border=2))
    # ---- 소리
    inputs = ['-i', cat]; fc = []; labs = ['[0:a]']
    for j, (f, at, db, ln, fin, fout) in enumerate(sfx + music):
        inputs += (['-stream_loop', '-1', '-i', f] if ln else ['-i', f])
        idx = j + 1; ms = int(at * 1000)
        ch = f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo"
        if ln:
            ch += f",atrim=0:{ln:.3f}"
            if fin: ch += ",afade=t=in:d=0.5"
            ch += f",afade=t=out:st={max(ln-(0.8 if fout else 0.06),0):.3f}:d={0.8 if fout else 0.06}"
        ch += f",volume={db}dB,adelay={ms}|{ms}[s{idx}]"
        fc.append(ch); labs.append(f'[s{idx}]')
    fc.append(''.join(labs) + f"amix=inputs={len(labs)}:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
    # 소리와 화면을 한 그래프에서 같이 돌리면 무음 구간 위 효과음·음악이 빠지는 문제(v2) → 2패스로 분리
    fcp = f'{A.T}/{name}_fc.txt'; open(fcp, 'w').write(';\n'.join(fc))
    wav = f'{A.T}/{name}_mix.wav'
    r = A.run(['ffmpeg', '-v', 'error', '-y'] + inputs + ['-filter_complex_script', fcp, '-map', '[aout]', '-ar', '48000', wav])
    if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
    vfp = f'{A.T}/{name}_vf.txt'; open(vfp, 'w').write('[0:v]' + ','.join(vf) + '[vout]')
    out = f'{V}/rough/{name}.mp4'
    r = A.run(['ffmpeg', '-v', 'error', '-y', '-i', cat, '-i', wav, '-filter_complex_script', vfp, '-map', '[vout]', '-map', '1:a',
               '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
               '-ar', '48000', '-shortest', '-movflags', '+faststart', out])
    if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
    json.dump({'timeline': starts, 'subs': subs, 'music': [m[:4] for m in music], 'sfx': [s[:4] for s in sfx]},
              open(f'{V}/rough/{name}_edl.json', 'w'), indent=1, ensure_ascii=False)
    print(name, round(A.dur(out), 2), 'cuts', len(starts), 'ASL', round(total / len(starts), 2), 'subs', len(subs))
    for a, d, c, _ in starts: print(f'  {a:6.2f} {d:5.2f} {c}')
    for f in ([] if os.environ.get('KEEP') else os.listdir(A.T)):
        if f.endswith(('.mp4', '.txt', '.wav')): os.remove(f'{A.T}/{f}')


if __name__ == '__main__':
    build(sys.argv[1] if len(sys.argv) > 1 else 'E02R_v1')
