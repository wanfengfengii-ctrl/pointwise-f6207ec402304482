# 社区电子琴合奏教室

教室服务把教师的课谱定稿转换成各席实际可用的琴键。学员用自己的席位键号按抬，教师在琴端操作踏板。每次实际起释音都会进入有序记录，教师可以用收场号复盘同一音高的发声区间和触发请求。音高单位为整数半音，样例琴支持 48 至 72，含端点。

## 运行

使用 Python 3.11 标准库，从项目根目录运行。两个监听器均绑定 `127.0.0.1`。一个数据目录供一个服务进程使用。

```sh
python3 -B seed.py init classroom-data
python3 -B -m lesson.http classroom-data --office-port 8765 --piano-port 8766
```

样例初始化使用 `examples/score.json` 和 `examples/lesson.json` 的固定标识，创建草稿、定稿和课次。重复初始化会保留原定稿、已办请求、实演输出、收场记录及教师对草稿的编辑。若样例定稿仍缺失且草稿已被改动，初始化报告 `sample_dependency_conflict`，保留教师草稿。已存在的课次若使用相同谱号和席位，初始化保留原开关状态。

```sh
python3 -B check_project.py
python3 -B -m unittest discover
python3 -B seed.py demo
```

`check_project.py` 由运行控制台提供。`unittest discover` 可直接运行同一套原回归。演示使用独立临时目录，通过真实 JSON HTTP 执行两席演奏、查单、收场与重开读取。

## 公开 JSON HTTP 接口

请求为 `POST`，内容类型为 `application/json`。标识为 1 至 80 个字符的非空字符串，不含首尾空白及控制字符。输入键为非负整数，草稿内的键用十进制字符串表示，禁止前导零。以下路径使用启动时打印的端口。

| 监听端 | 路径 | 请求字段 | 成功结果 |
| --- | --- | --- | --- |
| 教室 | `/score/draft` | `draft`，可选 `seats` | 提供 `seats` 保存草稿，省略时读取已有草稿 |
| 教室 | `/score/release` | `draft`, `revision`，可选 `seats` | 固定谱号和 `mapping`。提供 `seats` 时一同保存草稿，省略时使用已保存草稿 |
| 教室 | `/lesson/open` | `lesson`, `revision`, `seats` | 课次状态、绑定谱号和分配席。相同参数可复领原课次 |
| 教室 | `/desk/action` | `lesson`, `seat`, `key`, `request`, `action`。`release` 另需 `press` | 按抬实际回执或待查 |
| 教室 | `/desk/receipt` | `lesson`, `request` | 原号已知结局或待查 |
| 琴端 | `/piano/pedal` | `lesson`, `request`, `action` 为 `down` 或 `up` | 实际受理及本次输出号 |
| 教室 | `/lesson/close` | `lesson`, `request` | `record` 为整数收场号。原收场请求可复领 |
| 教室 | `/review/read` | `record` | `timeline` 按实际输出号排序，`pairs` 按起音号排序 |

草稿 `seats` 形如 `{"A":{"shift":2,"keys":{"4":58,"6":60}},"B":{"shift":-5,"keys":{"9":65}}}`。每席每键以原音加该席整数转调。任一转调结果越界时，整个定稿请求拒绝，既有草稿与定稿保留。定稿内容固定。样例甲席 `4` 与乙席 `9` 都是实际音高 `60`，甲席 `6` 是 `62`。同一谱号同内容重投复领，谱号异参冲突。

按键样例为 `{"lesson":"evening","seat":"A","key":4,"request":"A1","action":"press"}`。抬键改用 `action: "release"`，使用新 `request`，并以 `press: "A1"` 指向同课、同席和同输入键的原按次。同一席连续按同一键也有独立按次。琴端先办理的动作取得先到的受理号。空闲键第一次按下才起音，抬键仅结束指定按次。最后一次抬键时若踏板在下，已响琴键继续延音。踩踏板不会重新起音，延音期间重按也不重复起音。抬踏板仅释放无按次持有的延音键，一次释放多个音时按音高升序分配输出号。

回执的 `status` 为 `applied` 或 `rejected` 时包含 `lesson`、`source`、`request`、`acceptance` 和 `output_ids`。两个编号都按课次从 1 开始，只有实际起释音分配 `output_ids`，无新输出时返回空数组。引用合法但在琴端实际受理时已无对应按次，返回固定的 `rejected` 结局及 `press_not_active`。分席投递未取得可核对结局时以 HTTP 202 返回 `pending`，按号查单保持待查，可用同号同参重投。一旦已提交，重投复领首次结局，之后的持音不受影响。踏板请求与分席请求分别编号身份；同号异参返回 HTTP 409。未知请求、谱号或收场号返回 HTTP 404，输入不合法返回 HTTP 400，未分配席返回 HTTP 403。跨席抬键引用返回 HTTP 409。

收场要求分席无待查且琴端无活跃按次或延音。单有踏板踩下、没有持音可以收场。符合条件时事务内同时冻结收场记录并关闭课次，之后拒绝新动作，原回执仍可查领。`timeline` 每项含实际音高 `pitch`、方向 `kind`（`on` 或 `off`）、输出号 `number`、实际受理号及触发请求来源和标识。`pairs` 中每项包含同音高起释音各自的输出号、来源及请求号。空演奏返回两个空数组，内部输出缺对时拒绝签存。

## 存储与验证

`classroom.sqlite3` 保存草稿、定稿、课次、分席请求及固定收场快照。`piano.sqlite3` 保存实演按次、踏板、首次结局和实际输出。教室先提交待查再经环回投递，琴端以一次事务提交实演状态与首次结局。收场资格与琴端首次受理共享课次互斥，教室投递期间不占用该锁。测试用实际 HTTP 投递控制到达顺序和提交后回包丢失，并在独立临时目录重开服务，核对原回执和收场记录。
