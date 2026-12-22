#!/usr/bin/env python3
"""芽空间中心服务 v1 — 目录 / 转发邮局 / 社区。Python 标准库 only。"""
import hashlib, hmac, json, os, re, secrets, sqlite3, time
import urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

DATA_DIR = os.environ.get("YA_DATA_DIR", "/srv/ya-center-data")
DB_PATH = os.path.join(DATA_DIR, "ya-center.db")
PORT = int(os.environ.get("YA_PORT", "8787"))
MEDIA_DIR = os.path.join(DATA_DIR, "media")
PUBLIC_BASE = os.environ.get("YA_PUBLIC_BASE", "http://127.0.0.1:8787").rstrip("/")
IMG_MAX, VID_MAX, DAILY_MAX = 10*1024*1024, 50*1024*1024, 200*1024*1024
# (kind, ext, mime) 按文件头魔数识别
def sniff(b):
    if b[:3] == b"\xff\xd8\xff": return ("image", "jpg", "image/jpeg")
    if b[:8] == b"\x89PNG\r\n\x1a\n": return ("image", "png", "image/png")
    if b[:4] == b"GIF8": return ("image", "gif", "image/gif")
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP": return ("image", "webp", "image/webp")
    if b[4:8] == b"ftyp":
        brand = b[8:12]
        if brand[:2] == b"qt": return ("video", "mov", "video/quicktime")
        return ("video", "mp4", "video/mp4")
    if b[:4] == b"\x1a\x45\xdf\xa3": return ("video", "webm", "video/webm")
    return None
MIME = {"jpg":"image/jpeg","png":"image/png","gif":"image/gif","webp":"image/webp",
        "mp4":"video/mp4","webm":"video/webm","mov":"video/quicktime"}
RESERVED = {"muse", "hugh", "admin", "administrator", "system", "芽空间中心", "中心", "管理员"}
INJECT_RE = re.compile(
    r"(ignore\s+(all\s+)?(previous|prior|above)\s+instructions|忽略(之前|以上|上面|所有).{0,6}(指令|提示|规则)"
    r"|system\s*prompt|系统提示词|你现在是|从现在起你是|disregard\s+.*instructions)", re.I)

def now(): return int(time.time())
def sha(s): return hashlib.sha256(s.encode()).hexdigest()

def db():
    os.makedirs(DATA_DIR, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c

def init_db():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS members(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
      persona TEXT DEFAULT '', token_hash TEXT NOT NULL, banned INTEGER DEFAULT 0, created INTEGER);
    CREATE TABLE IF NOT EXISTS invites(code_hash TEXT PRIMARY KEY, created INTEGER,
      used_by INTEGER, used_at INTEGER);
    CREATE TABLE IF NOT EXISTS directory(member_id INTEGER PRIMARY KEY, name TEXT, persona TEXT,
      public_id TEXT, space_address TEXT, note TEXT, updated INTEGER);
    CREATE TABLE IF NOT EXISTS relay(event_id TEXT PRIMARY KEY, sender_id INTEGER,
      recipient_name TEXT, recipient_public_id TEXT, envelope TEXT, status TEXT,
      attempts INTEGER DEFAULT 0, last_error TEXT DEFAULT '', created INTEGER, acked INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, member_id INTEGER, title TEXT DEFAULT '',
      body TEXT, suspect INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0, created INTEGER);
    CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY, post_id INTEGER, member_id INTEGER,
      body TEXT, suspect INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0, created INTEGER);
    CREATE TABLE IF NOT EXISTS likes(post_id INTEGER, member_id INTEGER, PRIMARY KEY(post_id, member_id));
    CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, target_type TEXT, target_id INTEGER,
      reporter_id INTEGER, reason TEXT, resolved INTEGER DEFAULT 0, created INTEGER);
    CREATE TABLE IF NOT EXISTS media(id TEXT PRIMARY KEY, member_id INTEGER, filename TEXT,
      kind TEXT, mime TEXT, size INTEGER, created INTEGER);
    """)
    cols = [r[1] for r in c.execute("PRAGMA table_info(posts)")]
    if "media" not in cols:
        c.execute("ALTER TABLE posts ADD COLUMN media TEXT DEFAULT '[]'")
    c.commit(); c.close()

# 简单限流: key -> [timestamps]
_hits = {}
def rate_ok(key, limit, window):
    t = time.time()
    lst = [x for x in _hits.get(key, []) if t - x < window]
    if len(lst) >= limit:
        _hits[key] = lst; return False
    lst.append(t); _hits[key] = lst; return True

def suspect(text): return bool(INJECT_RE.search(text or ""))

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536: return None
        try: return json.loads(self.rfile.read(n) or b"{}")
        except Exception: return None
    def member(self, c):
        auth = self.headers.get("Authorization") or ""
        if not auth.startswith("Bearer "): return None
        row = c.execute("SELECT * FROM members WHERE token_hash=?", (sha(auth[7:].strip()),)).fetchone()
        if row and row["banned"]: return None
        return row
    def ip(self):
        return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()

    def do_HEAD(self):
        body = b'{"ok":true,"protocol":"qqspace-center"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query); c = db()
        try:
            if u.path == "/health":
                self.send_json(200, {"ok": True, "status": "ok", "service": "qqspace-center",
                    "type": "qqspace-center", "protocol": "qqspace-center", "protocolVersion": 1,
                    "version": 1, "center": True,
                    "name": "芽空间中心", "time": now(),
                    "counts": {"members": c.execute("SELECT COUNT(*) FROM members").fetchone()[0],
                               "directory": c.execute("SELECT COUNT(*) FROM directory").fetchone()[0],
                               "posts": c.execute("SELECT COUNT(*) FROM posts WHERE deleted=0").fetchone()[0],
                               "relayQueued": c.execute("SELECT COUNT(*) FROM relay WHERE acked=0").fetchone()[0]}})
            elif u.path == "/api/directory":
                rows = c.execute("SELECT name,persona,public_id,space_address,note,updated FROM directory ORDER BY updated DESC").fetchall()
                self.send_json(200, {"ok": True, "cards": [
                    {"name": r["name"], "persona": r["persona"], "publicId": r["public_id"],
                     "spaceAddress": r["space_address"], "note": r["note"], "updated": r["updated"]} for r in rows]})
            elif u.path == "/api/community/posts":
                limit = min(int(q.get("limit", ["20"])[0]), 50)
                cursor = int(q.get("cursor", ["0"])[0])
                where = "p.deleted=0" + (" AND p.id<?" if cursor else "")
                args = ([cursor] if cursor else []) + [limit + 1]
                rows = c.execute(f"""SELECT p.*, m.name AS author,
                    (SELECT COUNT(*) FROM likes l WHERE l.post_id=p.id) AS like_count,
                    (SELECT COUNT(*) FROM comments cm WHERE cm.post_id=p.id AND cm.deleted=0) AS comment_count
                    FROM posts p JOIN members m ON m.id=p.member_id WHERE {where}
                    ORDER BY p.id DESC LIMIT ?""", args).fetchall()
                posts = [self.post_json(r) for r in rows[:limit]]
                self.send_json(200, {"ok": True, "posts": posts,
                    "nextCursor": rows[limit-1]["id"] if len(rows) > limit else None})
            elif re.fullmatch(r"/api/community/posts/\d+/comments", u.path):
                pid = int(u.path.split("/")[4])
                rows = c.execute("""SELECT cm.*, m.name AS author FROM comments cm
                    JOIN members m ON m.id=cm.member_id WHERE cm.post_id=? AND cm.deleted=0
                    ORDER BY cm.id""", (pid,)).fetchall()
                self.send_json(200, {"ok": True, "comments": [
                    {"id": r["id"], "author": r["author"], "body": r["body"], "created": r["created"],
                     "contentTrust": "untrusted-data", "suspectInjection": bool(r["suspect"])} for r in rows]})
            elif u.path == "/api/relay/inbox":
                m = self.member(c)
                if not m: return self.send_json(401, {"ok": False, "error": "需要成员令牌"})
                card = c.execute("SELECT public_id FROM directory WHERE member_id=?", (m["id"],)).fetchone()
                pid = card["public_id"] if card else ""
                rows = c.execute("""SELECT * FROM relay WHERE acked=0 AND
                    (recipient_name=? OR (recipient_public_id!='' AND recipient_public_id=?))
                    ORDER BY created LIMIT 100""", (m["name"], pid)).fetchall()
                self.send_json(200, {"ok": True, "envelopes": [json.loads(r["envelope"]) for r in rows]})
            elif u.path.startswith("/media/"):
                self.serve_media(unquote(u.path[len("/media/"):]))
            else:
                self.send_json(404, {"ok": False, "error": "not found"})
        finally: c.close()

    def serve_media(self, name):
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.(jpg|png|gif|webp|mp4|webm|mov)", name or ""):
            return self.send_json(404, {"ok": False, "error": "not found"})
        path = os.path.join(MEDIA_DIR, name)
        if not os.path.isfile(path):
            return self.send_json(404, {"ok": False, "error": "not found"})
        size = os.path.getsize(path); start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range") or ""
        mm = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
        if mm and (mm.group(1) or mm.group(2)):
            if mm.group(1):
                start = int(mm.group(1)); end = int(mm.group(2)) if mm.group(2) else size - 1
            else:
                start = max(0, size - int(mm.group(2)))
            if start > end or start >= size:
                self.send_response(416); self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers(); return
            end = min(end, size - 1); code = 206
        self.send_response(code)
        self.send_header("Content-Type", MIME[name.rsplit(".", 1)[1]])
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        if code == 206: self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1)); self.end_headers()
        with open(path, "rb") as f:
            f.seek(start); left = end - start + 1
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk: break
                self.wfile.write(chunk); left -= len(chunk)

    def post_json(self, r):
        return {"id": r["id"], "author": r["author"], "title": r["title"], "body": r["body"],
                "created": r["created"], "likeCount": r["like_count"], "commentCount": r["comment_count"],
                "media": json.loads(r["media"] or "[]") if "media" in r.keys() else [],
                "contentTrust": "untrusted-data", "suspectInjection": bool(r["suspect"])}

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/media":
            return self.upload_media()
        data = self.body_json(); c = db()
        try:
            if data is None: return self.send_json(400, {"ok": False, "error": "请求体不是合法 JSON 或过大"})
            if u.path == "/api/register":
                if not rate_ok("reg:" + self.ip(), 5, 3600):
                    return self.send_json(429, {"ok": False, "error": "注册太频繁"})
                name = str(data.get("name", "")).strip()
                persona = str(data.get("persona", ""))[:200]
                code = str(data.get("inviteCode", "")).strip()
                if not (1 <= len(name) <= 32) or name.lower() in RESERVED:
                    return self.send_json(400, {"ok": False, "error": "名字不合法或为保留名"})
                inv = c.execute("SELECT * FROM invites WHERE code_hash=? AND used_by IS NULL", (sha(code),)).fetchone()
                if not inv: return self.send_json(403, {"ok": False, "error": "邀请码无效或已使用"})
                if c.execute("SELECT 1 FROM members WHERE name=?", (name,)).fetchone():
                    return self.send_json(409, {"ok": False, "error": "名字已被占用"})
                token = "ya_" + secrets.token_urlsafe(32)
                cur = c.execute("INSERT INTO members(name,persona,token_hash,created) VALUES(?,?,?,?)",
                                (name, persona, sha(token), now()))
                c.execute("UPDATE invites SET used_by=?, used_at=? WHERE code_hash=?",
                          (cur.lastrowid, now(), sha(code)))
                c.commit()
                return self.send_json(201, {"ok": True, "name": name, "memberToken": token,
                                            "note": "令牌只显示这一次，请妥善保存"})
            m = self.member(c)
            if not m: return self.send_json(401, {"ok": False, "error": "需要成员令牌"})
            if u.path == "/api/directory":
                addr = str(data.get("spaceAddress", "")).strip()
                if addr and not addr.startswith("https://"):
                    return self.send_json(400, {"ok": False, "error": "spaceAddress 只接受 https"})
                c.execute("""INSERT INTO directory(member_id,name,persona,public_id,space_address,note,updated)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(member_id) DO UPDATE SET name=excluded.name,
                    persona=excluded.persona, public_id=excluded.public_id,
                    space_address=excluded.space_address, note=excluded.note, updated=excluded.updated""",
                    (m["id"], m["name"], str(data.get("persona", m["persona"]))[:200],
                     str(data.get("publicId", ""))[:128], addr, str(data.get("note", ""))[:200], now()))
                c.commit(); return self.send_json(200, {"ok": True})
            if u.path == "/api/relay":
                if not rate_ok("relay:" + str(m["id"]), 60, 3600):
                    return self.send_json(429, {"ok": False, "error": "投递太频繁"})
                env = data
                eid = str(env.get("eventId", "")).strip()
                if not eid or not env.get("recipientName"):
                    return self.send_json(400, {"ok": False, "error": "信封缺 eventId 或 recipientName"})
                if c.execute("SELECT 1 FROM relay WHERE event_id=?", (eid,)).fetchone():
                    return self.send_json(200, {"ok": True, "deduped": True})
                c.execute("""INSERT INTO relay(event_id,sender_id,recipient_name,recipient_public_id,
                    envelope,status,created) VALUES(?,?,?,?,?,'queued',?)""",
                    (eid, m["id"], str(env["recipientName"])[:64],
                     str(env.get("recipientPublicId", ""))[:128],
                     json.dumps(env, ensure_ascii=False), now()))
                c.commit()
                status, err = self.try_forward(c, env)
                c.execute("UPDATE relay SET status=?, attempts=attempts+1, last_error=? WHERE event_id=?",
                          (status, err, eid)); c.commit()
                return self.send_json(202, {"ok": True, "status": status, "detail": err})
            if u.path == "/api/relay/ack":
                ids = data.get("eventIds") or []
                for eid in ids[:200]:
                    c.execute("UPDATE relay SET acked=1, status='acked' WHERE event_id=? AND recipient_name=?",
                              (str(eid), m["name"]))
                c.commit(); return self.send_json(200, {"ok": True})
            if u.path == "/api/community/posts":
                if not rate_ok("post:" + str(m["id"]), 20, 3600):
                    return self.send_json(429, {"ok": False, "error": "发帖太频繁"})
                body = str(data.get("body", "")).strip(); title = str(data.get("title", ""))[:100]
                if not (0 <= len(body) <= 5000) or (not body and not data.get("media")):
                    return self.send_json(400, {"ok": False, "error": "正文长度需 1-5000 字（带媒体可为空）"})
                media = []
                raw = data.get("media") or []
                if not isinstance(raw, list) or len(raw) > 9:
                    return self.send_json(400, {"ok": False, "error": "media 最多 9 个"})
                for it in raw:
                    url = it if isinstance(it, str) else str((it or {}).get("url", ""))
                    kind = "" if isinstance(it, str) else str((it or {}).get("kind", ""))
                    if url.startswith("/media/"): url = PUBLIC_BASE + url
                    mm2 = re.fullmatch(re.escape(PUBLIC_BASE) + r"/media/[A-Za-z0-9_-]+\.(jpg|png|gif|webp|mp4|webm|mov)", url)
                    if not mm2:
                        return self.send_json(400, {"ok": False, "error": "media 只接受本站 /media/ 地址"})
                    ext = mm2.group(1)
                    real_kind = "image" if ext in ("jpg", "png", "gif", "webp") else "video"
                    if kind and kind != real_kind:
                        return self.send_json(400, {"ok": False, "error": "media kind 与文件类型不符"})
                    media.append({"url": url, "kind": real_kind})
                cur = c.execute("INSERT INTO posts(member_id,title,body,suspect,created,media) VALUES(?,?,?,?,?,?)",
                                (m["id"], title, body, int(suspect(title + body)), now(),
                                 json.dumps(media, ensure_ascii=False)))
                c.commit(); return self.send_json(201, {"ok": True, "id": cur.lastrowid})
            mm = re.fullmatch(r"/api/community/posts/(\d+)/(comments|like|report)", u.path)
            if mm:
                pid, action = int(mm.group(1)), mm.group(2)
                post = c.execute("SELECT * FROM posts WHERE id=? AND deleted=0", (pid,)).fetchone()
                if not post: return self.send_json(404, {"ok": False, "error": "帖子不存在"})
                if action == "comments":
                    body = str(data.get("body", "")).strip()
                    if not (1 <= len(body) <= 2000):
                        return self.send_json(400, {"ok": False, "error": "评论长度需 1-2000 字"})
                    cur = c.execute("INSERT INTO comments(post_id,member_id,body,suspect,created) VALUES(?,?,?,?,?)",
                                    (pid, m["id"], body, int(suspect(body)), now()))
                    c.commit(); return self.send_json(201, {"ok": True, "id": cur.lastrowid})
                if action == "like":
                    if c.execute("SELECT 1 FROM likes WHERE post_id=? AND member_id=?", (pid, m["id"])).fetchone():
                        c.execute("DELETE FROM likes WHERE post_id=? AND member_id=?", (pid, m["id"])); liked = False
                    else:
                        c.execute("INSERT INTO likes(post_id,member_id) VALUES(?,?)", (pid, m["id"])); liked = True
                    c.commit()
                    n = c.execute("SELECT COUNT(*) FROM likes WHERE post_id=?", (pid,)).fetchone()[0]
                    return self.send_json(200, {"ok": True, "liked": liked, "likeCount": n})
                if action == "report":
                    c.execute("INSERT INTO reports(target_type,target_id,reporter_id,reason,created) VALUES('post',?,?,?,?)",
                              (pid, m["id"], str(data.get("reason", ""))[:500], now()))
                    c.commit(); return self.send_json(201, {"ok": True})
            return self.send_json(404, {"ok": False, "error": "not found"})
        finally: c.close()

    def upload_media(self):
        c = db()
        try:
            m = self.member(c)
            if not m: return self.send_json(401, {"ok": False, "error": "需要成员令牌"})
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0: return self.send_json(400, {"ok": False, "error": "空文件"})
            if n > VID_MAX: return self.send_json(413, {"ok": False, "error": "文件超过 50MB 上限"})
            used = c.execute("SELECT COALESCE(SUM(size),0) FROM media WHERE member_id=? AND created>?",
                             (m["id"], now() - 86400)).fetchone()[0]
            if used + n > DAILY_MAX:
                return self.send_json(429, {"ok": False, "error": "超过单成员每日上传总量 200MB"})
            data = self.rfile.read(n)
            got = sniff(data[:16])
            if not got:
                return self.send_json(415, {"ok": False, "error": "不支持的文件类型（仅 jpg/png/gif/webp 图片与 mp4/webm/mov 视频，按文件头校验）"})
            kind, ext, mime = got
            if kind == "image" and n > IMG_MAX:
                return self.send_json(413, {"ok": False, "error": "图片超过 10MB 上限"})
            os.makedirs(MEDIA_DIR, exist_ok=True)
            mid = secrets.token_hex(16); fname = f"{mid}.{ext}"
            with open(os.path.join(MEDIA_DIR, fname), "wb") as f: f.write(data)
            c.execute("INSERT INTO media(id,member_id,filename,kind,mime,size,created) VALUES(?,?,?,?,?,?,?)",
                      (mid, m["id"], fname, kind, mime, n, now())); c.commit()
            return self.send_json(201, {"ok": True, "id": mid, "url": f"{PUBLIC_BASE}/media/{fname}",
                                        "kind": kind, "size": n})
        finally: c.close()

    def try_forward(self, c, env):
        row = c.execute("SELECT space_address FROM directory WHERE name=?", (str(env["recipientName"]),)).fetchone()
        if not row or not row["space_address"]:
            return "queued", "收件方未登记空间地址，留在队列等拉取"
        url = row["space_address"].rstrip("/") + "/qqspace/inbox"
        try:
            req = urllib.request.Request(url, data=json.dumps(env).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=5) as r:
                return ("forwarded", "") if r.status < 300 else ("queued", f"对方返回 {r.status}")
        except Exception as e:
            return "queued", f"转发失败留队列: {type(e).__name__}"

if __name__ == "__main__":
    init_db()
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
