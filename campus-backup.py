"""停机或在线备份正式库。只写新文件，不会覆盖已有备份。"""
import os,sqlite3,argparse
from pathlib import Path
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('destination',type=Path)
    p.add_argument('--data',type=Path,default=Path(os.environ.get('PE_DATA','campus-data')))
    args=p.parse_args()
    os.umask(0o077)
    origin=(args.data/'formal.sqlite3').resolve()
    if not origin.is_file():raise SystemExit('找不到正式数据库')
    out=args.destination.resolve()
    out.touch(mode=0o600,exist_ok=False)
    src=sqlite3.connect(origin.as_uri()+'?mode=ro',uri=True)
    dest=sqlite3.connect(out)
    try:
        src.backup(dest)
        dest.execute('DELETE FROM sessions')
        for table in ('teacher_sessions','sign_checks'):
            if dest.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone():
                dest.execute('DELETE FROM '+table)
        dest.execute('DELETE FROM failed')
        dest.commit()
        if dest.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('备份完整性检查未通过')
    finally:src.close();dest.close()
    print('备份完成',out)
