"""稳定的人员档案与按学年签发的教师权限分离。一人一年度码，常用签名的密钥仅在登记浏览器保存。"""
from datetime import datetime, timedelta, timezone
import base64, json, os, secrets, time, re, hmac
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
import database as db
from scoring import signature, require, dump

SIX=('27D52941','27D5874a','27D5484a','27D52580','27D81040','27D51340')
DEVICE='staff_binding_'+db.MODE
TZ=timezone(timedelta(hours=8))
LIMIT=5
def school_year():
    today=datetime.now(TZ)
    return today.year-int(today.month<9)
def end(year):
    return int(datetime(year+1,9,1,tzinfo=TZ).timestamp())
def init(c):
    for ddl in [
    """CREATE TABLE IF NOT EXISTS staff_keys(
      uid INTEGER PRIMARY KEY REFERENCES users(id),year INTEGER NOT NULL,pin TEXT,device TEXT UNIQUE,
      activation TEXT UNIQUE,deadline INTEGER,failures INTEGER DEFAULT 0,ink BLOB,registered TEXT,issued TEXT)""",
    """CREATE TABLE IF NOT EXISTS teacher_sessions(
      token TEXT PRIMARY KEY REFERENCES sessions(token) ON DELETE CASCADE,device TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS staff_log(
      id INTEGER PRIMARY KEY,uid INTEGER,actor INTEGER,year INTEGER,at TEXT,action TEXT)""",
    """CREATE TABLE IF NOT EXISTS sign_checks(
      token TEXT PRIMARY KEY REFERENCES teacher_sessions(token) ON DELETE CASCADE,
      report INTEGER NOT NULL,revision TEXT NOT NULL,nonce TEXT NOT NULL,deadline INTEGER)"""]:
        c.execute(ddl)
    if 'code_tag' not in {r[1] for r in c.execute('PRAGMA table_info(staff_keys)')}:
        c.execute('ALTER TABLE staff_keys ADD COLUMN code_tag TEXT')
    if 'card_box' not in {r[1] for r in c.execute('PRAGMA table_info(staff_keys)')}:
        c.execute('ALTER TABLE staff_keys ADD COLUMN card_box BLOB')
    c.execute('UPDATE staff_keys SET card_box=NULL WHERE year<? AND card_box IS NOT NULL',(school_year(),))
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS staff_year_tag ON staff_keys(year,code_tag)')
    c.execute('CREATE TABLE IF NOT EXISTS issued_year_codes(year INTEGER,tag TEXT,PRIMARY KEY(year,tag))')
    c.execute('UPDATE staff_keys SET activation=NULL,deadline=NULL WHERE activation IS NOT NULL OR deadline IS NOT NULL')

def index_key(c):
    # 密钥随运行数据单独备份。年度码登录使用查找标签和 Argon2，制卡密文单独派生密钥。
    path=db.DB.parent/'.annual-code.key'
    if not path.is_file():
        if c.execute('SELECT 1 FROM issued_year_codes LIMIT 1').fetchone():
            raise HTTPException(503,'年度码索引密钥不可用，请联系管理员恢复备份。')
        with os.fdopen(os.open(path,os.O_CREAT|os.O_WRONLY|os.O_EXCL,0o600),'wb') as f:
            f.write(secrets.token_bytes(32))
    key=path.read_bytes()
    if len(key)!=32:raise HTTPException(503,'年度码索引密钥不可用，请联系管理员恢复备份。')
    return key

def tag_for(key,year,pin):
    return hmac.digest(key,f'{year}:{pin}'.encode(),'sha256').hex()

def card_cipher(key,uid,year,tag):
    # 独立用途的派生密钥绑定本人、学年和本次签发，换码后原密文不可用于新卡。
    ctx=f'pe-score/login-card/v1/{uid}/{year}/{tag}'.encode('ascii')
    derived=HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=ctx).derive(key)
    return Fernet(base64.urlsafe_b64encode(derived))


def open_card_code(key,row):
    require(row['year']==school_year() and row['pin'] and row['code_tag'] and row['card_box']
            and row['failures']<LIMIT,'年度码无效或未就绪，请刷新教师授权。')
    try:
        pin=card_cipher(key,row['uid'],row['year'],row['code_tag']).decrypt(row['card_box']).decode('ascii')
    except (InvalidToken,UnicodeError,TypeError):
        raise HTTPException(409,'登录卡校验失败，请核对密钥备份或重新签发。') from None
    require(re.fullmatch('[0-9]{4}',pin) and hmac.compare_digest(
        tag_for(key,row['year'],pin),row['code_tag']),'请核对年度码与登录卡记录。')
    return pin


def import_card_code(c,row,pin):
    """仅供本机升级，传入已发放的原码，校验通过后补存制卡密文。"""
    key=index_key(c)
    require(isinstance(pin,str) and re.fullmatch('[0-9]{4}',pin) and check(row,pin) and row['code_tag']
            and hmac.compare_digest(tag_for(key,row['year'],pin),row['code_tag']),'清单与已签发记录不一致。')
    if row['card_box']:
        require(open_card_code(key,row)==pin,'请核对原年度码清单。')
        return
    box=card_cipher(key,row['uid'],row['year'],row['code_tag']).encrypt(pin.encode('ascii'))
    c.execute('UPDATE staff_keys SET card_box=? WHERE uid=? AND code_tag=?',(box,row['uid'],row['code_tag']))


def claim(c,year,tag):
    return c.execute('INSERT OR IGNORE INTO issued_year_codes(year,tag) VALUES(?,?)',(year,tag)).rowcount==1

def device_name(uid):
    return DEVICE+'_'+str(uid)

def browser_key(request,uid):
    return request.cookies.get(device_name(uid)) or request.cookies.get(DEVICE,'')

def audit(c,uid,actor,year,action):
    c.execute('INSERT INTO staff_log(uid,actor,year,at,action) VALUES(?,?,?,?,?)',(uid,actor,year,db.now(),action))
def invalidate(c,uid):
    c.execute("DELETE FROM sessions WHERE user_id=? AND active_role='teacher'",(uid,))
def revoke(c,uid,actor):
    invalidate(c,uid)
    c.execute('UPDATE staff_keys SET activation=NULL,deadline=NULL,pin=NULL,code_tag=NULL,card_box=NULL,device=NULL,ink=NULL,registered=NULL WHERE uid=?',(uid,))
    audit(c,uid,actor,school_year(),'解除绑定')
def relevant(c,uid):
    return not db.DEMO or bool(c.execute(f"""SELECT 1 FROM tasks WHERE teacher=? AND code IN ({','.join('?'*6)})
        UNION ALL SELECT 1 FROM staff_keys WHERE uid=?""",(uid,*SIX,uid)).fetchone())
def info(c):
    y=school_year()
    rows=c.execute("""SELECT u.id,u.username,u.name,u.active,k.year,k.issued,k.deadline,k.failures,k.registered,
      k.ink IS NOT NULL bound,k.pin IS NOT NULL AND k.code_tag IS NOT NULL enabled
      FROM users u JOIN user_roles r ON r.user_id=u.id LEFT JOIN staff_keys k ON k.uid=u.id
      WHERE r.role='teacher' ORDER BY u.id""")
    items=[]
    for row in rows:
        person=dict(row)
        person['loads']=[dict(x) for x in c.execute("""SELECT t.term,t.code,json_extract(t.rule,'$.short') title,
          count(*) n FROM tasks t WHERE teacher=? GROUP BY t.term,t.code ORDER BY t.term DESC""",(person['id'],))]
        person['valid']=bool(person['active'] and person['enabled'] and person['year']==y and person['failures']<LIMIT)
        items.append(person)
    return dict(year=y,items=items)
def restrict(c,request,u):
    token=db.digest(request.cookies.get(db.COOKIE,''))
    session=c.execute('SELECT device FROM teacher_sessions WHERE token=?',(token,)).fetchone()
    if not session:
        if u['role']=='teacher' and relevant(c,u['id']):
            raise HTTPException(401,'请从教师入口使用本人年度码登录。')
        if 'teacher' in u['roles'] and relevant(c,u['id']):
            return dict(u,roles=[r for r in u['roles'] if r!='teacher'])
        return u
    key=c.execute('SELECT * FROM staff_keys WHERE uid=?',(u['id'],)).fetchone()
    if not key or not key['pin'] or key['year']!=school_year() or u['role']!='teacher' or key['failures']>=LIMIT or not (
        key['code_tag'] and session[0]==db.digest(browser_key(request,u['id']))):
        raise HTTPException(401,'本次教师授权已失效，请重新登录。')
    if not key['ink'] and request.url.path not in ('/api/me','/api/status','/api/teacher/autograph','/api/sign/create','/api/sign/status','/api/sign/cancel'):
        raise HTTPException(403,'请先登记本人的手写签名。')
    return dict(u,roles=['teacher'],by_code=True,year=key['year'],signed=bool(key['ink']),registered=key['registered'],
                can_reuse=bool(key['ink'] and key['device']==session[0]))
def issue(c,uid,u,mode,*,used=None):
    require('teacher' in db.role_list(c,uid) and c.execute('SELECT 1 FROM users WHERE active=1 AND id=?',(uid,)).fetchone(),'请先选择有效教师档案')
    require(mode in ('issue','replace','revoke'),'未知授权操作')
    if mode in ('replace','revoke'):revoke(c,uid,u['id'])
    if mode=='revoke':return dict(ok=True)
    old=c.execute('SELECT * FROM staff_keys WHERE uid=?',(uid,)).fetchone()
    y=school_year()
    pepper=index_key(c)
    for _ in range(2000):
        pin=f'{secrets.randbelow(10000):04}'
        if (used is not None and pin in used) or pin in ('1234','4321','0123','6789','2580','1314','2026','5200','8888') or len(set(pin))<3:continue
        tag=tag_for(pepper,y,pin)
        if c.execute('SELECT 1 FROM issued_year_codes WHERE year=? AND tag=?',(y,tag)).fetchone():continue
        if old and old['pin'] and (old['year']!=y or not old['code_tag']) and db.valid(pin,old['pin']):continue
        if claim(c,y,tag):break
    else:raise HTTPException(409,'本学年可用年度码不足，请联系管理员。')
    if used is not None:used.add(pin)
    invalidate(c,uid)
    box=card_cipher(pepper,uid,y,tag).encrypt(pin.encode('ascii'))
    c.execute("""INSERT INTO staff_keys(uid,year,pin,code_tag,issued,card_box) VALUES(?,?,?,?,?,?)
    ON CONFLICT(uid) DO UPDATE SET year=excluded.year,pin=excluded.pin,code_tag=excluded.code_tag,
    activation=NULL,deadline=NULL,issued=excluded.issued,card_box=excluded.card_box,failures=0""",(uid,y,db.HASH.hash(pin),tag,db.now(),box))
    audit(c,uid,u['id'],y,'批量签发年度码' if used is not None else '重置常用签名并换码' if mode=='replace' else '签发年度码')
    return dict(year=y,pin=pin)
def limited(c,request):
    now=int(time.time())
    c.execute('DELETE FROM failed WHERE at<?',(now-300,))
    k='yearcode:'+db.digest(request.client.host if request.client else 'local')
    if c.execute('SELECT COUNT(*) FROM failed WHERE key=?',(k,)).fetchone()[0]>=LIMIT:
        raise HTTPException(429,'请在五分钟后重试。')
    return k
def reject(c,request,row,limit=None):
    if limit:c.execute('INSERT INTO failed VALUES(?,?)',(limit,int(time.time())))
    if row and row['pin'] and row['year']==school_year() and row['failures']<LIMIT:
        c.execute('UPDATE staff_keys SET failures=failures+1 WHERE uid=?',(row['uid'],))
        if row['failures']+1>=LIMIT:
            invalidate(c,row['uid'])
            audit(c,row['uid'],row['uid'],row['year'],'连续输错，冻结')
            return JSONResponse({'detail':'连续输错五次，授权已冻结。请联系管理员换发。'},status_code=401)
    return JSONResponse({'detail':'四位年度码无效或已过期，请核对或联系管理员。'},status_code=403)
def check(row,pin):
    return bool(row and row['year']==school_year() and row['pin'] and row['failures']<LIMIT and db.valid(pin,row['pin']))
def encrypt_ink(request,ink,uid):
    return Fernet(browser_key(request,uid)).encrypt(dump(signature(ink)).encode())
def decrypt_ink(c,u,request):
    blob=c.execute('SELECT ink FROM staff_keys WHERE uid=?',(u['id'],)).fetchone()[0]
    require(blob,'请先登记签名。')
    require(u.get('can_reuse'),'请在登记签名的浏览器使用常用签名，或为本次重新签名。')
    try:return signature(json.loads(Fernet(browser_key(request,u['id'])).decrypt(blob)))
    except InvalidToken:raise HTTPException(403,'原浏览器签名不可用，请为本次重新签名。')
class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid')
class Number(Strict):
    current:str
    name:str
    number:str
class Grant(Strict):
    mode:str
    year:int
class PIN(Strict):
    pin:str=Field(pattern=r'^[0-9]{4}$')
class Autograph(Strict):
    ink:list
    consent:bool
class Use(PIN):
    revision:str
def authorize_signature(c,request,u,rid,x):
    require(u.get('by_code') and x.action=='submit' and x.consent,'请本人核对本次提交并确认使用签名。')
    token=db.digest(request.cookies[db.COOKIE])
    n=c.execute("""DELETE FROM sign_checks WHERE token=? AND nonce=? AND revision=? AND report=?
         AND deadline>=?""",(token,db.digest(x.proof),x.token,rid,time.time())).rowcount
    require(n==1,'签名确认已失效，请重新核对并签名。')
    return signature(x.signature) if x.signature is not None else decrypt_ink(c,u,request)

def register(app):
    @app.get('/api/admin/faculty')
    def staff(request:Request):
        with db.connect() as c:
            db.current(c,request,['admin'])
            return info(c)
    @app.post('/api/admin/faculty/{uid}/number')
    def correct_number(request:Request,uid:int,x:Number):
        with db.connect(True) as c:
            u=db.current(c,request,['admin'])
            person=c.execute('SELECT * FROM users WHERE id=? AND name=? AND username=?',(uid,x.name,x.current)).fetchone()
            require(person and re.fullmatch('pe26t[0-9]+',x.current) and 'teacher' in db.role_list(c,uid),'仅可核对尚未更正的临时工号。')
            number=x.number.strip().lower()
            require(re.fullmatch(r'[a-z0-9_.-]{3,40}',number) and not re.fullmatch('pe26t[0-9]+',number),'请使用正式工号，3 至 40 位字母或数字，可用 . _ -')
            c.execute('UPDATE users SET username=? WHERE id=?',(number,uid))
            c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
            revoke(c,uid,u['id'])
            audit(c,uid,u['id'],school_year(),'核对临时工号 '+x.current+' → '+number)
            return dict(ok=True)
    @app.post('/api/admin/faculty/{uid}')
    def grant(request:Request,uid:int,x:Grant):
        with db.connect(True) as c:
            u=db.current(c,request,['admin'])
            require(x.year==school_year(),'学年有变，请刷新后签发。')
            return issue(c,uid,u,x.mode)
    @app.post('/api/teacher/enter')
    def enter(request:Request,x:PIN):
        now=int(time.time())
        with db.connect(True) as c:
            lim=limited(c,request)
            y=school_year()
            tag=tag_for(index_key(c),y,x.pin)
            r=c.execute("""SELECT k.* FROM staff_keys k JOIN users u ON u.id=k.uid JOIN user_roles a
                ON a.user_id=u.id WHERE a.role='teacher' AND u.active=1 AND k.year=? AND k.code_tag=?""",(y,tag)).fetchone()
            if not check(r,x.pin):return reject(c,request,None,lim)
            # 登录不依赖已绑定设备。旧签名不会因换浏览器而清除或被自动带走。
            secret=browser_key(request,r['uid'])
            if not r['ink'] or db.digest(secret)!=r['device']:
                secret=Fernet.generate_key().decode()
            if not r['ink']:
                c.execute('UPDATE staff_keys SET device=? WHERE uid=?',(db.digest(secret),r['uid']))
            token=secrets.token_urlsafe(32)
            life=min(3600,end(r['year'])-now)
            c.execute('DELETE FROM sessions WHERE token=? OR expires<=?',(db.digest(request.cookies.get(db.COOKIE,'')),now))
            invalidate(c,r['uid'])
            c.execute("INSERT INTO sessions VALUES(?,?,?,'teacher')",(db.digest(token),r['uid'],now+life))
            c.execute('INSERT INTO teacher_sessions VALUES(?,?)',(db.digest(token),db.digest(secret)))
            audit(c,r['uid'],r['uid'],r['year'],'登录')
            res=JSONResponse({'ok':True})
            opts=dict(httponly=True,samesite='strict',secure=os.getenv('PE_SECURE')=='1')
            res.set_cookie(device_name(r['uid']),secret,max_age=365*86400,**opts)
            res.set_cookie(db.COOKIE,token,max_age=life,**opts)
            return res
    @app.post('/api/teacher/autograph')
    def sign(request:Request,x:Autograph):
        with db.connect(True) as c:
            u=db.current(c,request,['teacher'])
            require(u.get('by_code') and not u['signed'] and x.consent,'初次登记须由教师本人确认。重置常用签名请联系管理员。')
            c.execute('UPDATE staff_keys SET ink=?,registered=? WHERE uid=?',(encrypt_ink(request,x.ink,u['id']),db.now(),u['id']))
            audit(c,u['id'],u['id'],u['year'],'本人登记签名')
            return {'ok':True}
    @app.post('/api/teacher/confirm-sign/{rid}')
    def sign_once(request:Request,rid:int,x:Use):
        import teaching, course_runs
        with db.connect(True) as c:
            u=db.current(c,request,['teacher'])
            require(u.get('by_code'),'需使用年度码登录。')
            t=teaching.details(c,u,rid)
            course_runs.check(t,x.revision)
            require(t['can_write'] and t['report']['ready'],'仅可确认本人的待提交报告。')
            row=c.execute('SELECT * FROM staff_keys WHERE uid=?',(u['id'],)).fetchone()
            if not check(row,x.pin):return reject(c,request,row)
            c.execute('UPDATE staff_keys SET failures=0 WHERE uid=?',(u['id'],))
            proof=secrets.token_urlsafe(32)
            c.execute('INSERT OR REPLACE INTO sign_checks VALUES(?,?,?,?,?)',
                (db.digest(request.cookies[db.COOKIE]),rid,x.revision,db.digest(proof),int(time.time())+120))
            return dict(proof=proof)
