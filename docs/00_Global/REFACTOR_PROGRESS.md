# 重构进度跟踪（REFACTOR_PROGRESS）

> 状态图例：`已完成` ｜ `待执行` ｜ `进行中`
> 本文件记录“架构降熵重构”6 个波次的任务池与验收标准，作为后续各波唯一的进度事实源。

## 总览

| 波次 | 主题 | 状态 | 关键产物 |
| --- | --- | --- | --- |
| Wave 0 | 测试基线清零、实验脚本清理与架构决策建档 | 已完成 | 4 个 commit（含返工）、本文件、ADR-001；已合入 `main` `e5842fa` |
| Wave 1 | systemd 归一、单目导航退役与遗留 Web 退役 | 已完成 | 5 个 commit（4 个重构 + 1 个测试对齐） |
| Wave 2 | 取消单目视觉导航避障 | 已完成（并入 Wave 1） | 见 Wave 1 `278156d` |
| Wave 3 | 单一语言极简原则落地 | 待执行 | 待定 |
| Wave 4 | 模块去重与配置单一真源 | 待执行 | 待定 |
| Wave 5 | 文档 / CI 收口与发布校验 | 待执行 | 待定 |

## Wave 0 — 测试基线清零、实验脚本清理与架构决策建档（已完成）

**范围**：仅测试卫生、0 引用实验脚本、重复杂项清理与基线清零；不动生产功能代码与 `deploy/systemd/`。

**产出（分批独立 commit）**

- `969d63b chore(w0): remove unreferenced eval scripts, obsolete depth probes, and duplicate files`
- `5aab4a4 test(w0): eliminate dead external-path tests and burn down ros2 test baseline to zero`
- `f0be0e3 docs(w0): add refactor progress tracker and ADR-001 architectural decisions`
- `e5842fa test(w0): fix ros2 test pollution and remove external-firmware harness leaks`（docker 权威验证后的返工：删除硬编码宿主机路径 harness、修复 rclpy 隔离等）

**验收标准**

- [x] `deploy/test/eval_*.py`、`output/wp4-depth-static-20261128/`、重复 HANDOVER、重复 qos 脚本经 `rg` 确认 0 引用后删除
- [x] `.github/ros2-test-baseline.txt` 豁免条目 0 条
- [x] 类别 A 死测试删除、类别 B 断言对齐现役 50 字节协议与现役接线
- [x] `scripts/check_encoding.py` 全仓通过（UTF-8 无 BOM + LF）
- [x] `deploy/test`、`Master/Gateway/tests`、`Master/OTA/tests` 通过
- [x] docker（`c50c-humble` + `colcon`）验证 ROS 全包 0 失败
- [x] 已合入并推送 `main`（`origin/main` = `e5842fa`）

## Wave 1 — systemd 归一、单目导航退役与遗留 Web 退役（已完成）

**范围**：三套 systemd 归一与端口/路由 SSOT；退役单目视觉导航避障；退役双份遗留 Web 控制台。遵守 ADR-001 与实机红线。

**产出（分批独立 commit）**

- `827c253 refactor(w1): unify systemd units under deploy/ and enforce port map SSOT`
  - `iir-rknpu-dbgperm.service` 迁入 `deploy/systemd/`（系统级单元，`install.sh` 用户单元安装循环跳过它）
  - 删除 `Master/ROS/systemd/`（整目录）与 `Master/Web-Next/deploy/c50c-web-*.service`
  - 修复 `deploy/PORT_MAP.md`（断行、OTA `8090`、`/media/*`）；新增 Caddyfile / PORT_MAP / 各服务默认端口三方一致性契约测试
- `278156d refactor(w1): retire monocular vision navigation package and vision costmap layer`
  - 删除 `Master/ROS/ros2_ws/src/iir_navigation_vision/` 整包
  - 删除 `vision_obstacle_layer`（`.hpp/.cpp/vision_layer_probe.cpp/costmap_plugins.xml`）及 CMake 目标
  - 清理 `nav2_params_20261120.yaml`、`robot.launch.py`、`run-nav.sh`、`install.sh`、`ci.yml`、README 中 vision 引用
  - `test_costmap_sensors.py` 仅保留 lidar / ultrasonic 两条用例
- `71d7f71 refactor(w1): retire legacy Master/Web and opi_robot/web_node copies`
  - 删除 `Master/Web/` 与 `Master/ROS/ros2_ws/src/opi_robot/opi_robot/web_node/`
  - `inspection_capture.py` 迁至 `Master/Web-Next/deploy/`，`ros_bridge_shim.py` 改为同目录导入（保生产抓拍钩子）
  - `web_node.sensors` 纯逻辑剥离为现役 `opi_robot/sensors.py`，`real_ros_diag_check.py` 改用现役模块，并新增 `test_sensors.py`
  - 清理 `setup.py`、`robot.launch.py`、`run-nav.sh` 的 `web_debug` 入口/参数；清理 `params.yaml` `web_node` 段并删除 `wp3_charging.yaml`
  - 删除 ~20 个纯 Web 测试文件；裁剪 `test_qos / test_chassis_status / test_diagnostic_level / test_entrypoints / test_interface_contract / test_motion_gate / test_ros_isolation` 中的 Web 片段；删除 `c50c_uart3/test/test_chassis_diagnostics.py`（Web 专属）
- `5540c55 test(w1): align run-nav deployment test with vision retirement`
- `docs(w1): update refactor progress after Wave 1 completion`（本次文档提交）

**删减统计**（相对 Wave 0 `e5842fa`，不含本进度文档）：**105 files changed, +162 / −25739**。

**验收标准**

- [x] 旧 systemd 栈与旧 Web 单元删除；`deploy/systemd/` 成为单一单元目录
- [x] `PORT_MAP.md` / `Caddyfile` / 服务默认端口三方一致（新增契约单测通过）
- [x] `iir_navigation_vision` 与 `vision_obstacle_layer` 全仓代码/CI/部署引用清零
- [x] `Master/Web/` 与 `opi_robot/web_node/` 删除；现役 `lidar_node/fusion_node/cam_node/qos.py/chassis_status.py/diagnostic_level.py` 及其测试保留
- [x] 生产 `ros_bridge_shim.py` 的 `inspection_capture` 依赖已剥离，未被删除
- [x] docker `colcon build`：7 包成功；`colcon test-result`：**1469 tests, 0 errors, 0 failures, 4 skipped**
- [x] `compare_ros2_tests.py`：**1466 tests, skip 4, 基线内失败 0, 新增失败 0**
- [x] `scripts/check_encoding.py`：全仓通过（UTF-8 无 BOM + LF）
- [x] `deploy/test`：48 passed, 1 skipped；`Master/Gateway/tests`：39 passed；`Master/OTA/tests`：120 passed
- [x] `Master/Web-Next`：`node --check` 10 个 JS 全部通过
- [ ] 合并 `main` 前人工确认（本波次完成后暂停，等待确认）
- 备注：`Master/Web-Next` Rust `cargo test` 有 3 个既有失败（`test_api_auth_verify_enforces_token`、`ros::tests::test_nav_result_patrol_advance_and_fail_lock`、`ros::tests::test_patrol_status_ota_contract_and_nav_readiness`）；`Master/Web-Next/src` 相对 `e5842fa` 无改动，属既有问题，不在本波次范围。

## Wave 2 — 取消单目视觉导航避障（已完成，并入 Wave 1）

**说明**：单目视觉导航避障退役已在 Wave 1 `278156d` 完成（删除 `iir_navigation_vision` 与 `vision_layer`，摄像头仅保留视频监控与纯抓拍）。原 Wave 2 验收项已由 Wave 1 覆盖；本波次不再单独执行。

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