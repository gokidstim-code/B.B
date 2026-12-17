#!/usr/bin/env python3
"""On-screen text / subtitle OCR for Brand Style Analyzer.

Samples frames densely with ffmpeg, runs RapidOCR (PP-OCR models on ONNX Runtime,
bundled in the `rapidocr-onnxruntime` wheel, no network at run time), then:
  * classifies each text box as caption / emphasis_or_title / persistent_overlay,
  * merges repeated captions into a timed track (+ SRT),
  * summarizes position, alignment, relative text height, text colour and density,
  * draws annotated evidence frames.

All outputs are OCR *candidates*: text can be misread (and Traditional Chinese may come
back partly Simplified), box height is a proxy for font size, and colour is estimated
from compressed pixels. Visual review is still required.
"""
import difflib, json, re, statistics, subprocess, tempfile
from collections import Counter, defaultdict
from pathlib import Path

ENGINE_NAME = 'rapidocr-onnxruntime'
MAX_FRAMES = 600
ROLE_COLOURS = {'caption': (0, 200, 255), 'emphasis_or_title': (255, 200, 0), 'persistent_overlay': (160, 160, 160),
                'numeric_or_ui': (255, 80, 160)}
POSITION_PRIOR = {'lower': 1.0, 'top': 0.7, 'middle': 0.6}


def engine_available():
    try:
        import rapidocr_onnxruntime  # noqa: F401
        from PIL import Image  # noqa: F401
        return True
    except ImportError:
        return False


def _norm(text):
    return re.sub(r'[\s\W_]+', '', text, flags=re.UNICODE).lower()


def _similar(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def _extract_frames(video, interval, folder):
    scale = "scale='if(gte(iw,ih),min(1280,iw),-2)':'if(gte(iw,ih),-2,min(1280,ih))'"
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(video),
                    '-vf', f'fps=1/{interval},{scale}', '-q:v', '2', str(folder / 'f_%05d.jpg')], check=True)
    return sorted(folder.glob('f_*.jpg'))


def _text_colour(img, box):
    """Estimate text colour: the quantized colour farthest from the box's border (background)."""
    x0, y0, x1, y1 = box
    crop = img.crop((max(0, x0), max(0, y0), min(img.width, x1), min(img.height, y1))).convert('RGB')
    if crop.width < 4 or crop.height < 4:
        return None
    w, h = crop.size
    px = crop.load()
    ring = [px[x, y] for x in range(w) for y in (0, h - 1)] + [px[x, y] for y in range(h) for x in (0, w - 1)]
    bg = tuple(statistics.median(c[i] for c in ring) for i in range(3))
    q = crop.quantize(colors=4)
    pal = q.getpalette()
    counts = q.getcolors() or []
    total = sum(c for c, _ in counts) or 1
    best, best_d = None, -1
    for cnt, idx in counts:
        if cnt / total < 0.08:
            continue
        rgb = tuple(pal[idx * 3:idx * 3 + 3])
        d = sum((a - b) ** 2 for a, b in zip(rgb, bg))
        if d > best_d:
            best, best_d = rgb, d
    return '#%02X%02X%02X' % best if best else None


def _hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _colour_groups(hexes, limit=3, tol=40):
    """Merge near-identical colours (compression noise) and return the main groups with shares."""
    groups = []
    for h in hexes:
        rgb = _hex_rgb(h)
        g = next((g for g in groups if sum((a - b) ** 2 for a, b in zip(rgb, g['centre'])) <= tol ** 2), None)
        if g is None:
            groups.append({'centre': rgb, 'members': [rgb]})
        else:
            g['members'].append(rgb)
    total = len(hexes) or 1
    out = []
    for g in sorted(groups, key=lambda g: -len(g['members']))[:limit]:
        mean = tuple(round(statistics.mean(m[i] for m in g['members'])) for i in range(3))
        out.append({'hex': '#%02X%02X%02X' % mean, 'share': round(len(g['members']) / total, 3)})
    return out


def _position_label(yc):
    return 'top' if yc < 1 / 3 else ('middle' if yc < 2 / 3 else 'lower')


def _alignment_label(xc):
    return 'center' if abs(xc - 0.5) <= 0.06 else ('left' if xc < 0.5 else 'right')


def _srt_time(t):
    ms = int(round(t * 1000))
    return '%02d:%02d:%02d,%03d' % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def _segments(dets, interval):
    """Merge detections of the same role across consecutive samples into timed segments."""
    by_time = defaultdict(list)
    for d in dets:
        by_time[d['time_seconds']].append(d)
    open_segs, done = [], []
    for t in sorted(by_time):
        still_open = []
        used = set()
        for seg in open_segs:
            match = next((i for i, d in enumerate(by_time[t]) if i not in used and _similar(seg['_key'], _norm(d['text'])) >= 0.75), None)
            if match is not None and t - seg['_last'] <= interval * 1.5 + 1e-6:
                used.add(match)
                d = by_time[t][match]
                seg['_last'] = t
                seg['_samples'].append(d)
                still_open.append(seg)
            else:
                done.append(seg)
        for i, d in enumerate(by_time[t]):
            if i not in used:
                still_open.append({'_key': _norm(d['text']), '_last': t, '_samples': [d]})
        open_segs = still_open
    done += open_segs
    out = []
    for seg in done:
        s = seg['_samples']
        best = max(s, key=lambda d: d['confidence'])
        colours = Counter(d['text_colour'] for d in s if d['text_colour'])
        out.append({'start': s[0]['time_seconds'], 'end': round(seg['_last'] + interval, 3), 'text': best['text'],
                    'confidence': round(statistics.mean(d['confidence'] for d in s), 3),
                    'center_y_ratio': round(statistics.median(d['center_y_ratio'] for d in s), 3),
                    'center_x_ratio': round(statistics.median(d['center_x_ratio'] for d in s), 3),
                    'text_height_ratio': round(statistics.median(d['text_height_ratio'] for d in s), 4),
                    'text_colour': colours.most_common(1)[0][0] if colours else None, 'samples': len(s)})
    return sorted(out, key=lambda x: (x['start'], x['center_y_ratio']))


def _classify(dets, n_frames):
    # Persistent overlay: same text at ~same place in most sampled frames (watermark, channel name, logo text).
    groups = defaultdict(set)
    for d in dets:
        groups[(_norm(d['text']), round(d['center_x_ratio'], 1), round(d['center_y_ratio'], 1))].add(d['time_seconds'])
    persistent = {k for k, ts in groups.items() if n_frames >= 5 and len(ts) >= 0.6 * n_frames}
    rest = []
    for d in dets:
        if (_norm(d['text']), round(d['center_x_ratio'], 1), round(d['center_y_ratio'], 1)) in persistent:
            d['role'] = 'persistent_overlay'
        elif _norm(d['text']).isdigit():
            d['role'] = 'numeric_or_ui'  # timers, counters, prices: never the caption track
        else:
            rest.append(d)
    # Caption band: the vertical band whose *changing* text adds up to the most characters,
    # weighted toward horizontally centred text and the lower third (typical caption placement).
    texts, centred = defaultdict(set), defaultdict(list)
    for d in rest:
        b = round(d['center_y_ratio'] / 0.04)
        texts[b].add(_norm(d['text']))
        centred[b].append(abs(d['center_x_ratio'] - 0.5) <= 0.12)
    if not texts:
        return None
    def score(b):
        chars = sum(len(t) for o in (-1, 0, 1) for t in texts.get(b + o, ()))
        cen = statistics.mean(c for o in (-1, 0, 1) for c in centred.get(b + o, ()))
        return chars * (0.5 + cen) * POSITION_PRIOR[_position_label(b * 0.04)]
    main = max(texts, key=score)
    band_y = main * 0.04
    small = [d['text_height_ratio'] for d in rest if abs(d['center_y_ratio'] - band_y) <= 0.06]
    ref_h = statistics.median(small) if small else None
    for d in rest:
        in_band = abs(d['center_y_ratio'] - band_y) <= 0.06
        not_huge = ref_h is None or d['text_height_ratio'] <= ref_h * 1.6
        d['role'] = 'caption' if in_band and not_huge else 'emphasis_or_title'
    return band_y


def _annotate(frames_by_time, dets, out_dir, prefix, limit=6):
    from PIL import Image, ImageDraw
    by_t = defaultdict(list)
    for d in dets:
        by_t[d['time_seconds']].append(d)
    # Prefer frames showing several roles, but keep them spread across the video.
    ranked = sorted(by_t, key=lambda t: (-len({d['role'] for d in by_t[t]}), t))
    gap = (max(by_t) - min(by_t)) / (limit * 1.5) if len(by_t) > 1 else 0
    chosen = []
    for t in ranked:
        if len(chosen) < limit and all(abs(t - c) >= gap for c in chosen):
            chosen.append(t)
    chosen.sort()
    files = []
    for t in chosen:
        img = Image.open(frames_by_time[t]).convert('RGB')
        draw = ImageDraw.Draw(img)
        for d in by_t[t]:
            x0, y0, x1, y1 = d['box_px']
            draw.rectangle((x0, y0, x1, y1), outline=ROLE_COLOURS[d['role']], width=3)
            draw.text((x0, max(0, y0 - 12)), d['role'], fill=ROLE_COLOURS[d['role']])
        path = out_dir / f'{prefix}_annotated_{t:07.2f}s.jpg'
        img.save(path, quality=85)
        files.append(str(path))
    return files


def run_ocr(video, duration, out_dir, prefix, interval=1.0, min_confidence=0.6):
    """Return (summary_dict, detail_path). Requires engine_available()."""
    from PIL import Image
    from rapidocr_onnxruntime import RapidOCR

    out_dir.mkdir(parents=True, exist_ok=True)
    if duration / interval > MAX_FRAMES:
        interval = round(duration / MAX_FRAMES, 2)
    engine = RapidOCR()
    dets, frames_by_time = [], {}
    with tempfile.TemporaryDirectory(prefix='bsa_ocr_') as tmp:
        frames = _extract_frames(video, interval, Path(tmp))
        for k, f in enumerate(frames):
            t = round(k * interval, 3)
            if t > duration:
                break
            img = Image.open(f)
            W, H = img.size
            result, _ = engine(str(f))
            for box, text, conf in result or []:
                conf = float(conf)
                text = text.strip()
                if conf < min_confidence or not _norm(text):
                    continue
                xs, ys = [p[0] for p in box], [p[1] for p in box]
                bx = (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
                dets.append({'time_seconds': t, 'text': text, 'confidence': round(conf, 3), 'box_px': bx, 'frame_size': [W, H],
                             'center_x_ratio': round((bx[0] + bx[2]) / 2 / W, 4), 'center_y_ratio': round((bx[1] + bx[3]) / 2 / H, 4),
                             'text_height_ratio': round((bx[3] - bx[1]) / H, 4), 'width_ratio': round((bx[2] - bx[0]) / W, 4),
                             'text_colour': _text_colour(img, bx)})
            frames_by_time[t] = f
        n = len(frames_by_time)
        band_y = _classify(dets, n)
        annotated = []
        if dets:
            annotated = _annotate(frames_by_time, dets, out_dir, prefix)

    by_role = defaultdict(list)
    for d in dets:
        by_role[d['role']].append(d)
    caps = _segments(by_role['caption'], interval)
    emph = _segments(by_role['emphasis_or_title'], interval)
    overlays = _segments(by_role['persistent_overlay'], interval)

    srt = out_dir / f'{prefix}_captions.srt'
    srt.write_text(''.join(f"{i}\n{_srt_time(s['start'])} --> {_srt_time(min(s['end'], duration))}\n{s['text']}\n\n"
                           for i, s in enumerate(caps, 1)), encoding='utf-8')

    cap_times = {d['time_seconds'] for d in by_role['caption']}
    summary = {'engine': ENGINE_NAME, 'sample_interval_seconds': interval, 'frames_analyzed': n,
               'min_confidence': min_confidence, 'detections': len(dets), 'status': 'ocr_candidate_requires_review'}
    if caps:
        hs = [d['text_height_ratio'] for d in by_role['caption']]
        yc = statistics.median(d['center_y_ratio'] for d in by_role['caption'])
        xc = statistics.median(d['center_x_ratio'] for d in by_role['caption'])
        lens = [len(_norm(s['text'])) for s in caps]
        summary['caption'] = {
            'band_center_y_ratio': round(yc, 3), 'position': _position_label(yc), 'alignment': _alignment_label(xc),
            'bottom_margin_ratio': round(1 - statistics.median(d['box_px'][3] / d['frame_size'][1] for d in by_role['caption']), 3),
            'text_height_ratio_median': round(statistics.median(hs), 4),
            'approx_text_height_px_at_1920': round(statistics.median(hs) * 1920),
            'max_width_ratio': round(max(d['width_ratio'] for d in by_role['caption']), 3),
            'coverage_ratio': round(len(cap_times) / n, 3) if n else None,
            'segment_count': len(caps), 'segments_per_minute': round(len(caps) / (duration / 60), 1) if duration else None,
            'chars_per_segment_mean': round(statistics.mean(lens), 1), 'chars_per_segment_max': max(lens),
            'text_colours': _colour_groups([d['text_colour'] for d in by_role['caption'] if d['text_colour']])}
    else:
        summary['caption'] = None
    summary['emphasis_or_title'] = [{k: s[k] for k in ('start', 'end', 'text', 'center_y_ratio', 'text_height_ratio', 'text_colour')} for s in emph]
    summary['persistent_overlays'] = [{k: s[k] for k in ('text', 'center_x_ratio', 'center_y_ratio', 'text_colour')} for s in overlays]
    summary['caption_srt'] = str(srt)
    summary['annotated_frames'] = annotated

    detail = out_dir / f'{prefix}_ocr.json'
    for d in dets:
        d.pop('frame_size', None)
    detail.write_text(json.dumps({'summary': summary, 'caption_band_y_ratio': band_y, 'captions': caps,
                                  'emphasis_or_title': emph, 'persistent_overlays': overlays, 'detections': dets},
                                 ensure_ascii=False, indent=2), encoding='utf-8')
    summary['detail_file'] = str(detail)
    return summary
