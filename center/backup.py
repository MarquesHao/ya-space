import os, sqlite3, time, glob, tarfile
src="/srv/ya-center-data/ya-center.db"; dst_dir="/srv/ya-center-data/backups"
media_dir="/srv/ya-center-data/media"
os.makedirs(dst_dir, exist_ok=True)
stamp=time.strftime("%Y%m%d-%H%M%S")
dst=os.path.join(dst_dir, "ya-center-%s.db" % stamp)
s=sqlite3.connect(src); d=sqlite3.connect(dst); s.backup(d); d.close(); s.close()
for f in sorted(glob.glob(dst_dir+"/ya-center-*.db"))[:-14]: os.remove(f)
print("backup", dst)
# 媒体目录打包备份，只保留最近 3 份（防 25G 盘被备份吃满）
if os.path.isdir(media_dir) and os.listdir(media_dir):
    tar_path=os.path.join(dst_dir, "media-%s.tar.gz" % stamp)
    with tarfile.open(tar_path, "w:gz") as tar:
        tar.add(media_dir, arcname="media")
    for f in sorted(glob.glob(dst_dir+"/media-*.tar.gz"))[:-3]: os.remove(f)
    print("backup", tar_path)
