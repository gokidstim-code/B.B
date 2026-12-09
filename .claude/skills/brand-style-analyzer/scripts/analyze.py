#!/usr/bin/env python3
"""Evidence collection for Brand Style Analyzer. Requires ffmpeg/ffprobe."""
import argparse, csv, json, re, shutil, subprocess
from pathlib import Path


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


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--input',nargs='+',required=True)
    parser.add_argument('--output',default='output')
    parser.add_argument('--scene-threshold',type=float,default=0.3)
    parser.add_argument('--sample-seconds',type=float,default=5)
    args=parser.parse_args()
    if not 1<=len(args.input)<=3: parser.error('Provide 1-3 videos')
    for exe in ('ffmpeg','ffprobe'):
        if not shutil.which(exe): parser.error(f'{exe} not found in PATH')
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
        metrics.append(record)
        for feature,value,confidence in [('duration_seconds',meta['duration_seconds'],'high'),('frame_size',f"{meta['width']}x{meta['height']}",'high'),('candidate_scene_cut_count',len(cuts),'medium'),('candidate_shot_mean_seconds',record['candidate_shot_mean_seconds'],'medium'),('detected_silence_count',len(silence),'medium'),('subtitle_style','unknown','requires_review'),('music_genre','unknown','requires_review'),('animation_duration','unknown','requires_review')]:
            rows.append({'video':path.name,'feature':feature,'value':value,'evidence':'ffprobe/ffmpeg' if confidence!='requires_review' else 'visual/audio analysis required','confidence':confidence,'verification':'measured_candidate' if confidence!='requires_review' else 'pending'})
    (out/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'observations.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=['video','feature','value','evidence','confidence','verification']); writer.writeheader();writer.writerows(rows)
    (out/'analysis_prompt.md').write_text('''# AI 影片風格分析任務\n請查看 frames/ 下的影格，並閱讀 metrics.json 和 observations.csv。比較各影片的字幕位置、配色、字體視覺特徵、動效線索、剪輯節奏和配樂（僅在音訊證據充分時）。請區分量測值、推估值、未知值，提供每項依據與可信度。產出 style_analysis_report.md 與符合 references/schema-example.json 的 brand_style_draft.json。注意：全畫面主要色不等於品牌色；場景變化不等於真正切鏡；silencedetect 不等於語意停頓。無音訊分離或高頻抽幀時，不可聲稱精確量測音樂音量或動畫時長。''',encoding='utf-8')
    print('Created:',out/'metrics.json',out/'observations.csv',out/'analysis_prompt.md',frames_root)

if __name__=='__main__': main()
