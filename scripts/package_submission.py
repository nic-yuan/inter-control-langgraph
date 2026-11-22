# -*- coding: utf-8 -*-
"""构建参赛提交包（文件夹 + zip）：社会组-赛道二-内控智能体团队--内控专项检查智能体"""
from __future__ import annotations
import argparse, hashlib, os, shutil, sys, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "社会组-赛道二-内控智能体团队--内控专项检查智能体"

def cp(files, dst):
    os.makedirs(dst, exist_ok=True)
    for f in files:
        src = os.path.join(ROOT, f)
        if not os.path.exists(src):
            continue
        tgt = os.path.join(dst, os.path.basename(f))
        shutil.copytree(src, tgt, dirs_exist_ok=True) if os.path.isdir(src) else shutil.copy2(src, tgt)

def build(parent):
    base = os.path.join(parent, NAME)
    if os.path.isdir(base):
        shutil.rmtree(base)
    os.makedirs(base)
    open(os.path.join(base, "00-提交说明.md"), "w", encoding="utf-8").write(
        "# 提交说明\n\n| 目录 | 内容 |\n|---|---|\n"
        "| 01-方案书 | 方案书 md/docx/pdf、报名材料 |\n"
        "| 02-Demo | 项目源码（可运行）、便携包 zip |\n"
        "| 03-演示视频 | 演示 mp4、演示动画 gif、录屏分镜脚本、界面截图 |\n"
        "| 04-PPT | 工作流演示 PPT（10 页） |\n"
        "| 05-部署说明 | 部署说明一页版、DEPLOYMENT_GUIDE、管理员手册 |\n"
        "| 06-验收与证据 | 验收单、ACCEPTANCE、真实案例试跑记录、第三方声明、许可 |\n"
        "| 07-用户文档 | 用户手册、FAQ |\n\n"
        "Demo 启动：解压 02-Demo/内控智能体便携包_v2.9.0.zip，按《安装说明.txt》\n"
        "（Python 3.11+ → pip install -r requirements.txt → scripts/start_web.bat → http://127.0.0.1:8501）。\n\n"
        "说明：03-演示视频/演示视频.mp4 为 PPT 导出的 50 秒工作流演示（1920×1080）；"
        "真实鼠标操作录屏可按《操作录屏分镜脚本.md》5 分钟补录，"
        "产品界面实拍见 03-演示视频/screenshots/。\n")
    cp(["方案书.md", "报名材料.md"], os.path.join(base, "01-方案书"))
    for ext in (".docx", ".pdf"):
        p = os.path.join(ROOT, "方案书" + ext)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(base, "01-方案书", os.path.basename(p)))
    src = os.path.join(base, "02-Demo", "内控智能体-源码")
    cp(["src", "schemas", "scripts", "templates", "static", "requirements.txt", ".env.example",
        "README.md", "RUN.md", "使用说明.md", "LICENSE", "DEPLOYMENT_GUIDE.md"], src)
    pkg = None
    for d in (ROOT, os.path.join(ROOT, "dist")):
        cand = os.path.join(d, "内控智能体便携包_v2.9.0.zip")
        if os.path.exists(cand):
            pkg = cand; break
    if pkg:
        shutil.copy2(pkg, os.path.join(base, "02-Demo", "内控智能体便携包_v2.9.0.zip"))
    else:
        print("  [warn] 未找到 内控智能体便携包_v2.9.0.zip（先运行 scripts/package_portable.py）")
    demo = os.path.join(base, "03-演示视频")
    cp(["演示/工作流演示.gif", "演示/录屏/操作录屏分镜脚本.md"], demo)
    for v in ("演示视频.mp4", "演示/演示视频.mp4"):
        p = os.path.join(ROOT, v)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(demo, "演示视频.mp4")); break
    ss = os.path.join(ROOT, "演示", "screenshots")
    if os.path.isdir(ss):
        shutil.copytree(ss, os.path.join(demo, "screenshots"), dirs_exist_ok=True)
    cp(["演示/工作流演示.pptx"], os.path.join(base, "04-PPT"))
    cp(["部署说明.md", "DEPLOYMENT_GUIDE.md", "管理员手册.md"], os.path.join(base, "05-部署说明"))
    cp(["验收单.md", "ACCEPTANCE.md", "真实案例试跑记录.md", "THIRD_PARTY_NOTICES.md",
        "支持与数据保密说明.md", "LICENSE"], os.path.join(base, "06-验收与证据"))
    cp(["用户手册.md", "FAQ.md"], os.path.join(base, "07-用户文档"))
    return base

def zipdir(base):
    zp = base + ".zip"
    if os.path.exists(zp):
        os.remove(zp)
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for dp, _, fns in os.walk(base):
            for fn in fns:
                full = os.path.join(dp, fn)
                z.write(full, os.path.join(NAME, os.path.relpath(full, base)))
    return zp

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(ROOT), "..", "参赛提交"))
    a = ap.parse_args()
    parent = os.path.abspath(a.out); os.makedirs(parent, exist_ok=True)
    base = build(parent); zp = zipdir(base)
    h = hashlib.sha256(open(zp, "rb").read()).hexdigest()
    n = sum(len(fs) for _, _, fs in os.walk(base))
    print(f"提交文件夹：{base}")
    print(f"zip：{zp}（{n} 个文件，{os.path.getsize(zp)} 字节，sha256 {h[:16]}…）")

if __name__ == "__main__":
    main()
