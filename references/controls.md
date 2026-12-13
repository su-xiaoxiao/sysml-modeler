# 动作控制建模与反例

依据 [OMG SysML 2.0 Part 1](https://www.omg.org/spec/SysML/2.0/Language/PDF) §7.17、§8.3.17、§8.4.13，控制节点语义见正文第 424–428 页。后文的投影限制仅适用于本工具。

## 先定义一次发生

- 写清触发者、实例键、批次和单项、一次尝试、完成条件与禁止副作用。不同对象走不同路径不能证明单个对象分叉。起止只在已知作用域内引用标准库或建终止动作。无出边不等于成功。
- 正向从需求、场景和决定记录列举允许与禁止的轨迹，写验收反例。逆向沿调用、条件、提前返回、异常、去重键、调度和等待点复核代码与断言。证据不足时保留缺口，静态线索不保证实际执行。对照时保留旧关系到新路径的映射。
- 把计算结果的动作与依据结果作选择的控制点分开。仅约束先后用 succession，独立可选约束可用条件接续。持续状态与事件用状态迁移，消息和载荷用实际发送、接收或流。每个多入、多出点记录选择构造或保留原义的理由，禁止按度数、名称、排版或配额补节点。

| 同一实例的语义 | 文本与元类 | 检查 |
|---|---|---|
| 每次恰选一条后继 | decide · DecisionNode | 至多一入，出接续目标端 0..1。确定性策略核查守卫互斥、覆盖和可达，优先复用同一判定及其否定。 |
| 来自替代路径的任一路继续 | merge · MergeNode | 至多一出，入接续源端 0..1。核查替代路径互斥，不能当作去重或等待。 |
| 每个后继都有执行义务 | fork · ForkNode | 至多一入，出接续目标端 1..1。执行顺序另看约束。循环、异步投递、多线程能力均不足以证明分叉。 |
| 所有前驱完成才放行 | join · JoinNode | 至多一出，入接续源端 1..1。核对同一关联键、迟到、失败与取消。任一完成即可继续时不能用汇合。 |

控制点不必配对。选择可分别结束，分叉可各自完成。检查两个守卫同时真、同时假、同一输入重复尝试、一个并行前驱迟到时的行为。不要把 互斥路径接到必须等齐的 join。

## 受控投影

以下是 projection4 的 nodes 片段。条件属性放在路由动作的直接外层装配，控制点和关联接续同属该动作，引用使用完整路径。

```json
{
  "Process":{"kind":"package"},
  "Process.valid":{"kind":"attr","type":"Boolean"},
  "Process.route":{"kind":"action"},
  "Process.route.inspect":{"kind":"action"},
  "Process.route.choice":{"kind":"decision","doc":"一次检查只选一种处置。"},
  "Process.route.allow":{"kind":"action"},
  "Process.route.deny":{"kind":"action"},
  "Process.route.checked":{"kind":"succession","ends":["Process.route.inspect","Process.route.choice"]},
  "Process.route.yes":{"kind":"guard","ends":["Process.route.choice","Process.route.allow"],"expr":"Process.valid"},
  "Process.route.no":{"kind":"guard","ends":["Process.route.choice","Process.route.deny"],"expr":["==","Process.valid",false]}
}
```

- 合并用 merge，分叉用 fork，汇合用 join。普通接续回读为 SuccessionAsUsage，条件接续为 TransitionUsage，内部匿名接续不重复计数。
- 本投影要求选择、分叉至少两出，合并、汇合至少两入。分叉的出边与汇合的入边用无条件接续，分别连接不同对象。该子集不接受重复端点表示多次义务。确定性选择的每条出边用 guard。穷举每个决策的至多 12 个独立布尔量，拒绝重叠、空缺和死分支。局部真值不能证明跨决策可达。受约束的可达域、非确定选择或更大的表达式改用原生模型并附专项检查。避免为了通过检查虚构出口。
- semantic4 的 paths 按顺序列出动作、decision 和 merge。线性路径无法验证并发，需以实例标识、各支执行次数和等待点的独立事件记录复核。没有记录就列为未验证。
- 比对预期、SysON REST 和图形三层。核实元类、所有者、端点、守卫树、跨视图身份与反例。端点多重性仅有隐式表示时记录工具限制。

## SysON 可见性复核

导出当前项目检查每个目标视图。即使 REST 已回读到元类，General View 中的控制点仍可能带有 Hidden 修饰符，关联线也可能连带隐藏。对需要呈现这些对象的交付图，以语义 ID 比对节点、端口、边及方向，检查 state 与 modifiers。仅在新建的交付副本中恢复确认需要的可见性，保留控制点的原生图标、身份和端点，再次导出核验。不要修改原图或用普通动作代替控制点。
