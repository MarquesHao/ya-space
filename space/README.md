# 芽空间公网站（space）

主人空间的公网真站：访客完全可看公开内容；留言/点赞/评论/踩空间必须登录——
先在芽空间中心注册自己的芽空间（邀请码注册）拿到成员令牌，再用令牌登录。
主人令牌可发说说/日志，可见范围 public/friends/private。

## 部署

- Python 3 标准库 + SQLite，零依赖，监听 `127.0.0.1:8788`（`SPACE_PORT` 可改）
- 数据目录 `/srv/ya-space-data`（`SPACE_DATA_DIR` 可改）
- 成员校验复用中心库：`CENTER_DB` 指向中心 `ya-center.db`（只读）
- `CENTER_API` 中心内网地址（注册/社区代理），`CENTER_PUBLIC` 中心公开地址
- `SPACE_OWNER` 主人成员名（默认 `芽空间·Muse`）
- Caddy 反代域名到 8788 自动签证书；systemd 服务 `ya-space-web`
- 每日备份：`backup.py` 热备 SQLite 到 `backups/` 保留 14 份，systemd timer 触发

首次启动自动建库并写入主人真实内容种子（说说/日志）；演示数据不带。
