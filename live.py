"""One event loop per installation. Only invalidations and transient presence go over WS."""
import asyncio
import json
import sqlite3
from urllib.parse import urlsplit

from fastapi import HTTPException, WebSocket, WebSocketDisconnect


class Connection(sqlite3.Connection):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.events = set()

    def notify(self,room,kind="change",internal=False):
        self.events.add((room,kind,internal))


class Hub:
    def __init__(self):
        self.loop = None
        self.peers = set()

    def committed(self,db):
        if self.loop and not self.loop.is_closed() and db.events:
            self.loop.call_soon_threadsafe(self.publish,db.events)

    def publish(self,events):
        for room,kind,internal in events:
            for peer in self.peers:
                if peer.team or (not internal and room in (None,peer.room)):
                    peer.push({"type":kind,"room":room})

    def presence(self,room):
        if not room:
            return
        watching = [p for p in self.peers if p.room==room]
        for peer in watching:
            online = any(p.team!=peer.team for p in watching)
            if not online or peer.online!=online:
                peer.push({"type":"presence","room":room,"online":online})
            peer.online = online


hub = Hub()


class Peer:
    def __init__(self,team,room):
        self.team = team
        self.room = room
        self.online = None
        self.queue = asyncio.Queue(64)

    def push(self,data):
        if self.queue.full():
            while not self.queue.empty():
                self.queue.get_nowait()
            self.queue.put_nowait({"type":"change"})
        self.queue.put_nowait(data)

    def select(self,room):
        old = self.room
        self.room = room
        self.online = None
        if old!=room:
            hub.presence(old)
        hub.presence(room)


def same_origin(ws):
    origin = ws.headers.get("origin")
    if not origin:
        return True
    try:
        parts = urlsplit(origin)
        return parts.scheme in ("http","https") and parts.netloc.lower()==ws.headers.get("host","").lower()
    except ValueError:
        return False


async def receive(ws):
    raw = await ws.receive_text()
    if len(raw)>1024:
        raise ValueError()
    data = json.loads(raw)
    if not isinstance(data,dict):
        raise ValueError()
    return data


async def serve(ws:WebSocket,authenticate):
    if not same_origin(ws):
        return await ws.close(code=1008)
    await ws.accept()
    peer = None
    tasks = set()
    try:
        hello = await asyncio.wait_for(receive(ws),8)
        team,room = authenticate(hello)
        peer = Peer(team,room)
        hub.peers.add(peer)
        peer.push({"type":"ready"})
        peer.select(room)

        async def send():
            while True:
                try:
                    data = await asyncio.wait_for(peer.queue.get(),15)
                except asyncio.TimeoutError:
                    data = {"type":"ping"}
                if authenticate(hello)!=(team,room):
                    raise HTTPException(403)
                await asyncio.wait_for(ws.send_json(data),8)

        async def listen():
            last = 0
            while True:
                packet = await receive(ws)
                kind = packet.get("type")
                if kind not in ("watch","typing","ping"):
                    continue
                if authenticate(hello)!=(team,room):
                    raise HTTPException(403)
                if kind=="watch" and team:
                    target = packet.get("room")
                    if target is not None and (type(target)!=int or not 0<target<2**53):
                        raise ValueError()
                    if target!=peer.room:
                        peer.select(target)
                elif kind=="ping":
                    peer.push({"type":"pong"})
                elif kind=="typing" and peer.room and packet.get("room")==peer.room:
                    now = asyncio.get_running_loop().time()
                    if now-last<0.4:
                        continue
                    last = now
                    for other in hub.peers:
                        if other.team!=team and other.room==peer.room:
                            other.push({"type":"typing","room":peer.room})

        tasks = {asyncio.create_task(send()),asyncio.create_task(listen())}
        done,_ = await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (HTTPException,ValueError,TypeError,KeyError,asyncio.TimeoutError):
        try:
            await ws.close(code=4401)
        except (RuntimeError,WebSocketDisconnect):
            pass
    except (WebSocketDisconnect,RuntimeError,OSError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        if peer:
            hub.peers.discard(peer)
            hub.presence(peer.room)
