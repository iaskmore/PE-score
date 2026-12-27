"""学院独立服务入口。直接以 HTTPS 运行，禁用模拟身份与局域网试用环境。"""
import argparse
import os
import re
import ssl
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description='体育教育课程评价系统 · 校园 HTTPS 服务')
    p.add_argument('--check',action='store_true',help='检查配置后退出')
    p.add_argument('--bind',default='0.0.0.0')
    p.add_argument('--port',type=int,default=8443)
    args=p.parse_args()
    os.umask(0o077)
    os.environ['PE_MODE']='formal'
    os.environ['PE_SECURE']='1'
    os.environ.pop('PE_WIFI_IP',None)
    os.environ.pop('PE_WIFI_NET',None)
    host=os.environ.get('PE_HOST','').strip().lower()
    if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host) or host.endswith('.invalid'):
        raise SystemExit('请设置学院已分配的 PE_HOST 域名，例如 grade.school.edu.cn。不要带协议或端口。')
    os.environ['PE_HOST']=host
    if not os.getenv('PE_DATA'):raise SystemExit('请将 PE_DATA 指向单独的持久化数据目录')
    root=Path(os.environ['PE_DATA']).resolve()
    if not Path(os.environ['PE_DATA']).is_absolute():raise SystemExit('PE_DATA 需为绝对路径')
    app=Path(__file__).resolve().parent
    if root==app or root.is_relative_to(app/'web'):raise SystemExit('不能把数据库存放在代码根目录或静态目录中')
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not os.access(root,os.W_OK):raise SystemExit('服务用户没有数据目录写入权限')
    key=Path(os.environ.get('PE_TLS_KEY','certs/privkey.pem')).resolve()
    cert=Path(os.environ.get('PE_TLS_CERT','certs/fullchain.pem')).resolve()
    if not (key.is_file() and cert.is_file()):raise SystemExit('尚未配置证书链或私钥，请检查 PE_TLS_CERT、PE_TLS_KEY')
    if any(path.is_relative_to(app/'web') for path in (cert,key)):raise SystemExit('证书和私钥不得放入静态目录')
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert),str(key))
    import exports,uvicorn
    if not exports.FONT:raise SystemExit('请安装文泉驿正黑或设置 PE_FONT，中文 PDF 需要可嵌入的 TrueType 字体')
    from server import app as server
    if args.check:
        print('已检查服务配置、证书与私钥配对、目录和字体。请在部署后另行验证域名和证书信任链。')
        return
    print('入口 https://'+host+'/ ，请将学院 HTTPS 443 端口转至本服务端口。',flush=True)
    uvicorn.run(server,host=args.bind,port=args.port,ssl_keyfile=str(key),ssl_certfile=str(cert),
                access_log=False,proxy_headers=False,server_header=False,workers=1)
if __name__=='__main__':main()
