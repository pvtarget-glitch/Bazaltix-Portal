import base64
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
import sources


class Portal(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        password = secrets.token_hex(18)
        self.enterContext(patch.multiple(main, DB=Path(tmp)/"portal.sqlite",PASSWORD=password))
        self.enterContext(patch.multiple(sources,CRM="",DOCS="",DESK="",KEY=""))
        self.app = self.enterContext(TestClient(main.app))
        self.owner = self.auth("login",login="admin",password=password)
        self.password = secrets.token_hex(12)
        self.link = self.invite("anna")
        self.anna = self.auth("activate",key=self.link,password=self.password)

    def auth(self,endpoint,**data):
        response = self.app.post("/api/"+endpoint,json=data).raise_for_status().json()
        return {"Authorization":"Bearer "+response["token"]}

    def invite(self,name):
        return self.post("clients",self.owner,login=name,name=name).raise_for_status().json()["key"]

    def post(self,path,auth,**data):
        return self.app.post("/api/v1/"+path,headers=auth,json=data)

    def get(self,path,auth):
        return self.app.get("/api/v1/"+path,headers=auth)

    def file(self,auth):
        return self.post("clients/1/files",auth,filename="Отчёт.pdf",data=base64.b64encode(b"example").decode()).raise_for_status().json()["id"]


    def test_live_isolation_and_revocation(self):
        from starlette.websockets import WebSocketDisconnect
        self.auth("activate",key=self.invite("boris"),password=self.password)
        with self.app.websocket_connect("/api/live") as ws:
            ws.send_json(dict(token=self.anna["Authorization"][7:]))
            self.assertEqual(ws.receive_json(),dict(type="ready"))
            self.assertEqual(ws.receive_json(),dict(type="presence",room=1,online=False))
            ws.send_json(dict(type="watch",room=2))
            self.post("clients/2/messages",self.owner,text="private").raise_for_status()
            ws.send_json(dict(type="ping"))
            self.assertEqual(ws.receive_json(),dict(type="pong"))
            self.post("clients/1/messages",self.owner,text="hello").raise_for_status()
            self.assertEqual(ws.receive_json(),dict(type="reply",room=1))
            self.post("clients/1/revoke",self.owner).raise_for_status()
            with self.assertRaises(WebSocketDisconnect) as closed:
                ws.receive_json()
            self.assertEqual(closed.exception.code,4401)

    def test_isolation(self):
        boris = self.auth("activate",key=self.invite("boris"),password=self.password)
        mid = self.file(self.owner)
        self.assertEqual(self.get(f"files/{mid}",self.anna).content,b"example")
        for path in ["clients/1",f"files/{mid}","clients/1/tickets/1","clients/1/tickets/1/files/1"]:
            self.assertEqual(self.get(path,boris).status_code,404)
        self.assertEqual(self.post("clients/1/messages",boris,text="hello").status_code,404)
        self.assertEqual(self.post("clients/1/orders/1",boris).status_code,404)
        self.assertEqual(self.post("clients/1/revoke",boris).status_code,403)
        self.assertNotIn("anna",self.get("me",boris).text)
        self.assertNotIn("Отчёт",self.get("clients/2",boris).text)

    def test_invite_and_revocation(self):
        self.assertEqual(self.app.post("/api/activate",json=dict(key=self.link,password=self.password)).status_code,410)
        second = self.auth("login",login="anna",password=self.password)
        self.post("clients/1/revoke",self.owner).raise_for_status()
        for auth in [second,self.anna]:
            self.assertEqual(self.get("me",auth).status_code,401)
        self.assertEqual(self.app.post("/api/login",json=dict(login="anna",password=self.password)).status_code,401)
        new = self.post("clients/1/invite",self.owner).json()["key"]
        with patch.object(main,"now",return_value=main.now()+86401):
            self.assertEqual(self.app.post("/api/activate",json=dict(key=new,password=self.password)).status_code,410)

    def test_files(self):
        mid = self.file(self.owner)
        self.assertEqual(self.post(f"items/{mid}/withdraw",self.anna).status_code,403)
        self.post(f"items/{mid}/withdraw",self.owner).raise_for_status()
        self.assertEqual(self.get(f"files/{mid}",self.anna).status_code,404)
        self.assertEqual(self.get("clients/1",self.anna).json()["items"],[])
        self.assertTrue(self.get("clients/1",self.owner).json()["items"][0]["removed"])
        incoming = self.file(self.anna)
        self.assertEqual(self.get(f"files/{incoming}",self.owner).content,b"example")

    def test_notifications(self):
        self.assertEqual(self.post("news",self.anna,title="a",text="b").status_code,403)
        self.post("news",self.owner,title="Расписание",text="Общее").raise_for_status()
        self.post("clients/1/messages",self.owner,text="Личное").raise_for_status()
        def unread(auth):
            return self.get("me",auth).json()["clients"][0]["unread"]
        self.assertEqual(unread(self.anna),2)
        self.post("clients/1/seen",self.anna,last=2).raise_for_status()
        self.assertEqual(unread(self.anna),0)
        self.post("clients/1/messages",self.anna,text="Вопрос").raise_for_status()
        self.assertEqual(unread(self.owner),1)

    def test_sources_offline(self):
        self.assertFalse(any(self.get("me",self.anna).json()["services"].values()))
        self.assertEqual(self.post("clients/1/tickets",self.anna,subject="Тема",text="Текст").status_code,409)
        mid = self.file(self.owner)
        main.initialize()
        self.assertEqual(self.get(f"files/{mid}",self.anna).content,b"example")
