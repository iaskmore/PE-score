"""同一网络的演示入口。二维码只编码站点首页，不含身份、会话或密码。"""
from io import BytesIO
from ipaddress import IPv4Network,IPv4Interface,ip_address
import os
import re
import subprocess
from pathlib import Path

from reportlab.graphics.barcode import qrencoder
from PIL import Image,ImageDraw

PRIVATE=tuple(IPv4Network(cidr) for cidr in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
def local_interface():
    # Only inspect the host's local addresses, never contact the network.
    preferred=os.getenv('PE_ADAPTER','')
    candidates=[preferred] if preferred else ['en0','en1','en2','en3','en4','en5','en6','en7','en8','en9']
    for name in candidates:
        if not re.fullmatch('en[0-9]{1,3}',name):continue
        info=subprocess.run(['/sbin/ifconfig',name],capture_output=True,text=True,timeout=3).stdout
        if 'status: inactive' in info:continue
        for address,mask in re.findall(r'\binet ([0-9.]+) netmask (0x[0-9a-fA-F]+)',info):
            iface=IPv4Interface((address,int(mask,16).bit_count()))
            if any(iface.network.subnet_of(p) for p in PRIVATE):return iface
    raise SystemExit('没有检测到可用的私有局域网地址。请将 Mac 和手机连接到同一个可信 Wi-Fi 后重试。')

def qr_png(url):
    q=qrencoder.QRCode(None,qrencoder.QRErrorCorrectLevel.M)
    q.addData(url);q.make();size=q.getModuleCount();s=12
    picture=Image.new('RGB',((size+8)*s,(size+8)*s),'white');pen=ImageDraw.Draw(picture)
    for y in range(size):
        for x in range(size):
            if q.isDark(y,x):pen.rectangle(((x+4)*s,(y+4)*s,(x+5)*s-1,(y+5)*s-1),fill='#103f35')
    b=BytesIO();picture.save(b,'PNG')
    return b.getvalue()

def public_url(demo,wifi):
    if wifi:return 'http://'+str(ip_address(os.environ['PE_WIFI_IP']))+':8767/'
    if not demo and os.getenv('PE_HOST') and os.getenv('PE_SECURE')=='1':
        h=os.environ['PE_HOST'].strip().lower()
        if not re.fullmatch(r'[a-z0-9.-]{3,253}',h):raise RuntimeError('PE_HOST 仅填校内域名')
        return 'https://'+h+'/'
    return ''
