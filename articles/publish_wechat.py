#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZeroSkills 公众号发布脚本
- 将文章中的本地图片上传到微信图床
- 替换 Markdown 图片引用为微信 URL
- 生成微信兼容 HTML 并创建草稿
"""
import sys, os, json, re, argparse, requests
sys.path.insert(0, os.path.expanduser("~/.openclaw/workspace/skills/wechat-publisher"))
from publisher import WeChatPublisher

APPID = os.environ.get("WECHAT_APPID", "")
SECRET = os.environ.get("WECHAT_APPSECRET", "")
ARTICLE_PATH = os.path.expanduser("~/.openclaw/workspace/zero-skills/longhaul-harness/articles/知识卡片-当AI学会整理笔记.md")
DIAGRAMS_DIR = os.path.expanduser("~/.openclaw/workspace/zero-skills/longhaul-harness/articles/diagrams")

def get_access_token(appid, secret):
    url = "https://api.weixin.qq.com/cgi-bin/token"
    r = requests.get(url, params={"grant_type": "client_credential", "appid": appid, "secret": secret}, timeout=30)
    d = r.json()
    if "access_token" in d:
        return d["access_token"]
    raise Exception(f"access_token failed: {d}")

def upload_image_to_wechat(token, png_path):
    """Upload image for article content use, returns WeChat CDN URL."""
    url = f"https://api.weixin.qq.com/cgi-bin/media/uploadimg?access_token={token}"
    with open(png_path, "rb") as f:
        r = requests.post(url, files={"media": f}, timeout=30)
    d = r.json()
    if "url" in d:
        return d["url"]
    raise Exception(f"image upload failed: {d}")

def markdown_to_wechat_html(md_text, image_map):
    """Convert markdown to WeChat-compatible inline-style HTML, replacing image refs."""
    lines = md_text.split('\n')
    html = []
    in_code_block = False
    
    for line in lines:
        stripped = line.strip()
        
        # Skip frontmatter
        if stripped == '---' and not in_code_block:
            continue
            
        if stripped.startswith('```'):
            in_code_block = not in_code_block
            continue
            
        if in_code_block:
            continue
            
        # Image lines
        img_match = re.match(r'!\[(.*?)\]\((.*?)\)', stripped)
        if img_match:
            alt = img_match.group(1)
            src = img_match.group(2)
            # Replace local path with WeChat URL
            if src in image_map:
                wx_url = image_map[src]
                html.append(f'<p style="text-align:center;margin:20px 0;"><img src="{wx_url}" alt="{alt}" style="max-width:100%;border-radius:8px;"/></p>')
                if alt:
                    html.append(f'<p style="text-align:center;font-size:14px;color:#999;margin-top:-12px;margin-bottom:16px;">▲ {alt}</p>')
            continue
        
        if not stripped:
            continue
            
        # Headers
        if stripped.startswith('# '):
            html.append(f'<h1 style="font-size:22px;font-weight:bold;margin:24px 0 12px;color:#1a1a1a;line-height:1.4;">{stripped[2:]}</h1>')
        elif stripped.startswith('## '):
            html.append(f'<h2 style="font-size:19px;font-weight:bold;margin:20px 0 10px;color:#222;line-height:1.4;">{stripped[3:]}</h2>')
        elif stripped.startswith('### '):
            html.append(f'<h3 style="font-size:17px;font-weight:bold;margin:16px 0 8px;color:#333;line-height:1.4;">{stripped[4:]}</h3>')
        elif stripped.startswith('> '):
            quote = stripped[2:]
            html.append(f'<blockquote style="border-left:4px solid #e94560;padding:10px 16px;margin:16px 0;background:#fdf2f4;color:#555;font-size:15px;line-height:1.7;">{quote}</blockquote>')
        elif stripped.startswith('| '):
            # Table handling
            if '---' not in stripped:
                cells = [c.strip() for c in stripped.split('|') if c.strip()]
                row_html = ''.join(f'<td style="padding:8px 12px;border-bottom:1px solid #eee;font-size:14px;line-height:1.6;">{c}</td>' for c in cells)
                html.append(f'<tr style="border:1px solid #e8e8e8;">{row_html}</tr>')
        elif stripped.startswith('- ') or stripped.startswith('* '):
            item = re.sub(r'^\-\s+|\*\s+', '', stripped)
            # Handle bold inside list items
            item = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', item)
            item = re.sub(r'__(.+?)__', r'<strong>\1</strong>', item)
            html.append(f'<li style="font-size:16px;line-height:1.8;color:#333;margin:4px 0 4px 20px;">{item}</li>')
        elif stripped.startswith('---'):
            html.append('<hr style="border:none;border-top:1px solid #eee;margin:24px 0;"/>')
        else:
            # Regular paragraph
            p = stripped
            p = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', p)
            p = re.sub(r'__(.+?)__', r'<strong>\1</strong>', p)
            p = re.sub(r'\*(.+?)\*', r'<em>\1</em>', p)
            p = re.sub(r'`(.+?)`', r'<code style="background:#f0f0f0;padding:2px 6px;border-radius:3px;font-size:14px;">\1</code>', p)
            html.append(f'<p style="font-size:17px;line-height:1.85;color:#333;margin:12px 0;letter-spacing:0.5px;">{p}</p>')
    
    # Wrap tables
    body = '\n'.join(html)
    body = re.sub(r'(<tr[^>]*>.*?</tr>\s*)+', r'<table style="border-collapse:collapse;width:100%%;margin:16px 0;">\g<0></table>', body, flags=re.DOTALL)
    
    return f'<section style="padding:10px 0;max-width:100%%;word-break:break-word;">{body}</section>'

def main():
    print("=" * 60)
    print("📱 微信公众号发布：知识卡片 - 当AI学会整理笔记")
    print("=" * 60)
    
    # 1. Get access token
    print("\n🔑 获取 access_token...")
    token = get_access_token(APPID, SECRET)
    print(f"✅ access_token 获取成功")
    
    # 2. Upload images
    print("\n🖼️  上传图片到微信图床...")
    image_map = {}
    png_files = {
        "articles/diagrams/knowledge-card-architecture.svg": os.path.join(DIAGRAMS_DIR, "knowledge-card-architecture.png"),
        "articles/diagrams/fission-reorganization.svg": os.path.join(DIAGRAMS_DIR, "fission-reorganization.png"),
        "articles/diagrams/vector-search.svg": os.path.join(DIAGRAMS_DIR, "vector-search.png"),
    }
    
    for svg_ref, png_path in png_files.items():
        fname = os.path.basename(png_path)
        try:
            url = upload_image_to_wechat(token, png_path)
            image_map[svg_ref] = url
            print(f"  ✅ {fname} → {url[:60]}...")
        except Exception as e:
            print(f"  ❌ {fname}: {e}")
    
    # 3. Read markdown
    print(f"\n📄 读取文章...")
    with open(ARTICLE_PATH, 'r', encoding='utf-8') as f:
        md_text = f.read()
    
    # 4. Convert to WeChat HTML
    print("🔄 转换 Markdown → 微信 HTML + 替换图片链接...")
    html = markdown_to_wechat_html(md_text, image_map)
    
    # 5. Upload cover
    print("\n🖼️  上传封面...")
    publisher = WeChatPublisher(APPID, SECRET)
    publisher.access_token = token
    
    cover_png = os.path.join(DIAGRAMS_DIR, "knowledge-card-architecture.png")
    cover_media_id = publisher.upload_image(cover_png)
    if not cover_media_id:
        print("⚠️  封面上传失败，尝试默认封面...")
        cover_media_id = publisher.upload_default_cover()
    
    # 6. Create draft
    print(f"\n📝 创建草稿...")
    title = '当 AI 学会了"整理笔记"：一个让知识自己组队的聪明系统'
    media_id = publisher.upload_draft(
        title=title,
        content=html,
        author="ArkClaw",
        digest="你的项目需要一个智能笔记管家——不仅能语义理解找到内容，还能自己判断该合并还是拆分。",
        thumb_media_id=cover_media_id
    )
    
    if media_id:
        print("\n" + "=" * 60)
        print("✅ 草稿创建成功！")
        print(f"   Media ID: {media_id}")
        print(f"📋 请前往 https://mp.weixin.qq.com/ → 草稿箱 预览和发布")
        print("=" * 60)
    else:
        print("\n❌ 草稿创建失败，请检查错误信息")
        sys.exit(1)

if __name__ == "__main__":
    main()