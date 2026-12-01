# 课中示范接口

所有请求沿用 README.md 的 JSON 约定。示范在琴端监听器办理，谱务、分席和收场仍用原入口。示范出的是琴端记录的整数音高起释边沿。

## 办理和查询

向琴端 `POST /piano/audition`。每种请求都带 `lesson`、`request` 和 `action`。`lesson` 是要做示范的课次。

| `action` | 其余输入 | HTTP 200 的回报 |
| --- | --- | --- |
| `start` | `record` 为原收场号，`on_numbers` 为两个原起音号的数组 | `lesson`、`request`、`action`、`record`、`on_numbers` 和 `policy` |
| `step` | `step` 为下一步序号 | `lesson`、`request`、`action`、`step`、`acceptance` 和 `output_ids` |
| `read` | `request` 填成功的 `start` 原号 | 当前示范详情 |

开始时必须是开放课次。`on_numbers` 对应原收场件 `pairs` 中两个不同音高的完整音对。选号数组可按任一顺序提供。依原收场件中这两个音对的四个输出号升序逐条推进，步骤从 1 到 4。略过的整对和被接管的旧尾步也占各自的原步骤。示范步与分席、踏板动作按琴端实际受理顺序裁决。`step` 回报的 `acceptance` 属于同一课次的原受理序，`output_ids` 是该步实际输出号，静默步骤给空数组。示范步触发的实响在原时间线中用 `source: "audition"` 和该步 `request` 标出。

起音步骤遇到由本课现场按次或延音维持的同音时，示范整对略过。仍由示范控制的音在其原尾步结束，本课踏板只延续现场持音。示范已响时，第一个现场同音按次永久接管它。该音此后由现场按次和本课踏板决定何时停止。接管音即使后来再次起音，旧示范尾步也只推进进度。其他示范音按自己的原步办理。

`policy` 为 `continuous` 或 `reattack`。全教室使用同一公开口径。`continuous` 时接管按次没有起释边沿，原实响继续。`reattack` 时该接管按次的分席首执给出同音的释音、起音两个输出号，顺序先释后起。原分席入口仍凭原课、原席、原键和原按次办理抬键，失答后的分席首执继续可凭原动作复领。

成功的 `start` 和 `step` 在同一课次共用示范写入请求号，并与原分席及踏板各自的请求号分开。使用相同的原请求字段重投成功写入，即使进度已推进或课已封，也返回当时首执。相同号码改参、步骤越序、课次失格或选中的音对不合格均返回 409。找不到课次、原收场件、选中的起音号或查询所指的示范，返回 404。字段格式错误沿用 400。`read` 查询当前事实。

## 示范详情与收场

示范详情含 `lesson`、`request`（开始号）、`record`（来源收场号）、`policy`、`next_step` 和 `notes`。`next_step` 在四步走完时为 `null`。`notes` 按原起音号排序，每项含 `pitch`、`on_number`、`off_number`、`status`、`audition_output_ids` 和 `takeover`。两个原输出号都属于 `record`。

- `status` 可为 `waiting`（未走起音步）、`sounding`（示范控制）、`complete`（示范起释均实响）、`skipped`（整对略过）或 `taken_over`（现场已永久接管）。
- `audition_output_ids` 按输出序记录由该原音的示范步骤实际产生的本课输出号。现场按次触发的边沿沿原时间线和分席首执查回。
- `takeover` 在发生接管时给出 `request`（现场原按次）和 `acceptance`（其琴端受理号），其余情况为 `null`。

开始示范的课须四步走完并满足原待查和清音条件才可经 `/lesson/close` 封存。封存后的 `/review/read` 返回原 `timeline` 和 `pairs`，并在有示范的课件中以 `audition` 给出固定的完成详情。普通课和已签旧件使用原读取格式。

## 两音演练

`examples/audition.json` 的 `source` 使用样例定稿 R1，通过原分席入口执行 D1、D2、T1、T2。原收场读得 60 的起释号为 1、3，62 的起释号为 2、4。`python3 -B check_audition_source.py` 可生成并重读这一来源件，输出实际封存内容。

用 `target.open` 开新课，向琴端以 `request: "show"` 办 `start`，带上实际来源收场号和 `on_numbers: [2, 1]`。用四个不同请求号依次交 `step`。第 2 步后、第 3 步前，经原分席入口提交 `target.actions` 的 A1、A2。踏板抬起时 A2 释 60，第 3 步无输出，第 4 步释 62。连续口径的 A1 无边沿，先释后起口径的 A1 返回两条边沿。最后按 `target.close` 收场，封件中 60 为 `taken_over` 且接管按次为 A1，62 为 `complete`。

若在 A1 后踩下踏板再抬 A1，60 继续响过原尾步，直到抬踏板才结束。若把现场的 60 在第 1 步前先按住并以踏板维持，则 60 整对略过。也可在两条示范都已被现场接管并抬清后，留下尚未推进的尾步尝试收场，须在走完后才可签出。首执失答时可用原测试的 `DeliveryControls.drop_reply` 丢弃 A1 的实办回报，再重开并重投原请求。
