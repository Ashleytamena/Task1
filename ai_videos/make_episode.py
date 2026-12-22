"""Snow Kid episode builder (v2): one location, longer beats, narrator + captions.

Story JSON:
  name, hook, end_text, reference (series picture), cast (outfit text), style,
  location   - Kontext edit of the reference that sets this episode's place
  beats      - list of {shot, more (optional 2nd 5-s clip that continues the shot), say (narration), sfx}
Pipeline: Kontext location picture -> Kontext key frame per beat -> Wan 2.2 clips
(2nd clip continues from the 1st clip's last frame) -> ElevenLabs narration, score, sfx
-> ffmpeg 1080x1920 with captions. Re-run to resume; finished pieces are kept.
Usage: python3 -I make_episode.py story.json workdir
"""
import sys, os, json, base64, shutil, subprocess, re, textwrap, httpx
from gradio_client import Client, handle_file

PH = 'hf_proxyinjectedplaceholder000000000000'   # real tokens are injected by the network proxy
XI = {'xi-api-key': 'proxy-injected', 'Content-Type': 'application/json'}
VOICE = 'JBFqnCBsd6RMkjVDRZzb'                     # ElevenLabs premade storyteller voice
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
CLIP = 5.0625                                     # Wan clip length (81 frames at 16 fps)

story = json.load(open(sys.argv[1])); W = sys.argv[2]; os.makedirs(W, exist_ok=True)
here = os.path.dirname(os.path.abspath(sys.argv[1]))
def run(*a): subprocess.run(a, check=True, capture_output=True)
def fit(src, dst):
    run('ffmpeg', '-y', '-v', 'error', '-i', src, '-vf', 'scale=576:1024:force_original_aspect_ratio=increase,crop=576:1024', dst)

kontext = None
def edit(image, instruction, dst):
    global kontext
    kontext = kontext or Client('black-forest-labs/FLUX.1-Kontext-Dev', verbose=False, token=PH)
    r, _ = kontext.predict(handle_file(image), instruction, 0, True, 2.5, 24, api_name='/infer')
    fit(r['path'] if isinstance(r, dict) else r, dst)

KEEP = ('Keep exactly the same people with the same faces, hair and clothes, and keep the same place, light and weather. '
        'Photorealistic vertical photo. Show only the people this scene mentions. ')

# 1. the episode's location picture, edited from the series reference
loc = f'{W}/location.png'
if not os.path.exists(loc):
    edit(os.path.join(here, story['reference']), KEEP + story['location'], loc); print('location done')

# 2. clips: each beat gets a key frame edited from the location picture
wan = None; clips = []
for b, beat in enumerate(story['beats'], 1):
    parts = [beat['shot']] + ([beat['more']] if beat.get('more') else [])
    for k, prompt in enumerate(parts):
        clip = f'{W}/b{b:02d}_{k}.mp4'; clips.append(clip)
        if os.path.exists(clip): continue
        if k == 0:
            src = f'{W}/key{b:02d}.png'
            if not os.path.exists(src):
                base, extra = loc, ''
                if beat.get('from_reference'):   # bully-only shots: the location picture may not contain them
                    base = os.path.join(here, story['reference']); extra = ' ' + story['location'] + ' ' + story['style']
                try: edit(base, KEEP.replace(', and keep the same place, light and weather', '') + 'New moment: ' + beat['shot'] + extra, src)
                except Exception as e: print(f'key frame {b} failed: {str(e)[:120]}'); sys.exit(2)
        else:
            src = f'{W}/b{b:02d}_0_last.png'
            run('ffmpeg', '-y', '-v', 'error', '-sseof', '-0.1', '-i', f'{W}/b{b:02d}_0.mp4', '-update', '1', '-frames:v', '1', src)
        wan = wan or Client('prithivMLmods/Wan2.2-Fast', verbose=False, token=PH)
        img = 'data:image/png;base64,' + base64.b64encode(open(src, 'rb').read()).decode()
        try:
            r = wan.predict(img, story['style'] + ' ' + prompt, 6,
                            'blurry, low quality, distorted, deformed, static, text, watermark, black dots, dark specks, '
                            'floating spots, smeared motion blur, extra people, morphing faces', 5.0, 1.0, 1.0, 42, True,
                            api_name='/generate_video')
        except Exception as e:
            print(f'clip {b}.{k} failed: {str(e)[:150]}'); sys.exit(2)
        v = r.get('video') if isinstance(r, dict) else r
        if isinstance(v, dict): v = v.get('video') or v.get('path')
        if v.startswith('data:'): open(clip, 'wb').write(base64.b64decode(v.split(',', 1)[1]))
        else: shutil.copy(v, clip)
        print(f'beat {b} clip {k + 1}/{len(parts)} done')

# beat timing on the final timeline
starts, t = [], 0.0
for beat in story['beats']:
    starts.append(t); t += CLIP * (2 if beat.get('more') else 1)
total = round(t, 2)

# 3. audio: narration line per beat, score shaped to the story, one effect per beat
for b, beat in enumerate(story['beats'], 1):
    f = f'{W}/say{b:02d}.mp3'
    if beat.get('say') and not os.path.exists(f):
        r = httpx.post(f'https://api.elevenlabs.io/v1/text-to-speech/{VOICE}', headers=XI, timeout=120,
                       json={'text': beat['say'], 'model_id': 'eleven_multilingual_v2',
                             'voice_settings': {'stability': 0.4, 'similarity_boost': 0.8, 'style': 0.45}})
        r.raise_for_status(); open(f, 'wb').write(r.content)
    f = f'{W}/sfx{b:02d}.mp3'
    if beat.get('sfx') and not os.path.exists(f):
        r = httpx.post('https://api.elevenlabs.io/v1/sound-generation', headers=XI, timeout=120,
                       json={'text': beat['sfx'], 'duration_seconds': 4})
        if r.status_code == 200: open(f, 'wb').write(r.content)
music = f'{W}/music.mp3'
if not os.path.exists(music):
    secs = [('Hook', ['sneaky pizzicato strings', 'ticking clock', 'low tense pulse'], ['drums'], 10),
            ('Trouble', ['dark staccato strings', 'heartbeat kick', 'building tension'], ['happy'], 15),
            ('Chase', ['fast driving percussion', 'racing strings', 'rising synth riser'], ['slow'], 20),
            ('Karma', ['big comedic orchestral hit', 'bass boom', 'bouncy cartoon brass'], ['sad'], 10),
            ('Cliffhanger', ['ominous low strings', 'suspense sting', 'unresolved ending'], ['happy'], 10)]
    sc = total * 1000 / sum(s[3] for s in secs)
    plan = {'positive_global_styles': ['cinematic comedy-thriller score', 'instrumental', 'leaves room for a narrator'],
            'negative_global_styles': ['vocals', 'lyrics'],
            'sections': [{'section_name': n, 'positive_local_styles': p, 'negative_local_styles': q,
                          'duration_ms': int(ms * sc), 'lines': []} for n, p, q, ms in secs]}
    r = httpx.post('https://api.elevenlabs.io/v1/music', headers=XI, timeout=300, json={'composition_plan': plan})
    if r.status_code == 200: open(music, 'wb').write(r.content)

def dur(f):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f],
                                capture_output=True, text=True).stdout or 0)

def card(text, y, start, end, size, box=False):
    text = re.sub(r'[^\u0000-\u24ff]', '', text).strip(); out = ''
    for j, line in enumerate(textwrap.wrap(text, 26)):
        line = line.replace('\\', '').replace("'", '\u2019').replace(':', '\\:').replace(',', '\\,').replace('%', '\\%')
        extra = ':box=1:boxcolor=black@0.45:boxborderw=14' if box else ''
        out += (f",drawtext=fontfile={FONT}:text='{line}':fontsize={size}:fontcolor=white:borderw=5:bordercolor=black{extra}:"
                f"x=(w-text_w)/2:y={y}+{j}*{int(size * 1.3)}:enable='between(t,{start:.2f},{end:.2f})'")
    return out

# 4. join: captions follow the narration
open(f'{W}/list.txt', 'w').write(''.join(f"file '{os.path.basename(c)}'\n" for c in clips))
vf = 'scale=1080:1920:flags=lanczos,fps=30' + card(story['hook'], 230, 0, 3.0, 64)
inputs = ['-f', 'concat', '-safe', '0', '-i', f'{W}/list.txt']; mix = []; k = 1
if os.path.exists(music):
    inputs += ['-i', music]; mix.append(f'[{k}:a]volume=0.28[a{k}]'); k += 1
for b, beat in enumerate(story['beats'], 1):
    s0 = starts[b - 1] + 0.3
    f = f'{W}/say{b:02d}.mp3'
    if os.path.exists(f):
        d = int(s0 * 1000); inputs += ['-i', f]; mix.append(f'[{k}:a]adelay={d}|{d},volume=1.6[a{k}]'); k += 1
        vf += card(beat['say'], 1380, max(s0, 3.0 if b == 1 else s0), s0 + dur(f) + 0.3, 54, box=True)
    f = f'{W}/sfx{b:02d}.mp3'
    if os.path.exists(f):
        d = int((starts[b - 1] + beat.get('sfx_at', 0)) * 1000); inputs += ['-i', f]; mix.append(f'[{k}:a]adelay={d}|{d},volume=0.6[a{k}]'); k += 1
if story.get('end_text'):
    vf += card(story['end_text'], 760, total - 2.5, total, 62)
out = f'{W}/{story["name"]}.mp4'
labels = ''.join(f'[a{j}]' for j in range(1, k))
subprocess.run(['ffmpeg', '-y', '-v', 'error', *inputs, '-vf', vf,
                '-filter_complex', ';'.join(mix) + f';{labels}amix=inputs={k - 1}:normalize=0,atrim=0:{total}[aout]',
                '-map', '0:v', '-map', '[aout]', '-c:v', 'libx264', '-crf', '20', '-preset', 'medium', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '160k', '-t', str(total), '-movflags', '+faststart', out], check=True)
print('FINISHED', out)
