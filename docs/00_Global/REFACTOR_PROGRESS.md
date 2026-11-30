# 重构进度跟踪（REFACTOR_PROGRESS）

> 状态图例：`已完成` ｜ `待执行` ｜ `进行中`
> 本文件记录“架构降熵重构”6 个波次的任务池与验收标准，作为后续各波唯一的进度事实源。

## 总览

| 波次 | 主题 | 状态 | 关键产物 |
| --- | --- | --- | --- |
| Wave 0 | 测试基线清零、实验脚本清理与架构决策建档 | 已完成 | 3 个独立 commit、本文件、ADR-001 |
| Wave 1 | 退役遗留 Web 与旧部署栈 | 待执行 | 待定 |
| Wave 2 | 取消单目视觉导航避障 | 待执行 | 待定 |
| Wave 3 | 单一语言极简原则落地 | 待执行 | 待定 |
| Wave 4 | 模块去重与配置单一真源 | 待执行 | 待定 |
| Wave 5 | 文档 / CI 收口与发布校验 | 待执行 | 待定 |

## Wave 0 — 测试基线清零、实验脚本清理与架构决策建档（已完成）

**范围**：仅测试卫生、0 引用实验脚本、重复杂项清理与基线清零；本波次不动生产功能代码与 `deploy/systemd/`（留待 Wave 1）。

**产出（分批独立 commit）**

- `chore(w0): remove unreferenced eval scripts, obsolete depth probes, and duplicate files`
  - 删除 `deploy/test/eval_*.py`（20 个一次性 KWS/VAD 调参脚本，保留 3 个正式测试）
  - 删除 `output/wp4-depth-static-20261128/`（4 个废弃单目深度探针脚本）
  - 删除重复 `Master/Web-Next/HANDOVER.md`（其独有的旧/异地 LAN IP 信息已合并入 `docs/Web/HANDOVER.md`）
  - 删除重复顶层 `Master/ROS/ros2_ws/src/scripts/qos_four_scenario_check.py`（保留包内版本 `opi_robot/scripts/`）
- `test(w0): eliminate dead external-path tests and burn down ros2 test baseline to zero`
  - 类别 A（外部失联路径死测试）删除见下节明细
  - 类别 B（仓内逻辑但断言过时）修复见下节明细
  - `.github/ros2-test-baseline.txt` 清零（0 条豁免）
- `docs(w0): add refactor progress tracker and ADR-001 architectural decisions`
  - 新增本文件与 `ADR-001_SIMPLIFICATION_AND_RETIREMENT.md`

**类别 A（删除的外部路径死测试）**

- `Master/ROS/ros2_ws/src/opi_robot/test/test_deploy_script.py`（整文件，依赖仓库外 `deploy_stage1.sh`）
- `Master/ROS/ros2_ws/src/c50c_uart3/test/test_chassis_cmd/test_baseline_contract.py`（整文件，依赖 `baseline-src/` 外部基线树）
- `Master/ROS/ros2_ws/src/c50c_uart3/test/test_chassis_cmd/test_ros_baseline_chain.py::test_model_source_hashes_match_recorded_firmware`（依赖 `2026-11-08-50pct-migrate/` 外部树）
- `Master/ROS/ros2_ws/src/c50c_odom/test/test_odom_replay.py` 中 3 条依赖 `raw-data/*.jsonl` 的回放用例
- `Master/ROS/ros2_ws/src/opi_robot/test/test_qos_check_script.py::TestFourScenarioScript::test_copy_matches`（比较对象为已按决策删除的重复副本）

**类别 B（修复的过时断言）**

- `test_odom_replay.py`：组帧由旧 24 字节改为现役 50 字节状态帧
- `test_node_baseline_wiring.py`：`_status_frame` 改 50 字节；订阅数断言 3 -> 6；补 `_publish_ultrasonic` / `_publish_safety_from_status` 桩与 `_guard_wiring` 属性
- `test_chassis_cmd/test_rw_chain.py`：经 `firmware_harness/fw_v3_harness.py` 更新 `protocol_v3.h` 记录哈希至当前值

**验收标准**

- [x] `deploy/test/eval_*.py`、`output/wp4-depth-static-20261128/`、重复 HANDOVER、重复 qos 脚本经 `rg` 二次确认 0 引用后删除
- [x] `.github/ros2-test-baseline.txt` 豁免条目 0 条
- [x] 类别 A 死测试删除、类别 B 断言对齐现役 50 字节协议与现役接线
- [x] `scripts/check_encoding.py` 全仓通过（UTF-8 无 BOM + LF）
- [x] `deploy/test`、`Master/Gateway/tests`、`Master/OTA/tests` 通过
- [x] ROS 单元测试：`c50c_odom`、`c50c_uart3` 全绿；`opi_robot` 基线相关用例全绿
- [ ] 合并 `main` 前人工确认（本波次完成后暂停，等待确认）

## Wave 1 — 退役遗留 Web 与旧部署栈（待执行）

**范围**：清理 `Master/Web/opi_robot/`、`opi_robot/web_node/`、旧 `c50c-*` systemd 单元与旧部署脚本；处理 `deploy/systemd/`。

**验收标准（草案，待细化）**

- 上述遗留目录与旧部署单元全部删除，`rg` 无残留引用
- 现役 Web-Next 与部署链路不受影响，CI 六个 job 全绿
- `deploy/systemd/` 旧单元清理、新单元单一真源
- 回退/历史说明归档到 `docs/`

## Wave 2 — 取消单目视觉导航避障（待执行）

**范围**：移除 `iir_navigation_vision` 包、单目深度探针与相关 launch/config/依赖；摄像头仅保留实时视频监控与纯抓拍。

**验收标准（草案，待细化）**

- `colcon` 构建不再包含单目导航相关包
- 无单目导航 launch/配置/依赖残留
- 摄像头职责收敛为实时视频 + 纯抓拍，相关文档同步更新

## Wave 3 — 单一语言极简原则落地（待执行）

**范围**：合并可归一的多语言胶水层（如 Web 桥接 shim、跨语言脚本），同一功能只保留一种语言的实现。

**验收标准（草案，待细化）**

- 新增/变更功能不再引入多语言胶水层
- 既有冗余胶水层收敛，无重复功能实现

## Wave 4 — 模块去重与配置单一真源（待执行）

**范围**：清理重复脚本/配置，建立单一真源（推广本次已合并的 qos 脚本副本模式）。

**验收标准（草案，待细化）**

- `rg`/`diff` 无重复实现文件
- 关键配置单一来源，文档指向唯一真源

## Wave 5 — 文档 / CI 收口与发布校验（待执行）

**范围**：文档去重、CI 精简与加固、发布前全量校验。

**验收标准（草案，待细化）**

- `docs/` 无重复文档，交叉引用有效
- CI 六个 job 全绿，`ros2-test-baseline.txt` 维持 0 条豁免
- 发布/回退手册与 ADR 归档完整