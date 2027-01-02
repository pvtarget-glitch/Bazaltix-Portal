from uuid import UUID
import hub_login
"""Bazaltix Portal — one installation per organization."""
import asyncio
import live
from fastapi import WebSocket
import base64
import hashlib
import os
import re
import secrets
import sqlite3
import time
from collections import deque
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr

import sources

ROOT = Path(__file__).parent
DB = ROOT/"data/portal.sqlite"
PASSWORD = os.getenv("ADMIN_PASSWORD","")
VERSION = "0.6.1"
attempts = {}


@contextmanager
def database(write=False):
    db = sqlite3.connect(DB,timeout=10,factory=live.Connection)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
        live.hub.committed(db)
    finally:
        db.close()


def initialize():
    if len(PASSWORD)<16:
        raise RuntimeError("Set ADMIN_PASSWORD (16+ characters)")
    DB.parent.mkdir(exist_ok=True)
    with database() as db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS reads(room INTEGER,team INTEGER,last INTEGER,PRIMARY KEY(room,team));
        CREATE TABLE IF NOT EXISTS clients(
            id INTEGER PRIMARY KEY, login TEXT UNIQUE, name TEXT, contact TEXT DEFAULT '',
            state TEXT DEFAULT 'pending', salt BLOB, verifier BLOB, invite TEXT UNIQUE,
            expires INTEGER, seen INTEGER DEFAULT 0, admin_seen INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(
            digest TEXT PRIMARY KEY, uid INTEGER, expires INTEGER);
        CREATE TABLE IF NOT EXISTS items(
            id INTEGER PRIMARY KEY, client INTEGER REFERENCES clients, author INTEGER,
            kind TEXT, title TEXT, body TEXT, created INTEGER, filename TEXT, data BLOB,
            removed INTEGER, source TEXT UNIQUE);
        CREATE INDEX IF NOT EXISTS timeline ON items(client,id);
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT, client INTEGER REFERENCES clients, oid TEXT UNIQUE,
            origin TEXT, title TEXT, stage TEXT, updated INTEGER);
        CREATE TABLE IF NOT EXISTS flow_codes(
            digest TEXT PRIMARY KEY, client INTEGER REFERENCES clients, expires INTEGER,
            origin TEXT NOT NULL, oid TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS order_history(
            id INTEGER PRIMARY KEY, link INTEGER REFERENCES orders ON DELETE CASCADE,
            stage TEXT NOT NULL, observed INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS order_changes ON order_history(link,id);
        INSERT INTO order_history(link,stage,observed)
            SELECT id,stage,updated FROM orders WHERE NOT EXISTS
            (SELECT 1 FROM order_history WHERE link=orders.id);
        CREATE TABLE IF NOT EXISTS tickets(
            id INTEGER PRIMARY KEY, client INTEGER REFERENCES clients, origin TEXT,
            remote INTEGER, secret TEXT, subject TEXT, status TEXT, updated INTEGER);
        """)


@asynccontextmanager
async def lifespan(app):
    initialize()
    live.hub.loop = asyncio.get_running_loop()
    with database(True) as db:
        db.execute("DELETE FROM sessions")
    yield
    live.hub.loop = None
    attempts.clear()


app = FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")


@app.middleware("http")
async def protect(req:Request,call_next):
    if req.method=="POST":
        size = req.headers.get("content-length","")
        if not size.isdecimal() or len(size)>8 or int(size)>14100000 or "transfer-encoding" in req.headers:
            return Response(status_code=413)
        path = req.url.path.rstrip("/")
        if path in ("/api/login","/api/activate"):
            now = time.monotonic()
            for key in list(attempts):
                if attempts[key][-1]<now-60:
                    del attempts[key]
            hits = attempts.setdefault((req.client.host,path),deque())
            while hits and hits[0]<now-60:
                hits.popleft()
            if len(hits)>=15:
                return Response(status_code=429)
            hits.append(now)
    res = await call_next(req)
    res.headers.update({"Cache-Control":"no-store","Referrer-Policy":"no-referrer",
        "X-Content-Type-Options":"nosniff","Content-Security-Policy":
        "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"})
    return res


@app.exception_handler(RequestValidationError)
async def invalid(req,exc):
    return JSONResponse({"detail":"Проверьте значения и длину полей"},422)


@app.get("/")
def index():
    return FileResponse(ROOT/"static/index.html")


@app.get("/logo.svg")
def logo():
    return FileResponse(ROOT/"assets/logo.svg")


@app.get("/.well-known/bazaltix.json")
def manifest():
    return dict(id="portal",name="Bazaltix Portal",spec="1.0",version=VERSION,
                api=["portal.files.v1","portal.messages.v1"],accepts=[],publishes=[])


@app.get("/api/health")
def health():
    with database() as db:
        db.execute("SELECT id FROM clients LIMIT 1")
    return {"status":"ok","version":VERSION}


def now():
    return int(time.time())


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def derive(password,salt):
    return hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class Account(Model):
    login:str = Field(pattern=r"^[a-zA-Z0-9._@+-]{2,100}$")


class Invite(Account):
    name:str = Field(min_length=1,max_length=100)


class Login(Account):
    password:SecretStr = Field(max_length=256)


class Activation(Model):
    key:str = Field(min_length=40,max_length=64)
    password:SecretStr = Field(min_length=12,max_length=256)


def session(db,uid,ttl=43200):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=?",(now(),))
    db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),uid,now()+ttl))
    return {"token":token}


def identity(authorization:str=Header("")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401)
    return digest(authorization[7:])


def validate(db,key):
    row = db.execute("""SELECT uid FROM sessions s LEFT JOIN clients c ON c.id=s.uid
        WHERE digest=? AND s.expires>? AND (s.uid=0 OR c.state='active')""",(key,now())).fetchone()
    if not row:
        raise HTTPException(401,"Войдите заново")
    return row[0]


def authenticated(key=Depends(identity)):
    with database() as db:
        validate(db,key)
    return key


def admin(key=Depends(identity)):
    with database() as db:
        if validate(db,key)!=0:
            raise HTTPException(403,"Нужен администратор")
    return key


def access(db,key,cid):
    uid = validate(db,key)
    if uid not in (0,cid) or not db.execute("SELECT 1 FROM clients WHERE id=?",(cid,)).fetchone():
        raise HTTPException(404)
    return uid


@app.post("/api/login")
def login(body:Login):
    name = body.login.lower()
    password = body.password.get_secret_value()
    with database() as db:
        row = db.execute("SELECT id,salt,verifier FROM clients WHERE login=? AND state='active'",(name,)).fetchone()
    if name=="admin":
        if secrets.compare_digest(password.encode(),PASSWORD.encode()):
            with database(True) as db:
                return session(db,0)
    else:
        candidate = derive(password,row["salt"] if row else bytes(16))
        if row and secrets.compare_digest(candidate,row["verifier"]):
            with database(True) as db:
                if db.execute("SELECT id FROM clients WHERE id=? AND state='active' AND verifier=?",
                              (row["id"],candidate)).fetchone():
                    return session(db,row["id"])
    raise HTTPException(401,"Неверный логин или пароль")


@app.post("/api/logout")
def logout(key=Depends(identity)):
    with database(True) as db:
        db.execute("DELETE FROM sessions WHERE digest=?",(key,))
        db.notify(None,"auth")
    return {"ok":True}


def invitation(db,cid):
    db.execute("DELETE FROM flow_codes WHERE client=?",(cid,))
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE uid=?",(cid,))
    if not db.execute("""UPDATE clients SET state='pending',invite=?,expires=?,salt=NULL,verifier=NULL
                       WHERE id=?""",(digest(token),now()+86400,cid)).rowcount:
        raise HTTPException(404)
    db.notify(cid,"auth")
    return {"id":cid,"key":token}


@app.post("/api/v1/clients")
def invite(body:Invite,key=Depends(admin)):
    with database(True) as db:
        result = db.execute("INSERT OR IGNORE INTO clients(login,name) VALUES(?,?)",(body.login.lower(),body.name))
        if not result.rowcount or body.login.lower()=="admin":
            raise HTTPException(409,"Этот логин занят")
        return invitation(db,result.lastrowid)


@app.post("/api/v1/clients/{cid}/invite")
def renew(cid:int,key=Depends(admin)):
    with database(True) as db:
        return invitation(db,cid)


@app.post("/api/v1/clients/{cid}/revoke")
def revoke(cid:int,key=Depends(admin)):
    with database(True) as db:
        access(db,key,cid)
        db.execute("DELETE FROM sessions WHERE uid=?",(cid,))
        db.notify(cid,"auth")
        db.execute("DELETE FROM flow_codes WHERE client=?",(cid,))
        db.execute("UPDATE clients SET state='disabled',salt=NULL,verifier=NULL,invite=NULL,expires=NULL WHERE id=?",(cid,))
    return {"ok":True}


@app.post("/api/activate")
def activate(body:Activation):
    salt = secrets.token_bytes(16)
    verifier = derive(body.password.get_secret_value(),salt)
    with database(True) as db:
        row = db.execute("SELECT id FROM clients WHERE invite=? AND expires>? AND state='pending'",
                         (digest(body.key),now())).fetchone()
        if not row:
            raise HTTPException(410,"Ссылка недействительна. Запросите новое приглашение.")
        db.execute("UPDATE clients SET state='active',invite=NULL,expires=NULL,salt=?,verifier=? WHERE id=?",
                   (salt,verifier,row[0]))
        db.notify(row[0],"change",True)
        return session(db,row[0])


@app.get("/api/v1/me")
def me(key=Depends(identity)):
    with database() as db:
        uid = validate(db,key)
        rows = db.execute("""SELECT id,name,login,state,contact,expires,
               (SELECT count(*) FROM items WHERE (client=c.id OR client IS NULL) AND removed IS NULL
                AND author<>? AND items.id>CASE WHEN ?=0 THEN c.admin_seen ELSE c.seen END
                AND (kind!='message' OR items.id>coalesce((SELECT last FROM reads WHERE room=c.id AND team=?),0))) unread
               FROM clients c WHERE ?=0 OR id=? ORDER BY name,id""",(uid,uid,uid==0,uid,uid))
        return dict(version=VERSION,uid=uid,clients=list(map(dict,rows)),
                    services=sources.enabled(),flow=bool(flow_secret()),docs=sources.DOCS if not uid else "")


class Profile(Model):
    contact:str = Field(max_length=160)


@app.post("/api/v1/clients/{cid}/profile")
def profile(cid:int,body:Profile,key=Depends(identity)):
    with database(True) as db:
        access(db,key,cid)
        db.notify(cid)
        db.execute("UPDATE clients SET contact=? WHERE id=?",(body.contact,cid))
    return {"ok":True}


def record(db,cid,uid,kind,title,body="",filename=None,data=None,source=None):
    if data is not None and not 0<len(data)<=10485760:
        raise HTTPException(422,"Допустим непустой файл до 10 МиБ")
    result = db.execute("""INSERT OR IGNORE INTO items(client,author,kind,title,body,created,filename,data,source)
                         VALUES(?,?,?,?,?,?,?,?,?)""",(cid,uid,kind,title,body,now(),filename,data,source))
    if not result.rowcount:
        raise HTTPException(409,"Документ уже опубликован этому клиенту")
    db.notify(cid,("client" if uid else "reply") if kind=="message" else "change")
    return {"id":result.lastrowid}


@app.get("/api/v1/clients/{cid}")
def workspace(cid:int,key=Depends(identity)):
    with database() as db:
        uid = access(db,key,cid)
        items = db.execute("""SELECT id,author,kind,title,body,created,filename,length(data) size,removed FROM items
              WHERE (client=? OR client IS NULL) AND (removed IS NULL OR ?=0) ORDER BY id DESC""",(cid,uid))
        orders = db.execute("SELECT id,oid,title,stage,updated FROM orders WHERE client=? ORDER BY id DESC",(cid,))
        rows = {r["id"]:dict(r,history=[],files=[]) for r in orders}
        for link,row in rows.items():
            row["history"] = list(map(dict,db.execute(
                "SELECT stage,observed FROM order_history WHERE link=? ORDER BY id DESC LIMIT 50",(link,))))
        for fid,source in db.execute("SELECT id,source FROM items WHERE client=? AND removed IS NULL AND source GLOB 'pdf:*'",(cid,)):
            link = int(source.split(":")[1])
            if link in rows:
                rows[link]["files"].append(fid)
        tickets = db.execute("SELECT id,remote,subject,status,updated FROM tickets WHERE client=? ORDER BY id DESC",(cid,))
        field = "seen" if uid else "admin_seen"
        seen = db.execute(f"SELECT {field} FROM clients WHERE id=?",(cid,)).fetchone()[0]
        reads = dict(db.execute("SELECT team,last FROM reads WHERE room=?",(cid,)))
        return dict(customerRead=reads.get(0,0),teamRead=reads.get(1,0),items=list(map(dict,items)),orders=list(rows.values()),tickets=list(map(dict,tickets)),seen=seen)


class Seen(Model):
    last:int = Field(ge=0)


@app.post("/api/v1/clients/{cid}/seen")
def seen(cid:int,body:Seen,key=Depends(identity)):
    with database(True) as db:
        uid = access(db,key,cid)
        field = "seen" if uid else "admin_seen"
        db.notify(cid)
        db.execute(f"""UPDATE clients SET {field}=max({field},?) WHERE id=?
                      AND EXISTS(SELECT id FROM items WHERE id=? AND (client=? OR client IS NULL))""",
                   (body.last,cid,body.last,cid))
    return {"ok":True}


class Text(Model):
    text:str = Field(min_length=1,max_length=4000)


class Post(Text):
    title:str = Field(min_length=1,max_length=140)


@app.post("/api/v1/clients/{cid}/messages")
def message(cid:int,body:Text,key=Depends(identity)):
    with database(True) as db:
        uid = access(db,key,cid)
        return record(db,cid,uid,"message","Сообщение",body.text)


@app.post("/api/v1/news")
def news(body:Post,key=Depends(admin)):
    with database(True) as db:
        return record(db,None,0,"news",body.title,body.text)


class Upload(Model):
    filename:str = Field(min_length=1,max_length=150)
    data:str = Field(max_length=13981016)


@app.post("/api/v1/clients/{cid}/files")
def upload(cid:int,body:Upload,key=Depends(authenticated)):
    if not re.fullmatch(r"[\w .()+-]+\.(?:png|jpe?g|pdf|docx|xlsx|txt|csv|odt)",body.filename,re.I):
        raise HTTPException(422,"Проверьте расширение и имя файла")
    try:
        data = base64.b64decode(body.data,validate=True)
    except ValueError:
        raise HTTPException(422,"Ошибка загрузки") from None
    with database(True) as db:
        uid = access(db,key,cid)
        return record(db,cid,uid,"file",body.filename,filename=body.filename,data=data)


@app.get("/api/v1/files/{item}")
def download(item:int,key=Depends(identity)):
    with database() as db:
        uid = validate(db,key)
        row = db.execute("""SELECT data,filename FROM items WHERE id=? AND data IS NOT NULL AND removed IS NULL
                          AND (client=? OR ?=0)""",(item,uid,uid)).fetchone()
        if not row:
            raise HTTPException(404)
        return Response(row["data"],media_type="application/octet-stream",headers={
            "Content-Disposition":"attachment; filename*=UTF-8''"+quote(row["filename"],safe="")})


@app.post("/api/v1/items/{item}/withdraw")
def withdraw(item:int,key=Depends(admin)):
    with database(True) as db:
        target = db.execute("SELECT client FROM items WHERE id=?",(item,)).fetchone()
        if target:
            db.notify(target[0])
        if not db.execute("""UPDATE items SET removed=?,data=NULL,source=NULL WHERE id=? AND author=0
                           AND kind IN ('news','file') AND removed IS NULL""",(now(),item)).rowcount:
            raise HTTPException(404)
    return {"ok":True}


def flow_secret():
    secret=os.getenv("PORTAL_FLOW_KEY","")
    return secret if sources.enabled()["crm"] and re.fullmatch("[a-f0-9]{64}",secret) else ""


@app.get("/api/v1/flow/check")
async def flow_check(authorization:str=Header("")):
    key=os.getenv("PORTAL_FLOW_KEY","")
    if not re.fullmatch("[a-f0-9]{64}",key) or not secrets.compare_digest(authorization.encode(),("Bearer "+key).encode()):
        raise HTTPException(403)
    tenant=None
    if flow_secret():
        try:
            async with sources.connect(sources.CRM) as client:
                response=await client.get("v1/events/automation",headers={"Authorization":"Bearer "+sources.KEY},timeout=3)
                data=response.raise_for_status().json()
                if data.get("service")=="crm" and data.get("status") is True:
                    tenant=data.get("tenant")
        except HTTPException:
            pass
    return {"service":"portal","tenant":tenant}


@app.post("/api/v1/flow/code")
def flow_code(key=Depends(identity)):
    if not flow_secret():
        raise HTTPException(409,"Подключите Flow и CRM")
    with database(True) as db:
        cid=validate(db,key)
        if not cid:
            raise HTTPException(403)
        code=secrets.token_hex(16)
        db.execute("DELETE FROM flow_codes WHERE expires<=? OR (client=? AND oid IS NULL)",(now(),cid))
        db.execute("INSERT INTO flow_codes(digest,client,expires,origin) VALUES(?,?,?,?)",
                   (digest(code),cid,now()+3600,sources.CRM))
        return {"code":code}


class FlowOrder(BaseModel):
    code:str=Field(pattern="^[0-9a-f]{32}$")
    order:UUID


@app.post("/api/v1/flow/orders")
async def flow_order(body:FlowOrder,authorization:str=Header("")):
    secret=flow_secret()
    if not secret or not secrets.compare_digest(authorization.encode(),("Bearer "+secret).encode()):
        raise HTTPException(403)
    oid=str(body.order)
    def lookup(db):
        row=db.execute("""SELECT f.client,f.oid FROM flow_codes f JOIN clients c ON c.id=f.client
                        WHERE f.digest=? AND c.state='active' AND f.origin=? AND f.expires>?""",
                       (digest(body.code),sources.CRM,now())).fetchone()
        if not row or row["oid"] not in (None,oid):
            raise HTTPException(409,"Код недействителен")
        return row
    with database() as db:
        if lookup(db)["oid"]:
            return {"accepted":True}
    stage=await sources.stage(oid)
    with database(True) as db:
        row=lookup(db)
        if not row["oid"]:
            cid=row["client"]
            title="Заказ "+oid[:8]
            link=db.execute("""INSERT OR IGNORE INTO orders(client,oid,origin,title,stage,updated)
                            VALUES(?,?,?,?,?,?)""",(cid,oid,sources.CRM,title,stage,now()))
            if not link.rowcount:
                raise HTTPException(409,"Заказ уже привязан")
            db.execute("INSERT INTO order_history(link,stage,observed) VALUES(?,?,?)",(link.lastrowid,stage,now()))
            db.execute("UPDATE flow_codes SET oid=? WHERE digest=?",(oid,digest(body.code)))
            record(db,cid,0,"order","Добавлен заказ",title,source="order:"+str(link.lastrowid))
    return {"accepted":True}


sources.install(app,database,access,admin,identity,record,now)


def socket_user(data):
    token = data.get("token")
    if not isinstance(token,str) or not token:
        raise HTTPException(401)
    with database() as db:
        uid = validate(db,digest(token))
    return uid==0,uid or None


@app.websocket("/api/live")
async def socket(ws:WebSocket):
    await live.serve(ws,socket_user)


@app.post("/api/v1/clients/{cid}/read")
def mark_read(cid:int,body:Seen,key=Depends(identity)):
    with database(True) as db:
        uid = access(db,key,cid)
        if not db.execute("SELECT 1 FROM items WHERE client=? AND kind='message' AND id=? AND author<>?",
                          (cid,body.last,uid)).fetchone():
            raise HTTPException(404)
        if db.execute("""INSERT INTO reads VALUES(?,?,?) ON CONFLICT(room,team)
                         DO UPDATE SET last=excluded.last WHERE excluded.last>reads.last""",
                      (cid,uid==0,body.last)).rowcount:
            db.notify(cid,"read")
    return {"ok":True}


def hub_session(account,ttl):
    with database(True) as db:
        if account=="admin":
            return session(db,0,ttl)["token"]
        row=db.execute("SELECT id FROM clients WHERE login=? AND state='active'",(account,)).fetchone()
        if row:
            return session(db,row["id"],ttl)["token"]


def inbox_events(account):
    with database() as db:
        uid=0
        if account!="admin":
            client=db.execute("SELECT id FROM clients WHERE login=? AND state='active'",(account,)).fetchone()
            if not client:
                return None
            uid=client[0]
        rows=db.execute("""SELECT id,created,kind,coalesce(client,?) FROM items
            WHERE removed IS NULL AND author<>? AND (?=0 OR client=? OR client IS NULL)
            AND kind IN ('news','message','file') ORDER BY id DESC LIMIT 30""",(uid,uid,uid,uid))
        return [dict(id=i,at=at,kind=k,obj=f"{cid}.{i}") for i,at,k,cid in rows if cid]


hub_login.install_feed(app,"portal",lambda:DB,inbox_events)
hub_login.install(app,"portal","portal",lambda:DB,hub_session)
