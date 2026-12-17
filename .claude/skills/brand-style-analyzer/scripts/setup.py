#!/usr/bin/env python3
"""Cross-platform dependency doctor and opt-in installer. Never silently elevates."""
import argparse, importlib.util, json, os, platform, shutil, subprocess, sys, venv
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def command_version(name):
    exe = shutil.which(name)
    if not exe: return {'installed':False,'path':None,'version':None}
    p=subprocess.run([exe,'-version'],capture_output=True,text=True,timeout=15)
    return {'installed':p.returncode==0,'path':exe,'version':(p.stdout or p.stderr).splitlines()[0][:180] if (p.stdout or p.stderr) else None}

def status():
    return {'platform':platform.system(),'architecture':platform.machine(),'python':{'version':platform.python_version(),'ok':sys.version_info>=(3,10)},'ffmpeg':command_version('ffmpeg'),'ffprobe':command_version('ffprobe'),'pillow':{'installed':importlib.util.find_spec('PIL') is not None},'rapidocr_optional':{'installed':importlib.util.find_spec('rapidocr_onnxruntime') is not None},'package_managers':{x:bool(shutil.which(x)) for x in ('brew','apt-get','winget','choco')}}

def run_checked(args):
    print('RUN:', ' '.join(map(str,args)),flush=True)
    subprocess.run(args,check=True)

def install_ffmpeg():
    system=platform.system()
    if system=='Darwin' and shutil.which('brew'):
        run_checked(['brew','install','ffmpeg'])
    elif system=='Windows' and shutil.which('winget'):
        run_checked(['winget','install','--id','Gyan.FFmpeg','-e','--accept-package-agreements','--accept-source-agreements'])
    elif system=='Linux' and shutil.which('apt-get'):
        if os.geteuid()!=0: raise RuntimeError('Linux apt installation needs administrator privileges. Run sudo apt-get update && sudo apt-get install ffmpeg manually, then rerun --check. No automatic sudo.')
        run_checked(['apt-get','update']);run_checked(['apt-get','install','-y','ffmpeg'])
    else: raise RuntimeError('No supported package manager detected. Install FFmpeg/FFprobe manually and rerun --check.')

def main():
    p=argparse.ArgumentParser(description='Check dependencies; installs only with explicit --install')
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--check',action='store_true');g.add_argument('--install',action='store_true')
    p.add_argument('--json',action='store_true',help='machine-readable dependency report')
    p.add_argument('--ocr',action='store_true',help='with --install: also install optional subtitle OCR (rapidocr-onnxruntime, ~100 MB incl. onnxruntime/opencv) into .venv')
    a=p.parse_args()
    before=status()
    if a.check:
        print(json.dumps(before,ensure_ascii=False,indent=2))
        return 0 if before['python']['ok'] and before['ffmpeg']['installed'] and before['ffprobe']['installed'] else 2
    if not before['python']['ok']: raise RuntimeError('Python 3.10+ is required. Install Python manually first.')
    print('Requested installation: optional Pillow'+(' and rapidocr-onnxruntime (OCR)' if a.ocr else '')+' into project .venv, and FFmpeg via supported system package manager if absent. Package managers may prompt or modify system packages.')
    if not (before['ffmpeg']['installed'] and before['ffprobe']['installed']): install_ffmpeg()
    env=ROOT/'.venv'
    if not env.exists(): venv.EnvBuilder(with_pip=True).create(env)
    py=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    run_checked([str(py),'-m','pip','install','--disable-pip-version-check','Pillow>=10,<13']+(['rapidocr-onnxruntime>=1.2,<2'] if a.ocr else []))
    after=status()
    # Check Pillow inside isolated venv (not parent Python).
    check=subprocess.run([str(py),'-c','from PIL import Image; print(Image.__version__)'],capture_output=True,text=True)
    after['pillow_venv']={'installed':check.returncode==0,'version':check.stdout.strip()}
    if a.ocr:
        c=subprocess.run([str(py),'-c','import rapidocr_onnxruntime'],capture_output=True,text=True)
        after['rapidocr_venv']={'installed':c.returncode==0}
    print(json.dumps(after,ensure_ascii=False,indent=2))
    if not (after['ffmpeg']['installed'] and after['ffprobe']['installed'] and after['pillow_venv']['installed']): return 2
    if a.ocr and not after['rapidocr_venv']['installed']: return 2
    print('Dependencies verified. Run analysis using the .venv Python interpreter.')
    return 0

if __name__=='__main__':
    try: sys.exit(main())
    except (RuntimeError,subprocess.CalledProcessError,subprocess.TimeoutExpired) as e:
        print('SETUP ERROR:',e,file=sys.stderr);sys.exit(1)
