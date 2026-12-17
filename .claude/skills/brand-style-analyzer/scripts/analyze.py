#!/usr/bin/env python3
"""Evidence collection for Brand Style Analyzer. Requires ffmpeg/ffprobe."""
import argparse, csv, json, re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import subtitle_ocr  # noqa: E402


def run(args):
    return subprocess.run(args, capture_output=True, text=True, check=True)


def probe(path):
    raw = json.loads(run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)]).stdout)
    video = next((s for s in raw['streams'] if s['codec_type']=='video'), {})
    fps = video.get('avg_frame_rate','0/1')
    try:
        n,d = map(float,fps.split('/')); fps_value=round(n/d,3) if d else 0
    except (ValueError,ZeroDivisionError): fps_value=0
    return {'duration_seconds':float(raw.get('format',{}).get('duration',0)), 'width':video.get('width'), 'height':video.get('height'), 'fps':fps_value, 'has_audio':any(s['codec_type']=='audio' for s in raw['streams'])}


def scene_times(path, threshold):
    cmd=['ffmpeg','-hide_banner','-i',str(path),'-vf',f"select='gt(scene,{threshold})',showinfo",'-an','-f','null','-']
    p=subprocess.run(cmd,capture_output=True,text=True)
    return sorted(set(round(float(v),3) for v in re.findall(r'pts_time:([0-9.]+)',p.stderr)))


def silences(path, noise, min_duration):
    cmd=['ffmpeg','-hide_banner','-i',str(path),'-af',f'silencedetect=noise={noise}:d={min_duration}','-f','null','-']
    p=subprocess.run(cmd,capture_output=True,text=True)
    starts=[float(x) for x in re.findall(r'silence_start:\s*([0-9.]+)',p.stderr)]
    ends=[float(x) for x in re.findall(r'silence_end:\s*([0-9.]+)',p.stderr)]
    return [{'start':round(a,3),'end':round(b,3),'duration':round(b-a,3)} for a,b in zip(starts,ends)]


def palette(frame):
    try:
        from PIL import Image
        im=Image.open(frame).convert('RGB'); im.thumbnail((128,128))
        q=im.quantize(colors=5)
        pal=q.getpalette(); counts=sorted(q.getcolors() or [],reverse=True)[:5]
        return [{'hex':'#%02X%02X%02X'%tuple(pal[idx*3:idx*3+3]),'share':round(cnt/sum(c for c,_ in counts),3)} for cnt,idx in counts]
    except ImportError:
        return []


def ocr_rows(name, ocr):
    pending={'video':name,'feature':'subtitle_style','value':'unknown','evidence':'visual analysis required (OCR '+ocr.get('status','not_run')+')','confidence':'requires_review','verification':'pending'}
    cap=ocr.get('caption') if ocr.get('status')!='not_run' else None
    if not cap:
        if ocr.get('status')!='not_run': pending['evidence']=f"OCR found no recurring caption band ({ocr.get('detections',0)} text boxes)"
        return [pending]
    ev=f"{ocr['engine']} every {ocr['sample_interval_seconds']}s, {ocr['frames_analyzed']} frames"
    colours=', '.join(f"{c['hex']} ({c['share']:.0%})" for c in cap['text_colours']) or 'unknown'
    feats=[('subtitle_position',f"{cap['position']} (center y={cap['band_center_y_ratio']}, bottom margin={cap['bottom_margin_ratio']})"),
           ('subtitle_alignment',cap['alignment']),
           ('subtitle_text_height',f"{cap['text_height_ratio_median']} of frame height (~{cap['approx_text_height_px_at_1920']}px box at 1920)"),
           ('subtitle_text_colour',colours),
           ('subtitle_coverage',cap['coverage_ratio']),
           ('subtitle_segments_per_minute',cap['segments_per_minute']),
           ('subtitle_chars_per_segment',f"mean {cap['chars_per_segment_mean']}, max {cap['chars_per_segment_max']}"),
           ('emphasis_or_title_text_count',len(ocr['emphasis_or_title'])),
           ('persistent_overlay_text','; '.join(o['text'] for o in ocr['persistent_overlays']) or 'none')]
    rows=[{'video':name,'feature':f,'value':v,'evidence':ev,'confidence':'medium','verification':'ocr_candidate'} for f,v in feats]
    rows.append({'video':name,'feature':'subtitle_font_family','value':'unknown','evidence':'OCR cannot identify fonts; describe visually','confidence':'requires_review','verification':'pending'})
    return rows


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--input',nargs='+',required=True)
    parser.add_argument('--output',default='output')
    parser.add_argument('--scene-threshold',type=float,default=0.3)
    parser.add_argument('--sample-seconds',type=float,default=5)
    parser.add_argument('--ocr',choices=['auto','on','off'],default='auto',help='on-screen text OCR: auto runs it when rapidocr-onnxruntime is installed')
    parser.add_argument('--ocr-interval',type=float,default=1.0,help='seconds between OCR samples')
    parser.add_argument('--ocr-min-confidence',type=float,default=0.6)
    args=parser.parse_args()
    if not 1<=len(args.input)<=3: parser.error('Provide 1-3 videos')
    for exe in ('ffmpeg','ffprobe'):
        if not shutil.which(exe): parser.error(f'{exe} not found in PATH')
    ocr_ready=subtitle_ocr.engine_available()
    if args.ocr=='on' and not ocr_ready: parser.error('--ocr on needs rapidocr-onnxruntime and Pillow: run python scripts/setup.py --install --ocr, then use the .venv interpreter')
    run_ocr=args.ocr=='on' or (args.ocr=='auto' and ocr_ready)
    out=Path(args.output); out.mkdir(parents=True,exist_ok=True)
    frames_root=out/'frames'; frames_root.mkdir(exist_ok=True)
    metrics=[]; rows=[]
    for i,name in enumerate(args.input,1):
        path=Path(name)
        if not path.is_file(): parser.error(f'File not found: {path}')
        meta=probe(path); cuts=scene_times(path,args.scene_threshold)
        silence=silences(path,'-35dB',0.35) if meta['has_audio'] else []
        folder=frames_root/f'ref_{i:02d}'; folder.mkdir(exist_ok=True)
        count=min(24,max(1,int((meta['duration_seconds']-0.1)/args.sample_seconds)+1))
        samples=[]
        for k in range(count):
            t=min(max(0,meta['duration_seconds']-0.5),k*args.sample_seconds)
            file=folder/f'frame_{k+1:03d}.jpg'
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-ss',str(t),'-i',str(path),'-frames:v','1','-q:v','3',str(file)],check=True)
            if file.exists(): samples.append({'time_seconds':round(t,2),'file':str(file),'frame_palette':palette(file)})
        gaps=[b-a for a,b in zip([0]+cuts,cuts+[meta['duration_seconds']]) if b>a]
        record={'video':str(path),'metadata':meta,'candidate_scene_cut_seconds':cuts,'candidate_shot_mean_seconds':round(sum(gaps)/len(gaps),3) if gaps else None,'detected_silences':silence,'samples':samples}
        if run_ocr:
            print(f'OCR {path.name} every {args.ocr_interval}s ...',flush=True)
            record['ocr']=subtitle_ocr.run_ocr(path,meta['duration_seconds'],out/'ocr',f'ref_{i:02d}',args.ocr_interval,args.ocr_min_confidence)
        else:
            record['ocr']={'status':'not_run','reason':'disabled with --ocr off' if args.ocr=='off' else 'rapidocr-onnxruntime not installed'}
        metrics.append(record)
        for feature,value,confidence in [('duration_seconds',meta['duration_seconds'],'high'),('frame_size',f"{meta['width']}x{meta['height']}",'high'),('candidate_scene_cut_count',len(cuts),'medium'),('candidate_shot_mean_seconds',record['candidate_shot_mean_seconds'],'medium'),('detected_silence_count',len(silence),'medium'),('music_genre','unknown','requires_review'),('animation_duration','unknown','requires_review')]:
            rows.append({'video':path.name,'feature':feature,'value':value,'evidence':'ffprobe/ffmpeg' if confidence!='requires_review' else 'visual/audio analysis required','confidence':confidence,'verification':'measured_candidate' if confidence!='requires_review' else 'pending'})
        rows.extend(ocr_rows(path.name,record['ocr']))
    (out/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'observations.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=['video','feature','value','evidence','confidence','verification']); writer.writeheader();writer.writerows(rows)
    (out/'analysis_prompt.md').write_text('''# AI 影片風格分析任務\n請查看 frames/ 下的影格，並閱讀 metrics.json 和 observations.csv。若 metrics.json 有 ocr 結果，先用 ocr/ 下的 *_annotated_*.jpg 核對 caption（字幕）、emphasis_or_title（重點字／標題）、persistent_overlay（浮水印／頻道名）分類是否正確，再引用 ocr 摘要的位置、字高比例、文字色與字幕密度；OCR 文字可能誤讀或被轉成簡體。比較各影片的字幕位置、配色、字體視覺特徵、動效線索、剪輯節奏和配樂（僅在音訊證據充分時）。請區分量測值、推估值、未知值，提供每項依據與可信度。產出 style_analysis_report.md 與符合 references/schema-example.json 的 brand_style_draft.json。注意：全畫面主要色不等於品牌色；場景變化不等於真正切鏡；silencedetect 不等於語意停頓。無音訊分離或高頻抽幀時，不可聲稱精確量測音樂音量或動畫時長。''',encoding='utf-8')
    print('Created:',out/'metrics.json',out/'observations.csv',out/'analysis_prompt.md',frames_root)

if __name__=='__main__': main()
