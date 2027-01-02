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
    def test_inbox_is_personal(self):
        self.auth("activate",key=self.invite("boris"),password=self.password)
        self.post("clients/1/messages",self.owner,text="Private").raise_for_status()
        self.post("clients/2/messages",self.owner,text="Other").raise_for_status()
        self.post("clients/1/messages",self.anna,text="Response").raise_for_status()
        self.post("news",self.owner,title="News",text="Notice").raise_for_status()
        self.assertEqual([e["obj"] for e in main.inbox_events("anna")],["1.4","1.1"])
        self.assertEqual([e["obj"] for e in main.inbox_events("boris")],["2.4","2.2"])
        self.assertEqual([e["obj"] for e in main.inbox_events("admin")],["1.3"])
        with main.database(True) as db:
            db.execute("UPDATE clients SET state='blocked' WHERE login='anna'")
        self.assertIsNone(main.inbox_events("anna"))

    def test_flow_check_without_crm(self):
        with patch.dict(main.os.environ,PORTAL_FLOW_KEY="a"*64),patch.object(sources,"KEY",""):
            self.assertEqual(self.get("flow/check",self.owner).status_code,403)
            auth={"Authorization":"Bearer "+"a"*64}
            self.assertEqual(self.get("flow/check",auth).json(),dict(service="portal",tenant=None))

    def test_flow_code(self):
        import uuid
        key="a"*64
        auth={"Authorization":"Bearer "+key}
        with patch.dict(main.os.environ,PORTAL_FLOW_KEY=key),patch.multiple(sources,CRM="http://api:3000",KEY="key"),patch.object(sources,"stage",return_value="new"):
            self.assertEqual(self.post("flow/code",self.owner).status_code,403)
            code=self.post("flow/code",self.anna).raise_for_status().json()["code"]
            order=str(uuid.uuid4())
            self.assertEqual(self.post("flow/orders",self.anna,code=code,order=order).status_code,403)
            for _ in range(2):
                self.post("flow/orders",auth,code=code,order=order).raise_for_status()
            self.assertEqual(self.post("flow/orders",auth,code=code,order=str(uuid.uuid4())).status_code,409)
            self.assertEqual(len(self.get("clients/1",self.anna).json()["orders"]),1)

    def test_orders(self):
        import uuid
        oid = str(uuid.uuid4())
        path = 'clients/1/orders'
        route = path+'/1/documents'
        boris = self.auth("activate",key=self.invite("boris"),password=self.password)
        doc = dict(id=14,title="Report",number="ABC-2026-00021")
        body = dict(document=14,number=doc["number"])
        with patch.multiple(sources,CRM="http://api:3000",KEY="key"), patch.object(sources,"stage",return_value="new") as status:
            self.post(path,self.owner,oid=oid,title="Repair").raise_for_status()
            self.assertEqual(self.post('clients/2/orders',self.owner,oid=oid,title="Copy").status_code,409)
            status.return_value="active"
            for _ in range(2):
                self.post(path+'/1',self.anna).raise_for_status()
            main.initialize()
            history = self.get('clients/1',self.anna).json()['orders'][0]['history']
            self.assertEqual([x['stage'] for x in history],['active','new'])
            with patch.object(sources,'order_docs',return_value=(doc,b'%PDF-test')) as upstream:
                self.assertEqual(self.get(route,self.anna).status_code,403)
                self.assertEqual(self.post(route,self.anna,**body).status_code,403)
                self.assertEqual(self.post('clients/2/orders/1/documents',self.owner,**body).status_code,404)
                upstream.assert_not_called()
                fid = self.post(route,self.owner,**body).raise_for_status().json()['id']
                self.assertEqual(self.post(route,self.owner,**body).status_code,409)
                self.assertEqual(self.get('files/'+str(fid),boris).status_code,404)
        self.assertEqual(self.get('files/'+str(fid),self.anna).content,b'%PDF-test')
        self.post(path+'/1/detach',self.owner).raise_for_status()
        self.assertEqual(self.get('files/'+str(fid),self.anna).status_code,404)
        self.assertEqual(self.get('clients/1',self.anna).json()['items'],[])

    def test_detach_during_fetch(self):
        from uuid import uuid4
        async def late(oid,body):
            with main.database(True) as db:
                db.execute('DELETE FROM orders')
            return dict(title='Late',number='1'),b'%PDF-test'
        with patch.multiple(sources,CRM="http://api:3000",KEY="key"), patch.object(sources,"stage",return_value="new"), patch.object(sources,'order_docs',late):
            self.post('clients/1/orders',self.owner,oid=str(uuid4()),title='Test').raise_for_status()
            res = self.post('clients/1/orders/1/documents',self.owner,document=1,number='1')
            self.assertEqual(res.status_code,404)
            self.assertNotIn('Late',self.get('clients/1',self.anna).text)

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
