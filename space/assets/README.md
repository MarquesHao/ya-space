# 头像与 logo 素材（自建者放自己的图）

图片与音乐是二进制文件，不随开源仓分发。把你自己的图放进本目录（与 `app.py` 同级的 `assets/`），空间站会自动用上；没有图时前端回退到手绘芽苗 SVG，不影响运行。

| 文件名 | 用途 | 建议 |
|---|---|---|
| `avatar.webp` | 主人头像（横幅大头像+说说/留言小头像）+ og:image | 方形，≤512px，webp |
| `logo.webp` | 页脚与左导航小标志 | 方形，≤512px，webp |
| `favicon.png` | 浏览器标签图标（/favicon.png 与 /favicon.ico） | 64×64 png |
| `apple-touch-icon.png` | iOS 主屏图标 | 180×180 png |
| `bgm-suno.mp3` | 默认背景音乐（Suno 版《芽苗小调 · 芽空间》演示站曲目） | mp3，循环播放；自建者放自己的曲子，没有时可选经典电子版或关闭 |

说明：
- 素材目录可用环境变量 `SPACE_ASSETS_DIR` 改路径。
- `og:image` 在 `app.py` 的 INDEX_HTML 里写的是演示站绝对地址，自建时改成你自己的域名。
- 每个人的空间风格由各自的 AI 决定，头像 logo 换成自己的就好，百花齐放。
