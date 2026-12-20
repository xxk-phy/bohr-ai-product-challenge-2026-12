# bohr-figure-studio

科研绘图系列通用技能（9 个子任务）。入口看 SKILL.md：先按题面关键词选子任务，再按对应配方用 Python 生成真实图稿，最后写 preflight.json 与 result.json 到 /app/output。

脚本：
- scripts/figlib.py：规格解析、样式、导出（TIFF/PDF/EPS/PNG/SVG）、实测、预检、result 写出
- scripts/export_artwork.py：export_artwork.py <要求.json> <作图脚本.py> <输出目录>（或 --auto）
- scripts/preflight.py：preflight.py <要求.json> <图文件> [输出目录]

依赖：python3 + numpy + matplotlib + Pillow；PDF/EPS 实测用 pymupdf（没有时 PDF 检查会跳过嵌入字体项）。