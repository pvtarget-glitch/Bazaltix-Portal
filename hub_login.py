"""Optional Bazaltix Hub sign-in. Local authentication works without a Hub."""
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool


def consume(payload, product, origin, key, database):
    import jwt
    try:
        claims = jwt.decode(payload, key, algorithms=["HS256"], audience="bazaltix:"+product,
                            issuer=origin, options={"strict_aud":True,
                              "require":["iat","exp","iss","aud","jti","sub","account"]})
        if (type(claims["iat"]) is not int or type(claims["exp"]) is not int or
                claims["exp"]-claims["iat"] != 30 or not re.fullmatch("[0-9a-f]{48}",claims["jti"]) or
                not isinstance(claims["account"],str) or not 1<=len(claims["account"])<=254):
            return None
        # A UNIQUE insert consumes the grant once, including across worker restarts.
        with closing(sqlite3.connect(database.parent/"hub-tickets.sqlite")) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS spent(id TEXT PRIMARY KEY, expires INTEGER)")
            db.execute("DELETE FROM spent WHERE expires<=?",(int(time.time()),))
            if claims["exp"]<=time.time():
                return None
            db.execute("INSERT INTO spent VALUES(?,?)",(claims["jti"],claims["exp"]))
        return claims["account"]
    except (jwt.InvalidTokenError, sqlite3.Error, TypeError, ValueError, RecursionError):
        return None


def install(app, product, storage_key, db_path, issue):
    @app.post("/api/auth/hub",include_in_schema=False)
    async def sign_in(request:Request):
        key=os.getenv("BAZALTIX_HUB_KEY","")
        origin=os.getenv("BAZALTIX_HUB_ORIGIN","").rstrip("/")
        headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer",
                 "Content-Security-Policy":"default-src 'none'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'"}
        def denied():
            return HTMLResponse('<meta charset="utf-8"><p>Билет недействителен или доступ отключён. '
                                'Вернитесь в Hub или <a href="/">войдите локально</a>.</p>',403,headers)
        size=request.headers.get("content-length","")
        if (not re.fullmatch("[0-9a-f]{64}",key) or not origin or request.headers.get("origin")!=origin
                or request.headers.get("content-type","").split(";")[0]!="application/x-www-form-urlencoded"
                or not re.fullmatch("[0-9]{1,4}",size) or int(size)>2048 or "transfer-encoding" in request.headers):
            return denied()
        try:
            form=parse_qs((await request.body()).decode("ascii"),strict_parsing=True,max_num_fields=1)
            ticket=form["ticket"][0]
        except (ValueError, KeyError):
            return denied()
        account=await run_in_threadpool(consume,ticket,product,origin,key,db_path())
        if not account:
            return denied()
        token=await run_in_threadpool(issue,account,900)
        if not token or not re.fullmatch("[A-Za-z0-9_-]+",token):
            return denied()
        return HTMLResponse('<meta charset="utf-8"><title>Bazaltix</title>'
                            f'<meta name="session" data-key="{storage_key}" content="{token}">'
                            '<script src="/static/hub-entry.js" defer></script>',headers=headers)


def install_feed(app, product, db_path, read):
    """Read-only audience. Never accept a browser sign-in ticket here."""
    from fastapi.responses import JSONResponse

    @app.get("/api/hub/inbox",include_in_schema=False)
    def feed(request:Request):
        key=os.getenv("BAZALTIX_HUB_KEY","")
        origin=os.getenv("BAZALTIX_HUB_ORIGIN","").rstrip("/")
        auth=request.headers.get("authorization","")
        headers={"Cache-Control":"no-store"}
        if origin and re.fullmatch("[0-9a-f]{64}",key) and auth.startswith("Bearer ") and len(auth)<=2048:
            account=consume(auth[7:],"inbox:"+product,origin,key,db_path())
            if account and (product=="portal" or account=="admin"):
                events=read(account)
                if events is not None:
                    return JSONResponse({"events":events},headers=headers)
        return JSONResponse({},403,headers=headers)
