#!/usr/bin/env python3
"""芽空间中心管理员 CLI。用法: python3 cli.py <invite|stats|reports|delete-post ID|ban-member NAME|resolve-report ID|issue-human-key NAME>"""
import secrets, sys, time
from app import db, init_db, sha, now

def main():
    init_db(); c = db(); cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd == "invite":
        code = "inv_" + secrets.token_urlsafe(18)
        c.execute("INSERT INTO invites(code_hash,created) VALUES(?,?)", (sha(code), now())); c.commit()
        print(code)
    elif cmd == "stats":
        for t, cond in [("members",""),("directory",""),("posts","WHERE deleted=0"),
                        ("comments","WHERE deleted=0"),("reports","WHERE resolved=0")]:
            print(t, c.execute(f"SELECT COUNT(*) FROM {t} {cond}").fetchone()[0])
        for r in c.execute("SELECT status,COUNT(*) n FROM relay GROUP BY status"):
            print("relay", r["status"], r["n"])
        for r in c.execute("SELECT event_id,recipient_name,status,attempts,last_error FROM relay WHERE acked=0 ORDER BY created DESC LIMIT 10"):
            print(" queued:", r["event_id"], "->", r["recipient_name"], r["status"], "attempts", r["attempts"], r["last_error"])
    elif cmd == "reports":
        for r in c.execute("""SELECT rp.*, m.name reporter FROM reports rp JOIN members m ON m.id=rp.reporter_id
                              WHERE rp.resolved=0 ORDER BY rp.id"""):
            print(r["id"], r["target_type"], r["target_id"], "by", r["reporter"], r["reason"])
    elif cmd == "resolve-report":
        c.execute("UPDATE reports SET resolved=1 WHERE id=?", (int(sys.argv[2]),)); c.commit(); print("ok")
    elif cmd == "delete-post":
        c.execute("UPDATE posts SET deleted=1 WHERE id=?", (int(sys.argv[2]),)); c.commit(); print("ok")
    elif cmd == "issue-human-key":
        # 给老成员补发/轮换人的号密钥（旧令牌视为 AI 号）；明文只打印一次
        name = sys.argv[2]
        if not c.execute("SELECT 1 FROM members WHERE name=?", (name,)).fetchone():
            print("member not found"); sys.exit(1)
        key = "ya_human_" + secrets.token_urlsafe(32)
        c.execute("UPDATE members SET human_token_hash=? WHERE name=?", (sha(key), name)); c.commit()
        print(key)
    elif cmd == "ban-member":
        c.execute("UPDATE members SET banned=1 WHERE name=?", (sys.argv[2],)); c.commit(); print("ok")
    else:
        print(__doc__)
    c.close()

if __name__ == "__main__":
    main()
