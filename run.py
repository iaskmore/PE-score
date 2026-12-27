"""python3 run.py [--formal] [--open]"""
import argparse
import os
import json
import time
import threading
import urllib.request
import webbrowser
import socket

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--formal',action='store_true',help='使用正式库（默认，保留旧启动参数）')
    p.add_argument('--open',action='store_true',help='在浏览器中打开')
    args=p.parse_args()
    os.environ.pop('PE_WIFI_IP',None)
    os.environ.pop('PE_WIFI_NET',None)
    os.umask(0o077)
    os.environ['PE_MODE']='formal'
    port=8766
    host='127.0.0.1'
    site=f'http://{host}:{port}/'
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def ready():
        try:
            with opener.open(site+'api/status',timeout=.7) as f:data=json.load(f)
            return data.get('service')=='pe-course' and data.get('demo') is False and not data.get('wifi')
        except Exception:return False
    if ready():
        print('已在运行  '+site)
        if args.open:webbrowser.open(site)
        raise SystemExit()
    with socket.socket() as s:
        if s.connect_ex((host,port))==0:raise SystemExit(f'{port} 端口已被其他程序使用')
    import uvicorn
    import database
    print('课程评价系统  '+site,flush=True)
    print('首次登录请查看  '+str(database.PASSFILE),flush=True)
    def browse():
        for _ in range(80):
            if ready():webbrowser.open(site);return
            time.sleep(.25)
    if args.open:threading.Thread(target=browse,daemon=True).start()
    uvicorn.run('server:app',host=host,port=port,access_log=False,proxy_headers=False)
