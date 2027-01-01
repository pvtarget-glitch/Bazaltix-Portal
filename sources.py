"""Optional server-side integrations with explicit recipient binding."""
import os
import asyncio
import hashlib
import json
import live
from fastapi import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect as websocket_connect
from websockets.exceptions import WebSocketException
from contextlib import asynccontextmanager
from typing import Literal
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, Field, SecretStr

CRM = os.getenv("CRM_URL","").rstrip("/")
KEY = os.getenv("CRM_KEY","")
DESK = os.getenv("DESK_URL","").rstrip("/")
DOCS = os.getenv("DOCS_URL","").rstrip("/")


def enabled():
    return dict(crm=bool(CRM and KEY),docs=bool(DOCS),desk=bool(DESK))


@asynccontextmanager
async def connect(origin):
    if not origin:
        raise HTTPException(409,"Подключение отключено")
    try:
        url = httpx.URL(origin)
        if url.userinfo or url.query or url.fragment or not url.host or url.path!="/" or not (
            url.scheme=="https" or (url.scheme=="http" and url.host in ("api","desk","docs","127.0.0.1","localhost"))):
            raise HTTPException(400,"Проверьте адрес сервиса")
        async with httpx.AsyncClient(base_url=origin+"/api/",trust_env=False,timeout=15) as client:
            yield client
    except (httpx.HTTPError,httpx.InvalidURL,KeyError,ValueError,TypeError):
        raise HTTPException(502,"Проверьте доступность сервиса, права и введённые данные") from None


class Order(BaseModel):
    oid:UUID
    title:str = Field(min_length=1,max_length=140)


async def stage(oid):
    if not KEY:
        raise HTTPException(409,"Отсутствует ключ CRM")
    async with connect(CRM) as client:
        res = await client.get("v1/orders/"+oid,headers={"Authorization":"Bearer "+KEY})
        data = res.raise_for_status().json()
        if data["id"]!=oid or data["stage"] not in ("new","active","done","cancelled"):
            raise ValueError()
        return data["stage"]


class Publication(BaseModel):
    document:int = Field(gt=0,lt=10**15)
    number:str = Field(min_length=1,max_length=64)


async def order_docs(oid,publication=None):
    if not KEY:
        raise HTTPException(409,"Подключение отключено")
    async with connect(CRM) as client:
        client.headers["Authorization"]="Bearer "+KEY
        route = f"v1/orders/{oid}/documents"
        res = await client.get(route)
        if res.status_code in (403,404):
            raise HTTPException(409,"Проверьте подключение Docs и право orders:documents в CRM")
        items = [dict(id=int(r["id"]),title=r["title"],number=r["number"])
                 for r in res.raise_for_status().json()["items"]]
        if publication is None:
            return items
        doc = next((r for r in items if r["id"]==publication.document and r["number"]==publication.number),None)
        if not doc:
            raise HTTPException(409,"Обновите список документов заказа")
        file = await client.get(route+f"/{publication.document}/pdf")
        data = file.raise_for_status().content
        if not data.startswith(b"%PDF-"):
            raise ValueError()
        return doc,data


class Document(BaseModel):
    password:SecretStr
    number:str = Field(pattern=r"^[A-Z0-9]{1,10}-[0-9]{4}-[0-9]{5,12}$")
    fmt:Literal["pdf","docx"]


class Question(BaseModel):
    subject:str = Field(min_length=1,max_length=140)
    text:str = Field(min_length=1,max_length=4000)


class Receipt(BaseModel):
    last:int = Field(gt=0,lt=2**53)


class Reply(BaseModel):
    text:str = Field(min_length=1,max_length=4000)


def install(app,database,access,admin,identity,record,now):
    @app.post("/api/v1/clients/{cid}/orders")
    async def attach(cid:int,body:Order,key=Depends(admin)):
        oid = str(body.oid)
        value = await stage(oid)
        with database(True) as db:
            access(db,key,cid)
            result = db.execute("""INSERT OR IGNORE INTO orders(client,oid,origin,title,stage,updated)
                                   VALUES(?,?,?,?,?,?)""",(cid,oid,CRM,body.title,value,now()))
            if not result.rowcount:
                raise HTTPException(409,"Заказ уже привязан")
            db.execute("INSERT INTO order_history(link,stage,observed) VALUES(?,?,?)",(result.lastrowid,value,now()))
            return record(db,cid,0,"order","Добавлен заказ",body.title,source="order:"+str(result.lastrowid))

    def linked(db,key,cid,item):
        access(db,key,cid)
        row = db.execute("SELECT * FROM orders WHERE client=? AND id=?",(cid,item)).fetchone()
        if not row or row["origin"]!=CRM:
            raise HTTPException(404)
        return row

    @app.post("/api/v1/clients/{cid}/orders/{item}")
    async def refresh(cid:int,item:int,key=Depends(identity)):
        with database() as db:
            order = linked(db,key,cid,item)
        value = await stage(order["oid"])
        with database(True) as db:
            current = linked(db,key,cid,item)
            if current["stage"]!=order["stage"] or current["updated"]!=order["updated"]:
                return {"stage":current["stage"]}
            stamp = now()
            db.execute("UPDATE orders SET stage=?,updated=? WHERE id=?",(value,stamp,item))
            if value!=current["stage"]:
                db.execute("INSERT INTO order_history(link,stage,observed) VALUES(?,?,?)",(item,value,stamp))
                labels = dict(new="Новый",active="В работе",done="Выполнен",cancelled="Отменён")
                record(db,cid,0,"order",current["title"],labels[current["stage"]]+" → "+labels[value],
                       source=f"stage:{item}:"+str(db.execute("SELECT last_insert_rowid()").fetchone()[0]))
        return {"stage":value}

    @app.get("/api/v1/clients/{cid}/orders/{item}/documents")
    async def documents(cid:int,item:int,key=Depends(admin)):
        with database() as db:
            row = linked(db,key,cid,item)
        items = await order_docs(row["oid"])
        with database() as db:
            linked(db,key,cid,item)
        return {"items":items}

    @app.post("/api/v1/clients/{cid}/orders/{item}/documents")
    async def share(cid:int,item:int,body:Publication,key=Depends(admin)):
        with database() as db:
            row = linked(db,key,cid,item)
        doc,data = await order_docs(row["oid"],body)
        with database(True) as db:
            linked(db,key,cid,item)
            filename = f"document-{body.document}.pdf"
            return record(db,cid,0,"file",row["title"]+" · "+doc["title"]+" · "+doc["number"],
                          filename=filename,data=data,source=f"pdf:{item}:{body.document}")

    @app.post("/api/v1/clients/{cid}/orders/{item}/detach")
    def detach(cid:int,item:int,key=Depends(admin)):
        with database(True) as db:
            access(db,key,cid)
            if not db.execute("DELETE FROM orders WHERE client=? AND id=?",(cid,item)).rowcount:
                raise HTTPException(404)
            db.notify(cid)
            db.execute("""UPDATE items SET removed=?,data=NULL WHERE client=? AND removed IS NULL
                          AND (source GLOB ? OR source GLOB ?)""",(now(),cid,f"stage:{item}:*",f"pdf:{item}:*"))
            db.execute("UPDATE items SET removed=? WHERE client=? AND source=?",(now(),cid,"order:"+str(item)))
        return {"ok":True}

    @app.post("/api/v1/clients/{cid}/docs")
    async def publish(cid:int,body:Document,key=Depends(admin)):
        with database() as db:
            access(db,key,cid)
        async with connect(DOCS) as client:
            res = await client.post("login",json={"password":body.password.get_secret_value()})
            client.headers["Authorization"]="Bearer "+res.raise_for_status().json()["token"]
            try:
                res = await client.get("v1/documents",params={"q":body.number})
                row = next((r for r in res.raise_for_status().json()["items"] if r["number"]==body.number),None)
                if not row:
                    raise HTTPException(404,"Документ не найден в Docs")
                file = await client.get(f'v1/documents/{int(row["id"])}/{body.fmt}')
                data = file.raise_for_status().content
            finally:
                await client.post("logout",json={})
        filename = body.number+"."+body.fmt
        with database(True) as db:
            access(db,key,cid)
            return record(db,cid,0,"file",row["title"]+" · "+filename,filename=filename,
                          data=data,source=f"{cid}|{DOCS}|{filename}")

    @app.post("/api/v1/clients/{cid}/tickets")
    async def create(cid:int,body:Question,key=Depends(identity)):
        with database() as db:
            if not access(db,key,cid):
                raise HTTPException(403)
            user = db.execute("SELECT name,contact FROM clients WHERE id=?",(cid,)).fetchone()
        async with connect(DESK) as client:
            res = await client.post("v1/tickets",json=dict(name=user["name"][:80],contact=user["contact"][:150],
                                                           subject=body.subject,text=body.text))
            ticket = res.raise_for_status().json()
            with database(True) as db:
                row = db.execute("""INSERT INTO tickets(client,origin,remote,secret,subject,status,updated)
                                  VALUES(?,?,?,?,?,'new',?)""",
                                 (cid,DESK,ticket["id"],ticket["key"],body.subject,now()))
                db.notify(cid)
                return {"id":row.lastrowid}

    def lookup(cid,item,key):
        with database() as db:
            access(db,key,cid)
            row = db.execute("SELECT * FROM tickets WHERE id=? AND client=?",(item,cid)).fetchone()
            if not row or row["origin"]!=DESK:
                raise HTTPException(404)
            return row

    async def exchange(cid,item,key,body=None):
        row = lookup(cid,item,key)
        async with connect(DESK) as client:
            client.headers["X-Ticket"]=row["secret"]
            res = await client.get("v1/customer") if body is None else await client.post("v1/customer",json=body)
            data = res.raise_for_status().json()
            if data["id"]!=row["remote"]:
                raise HTTPException(409,"Проверьте подключение Desk")
            with database(True) as db:
                access(db,key,cid)
                db.execute("UPDATE tickets SET status=?,updated=? WHERE id=?",(data["status"],now(),item))
            return {"status":data["status"],"teamRead":data.get("teamRead"),"customerRead":data.get("customerRead"),"messages":[m for m in data["messages"] if m["kind"] in ("reply","client")]}

    @app.get("/api/v1/clients/{cid}/tickets/{item}")
    async def read(cid:int,item:int,key=Depends(identity)):
        return await exchange(cid,item,key)

    @app.post("/api/v1/clients/{cid}/tickets/{item}")
    async def answer(cid:int,item:int,body:Reply,key=Depends(identity)):
        with database() as db:
            if not access(db,key,cid):
                raise HTTPException(403)
        return await exchange(cid,item,key,body.model_dump())

    @app.get("/api/v1/clients/{cid}/tickets/{item}/files/{mid}")
    async def attachment(cid:int,item:int,mid:int,key=Depends(identity)):
        row = lookup(cid,item,key)
        async with connect(DESK) as client:
            res = await client.get(f"v1/customer/files/{mid}",headers={"X-Ticket":row["secret"]})
            return Response(res.raise_for_status().content,media_type="application/octet-stream",
                            headers={"Content-Disposition":"attachment"})

    @app.post("/api/v1/clients/{cid}/tickets/{item}/read")
    async def receipt(cid:int,item:int,body:Receipt,key=Depends(identity)):
        with database() as db:
            if not access(db,key,cid):
                raise HTTPException(403)
        row = lookup(cid,item,key)
        async with connect(DESK) as client:
            response = await client.post("v1/customer/read",json={"last":body.last},headers={"X-Ticket":row["secret"]})
            response.raise_for_status()
        return {"ok":True}

    @app.websocket("/api/live/desk/{item}")
    async def relay(ws:WebSocket,item:int):
        if not live.same_origin(ws):
            return await ws.close(code=1008)
        await ws.accept()
        tasks = set()
        try:
            hello = await asyncio.wait_for(live.receive(ws),8)
            key = hashlib.sha256(hello["token"].encode()).hexdigest()
            with database() as db:
                session = db.execute("SELECT uid FROM sessions WHERE digest=?",(key,)).fetchone()
                if not session or not session[0]:
                    raise HTTPException(403)
                cid = session[0]
            row = lookup(cid,item,key)
            async with connect(DESK):  # Same trusted origin policy as the HTTP API.
                endpoint = "ws"+DESK[4:]+"/api/live"
                async with websocket_connect(endpoint,proxy=None,open_timeout=6,close_timeout=1,max_size=2048) as remote:
                    await remote.send(json.dumps({"token":row["secret"],"widget":True}))

                    async def upstream():
                        while True:
                            packet = await live.receive(ws)
                            if packet.get("type") in ("typing","ping"):
                                lookup(cid,item,key)
                                await remote.send(json.dumps({"type":packet["type"],"room":row["remote"]}))

                    async def downstream():
                        async for frame in remote:
                            lookup(cid,item,key)
                            packet = json.loads(frame)
                            if packet.get("type") in ("ready","presence","typing","change","read","reply","client","ping","pong"):
                                await ws.send_json({"type":packet["type"],"room":row["remote"],
                                                    "online":bool(packet.get("online"))})

                    tasks = {asyncio.create_task(upstream()),asyncio.create_task(downstream())}
                    done,_ = await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
        except (HTTPException,ValueError,TypeError,KeyError,AttributeError,WebSocketDisconnect,
                WebSocketException,OSError,RuntimeError,asyncio.TimeoutError):
            pass
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            try:
                await ws.close()
            except (RuntimeError,WebSocketDisconnect):
                pass
