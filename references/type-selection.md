# 按问题选择构造

适用于正向、逆向和差异评审。先读现有的 [构造决策](decisions.md)，遇到相近构造时按下面的判据查找。章节指 [SysML 2.0 第 1 部分](https://www.omg.org/spec/SysML/2.0/Language/PDF)，底层关系见 [KerML 1.0](https://www.omg.org/spec/KerML/1.0)。菜单是工具能力清单，不能充当规范。下面是选型指南，涉及具体合法性时查第 8 章及规则快照。

## 先说明这次决定

记录「要回答的问题、上下文与所有者、拟用构造及角色、端点与数量、依据、最相近的替代构造及排除理由」。正向用约定、需求、设计决策或待验证假设，逆向用声明、装配位置、配置、分支、运行记录和测试。缺少判别事实时保留候选，说明什么新证据能改变选择。不要从菜单里逐项挑选来凑覆盖率。

下文的 `XDefinition / XUsage` 在每一组都按两步判定。系统内需要独立命名和治理一类事物的共同契约时建定义。要表达此处的一次角色、出现、连接、数量、方向、约束或绑定时建用法。用法可引用同一份定义，允许先建没有显式自定义类型的用法。不要为每个实例配一份定义。已有专用子类时优先专用构造，裸 Definition、Usage 仅在确实需要通用概念且工具支持时使用。

## 边界、复用和视图（§7.5–7.6、7.26–7.27）

| 类型或角色 | 使用判据和反例 |
| --- | --- |
| Package、LibraryPackage | 前者给一组主张提供命名与组织边界，后者表达模型库语义。需要运行时组成时另建部件。一个叫 library 的源码目录不足以判定库包。 |
| NamespaceImport、MembershipImport | 需要在本命名空间解析别处的成员时，分别考虑导入范围或指定成员。限定名已足够时无需再导入，导入不转移所有权。 |
| NamespaceExpose、MembershipExpose | 由视图选择一组可见成员或一个特定成员。展示包、展示包内成员、浏览器里临时展开包是三件事。 |
| OwningMembership、FeatureMembership | 前者让命名空间拥有成员，后者为类型拥有的特征建立角色。通常由语法和编辑器生成。不要把树中间节点当成额外系统部件。 |
| ViewpointDefinition / ViewpointUsage、ViewDefinition / ViewUsage、RenderingDefinition / RenderingUsage | 依次用于读者关切和构建约定、选取实际模型内容、规定呈现方法。调整坐标、缩放或分组一般只改编辑器设置。 |
| MetadataDefinition / MetadataUsage、Documentation、Comment、TextualRepresentation | 要检索或验证有类型的附加字段时定义并应用元数据。描述元素本意用文档，旁注用评论，保留特定语言下的文本表示用文本表示。不可将验证结果只写成可随意变化的标签。 |

## 结构、交互和关系（§7.7–7.16）

| 类型或角色 | 使用判据和反例 |
| --- | --- |
| AttributeDefinition / AttributeUsage、EnumerationDefinition / EnumerationUsage | 属性表示值和度量。值域有限并且各个值有稳定名称时使用枚举及其取值。值之间有触发、停留和迁移规则时再建状态。LiteralBoolean、LiteralInteger、LiteralRational、LiteralString 是表达式中的字面值，LiteralInfinity 表示无限值，不能拿未知数量充当无限。 |
| OccurrenceDefinition / OccurrenceUsage、EventOccurrenceUsage | 需要描述随时间存在的事物时考虑发生体。以另一发生体的一次事件出现来观察它时考虑事件发生。Snapshot 关注一个时点，Timeslice 关注一段时间，二者是时间范围的角色。 |
| ItemDefinition / ItemUsage、PartDefinition / PartUsage、ReferenceUsage | 要跟踪有身份的对象或载荷时用项。承担系统组成和运行职责时用部件。引用已存在对象且不主张组合所有权时使用引用。收到一个订单并不说明处理者拥有它的生命周期。 |
| PortDefinition / PortUsage、ConjugatedPortDefinition | 对外可识别的交互点及其方向契约。核对端口所在的主体、入出方向与特征类型。共轭定义来自原端口定义，优先使用其共轭形式，避免手工复制。In、Out、Inout 是方向修饰。双向通道不保证所有特征都是双向的。 |
| ConnectionDefinition / ConnectionUsage、InterfaceDefinition / InterfaceUsage | 确认端点之间存在结构连接时建连接。已确定协作双方的端口及契约时可建接口。仅发现函数调用先记录调用或依赖。一个源码 interface 可能只定义编程语言类型。 |
| FlowDefinition / FlowUsage、SuccessionFlowUsage、SuccessionAsUsage | 有可辨认的传递对象、来源和去向时建流。需要同时表达传递与先后才用接续流。只有控制顺序时用接续。追踪读取和写入的究竟是不是同一份对象。 |
| BindingConnectorAsUsage、Dependency | 同值约束用绑定。一个元素的理解或变更依赖另一元素时，从客户指向供应者建依赖。赋值是动作，依赖也不证明有数据传输。 |
| AllocationDefinition / AllocationUsage | 明确两个模型域之间的映射，例如行为分配给执行部件。分配方向取决于所定义的角色。v4 采用动作到部件这一子集。 |
| FeatureTyping、Subclassification、Subsetting、Redefinition、ReferenceSubsetting | 分别说明特征由什么类型约束、分类器如何专门化、取值集合的包含、特定上下文替换继承特征、引用特征指向哪个被引用特征。相同名字或调用顺序都不足以证明这些关系。 |

## 行为和条件（§7.17–7.20）

| 类型或角色 | 使用判据和反例 |
| --- | --- |
| ActionDefinition / ActionUsage、PerformActionUsage | 可描述启动条件、执行及结果时建动作。特定主体执行某动作时表达执行角色。执行、分配、源代码调用可以有不同依据。 |
| AcceptActionUsage、SendActionUsage、AssignmentActionUsage、TerminateActionUsage | 依次表示接受事件、发送载荷、修改特征值、显式终止。普通函数返回不自动表示终止其所属系统。 |
| IfActionUsage、ForLoopActionUsage、WhileLoopActionUsage | 有明确结构化分支体、按集合迭代、按条件循环时分别使用。重试需核对退出、上限和异常路径。若要突出跨分支的汇合或同步，再建明确的控制图。 |
| DecisionNode、MergeNode、ForkNode、JoinNode | 分别表达选择、替代路径合流、并发分发、同步等待。要知道等待哪些到达，不能凭分支数判断。节点的所属类型必须为动作定义、动作用法或其子类。详见 [控制节点](controls.md)。 |
| StateDefinition / StateUsage、ExhibitStateUsage、TransitionUsage | 可持续的条件用状态，某个主体呈现的状态用展示角色，因触发和守卫从源到目标的变化用迁移。并行区域需要可同时成立的依据。状态机内部的进入、期间、退出行为要说明各自角色。 |
| CalculationDefinition / CalculationUsage、ConstraintDefinition / ConstraintUsage、AssertConstraintUsage | 先问要得到一个结果、描述真假条件，还是在当前情境断言条件成立。条件本身不等于利益相关方要求，断言不等于实测通过。 |

## 需求、场景和验证（§7.21–7.25）

| 类型或角色 | 使用判据和反例 |
| --- | --- |
| ConcernDefinition / ConcernUsage、RequirementDefinition / RequirementUsage | 需要跟踪的关切用 Concern。要对主体施加可检验义务时用 Requirement，分清假设和要求。逆向只有实际行为时保留待确认来源。 |
| SubjectMembership、ActorMembership、StakeholderMembership、FramedConcernMembership | 分别表示讨论主体、交互参与者、利益相关方、需求所涉及的关切。先选角色再定成员类型。需求或案例至多一个直接主题，已有主题时检查是否应引用现有主体。 |
| RequirementConstraintMembership、SatisfyRequirementUsage | 明确条件在需求中的假设或义务角色。设计方主张某元素满足某要求时用满足关系并标记依据，独立验证仍要给出方法和证据。 |
| CaseDefinition / CaseUsage、ObjectiveMembership | 有主体、目标及求解或评判过程时考虑案例。已知目的时优先选专门子类。案例的目标用目标成员表达，一般性的待办项不构成案例目标。 |
| UseCaseDefinition / UseCaseUsage、IncludeUseCaseUsage | 交互给参与者带来可观察收益时建用例，复用另一用例的行为时用包含角色。内部调用或共用工具类不足以判定包含。 |
| AnalysisCaseDefinition / AnalysisCaseUsage、VerificationCaseDefinition / VerificationCaseUsage、RequirementVerificationMembership | 关于假设、方案或性能的问题用分析案例。按验收判据检验指定要求用验证案例，经目标中的验证成员标注被验要求。没有运行记录时报告计划或缺口。 |

## 示例与检查

同一个“温度上限”可以是装置的属性、判断表达式中的比较值、要求中的允许阈值，或试验中的输入。先问是在描述配置、条件、义务还是试验，再决定是否需要多个对象，以及如何引用同一事实。

- `python S/model_rules.py DecisionNode --owner Package` 会报告归属不成立。改为 ActionDefinition 可通过这一项检查，仍需检查控制路径。
- `python S/model_rules.py InterfaceUsage --ends PortUsage PortUsage` 只检查已解析的直接语义端点，不替代方向、类型兼容和角色绑定检查。引用字段三元组为目标类型、下界、上界，-1 表示无上界。
- 脚本使用随 Skill 分发的规则快照。它包含本版 SysON 的类继承和引用属性，以及选定的归属、端点和数量限制。空结果只说明这些检查未发现冲突。没有相应构造的 v4 输入应改用原生 SysML 并回读，不要用一般依赖偷换含义。
- 维护时在可信的本地 SysON 源码检出上运行 `python S/sync_rules.py SYSON_REPO` 核对两份快照。修改规则或升级元模型并评审后用同一命令加 `--write` 同步。日常建模不要求安装 SysON、源仓库或特定服务。
