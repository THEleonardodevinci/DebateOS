import datetime
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DB = os.environ.get("DEBATE_DB", str(ROOT / "debate.sqlite3"))
def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db

with connect() as db:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT,login TEXT UNIQUE,pw TEXT,salt TEXT);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER,expires INTEGER);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,owner INTEGER,title TEXT,day TEXT,fmt TEXT,venue TEXT,closed INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY,event INTEGER,uid INTEGER,label TEXT,role TEXT,UNIQUE(event,uid));
    CREATE TABLE IF NOT EXISTS rounds(id INTEGER PRIMARY KEY,event INTEGER,num INTEGER,a INTEGER,b INTEGER,j INTEGER,room TEXT,winner INTEGER,reason TEXT);
    CREATE TABLE IF NOT EXISTS news(id INTEGER PRIMARY KEY,event INTEGER,body TEXT);
    CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY,uid INTEGER,kind TEXT,title TEXT,body TEXT,source TEXT,shared INTEGER);
    """)
def rows(db, query, *values):
    return [dict(x) for x in db.execute(query, values)]
def need(ok, msg):
    if not ok:
        raise ValueError(msg)
def dispatch(db, uid, action, p):
    def field(key, cap=200):
        v = p.get(key,'')
        need(isinstance(v,str) and 0 < len(v.strip()) <= cap,'Check the '+key+' field.')
        return v.strip()
    if action == 'state':
        return dict(user=rows(db,'select id,name from users where id=?',uid)[0],
            events=rows(db,'select * from events order by day,id'), entries=rows(db,'select * from entries'),
            rounds=rows(db,'select id,event,num,a,b,j,room,winner,case when winner is not null then reason end reason from rounds'),
            news=rows(db,'select * from news order by id desc'),
            docs=rows(db,'select d.*,u.name author from docs d join users u on d.uid=u.id where uid=? or shared=1 order by d.id desc',uid))
    if action == 'event':
        day=datetime.date.fromisoformat(field('day')).isoformat()
        fmt=field('fmt')
        need(fmt in ['Public Forum','Lincoln-Douglas','Policy'],'Unknown format.')
        return db.execute('insert into events(owner,title,day,fmt,venue) values(?,?,?,?,?)',(uid,field('title'),day,fmt,field('venue'))).lastrowid
    if action in ('entry','close','broadcast','pair'):
        eid=int(p['event'])
        ev=db.execute('select * from events where id=?',(eid,)).fetchone()
        need(ev,'Tournament unavailable.')
        if action=='entry':
            need(not ev['closed'],'Registration is closed.')
            role=field('role')
            need(role in ['Student','Judge'],'Choose a role.')
            db.execute('insert into entries(event,uid,label,role) values(?,?,?,?)',(eid,uid,field('label'),role))
        else:
            need(ev['owner']==uid,'Organizer access required.')
            if action=='close':
                db.execute('update events set closed=1-closed where id=?',(eid,))
            if action=='broadcast':
                db.execute('insert into news(event,body) values(?,?)',(eid,field('body',5000)))
            if action=='pair':
                prior=rows(db,'select * from rounds where event=?',eid)
                need(all(r['winner'] is not None for r in prior),'Finish outstanding ballots first.')
                teams=rows(db,"select id from entries where event=? and role='Student' order by id",eid)
                judges=rows(db,"select id from entries where event=? and role='Judge' order by id",eid)
                ids=[t['id'] for t in teams]
                need(len(ids)>=2 and len(ids)%2==0,'Pairing requires an even number of teams (at least two).')
                need(len(judges)>=len(ids)//2,'Register one judge per room.')
                num=max((r['num'] for r in prior),default=0)+1
                for _ in range((num-1)%(len(ids)-1)):
                    ids=[ids[0],ids[-1],*ids[1:-1]]
                for k in range(len(ids)//2):
                    a,b=ids[k],ids[-k-1]
                    if num%2==0: a,b=b,a
                    db.execute('insert into rounds(event,num,a,b,j,room) values(?,?,?,?,?,?)',(eid,num,a,b,judges[(k+num-1)%len(judges)]['id'],f'Room {101+k}'))
    elif action=='ballot':
        r=db.execute('select r.* from rounds r join entries e on r.j=e.id where r.id=? and e.uid=?',(int(p['round']),uid)).fetchone()
        need(r and r['winner'] is None,'Ballot unavailable.')
        winner=int(p['winner'])
        need(winner in [r['a'],r['b']],'Choose a team.')
        db.execute('update rounds set winner=?,reason=? where id=?',(winner,field('reason',16000),r['id']))
    elif action=='doc':
        kind=field('kind')
        need(kind in ['Evidence','Contentions','Flow sheets','Case disclosures'],'Unknown document type.')
        values=(kind,field('title'),field('body',60000),str(p.get('source',''))[:2000],int(kind=='Case disclosures' and p.get('shared')=='yes'))
        if p.get('id'):
            need(db.execute('update docs set kind=?,title=?,body=?,source=?,shared=? where uid=? and id=?',(*values,uid,int(p['id']))).rowcount,'Document unavailable.')
        else:
            db.execute('insert into docs(kind,title,body,source,shared,uid) values(?,?,?,?,?,?)',(*values,uid))
    else:
        raise ValueError('Unknown action.')

class Handler(BaseHTTPRequestHandler):
    def send(self,data,status=200,mime='application/json',cookie=None):
        if mime=='application/json': data=json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(data)))
        if cookie: self.send_header('Set-Cookie',cookie)
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.path in ['/','/index.html']:
            self.send((ROOT/'index.html').read_bytes(),mime='text/html; charset=utf-8')
        else: self.send({},404)
    def do_POST(self):
        try:
            need(self.path=='/api' and self.headers.get('Content-Type')=='application/json','Invalid request.')
            size=int(self.headers.get('Content-Length',0))
            need(0<size<400000,'Invalid request size.')
            p=json.loads(self.rfile.read(size))
            action=p['action']
            token=next((s.strip()[4:] for s in self.headers.get('Cookie','').split(';') if s.strip().startswith('sid=')),'')
            cookie=None
            with connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if action in ('signup','login'):
                    login=p['login'].strip().lower()
                    pw=p['password']
                    need(1<=len(login)<=100 and 8<=len(pw)<=256,'Use a username and a password of 8 to 256 characters.')
                    account=db.execute('select * from users where login=?',(login,)).fetchone()
                    salt=account['salt'] if account else secrets.token_hex(16)
                    digest=hashlib.scrypt(pw.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
                    if action=='signup':
                        need(not account,'Username already taken.')
                        name=p['name'].strip()
                        need(0<len(name)<=80,'Enter a display name.')
                        uid=db.execute('insert into users(name,login,pw,salt) values(?,?,?,?)',(name,login,digest,salt)).lastrowid
                    else:
                        need(account and hmac.compare_digest(account['pw'],digest),'Check your username and password.')
                        uid=account['id']
                    token=secrets.token_urlsafe(32)
                    db.execute('insert into sessions values(?,?,?)',(token,uid,int(time.time())+604800))
                    cookie='sid='+token+'; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800'+('; Secure' if os.environ.get('HTTPS_ONLY')=='1' else '')
                    result=True
                else:
                    session=db.execute('select uid from sessions where token=? and expires>?',(token,time.time())).fetchone()
                    if not session: return self.send({'error':'Sign in required.'},401)
                    if action=='logout':
                        db.execute('delete from sessions where token=?',(token,))
                        result=True
                        cookie='sid=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'
                    else: result=dispatch(db,session['uid'],action,p)
            self.send({'result':result},cookie=cookie)
        except sqlite3.IntegrityError:
            self.send({'error':'This registration or username already exists.'},409)
        except (ValueError,KeyError,TypeError,AttributeError) as exc:
            self.send({'error':str(exc)},400)

if __name__=='__main__':
    port=int(os.environ.get('PORT','8000'))
    print(f'DebateOS is ready at http://localhost:{port}',flush=True)
    ThreadingHTTPServer((os.environ.get('HOST','127.0.0.1'),port),Handler).serve_forever()
