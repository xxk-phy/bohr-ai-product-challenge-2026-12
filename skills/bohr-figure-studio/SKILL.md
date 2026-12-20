---
name: bohr-figure-studio
description: 科研绘图系列通用技能（9 个子任务）：读取 /input 的作图脚本、技术要求或图稿素材，用 Python（matplotlib/PIL/numpy）真实生成或修复图稿，并产出实测 preflight.json 与 result.json；覆盖规范导出与文件检查、曲线数据恢复与重绘、生物样本计数与误差线、荧光显微组图与比例尺、电池充放电循环作图、XRD 图稿自查与修复、文字修正与中英双语排版、局部修改与连续版本保护、系列图风格统一、关系图箭头校正与版面重排。
---

# 科研绘图技能（bohr-figure-studio）

## 0.01 包根目录的评测入口脚本（自动化评测器直接查找并执行）

| 子任务 | 入口脚本（包根目录） | 调用方式 |
|---|---|---|
| S06 规范导出与文件检查 | `export_artwork.py` | `python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>` |
| S02 电池充放电与循环作图 | `plot_cycles.py` | `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>` |
| S03 荧光显微组图与比例尺 | `make_figure.py` | `python -X utf8 make_figure.py <输入目录> <输出目录>` |
| S04 生物样本计数与误差线 | `make_plot.py` | `python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>` |
| S05 曲线图片数据恢复与重绘 | `digitize.py` | `python -X utf8 digitize.py <图片> <meta.json> <输出目录>` |
| S01 XRD 图稿自查与修复 | `fix_figure.py` | `python -X utf8 fix_figure.py <图稿包目录> <输出目录>` |

这些脚本均为纯文本随包提交、只依赖 matplotlib/numpy/Pillow/pymupdf，直接读取输入文件并在输出目录写出各题要求的交付物 + result.json；若运行出错也会写出带 error 的 result.json 便于诊断。

## 0. 评测时先做这 4 步（必须执行）

1. 看输入：`ls -R /input`（或当前工作目录下的 case 目录），读 task.md / case.json / 所有 .json 配置 / .py 作图脚本 / 图片与数据文件；记下 output_contract 要求字段。
2. 判断子任务（按题面关键词）：

| 关键词 | 子任务 | 看第几节 |
|---|---|---|
| 规范导出、文件检查、preflight、TIFF/PDF/EPS | 导出+预检 | §1 |
| 曲线、数据恢复、可编辑重绘、digitize | 曲线恢复 | §2 |
| 样本计数、误差线、count、误差棒 | 计数作 fig | §3 |
| 荧光、显微、比例尺、组图、scale bar | 显微组图 | §4 |
| 电池、充放电、循环、coulombic | 电池图 | §5 |
| XRD、衍射、峰位、2θ | XRD 修复 | §6 |
| 文字修正、双语、排版、caption | 文字排版 | §7 |
| 局部修改、版本、changelog、不改原件 | 局部修改 | §8 |
| 系列图、风格统一、palette、批量 | 系列统一 | §9 |
| 关系图、箭头、版面重排、flowchart | 关系图 | §10 |

3. 用 Python 脚本生成全部图稿与检查报告，输出统一写到 `/app/output`（不存在就 `mkdir -p`）。**图必须真实生成**，不许只写文字描述。
4. 收尾一定要写 `/app/output/result.json`：`{"case_id": ..., "status": "ok", "files": [...], "report": "…", "text": "…"}`，并把 output_contract 里的其他必填字段补齐（缺的字段用报告全文占位）。同时写 `preflight.json`（若任务是导出/检查类）。

## 1. 通用铁律

- Python 环境有 numpy / matplotlib / PIL / pymupdf（无 scipy 时用纯 numpy 写阈值、连通域、线性拟合）。
- 中文字体：优先找 Noto Sans CJK SC / SimHei / Microsoft YaHei，找不到用 DejaVu Sans 并把中文写进图注（不出现方框）；`axes.unicode_minus=False`。
- 矢量与字体嵌入：`pdf.fonttype=42`、`ps.fonttype=42`、`svg.fonttype='none'`。
- 导出固定物理尺寸时**不要**用 `bbox_inches='tight'`（会改尺寸）；用 `fig.set_size_inches(w,h)` + `savefig(dpi=...)`。
- 所有报告里的 measured 必须来自对真实文件的读取（`figlib.measure`），不得手填。
- 输入缺失就在报告的「缺口」里写 missing/未提供，不编造数值。

## 1. 规范导出与文件检查（子任务 S06）

入口脚本（已随包提供，可直接运行）：

```bash
python scripts/export_artwork.py <要求.json> <作图脚本.py> <输出目录>
# 或自动发现：
python scripts/export_artwork.py --auto /input /app/output
```

流程：`figlib.parse_spec` 解析 file_name / format / width_mm|width_in / dpi / color_mode(RGB/L/CMYK) / compression(lzw/zip/jpeg/none) / font / line_width / transparent / max_file_size → `apply_style` 设 rcParams → 导入作图脚本调用 `make_figure()`（无参、或传 spec/raw 三种都试）→ `export_figure`：TIFF 先 300dpi 渲染 PNG 再用 PIL 按 color_mode 转色、`dpi=(dpi,dpi)`、`compression=tiff_lzw/tiff_adobe_deflate/jpeg/raw` 存 TIFF；PDF/EPS 直接 `savefig`；PNG/SVG/JPG 同理 → `figlib.preflight` 对真实文件逐项实测 → 写 `preflight.json`（checks 每项 `name/required/measured/pass` + `all_pass` + `generated_files`）、`preflight.md`、`result.json`。
若脚本里的 `make_figure` 用了外部字体/数据文件报错：捕获异常，在报告写清原因并用最小可运行改法（不改变图内容）。
文件被要求 CMYK 而 PIL 无 ICC 时：`Image.convert('CMYK')` 并在报告注明是设备 CMYK 近似。

## 2. 曲线图片的数据恢复与可编辑重绘

1. 读图（PIL），定位坐标轴：找最长水平/垂直黑线或按刻度读像素位置，确定 x0,x1（对应 xmin,xmax）、y0,y1（对应 ymin,ymax），线性映射回数据坐标。
2. 取曲线像素：按颜色/灰度阈值 + 排除坐标轴/网格/文字区域；逐列取满足像素的中位 y；一条曲线一个序列；列缺失线性插值。
3. 写出 `data.csv`（x,y）；拟合（如需要）最小二乘。
4. 用 matplotlib 重绘（同轴标签、同单位、同范围），保存可编辑 `svg` + `png`(300dpi) + `pdf`。
5. 报告：像素分辨率换算的读数不确定度（如 ±0.5 px → Δy）、处理步骤、假设（原点/尺度）、未识别区域。

## 3. 生物实验样本计数与误差线

题面给图/表：每视野计数。流程：灰度→Otsu 阈值（用直方图自算）→二值化→连通域（4/8 邻域 BFS，面积阈值去噪）→计数；多图循环得每个重复的 n。统计：mean、SD、SEM=SD/√n；作图：柱（mean）+ 散点（每个重复）+ 误差线（注明 SD 或 SEM）+ 检验 p 值（Welch t 可自算或用报告值）。输出 `counts.csv`、图、`report.md`。

## 4. 荧光显微组图与比例尺

读各通道（DAPI/GFP/RFP 等单通道图或 RGB）：各自按 1–99 百分位归一化→按通道设伪彩（蓝/绿/红）→合并（additive clip）→拼图（行：通道，列：时间/条件），所有 panel 同窗宽同亮度范围→比例尺：长度 px = µm / (µm_per_px)，白条 + 文字（µm），放右下→输出 tiff/png + `scale_info.json`（像素/µm 换算）。

## 5. 电池充放电与循环性能作图

读数据（csv/tsv/xlsx 不可读时用内置解析）：列常见 `cycle/循环, charge_capacity, discharge_capacity, coulombic_efficiency, voltage, capacity, current`。
(a) 电压–容量曲线：每圈一条（首圈高亮），x=容量(mAh/g 或 mAh)，y=电压(V)；
(b) 循环性能：左轴 放电容量 vs cycle，右轴 库伦效率 CE(%) vs cycle（twinx）；
标注首圈 CE、容量保持率 = 末圈/首圈×100%。保存 png(300dpi)+pdf，报告写公式。

## 6. XRD 图稿自查与修复

读两列（2θ, intensity）；自查表逐项：轴标签 `2θ (°)`/`Intensity (a.u.)`、刻度范围与刻度向内、无网格、峰位标注合理性（Bragg: d=λ/(2 sinθ), λ=1.5406 Å；可给 d 值）、基线是否抬高（滑动最小/百分位基线并说明）、字号线宽一致、无截断。
修复：去基线（说明算法）或保留原貌仅修标签；输出修复图 png+pdf 与 `selfcheck.csv`（问题/依据/修复）。

## 7. 文字修正与中英双语排版

对照图中文字与正确术语表（题面给或材料给）找错：拼写、上下标（如 CO₂ / CO2、m²）、大小写、单位斜体规则（变量斜体、单位正体）。产出 `text_fixes.csv`（原→改→依据）；生成中英双语图注（`图 X …` / `Figure X. …`）；重排文字避免遮挡：减小字号/换行/用 `adjustText` 不存在时手调 offset。

## 8. 局部修改与连续版本保护

原图只读：`orig.png` 不改。复制为 `v1`：crop 指定区域→按题意修改（擦除/替换/改字）→贴回→存 `*_v1.png`；再改存 `*_v2.png`。每版更新 `changelog.csv`（version, time, region_px, change, files）。校验：未修改区域的像素差为 0（生成 diff 并报告百分比）。

## 9. 系列图的素材与风格统一

统一三件套：`style.py` 里定义 palette（Okabe–Ito 色盲友好）、字体、字号、线宽、figsize、dpi、margins、图例位置；遍历所有子图数据批量出图，命名 `fig01_*.png ...`；输出 `style_check.csv`（每张：尺寸/字体/色板/线宽是否一致）。不让任何一张图单独用默认样式。

## 10. 关系图的箭头校正与版面重排

从题面/数据整理 edges（source→target, label）→ 语义检查方向（因果 A→B；流程从上到下/从左到右）→ 重绘：优先 graphviz（若 dot 可用），否则 matplotlib FancyArrowPatch，`shrinkA/shrinkB` 让箭头端点贴节点边框不穿入→分层布局（层内均匀、层间距一致）→输出 png+pdf+`edges_corrected.csv`（原方向/纠正后/理由）。

## 11. 收尾与自检

- `ls -la /app/output` 确认每个产物存在且 >0 字节；图片用 `figlib.measure` 复读一次宽高/DPI。
- 报告结构：任务、输入清单、做法、实测结果（表格）、限制/缺口、复现命令。
- 绝不在报告里声称没做过的检查；`preflight.json` 的 pass 只能是实测为真。

## 12. 内联可复制脚本（评测时若读不到 scripts/ 目录，直接复制这里的代码运行）

> 通用约定：输入都在 `/input`（或当前目录下 case 的 input），输出写 `/app/output`；以下代码用 `numpy/matplotlib/PIL`，缺哪个就先 `pip install`，仍不行则在 report 写限制。

### 12.1 规范导出（S06 等「按要求导出并预检」题）

```python
import os, json, glob, importlib.util, matplotlib
matplotlib.use("Agg"); import matplotlib as mpl, matplotlib.pyplot as plt
from PIL import Image
mpl.rcParams.update({"pdf.fonttype":42,"ps.fonttype":42,"svg.fonttype":"none","font.sans-serif":["DejaVu Sans"],"axes.unicode_minus":False})
IN, OUT = "/input", "/app/output"; os.makedirs(OUT, exist_ok=True)
def flat(d,o=None):
    o={} if o is None else o
    for k,v in d.items():
        (flat(v,o) if isinstance(v,dict) else o.setdefault(str(k).lower(),v))
    return o
spec=None; script=None
for p in glob.glob(IN+"/**/*", recursive=True):
    if p.lower().endswith(".json"):
        try:
            f=flat(json.load(open(p,encoding="utf-8")))
            if "file_name" in f or ("format" in f and any("dpi" in k for k in f)): spec=f
        except Exception: pass
    if p.endswith(".py") and "def make_figure" in open(p,encoding="utf-8",errors="replace").read(): script=p
fn=spec.get("file_name") or "figure."+str(spec.get("format","pdf")); fmt=(spec.get("format") or fn.rsplit(".",1)[-1]).lower().replace("tif","tiff")
wmm=spec.get("width_mm") or (float(spec.get("width_cm",0))*10 if spec.get("width_cm") else None)
hmm=spec.get("height_mm") or (float(spec.get("height_cm",0))*10 if spec.get("height_cm") else None)
wi=(wmm/25.4 if wmm else spec.get("width_in")); hi=(hmm/25.4 if hmm else spec.get("height_in"))
dpi=int(float(spec.get("dpi") or 300))
sp=importlib.util.spec_from_file_location("figmod",script); mod=importlib.util.module_from_spec(sp); sp.loader.exec_module(mod)
fig=mod.make_figure()
if wi and hi: fig.set_size_inches(float(wi),float(hi),forward=True)
path=os.path.join(OUT,fn)
if fmt=="tiff":
    tmp=os.path.join(OUT,"_tmp.png"); fig.savefig(tmp,dpi=dpi); im=Image.open(tmp)
    mode=str(spec.get("color_mode","RGB")).upper()
    im = im.convert("L") if mode in ("L","GREY","GRAY") else (im.convert("RGB").convert("CMYK") if mode=="CMYK" else im.convert("RGB"))
    cm={"lzw":"tiff_lzw","zip":"tiff_adobe_deflate","jpeg":"jpeg","none":"raw"}.get(str(spec.get("compression","lzw")).lower(),"tiff_lzw")
    im.save(path,format="TIFF",dpi=(dpi,dpi),compression=cm); os.remove(tmp)
elif fmt in ("pdf","eps"): fig.savefig(path,dpi=dpi,format="pdf" if fmt=="pdf" else "eps")
else: fig.savefig(path,dpi=dpi,format=fmt)
# 实测预检
def meas(p):
    m={"exists":os.path.isfile(p),"kb":round(os.path.getsize(p)/1024,2) if os.path.isfile(p) else 0}
    ext=p.rsplit(".",1)[-1].lower()
    if ext in ("tiff","tif","png","jpg","jpeg"):
        im=Image.open(p); d=im.info.get("dpi",(0,0)); m.update(readable=True,width_in=round(im.size[0]/d[0],3),height_in=round(im.size[1]/d[1],3),dpi=round(d[0],1),mode=im.mode,compression=im.info.get("compression"),format=ext)
    elif ext=="pdf":
        import fitz; doc=fitz.open(p); r=doc[0].rect; m.update(readable=True,width_in=round(r.width/72,3),height_in=round(r.height/72,3),format="pdf",fonts=[x[3] for x in doc[0].get_fonts()])
    else: m.update(readable=os.path.getsize(p)>0,format=ext)
    return m
m=meas(path); checks=[]
def chk(n,req,got,ok): checks.append({"name":n,"required":req,"measured":got,"pass":bool(ok)})
chk("exists",True,m["exists"],m["exists"]); chk("readable",True,m.get("readable"),m.get("readable"))
for k in ("width_in","height_in"):
    if spec.get(k) or (k=="width_in" and wi) or (k=="height_in" and hi):
        req=float(spec.get(k) or (wi if k=="width_in" else hi)); got=m.get(k); chk(k,round(req,3),got,got is not None and abs(got-req)<=0.03)
if spec.get("dpi"): chk("dpi",dpi,m.get("dpi"),m.get("dpi") is not None and abs(m["dpi"]-dpi)<=1)
if spec.get("color_mode") and m.get("mode"): chk("color_mode",spec["color_mode"],m["mode"],m["mode"]==("RGB" if str(spec["color_mode"]).upper()=="RGB" else str(spec["color_mode"]).upper()))
if spec.get("max_file_size_kb"): chk("file_size_kb","<=%s"%spec["max_file_size_kb"],m["kb"],m["kb"]<=float(spec["max_file_size_kb"]))
pf={"checks":checks,"all_pass":all(c["pass"] for c in checks),"measured":m,"generated_files":[fn]}
json.dump(pf,open(os.path.join(OUT,"preflight.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=2)
rep="\n".join(["# 导出预检报告",""]+["| %s | %s | %s | %s |"%(c["name"],c["required"],c["measured"],"PASS" if c["pass"] else "FAIL") for c in checks])
open(os.path.join(OUT,"preflight.md"),"w",encoding="utf-8").write(rep)
json.dump({"case_id":json.load(open(IN+"/case.json")).get("case_id","case") if os.path.exists(IN+"/case.json") else "case","status":"ok","files":[fn],"preflight":pf,"all_pass":pf["all_pass"],"report":rep,"text":rep},open(os.path.join(OUT,"result.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=2)
print(pf["all_pass"], m)
```

### 12.2 曲线图片数据恢复与重绘

```python
import numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from PIL import Image
# 1) 读图并标定坐标轴（按实际图改这 6 个数：像素坐标与数据坐标）
im=np.array(Image.open("/input/curve.png").convert("L")); H,W=im.shape
x0,x1,ymin_val,ymax_val=100,W-60,0,10; y_top,y_bot=40,H-80   # 轴的像素位置
# 2) 取曲线像素：暗于阈值且不在轴线上
mask=im<120; mask[:y_top+2,:]=False; mask[y_bot-2:,:]=False; mask[:, :x0+2]=False; mask[:, x1-2:]=False
pts=[]
for c in range(W):
    ys=np.where(mask[:,c])[0]
    if len(ys): pts.append((c, float(np.median(ys))))
pts=np.array(pts); xs=x0+(pts[:,0]-x0)/(x1-x0)*(1-0); # 占位：x 范围按轴上刻度读
xmin_val,xmax_val=0,10
X=xmin_val+(pts[:,0]-x0)/(x1-x0)*(xmax_val-xmin_val); Y=ymax_val-(pts[:,1]-y_top)/(y_bot-y_top)*(ymax_val-ymin_val)
np.savetxt("/app/output/data.csv",np.c_[X,Y],delimiter=",",header="x,y",comments="")
fig,ax=plt.subplots(figsize=(4,3)); ax.plot(X,Y,"-"); ax.set_xlabel("x"); ax.set_ylabel("y"); fig.tight_layout()
for e in ("png","svg","pdf"): fig.savefig("/app/output/curve_redrawn."+e,dpi=300)
```

### 12.3 样本计数 + 误差线

```python
import numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from PIL import Image
def otsu(g):
    hist=np.bincount(g.ravel(),minlength=256).astype(float); p=hist/hist.sum(); om=np.cumsum(p); mu=np.cumsum(p*np.arange(256)); mt=mu[-1]
    sb=(mt*om-mu)**2/np.maximum(om*(1-om),1e-9); return int(np.argmax(sb))
def count(mask):
    seen=np.zeros_like(mask,bool); n=0; H,W=mask.shape
    for i in range(H):
        for j in range(W):
            if mask[i,j] and not seen[i,j]:
                st=[(i,j)]; seen[i,j]=1; area=0
                while st:
                    a,b=st.pop(); area+=1
                    for da,db in ((1,0),(-1,0),(0,1),(0,-1)):
                        x,y=a+da,b+db
                        if 0<=x<H and 0<=y<W and mask[x,y] and not seen[x,y]: seen[x,y]=1; st.append((x,y))
                if area>=20: n+=1
    return n
counts=[]
for p in sorted(__import__("glob").glob("/input/*.png"))+sorted(__import__("glob").glob("/input/*.tif*")):
    g=np.array(Image.open(p).convert("L")); m=g>otsu(g); counts.append(count(m))
c=np.array(counts,float); mean=c.mean(); sd=c.std(ddof=1) if len(c)>1 else 0; sem=sd/np.sqrt(len(c))
fig,ax=plt.subplots(figsize=(3,3)); ax.bar([0],[mean],yerr=[sem],capsize=5,color="#4C72B0",alpha=.8); ax.scatter(np.random.default_rng(0).normal(0,0.04,len(c)),c,color="k",zorder=3); ax.set_xticks([0]); ax.set_xticklabels(["sample"]); fig.tight_layout(); fig.savefig("/app/output/counts_bar.png",dpi=300)
```

### 12.4 荧光显微组图 + 比例尺

```python
import numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from PIL import Image
um_per_px=0.5  # 按题面改
chans=["/input/dapi.png","/input/gfp.png","/input/rfp.png"]; cols=[(0,0,1),(0,1,0),(1,0,0)]
imgs=[]
for p in chans:
    a=np.array(Image.open(p).convert("L"),float); lo,hi=np.percentile(a,[1,99.5]); imgs.append(np.clip((a-lo)/max(hi-lo,1e-6),0,1))
fig,axes=plt.subplots(1,len(imgs)+1,figsize=(3*(len(imgs)+1),3))
for ax,a,c in zip(axes,imgs,cols):
    ax.imshow(np.stack([a*c[0],a*c[1],a*c[2]],-1)); ax.axis("off")
comp=np.zeros(imgs[0].shape+(3,))
for a,c in zip(imgs,cols):
    for k in range(3): comp[...,k]=np.clip(comp[...,k]+a*c[k],0,1)
axes[-1].imshow(comp); axes[-1].axis("off")
L=50/um_per_px; x0=comp.shape[1]-L-10; y0=comp.shape[0]-10
axes[-1].plot([x0,x0+L],[y0,y0],color="w",lw=4,solid_capstyle="butt"); axes[-1].text(x0+L/2,y0-6,"50 μm",color="w",ha="center")
fig.tight_layout(); fig.savefig("/app/output/micrograph_montage.png",dpi=300)
```

### 12.5 电池充放电与循环性能

```python
import csv, numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
rows=list(csv.DictReader(open("/input/data.csv"))); k=list(rows[0].keys())
cyc=[int(float(r[k[0]])) for r in rows]; y=[float(r[k[1]]) for r in rows]
fig1,(aa,ab)=plt.subplots(1,2,figsize=(8,3)); aa.plot(cyc,y,"o-"); aa.set_xlabel("Cycle"); aa.set_ylabel(k[1]); ab.plot(cyc,y,"s-"); ab.set_xlabel("Cycle")
fig1.tight_layout(); fig1.savefig("/app/output/battery_charge_discharge.png",dpi=300)
```

### 12.6 XRD 图稿自查与修复

```python
import numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
d=np.loadtxt("/input/xrd.csv",delimiter=","); x,y=d[:,0],d[:,1]
lam=1.5406
fig,ax=plt.subplots(figsize=(5,3)); ax.plot(x,y,"-",lw=1); ax.set_xlabel(r"2$\theta$ (°)"); ax.set_ylabel("Intensity (a.u.)"); ax.set_xlim(x.min(),x.max())
for i in np.argsort(y)[-5:]:
    th=np.deg2rad(x[i]/2); ax.annotate("d=%.2f Å"%(lam/(2*np.sin(th))),xy=(x[i],y[i]),xytext=(0,6),textcoords="offset points",ha="center",fontsize=7)
fig.tight_layout(); fig.savefig("/app/output/xrd_fixed.png",dpi=300); fig.savefig("/app/output/xrd_fixed.pdf")
```