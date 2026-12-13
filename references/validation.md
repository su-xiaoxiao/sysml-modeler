# 验收与比较

## 分层验收

1. 在 Skill 目录执行 `python scripts/test_model.py`。测试在临时目录中构建夹具，Git 快照测试使用本地 Git。无需连接 SysON。
2. model.py --check 重新扫描来源，验证 inventory 摘要、各元素引用文件的 SHA-256、根目录及提交、问题清单和确定性输出。若同一行内容变化也会失败。锁用于一致性检查，不能证明篡改者没有同时重写锁和证据。扫描器或 Python AST 版本改变后可能需要重新建基线。
3. 结构校验限于本工具生成的子集。检查问题覆盖、类型、端口方向、连接端点、状态对象、触发、动作和验证目标。--strict 拒绝标为 open 的问题，risk 仍须单独列出。编译和范围检查无法证明代码解释正确。
4. syson.py 适配本地 GraphQL /api/graphql/upload 和 Systems Modeling REST 接口。检查 syson.json 的上传类型、reportStatus、readback、mismatch、cleanup。错误报告会中止，警告和未知非空报告要求人工复核且不会静默通过。比较 SysON 实际回读与 expected.json，包括职责文档、端口类型及共轭、连接端点、动作顺序、迁移源目标、事件、条件引用和需求验证关系。保留 elements.json.gz 原始对象和 readback.json 规范化结果。仅对本次项目 ID 操作。服务版本不支持回读时注明只完成的部分，勿将旧结果算作本次成功。
5. 图形视图、仿真、业务代码执行需单独验证。模型包含符号化条件和逻辑接口，SysON 接受不证明实际程序路径可达。

离线复核用 `python scripts/replay.py OUT`。它从已保存的 REST 数据重新解析模型，检查文件哈希和语义关系，不连接服务，也不重新扫描源码。配合 model.py --check 检查来源。若导入失败，先看本轮 syson.json，勿使用先前同名的 readback.json 认定成功。

## 变更

比较时 refs 和 anchors 只归 evidence，迁移列在 evidenceRelocated，命中的内容变化文件见各证据项 changedFiles.refs 或 changedFiles.anchors。must、targets、expose 和同一结果类别中的 requiredPaths 按集合比较，via 与 steps 保留执行顺序。问题可由 anchors 直接命中，也可经 must 或 requiredPaths 从模型元素间接传递。已直接命中或已有语义差异的问题不再重复列在 dependent。

sources.py 先按证据重编译核对 model.sysml、coverage.json、expected.json、open.md 和生成时的 projection.sha256，旧版未保存摘要时按投影内容复核。过期产物导致非零退出，需重新生成，勿沿用旧 diff 文件。categories 给出 structure、interface、behavior、policy、wording、evidence 六类，按字段划分，可同时出现。note 归入文案，若涉及策略改变，应同步更新 policy、guard 或动作路径。semantic 保留旧接口的非 refs 变化全集，包含文案。

以同一逻辑输入 ID 和相对路径建立两版。sources.py 的 semantic 按组名和稳定 ID 比较非 refs 字段，evidenceRelocated 单列证据移动。changedFiles 是清单里的内容哈希差异。direct 为所引文件变化的元素，粒度为文件，可能包含无关行。dependent 通过部件归属、连接端点、状态和问题目标扩散，仅作复核候选。代码符号改名或路径移动时由宿主回读调用方并确认是否同一职责。只传一个固定提交时仍读取该提交，比较到工作区需另建 live 基线。新文件没有旧证据绑定，要单独审查。

若源码改变，先保存影响报告，在新目录重新扫描、回读受影响业务链并建立新锁。不要通过替换哈希来消除失败。区分仅行号变化、实现变化、业务职责变化、配置可达性和运行结果。

## SysON 持久项目

--keep NAME 在本机创建新项目并保留。回读通过后将项目 ID、上下文、模型哈希、元素摘要和图形元数据写入 persistent.json。发生异常时先看 syson.json，持久模式不自动删除项目。不得在旧输出目录运行新版本生成。用 --previous BEFORE 时先验证旧投影，再只读比较旧项目与快照，将差异写入新目录 impact.json，创建独立项目并再次检查旧项目是否在此期间改变。previous.drift 提醒旧项目已有变化。人工内容不会自动复制或合并，图形布局微调也可能不改变元数据。若需要迁移人工内容，应由建模者单独审查。该流程不对原项目做原地补丁。

views 按部件定义生成 SysML GeneralView，读取 MembershipExpose 的实际目标，用当前项目的 editingContextId 查询可用描述并创建对应 Diagram，核对其 ID 和名称。图形创建记录见 syson.json 的 views。REST 导出反映创建图形前的导入模型，图形布局和节点可见性需另验。
