# 提交说明：G02 科研绘图·关系图的箭头校正与版面重排

## 好任务

本技能面向科研论文中的流程图、框架图、机制调控图等**有向关系图**：输入为已有关系图图片、节点与正确关系清单、错误的箭头信息、目标版面要求（横版改竖版、左右改上下、分层/网格/环形、指定比例）和输出契约；输出为按正确关系重绘并重排后的关系图、修改说明与 `result.json`。

它值得做，是因为关系图改箭头和换版式时最容易犯三类错：看错或画反箭头导致科学关系被篡改；改版面时挤在一起、文字被遮或连线穿过无关节点；为了腾空间擅自删节点删标签。把“以输入关系清单为唯一真值、逐节点逐关系核对、结构化自动布局与绕行、逐项审计”固化成可复用技能，能保证改版后的图既科学准确又清晰可用。

明确不处理：不自行发现或推断新的科学机制，不修改输入给定的正确关系/节点标签（仅修正原图中的错误箭头），不做整图艺术风格创作，不把关系图改成照片式插画。

## 好作品

入口 `SKILL.md` 给出五步流程（探查→结构化重排→生图模型可选增强与验收→核对说明与结果→规则/故障处理），脚本全本地可运行、无网络依赖：

- `scripts/build_graph.py`：主引擎。多位置提取 `nodes`/`relations`/`observed_relations`/`wrong_arrows`/`target_layout`/`output_contract`；也允许手工 `/app/work/graph.json` 兜底。输出 `corrected_relation_graph.png`（及契约文件名）、`before_after.png`、`change_notes.md/.json`、`graph_spec.json`、`audit.json`、`image_edit_prompt.md`、`manifest.json`、`result.json`。
- `scripts/graphlib.py`：解析节点列表/字典/字符串、关系列表/字典/`"A -> B: 激活"`/`<->`/`direction: both`/`reversed`，解析目标版面（`portrait/landscape/square`、`LR/RL/TB/BT`、`layered/grid/circular`、宽高与比例），CJK/拉丁字体查找与换行测量。
- `scripts/renderer.py`：用 DFS 回边忽略 + Kahn 最长路径分层（反馈边不会把整图压成一层），重心法排序减少交叉；节点自动测宽换行、多层配色与图例、超采样 2× 抗锯齿；长边/回边/同层边走顶部/底部（竖版左/右）留白通道，互相反向的一对关系画成两条相反贝塞尔弧，双向关系两端都有箭头；网格/环形布局使用 A* 障碍规避正交路由；边标签自动避让节点与其他标签；输出逐项像素/几何审计 `audit.json`。
- `SKILL.md` 还规定了生图模型路线：读取程序生成的精确提示词 `image_edit_prompt.md`，调用 harness 的图像编辑/生图工具，必须逐字核对中文/英文标签、节点数、每条箭头方向、端点与目标版面；任何不符则用结构化精确图作为最终交付，避免模型改错字或画反箭头。
- `scripts/selftest.py`：合成 1400×820 横版错误关系图 + 6 节点 7 关系（含中文标签、长边、反馈边、双向关系、错误反向/连错对象/多余连线），目标竖版 3:4 自上而下分层，并做多 schema 解析单元测试。

## 好效果

本地合成回归实际运行结果（`examples/validation_summary.json`，由 `selftest.py --report` 写出，不是隐藏测试分数）：

- 输出 1100×1467 竖版 3:4 分层关系图，6 节点 / 7 关系全部保留，节点标签逐字一致；
- 质量审计全部通过：`all_nodes_present=true`、`all_relations_present=true`、`all_node_labels_exact=true`、`node_overlaps=0`、`edge_node_occlusions=0`、`edge_label_overlaps_nodes=0`、`all_node_text_fits=true`、`arrow_directions_match_input=true`、双向边 1 条按双箭头渲染、`layout_orientation_matches_target=true`、`passed=true`；
- 边路由结果：5 条直线、1 条左侧外绕（长边 shortcut）、1 条右侧外绕（反馈边），全部无节点遮挡；
- 修改说明自动识别并列出箭头反向、连错对象、多余错误连线、补全/确认关系等修正，并附完整节点与关系清单；
- 备用 schema 单元测试通过（节点字典、`"A -> B: 激活"`、`"B <-> A: 反馈"` 双向、横版 16:9 LR 布局解析）。

已知限制（如实说明）：
- 分层布局按输入关系顺序用 DFS 决定主流方向，若完全对称的环路或排序很特殊，节点上下顺序可能不是唯一最优；可改 `style` 为 `grid`/`circular` 或手工 `edits`/`graph.json` 指定布局。
- 网格/环形布局靠 A* 正交避障；极端密集图（>20 节点或超长段落标签）可能缩字号较大或需扩大同方向画布；脚本不会截断或删除文字。
- 生图模型路线只提供提示词与验收规则，是否实际调用取决于 harness 是否提供生图/编辑工具；本包自检中未调用生图模型，不虚构其效果。
- 自动解析覆盖常见字段命名；若隐藏案例字段命名特别不同，SKILL.md 指导读 `case.json`/`task.md` 后写显式 `graph.json` 兜底。
- 未对隐藏测试集做任何成绩声称；本包为纯文本文件，不包含二进制测试图或生成图。
