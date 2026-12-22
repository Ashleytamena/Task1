"""Free AI story video pipeline: FLUX picture -> chained Wan 2.2 clips -> ElevenLabs sound -> ffmpeg.
Resumable: re-run with the same story file; finished pieces are skipped.
Usage: python3 -I make_video.py story.json workdir [max_new_clips]"""
import sys, os, json, base64, shutil, subprocess, time, httpx
from gradio_client import Client
PH = 'hf_proxyinjectedplaceholder000000000000'   # real token injected by the network proxy
story = json.load(open(sys.argv[1])); W = sys.argv[2]; os.makedirs(W, exist_ok=True)
max_new = int(sys.argv[3]) if len(sys.argv) > 3 else 99
DEFAULT_SECTIONS = [  # (name, styles, avoid, relative length) - the shape viral karma/escape shorts use
    ('Hook', ['sneaky pizzicato strings', 'ticking clock', 'low tense pulse'], ['drums'], 10),
    ('Trouble', ['dark staccato strings', 'heartbeat kick', 'building tension'], ['happy'], 15),
    ('Chase', ['fast driving percussion', 'racing strings', 'rising synth riser'], ['slow'], 20),
    ('Karma drop', ['big comedic orchestral hit', 'bass boom', 'bouncy cartoon brass'], ['sad'], 10),
    ('Payoff', ['triumphant feel-good brass', 'playful bells', 'satisfying ending sting'], ['dark'], 10)]
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
def run(*a): subprocess.run(a, check=True, capture_output=True)

# 1. starting picture
start = f'{W}/start.png'
if not os.path.exists(start):
    if story.get('reference'):   # series: edit the shared character picture so faces stay the same
        from gradio_client import handle_file
        ref = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), story['reference'])
        try:
            c = Client('black-forest-labs/FLUX.1-Kontext-Dev', verbose=False, token=PH)
            r, _ = c.predict(handle_file(ref), story['start_image'], 0, True, 2.5, 20, api_name='/infer')
        except Exception as e:
            print('start picture: Kontext failed, using FLUX text instead')
            c = Client('black-forest-labs/FLUX.1-schnell', verbose=False, token=PH)
            r, _ = c.predict('Photorealistic cinematic vertical photo. ' + story.get('cast', '') + ' ' + story['start_image'],
                             0, True, 576, 1024, 4, api_name='/infer')
    else:
        c = Client('black-forest-labs/FLUX.1-schnell', verbose=False, token=PH)
        r, _ = c.predict(story['start_image'], 0, True, 576, 1024, 4, api_name='/infer')
    run('ffmpeg', '-y', '-v', 'error', '-i', r['path'] if isinstance(r, dict) else r, '-vf', 'scale=576:1024:force_original_aspect_ratio=increase,crop=576:1024', start)
    print('picture done')

# 2. clips, each starting from the last frame of the one before
wan = None; made = 0
for i, prompt in enumerate(story['scenes'], 1):
    clip = f'{W}/clip{i:02d}.mp4'
    if os.path.exists(clip): continue
    if made >= max_new: print('stopping: max clips for this run'); break
    src = start if i == 1 else f'{W}/last{i-1:02d}.png'
    if i > 1 and story.get('keyframes'):
        # fresh key frame per scene, edited from the series reference so the cast never drifts
        src = f'{W}/key{i:02d}.png'
        if not os.path.exists(src):
            from gradio_client import handle_file
            ref = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), story['reference'])
            kc = Client('black-forest-labs/FLUX.1-Kontext-Dev', verbose=False, token=PH)
            try:
                r, _ = kc.predict(handle_file(ref), story['keep'] + ' Change the scene: ' + prompt + ' ' + story['style'],
                                  0, True, 2.5, 20, api_name='/infer')
            except Exception as e:
                # Kontext unavailable: draw the key frame from text with FLUX schnell (same outfits, faces may vary)
                print(f'key frame {i}: Kontext failed ({str(e)[:60]}), using FLUX text instead')
                try:
                    fc = Client('black-forest-labs/FLUX.1-schnell', verbose=False, token=PH)
                    r, _ = fc.predict('Photorealistic cinematic vertical photo. ' + story.get('cast', '') + ' ' + prompt + ' ' + story['style'],
                                      0, False, 576, 1024, 4, api_name='/infer')
                except Exception as e2:
                    print(f'key frame {i} failed: {e2}'); break
            run('ffmpeg', '-y', '-v', 'error', '-i', r['path'] if isinstance(r, dict) else r, '-vf',
                'scale=576:1024:force_original_aspect_ratio=increase,crop=576:1024', src)
    elif i > 1 and not os.path.exists(src):
        run('ffmpeg', '-y', '-v', 'error', '-sseof', '-0.1', '-i', f'{W}/clip{i-1:02d}.mp4', '-update', '1', '-frames:v', '1', src)
    wan = wan or Client('prithivMLmods/Wan2.2-Fast', verbose=False, token=PH)
    b64 = 'data:image/png;base64,' + base64.b64encode(open(src, 'rb').read()).decode()
    try:
        r = wan.predict(b64, story['style'] + ' ' + prompt, 6, story.get('negative', 'blurry, low quality, distorted, deformed, static, text, watermark, black dots, dark specks, dark particles, floating spots, smeared motion blur'),
                        5.0, 1.0, 1.0, 42, True, api_name='/generate_video')
    except Exception as e:
        print(f'clip {i} failed: {e}'); break           # usually the daily free GPU limit -> resume tomorrow
    v = r.get('video') if isinstance(r, dict) else r
    if isinstance(v, dict): v = v.get('video') or v.get('path')
    if v.startswith('data:'): open(clip, 'wb').write(base64.b64decode(v.split(',', 1)[1]))
    else: shutil.copy(v, clip)
    made += 1; print(f'clip {i}/{len(story["scenes"])} done')

done = all(os.path.exists(f'{W}/clip{i:02d}.mp4') for i in range(1, len(story['scenes']) + 1))
if not done: print('NOT FINISHED - run again later'); sys.exit(2)

# 3. sound from ElevenLabs (music bed + one effect per scene)
H = {'xi-api-key': 'proxy-injected', 'Content-Type': 'application/json'}
n = len(story['scenes']); total = n * 5.0
music = f'{W}/music.mp3'
if not os.path.exists(music):
    # Structured score: tension build -> chase -> karma drop -> feel-good payoff, timed to the scenes.
    secs = story.get('music_sections') or DEFAULT_SECTIONS
    scale = total * 1000 / sum(x[3] for x in secs)
    plan = {'positive_global_styles': ['cinematic comedy-thriller score', 'instrumental', 'punchy modern trailer production'],
            'negative_global_styles': ['vocals', 'lyrics', 'lo-fi', 'ambient drone'],
            'sections': [{'section_name': n, 'positive_local_styles': pos, 'negative_local_styles': neg,
                          'duration_ms': int(ms * scale), 'lines': []} for n, pos, neg, ms in secs]}
    r = httpx.post('https://api.elevenlabs.io/v1/music', headers=H, timeout=300, json={'composition_plan': plan})
    if r.status_code == 200: open(music, 'wb').write(r.content)
    else: print('music skipped:', r.status_code, r.text[:150])
for i, fx in enumerate(story.get('sfx', []), 1):
    f = f'{W}/sfx{i:02d}.mp3'
    if fx and not os.path.exists(f):
        r = httpx.post('https://api.elevenlabs.io/v1/sound-generation', headers=H, timeout=120,
                       json={'text': fx, 'duration_seconds': 4})
        if r.status_code == 200: open(f, 'wb').write(r.content)

# 4. join: 1080x1920, 30fps, hook title on first 3.5 s, audio mixed
lst = f'{W}/list.txt'
open(lst, 'w').write(''.join(f"file 'clip{i:02d}.mp4'\n" for i in range(1, n + 1)))
import re, textwrap
def card(text, y, start, end, size):
    """Centered text, wrapped to fit 1080 px, shown from start to end seconds."""
    text = re.sub(r'[^\u0000-\u24ff]', '', text).strip()
    out = ''
    for j, line in enumerate(textwrap.wrap(text, 24)):
        line = line.replace("'", "\u2019").replace(':', '\\:').replace(',', '\\,')
        out += (f",drawtext=fontfile={FONT}:text='{line}':fontsize={size}:fontcolor=white:borderw=6:bordercolor=black:"
                f"x=(w-text_w)/2:y={y}+{j}*{int(size*1.25)}:enable='between(t,{start},{end})'")
    return out
vf = 'scale=1080:1920:flags=lanczos,fps=30' + card(story['hook'], 230, 0, 3.5, 66)
if story.get('end_text'):   # cliffhanger card over the last 3 s
    vf += card(story['end_text'], 1480, total - 3, total, 62)
inputs = ['-f', 'concat', '-safe', '0', '-i', lst]; mix = []; k = 1
if os.path.exists(music): inputs += ['-i', music]; mix.append(f'[{k}:a]volume=0.55[a{k}]'); k += 1
for i in range(1, n + 1):
    f = f'{W}/sfx{i:02d}.mp3'
    if os.path.exists(f):
        d = int((i - 1) * 5000); inputs += ['-i', f]; mix.append(f'[{k}:a]adelay={d}|{d},volume=1.0[a{k}]'); k += 1
out = f'{W}/{story["name"]}.mp4'
cmd = ['ffmpeg', '-y', '-v', 'error', *inputs, '-vf', vf]
if k > 1:
    labels = ''.join(f'[a{j}]' for j in range(1, k))
    cmd += ['-filter_complex', ';'.join(mix) + f';{labels}amix=inputs={k-1}:normalize=0,atrim=0:{total}[aout]', '-map', '0:v', '-map', '[aout]']
cmd += ['-c:v', 'libx264', '-crf', '20', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-t', str(total), '-movflags', '+faststart', out]
subprocess.run(cmd, check=True); print('FINISHED', out)
