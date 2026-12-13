# 输入契约

## 从清单追到运行路径

inventory.json 按目录 ID 和相对路径记录 SHA-256、行数、signals、ast、python 和 incoming。关键字只用于定位，非 Python 默认按 UTF-8 扫描。scan.py 中 IGNORE 和 SECRET 默认跳过构建目录、依赖目录、密钥类名称等，链接不跟随，二进制、解码失败和过大文件见 gaps。默认单文件 4 MiB，可改 --max-bytes。没有每仓记录上限。清单含路径与符号，应按项目权限保管。

python.definitions 含作用域、参数、装饰器名和起止行。imports 记录别名、相对来源和作用域。calls 记录调用表达式、调用方、关键字参数、静态目标和候选行。incoming 每行依次为目标行、调用仓、路径、调用行、调用方、调用或导入。按模块后缀匹配的 candidates 可能跨仓重名，无法证明绑定。实例方法、工厂返回、猴子补丁、同名覆盖、星号导入等需复核。沿构造函数注入和路由注册双向检查，无法证实的边写 inferred 并说明如何验证。

## 问题和证据图

先确定问题和验收反例，追查入口、判断点、写入点后固定 anchors 和 must。不要从已完成的模型自动推导全部覆盖要求。下面的最小样例使用两个实际存在的文件及行号。按输入替换。

questions.json

```json
{"Write":{"question":"哪些请求进入写入流程？","must":["actions/Submit","links/Save"],"anchors":["A:api.py:1-2","A:worker.py:1"]}}
```

evidence.json

```json
{
 "name":"Orders","types":["SavePort"],
 "parts":{
  "Api":{"layer":"Interface","ports":{"Send":"SavePort"},"basis":"direct","note":"接收请求","refs":["A:api.py:1-2"]},
  "Store":{"layer":"Storage","ports":{"Receive":"SavePort"},"basis":"direct","note":"保存记录","refs":["A:worker.py:1"]}
 },
 "links":{"Save":{"from":"Api.Send","to":"Store.Receive","request":"Data","response":"Receipt","basis":"direct","note":"调用存储接口","refs":["A:api.py:1-2","A:worker.py:1"]}},
 "actions":{"Submit":{"owner":"Api","steps":["Check","Write"],"basis":"direct","note":"先检查再写入","refs":["A:api.py:1-2"]}},
 "states":{
  "New":{"owner":"Store","object":"Entry","basis":"direct","note":"待写","refs":["A:worker.py:1"]},
  "Saved":{"owner":"Store","object":"Entry","basis":"direct","note":"已写","refs":["A:worker.py:1"]}
 },
 "transitions":{"Commit":{"owner":"Store","object":"Entry","from":"New","to":"Saved","event":"WriteEvent","guard":"Valid","basis":"direct","note":"有效请求触发写入","refs":["A:worker.py:1"]}},
 "requirements":{"Write":{"targets":["actions/Submit","links/Save"],"note":"通过检查后写入","verify":"比较有效与无效请求的写入次数","result":"observed","basis":"direct","refs":["A:api.py:1-2"]}},
 "open":[]
}
```

- 各 ID 以大写英文字母开头，后续限 ASCII 字母、数字、下划线。跨版本保持组名与 ID 稳定。所有组保留，空集合用空对象或数组。文档单行，避免块注释定界符。
- refs 用 输入ID:相对路径:起止行 或单行。direct 以代码事实为准，inferred 交代理由和验证方法。layer 表示逻辑层，口径写入职责文档，同进程角色不代表独立部署。
- links 从发起端指向接收端。端口类型必须声明、同型、方向一致且实际连接。请求和响应是概念数据类型，接收端用共轭端口。单向事件可用 NoReply 表明无业务响应，说明协议限制。
- steps 表示同一执行路径的顺序。条件分支、失败和重试用同一 object 下的状态和迁移，event 为触发事件，guard 为条件名称，note 给出判断和副作用。条件是符号化布尔量，不执行目标代码。
- 每个问题都要有同名 requirement，targets 必须含 must，直接目标的 refs 并集须逐字包含 anchors。observed 表示源码可见，risk 指待验证的影响，open 时在 open 数组写含问题 ID 的说明。verify 指明验证方法，运行证据另存。覆盖检查无法发现未列入问题清单的需求。
