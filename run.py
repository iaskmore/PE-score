"""python3 run.py [--formal] [--open]"""
import argparse
import os
import json
import time
import threading
import urllib.request
import webbrowser
import socket
from pathlib import Path

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--formal',action='store_true',help='使用与模拟数据分开的空白正式库')
    p.add_argument('--open',action='store_true',help='在浏览器中打开')
    p.add_argument('--wifi',action='store_true',help='仅在当前私有网络提供独立模拟环境')
    args=p.parse_args()
    if args.formal and args.wifi:p.error('同网试用禁止连接正式库')
    os.environ.pop('PE_WIFI_IP',None)
    os.environ.pop('PE_WIFI_NET',None)
    os.umask(0o077)
    os.environ['PE_MODE']='formal' if args.formal else 'demo'
    port=8766 if args.formal else 8765
    host='127.0.0.1'
    if args.wifi:
        from access import local_interface,qr_png
        iface=local_interface()
        host=str(iface.ip);port=8767
        os.environ['PE_WIFI_IP']=host
        os.environ['PE_WIFI_NET']=str(iface.network)
        os.environ['PE_DATA']=str(Path(__file__).resolve().parent/'var'/'wifi')
        os.environ['PE_SECURE']='0'
        print('仅在同一可信网络试用，只填模拟资料和练习签名。按 Control + C 停止。',flush=True)
    site=f'http://{host}:{port}/'
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def ready():
        try:
            with opener.open(site+'api/status',timeout=.7) as f:data=json.load(f)
            return data.get('service')=='pe-course' and data.get('demo')!=args.formal and bool(data.get('wifi'))==args.wifi
        except Exception:return False
    if args.wifi:
        path=Path(__file__).resolve().parent/'手机登录二维码.png'
        path.write_bytes(qr_png(site));print('手机登录二维码  '+str(path))
    if ready():
        print('已在运行  '+site)
        if args.open:webbrowser.open(site)
        raise SystemExit()
    with socket.socket() as s:
        if s.connect_ex((host,port))==0:raise SystemExit(f'{port} 端口已被其他程序使用')
    import uvicorn
    import database
    if not args.formal:
        import demo_six
        demo_six.prepare()
    print('课程评价系统  '+site,flush=True)
    print('首次登录请查看  '+str(database.PASSFILE),flush=True)
    def browse():
        for _ in range(80):
            if ready():webbrowser.open(site);return
            time.sleep(.25)
    if args.open:threading.Thread(target=browse,daemon=True).start()
    uvicorn.run('server:app',host=host,port=port,access_log=False,proxy_headers=False)
