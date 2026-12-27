"""仅用于《武术》独立试用。脱离临时测试夹具，持久保存试用流程并复读导出件。"""
from pathlib import Path
import sqlite3,hashlib,os,json,tempfile
from scoring import signature
import database as db

FILES=('武术_教师签批报告_模拟.pdf','武术_全课汇总_模拟.pdf')
def persist_database(target):
    if not db.DEMO or not db.WIFI or db.DB.name!='mock.db':
        raise RuntimeError('仅用于新建的同网模拟库')
    target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with target.open('xb'):pass
    os.chmod(target,0o600)
    src=sqlite3.connect(db.DB)
    dst=sqlite3.connect(target)
    try:
        src.backup(dst)
        if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok':
            raise IOError('模拟库备份未通过检查')
    finally:
        src.close()
        dst.close()
    db.DB=target

def verified_write(file,data):
    if file.exists() and file.read_bytes()==data:return
    with tempfile.NamedTemporaryFile(dir=file.parent,delete=False) as f:
        tmp=Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        if tmp.read_bytes()!=data:raise IOError('写入的文件不完整')
        os.replace(tmp,file)
        if file.read_bytes()!=data:raise IOError('文件复核失败')
    finally:
        tmp.unlink(missing_ok=True)

def save(dbfile,rid,folder):
    """只读原始签批记录。可在服务停止后对留存试用库独立复核。"""
    c=sqlite3.connect(Path(dbfile).resolve().as_uri()+'?mode=ro',uri=True)
    c.row_factory=sqlite3.Row
    try:
        c.execute('BEGIN')
        r=c.execute('''SELECT t.id,t.version,t.state,t.pdf,t.course,a.code,a.term,a.pdf AS total,a.state AS overall
            FROM teaching_reports t JOIN course_runs a ON t.course=a.id WHERE t.id=?''',(rid,)).fetchone()
        if not r or r['code']!='27D52941':raise ValueError('未找到武术试用材料')
        signed=list(c.execute('''SELECT role,time,action,signature,label FROM teaching_history WHERE report=?
            AND version=? AND action IN ('submit','approve','confirm') ORDER BY id''',(rid,r['version'])))
    finally:c.close()
    n=['draft','office','dept','archived'].index(r['state'])
    if [(a['role'],a['action']) for a in signed]!=[('teacher','submit'),('office','approve'),('dept','confirm')][:n]:
        raise ValueError('流程与签批明细不一致')
    steps=[]
    for a in signed:
        lines=signature(json.loads(a['signature']))
        steps.append({'环节':a['label'],'时间':a['time'],'有效笔画数':len(lines)})
    record={'课程':'武术','学期':r['term'],'教师报告编号':rid,'版本':r['version'],'已完成环节':steps,'归档文件':{}}
    content={}
    if n==3:
        if r['overall']!='archived':raise ValueError('待生成全课报告')
        for i,k in enumerate(['pdf','total']):
            raw=r[k]
            if not raw or not raw.startswith(b'%PDF-') or not raw.rstrip().endswith(b'%%EOF'):raise ValueError('PDF 不完整')
            file=folder/FILES[i]
            if file.exists() and file.read_bytes()!=raw:raise IOError('同名文件不同，已保留原文件')
            verified_write(file,raw)
            content[i]=file.read_bytes()
            record['归档文件'][file.name]=dict(SHA256=hashlib.sha256(content[i]).hexdigest())
    verified_write(folder/'签批核对记录.json',json.dumps(record,ensure_ascii=False,indent=2).encode())
    return content
