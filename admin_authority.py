"""独立的管理员任命。超级管理员只在受管主机上初始化，不能通过人员表授予。"""
import time
from typing import Literal
from fastapi import HTTPException, Request
from pydantic import Field, StrictInt
import database as db
from faculty_access import Strict
from scoring import require


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS admin_owner(
        slot INTEGER PRIMARY KEY CHECK(slot=1),uid INTEGER UNIQUE NOT NULL REFERENCES users(id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS management_log(
        id INTEGER PRIMARY KEY, at TEXT NOT NULL,actor INTEGER REFERENCES users(id),
        action TEXT NOT NULL,target INTEGER REFERENCES users(id), detail TEXT NOT NULL)""")
    c.execute("CREATE INDEX IF NOT EXISTS log_by_target ON management_log(target,id)")


def log(c,actor,action,target,detail=''):
    c.execute('INSERT INTO management_log(at,actor,action,target,detail) VALUES(?,?,?,?,?)',
              (db.now(),actor,action,target,detail))


def is_owner(c,uid):
    return c.execute('SELECT 1 FROM admin_owner WHERE slot=1 AND uid=?',(uid,)).fetchone() is not None


def owner(c,request):
    u=db.current(c,request,['admin'])
    if not is_owner(c,u['id']):raise HTTPException(403,'仅超级管理员可以任命或管理管理员。')
    return u['id']


def issue(c,uid,code):
    import semester
    expiry=semester.expires()
    c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
    c.execute('INSERT OR REPLACE INTO account_setup(user_id,expires) VALUES(?,?)',(uid,expiry))
    row=c.execute('SELECT name,username FROM users WHERE id=?',(uid,)).fetchone()
    c.execute('DELETE FROM failed WHERE key=?',(db.digest(row['username']),))
    return dict(row,id=uid,code=code,expires=expiry)


def create(c,username,name,actor=None):
    import semester
    code=semester.passcode()
    uid=db.add_user(c,username,name,'admin',code)
    if actor is None:
        c.execute('INSERT INTO admin_owner(slot,uid) VALUES(1,?)',(uid,))
    log(c,actor,'初始化超级管理员' if actor is None else '任命管理员',uid)
    return issue(c,uid,code)


def bootstrap(c,username='superadmin',name='学院超级管理员',*,reset=False):
    import semester
    row=c.execute('SELECT u.id,u.username FROM admin_owner a JOIN users u ON u.id=a.uid').fetchone()
    if not reset:
        require(not row,'已设置超级管理员，不会重复创建。')
        require(not c.execute('SELECT 1 FROM users WHERE username=?',(username.strip().lower(),)).fetchone(),
                '账号已存在，请使用新的独立账号。')
        return create(c,username,name)
    require(row and username==row['username'],'请指定原超级管理员的准确账号。')
    code=semester.passcode()
    c.execute("UPDATE users SET pw=?,active=1 WHERE id=? AND role='admin'",(db.HASH.hash(code),row['id']))
    log(c,None,'主机重置超级管理员口令',row['id'])
    return issue(c,row['id'],code)


class Appointment(Strict):
    name:str=Field(min_length=1,max_length=24)
    username:str=Field(min_length=3,max_length=40)


class Change(Strict):
    action:Literal['disable','enable','reset']
    revision:StrictInt


def roster(c):
    rows=c.execute("""SELECT u.id,u.name,u.username,u.active, s.expires,
        EXISTS(SELECT 1 FROM admin_owner a WHERE a.uid=u.id) AS superadmin,
        coalesce((SELECT max(l.id) FROM management_log l WHERE l.target=u.id),0) AS revision
        FROM users u LEFT JOIN account_setup s ON u.id=s.user_id
        WHERE u.role='admin' ORDER BY superadmin DESC,u.active DESC,u.id""")
    return [dict(r) for r in rows]


def register(app):
    url='/api/admin/administrators'

    @app.get(url)
    def index(request:Request):
        with db.connect() as c:
            owner(c,request)
            history=c.execute("""SELECT l.at,l.action,a.name actor,t.name target,t.username,l.detail
                FROM management_log l LEFT JOIN users a ON a.id=l.actor
                LEFT JOIN users t ON t.id=l.target ORDER BY l.id DESC LIMIT 30""")
            return dict(items=roster(c),history=[dict(r) for r in history],now=int(time.time()))

    @app.post(url)
    def appoint(request:Request,x:Appointment):
        with db.connect(True) as c:
            actor=owner(c,request)
            require(not c.execute('SELECT 1 FROM users WHERE username=?',(x.username.strip().lower(),)).fetchone(),
                    '该账号已使用，请为管理身份设置独立的新账号。')
            return create(c,x.username,x.name,actor)

    @app.post(url+'/{uid}')
    def change(request:Request,uid:int,x:Change):
        import semester
        with db.connect(True) as c:
            actor=owner(c,request)
            user=next((r for r in roster(c) if r['id']==uid),None)
            if not user or user['superadmin'] or uid==actor:
                raise HTTPException(403,'仅可管理普通管理员账号。')
            if user['revision']!=x.revision or bool(user['active'])==(x.action=='enable'):
                raise HTTPException(409,'该账号状态已更新，请刷新后重试。')
            if x.action=='disable':
                c.execute('UPDATE users SET active=0 WHERE id=?',(uid,))
                c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
                c.execute('DELETE FROM account_setup WHERE user_id=?',(uid,))
                log(c,actor,'停用管理员',uid)
                return dict(ok=True)
            code=semester.passcode()
            c.execute('UPDATE users SET active=1,pw=? WHERE id=?',(db.HASH.hash(code),uid))
            log(c,actor,'重新启用管理员' if x.action=='enable' else '重置管理员口令',uid)
            return issue(c,uid,code)


def main():
    import argparse,os
    from pathlib import Path
    from datetime import datetime
    from faculty_access import TZ
    os.umask(0o077)
    p=argparse.ArgumentParser(description='初始化唯一的超级管理员，或在本人丢失口令时由主机运维重置。')
    p.add_argument('--data',required=True,type=Path)
    p.add_argument('--username',default='superadmin')
    p.add_argument('--name',default='学院超级管理员')
    p.add_argument('--output',required=True,type=Path)
    p.add_argument('--reset',action='store_true',help='仅限重置已存在的超级管理员口令，立即撤销旧会话')
    opt=p.parse_args()
    db.ROOT=opt.data.resolve()
    db.DB=db.ROOT/'formal.sqlite3'
    db.PASSFILE=db.ROOT/'首次管理员.txt'
    dest=opt.output.resolve()
    if db.DEMO or not db.DB.is_file():p.error('请指定已有的正式数据目录。')
    if dest.is_relative_to((db.HOME/'web').resolve()):p.error('初始口令文件不得位于网站静态目录。')
    db.init_db()
    with db.connect(True) as c:
        result=bootstrap(c,opt.username,opt.name,reset=opt.reset)
        expires=datetime.fromtimestamp(result['expires'],TZ).strftime('%Y-%m-%d %H:%M:%S')
        with dest.open('x',encoding='utf8') as f:
            f.write('体育科学学院课程评价系统 · 超级管理员\n\n')
            if db.PUBLIC_URL:f.write('登录网址　'+db.PUBLIC_URL+'\n')
            f.write('账号　'+result['username']+'\n初始口令　'+result['code']+'\n有效期至　'+expires+'（北京时间）\n\n')
            f.write('点击“管理与审批”，首次登录设置新的个人密码。完成后请移除此初始口令文件。\n')
            f.write('进入“管理员任命”可任命、停用或重新启用管理员。不要将此文件交给其他管理员。\n')
    print('超级管理员初始口令已写入指定的专用文件。')


if __name__=='__main__':main()
