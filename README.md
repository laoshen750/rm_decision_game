# DDS Decision Monitor — 独立运行的决策软件测试观察平台

**定位：** 不重建任何三维物理仿真、点云、避障和 Nav2；只从你现有 ROS2 项目**原生 DDS 订阅**状态，显示、存储与离线回放。Pygame 是独立 GUI 进程，ROS2 仿真及其算法继续按原来的方式运行。本工程**只读**，不发送运动控制、武器控制、导航目标或对抗策略指令。

## 1. DDS 解耦的准确含义

- `ros_interface.py` 通过 `rclpy` 创建 ROS2 Node + Executor，底层通过 `rmw` 使用 DDS（例如 Cyclone DDS / Fast DDS），**没有 rosbridge / WebSocket / JSON 协议网关**。
- 这叫“ROS2 原生 DDS 通信”，**不等同于**不依赖 ROS2 的“直接调用 CycloneDDS Python API 订阅裸 DDS Topic”。如果原项目使用 ROS2，优先前者，兼容 ROS2 类型支持、Topic 命名和 QoS。
- **独立进程、独立代码仓库**，但 `--live` 的运行机器必须装有与原工程兼容的 ROS2 环境及消息接口包；网络须支持 DDS 发现与通信。
- 原 ROS2 项目不必导入或调用本平台模块；只需已有可订阅的 Topic。自定义 `*.msg` 需要在平台环境安装相同的接口定义，并在适配层扩展 `get_message` 路径。

## 2. 目录

```text
main.py                 # UI 主线程 / 数据流编排
ros_interface.py        # 唯一 DDS/ROS2 适配模块（只订阅）
state_store.py          # 单线程归约器、事件队列消费、状态快照
models.py               # 通用只读状态结构
demo.py                 # 离线演示输入
ui.py                   # Pygame 地图、实体、诊断、BT 文本状态
storage.py              # 单写线程、SQLite WAL、运行记录与快照回放
config/platform.yaml    # Topic、QoS、地图范围、UI、数据库配置
tests/test_core.py      # 无需 ROS2/Pygame 的单元测试
requirements.txt        # 非 ROS 依赖
```

## 3. 安装与运行

推荐在 **Ubuntu + 与原工程一致的 ROS2 发行版** 运行实时订阅。Python >=3.10。

```bash
# 在项目根目录，离线模式不需要 ROS2
python3 -m pip install -r requirements.txt
python3 main.py --demo

# 核心测试无需 pygame / ROS2（仅用标准库）
python3 -m unittest discover -s tests -v
```

实时订阅（示例使用 ROS2 Humble；如果是 Jazzy/Kilted 换成对应目录）：

```bash
source /opt/ros/humble/setup.bash
# 如 Topic 使用自定义 msg，请额外 source 你原项目的 install/setup.bash
source /path/to/your_ros_ws/install/setup.bash

# 终端 A：启动你已有的仿真、导航、行为树
# 终端 B：在本工程中运行
python3 main.py --live
```

ROS2 推荐使用系统 Python 和 ROS2 所需包，避免混用不同版本的 Conda / venv 导致 `rclpy` 导入失败。GUI 与 ROS2 使用同一个已正确 source 的 Python 环境。

回放历史：

```bash
python3 main.py --replay 1
```

### UI 快捷键

- `SPACE`：暂停/继续接收并展示数据（暂停期间数据被丢弃，暂停不是冻结 ROS2 数据流）
- `R`：清除当前显示状态（演示 / 实时模式）
- `P`：进入最近一次已结束记录的快照回放
- `←` / `→`：回放上一帧 / 下一帧
- `HOME` / `END`：跳转到首帧 / 末帧
- `ESC`：退出

回放模式为**离线状态展示**，不会重新发布数据进入 ROS2，也不具备实时控制作用。

## 4. 通信配置

编辑 `config/platform.yaml`：

```yaml
ros:
  node_name: decision_test_monitor
  subscriptions:
    - topic: /robot_1/odom
      adapter: odometry
      type: nav_msgs/msg/Odometry
      entity: robot_1
      reliability: best_effort
      depth: 10
```

已经实现的 Adapter：

| adapter | ROS2 消息类型 | 归约事件 | 说明 |
|---|---|---|---|
| `odometry` | `nav_msgs/msg/Odometry` | `pose` | 取 `pose.pose`，x/y/yaw |
| `pose_stamped` | `geometry_msgs/msg/PoseStamped` | `pose` | 取 `pose`，x/y/yaw |
| `diagnostics` | `diagnostic_msgs/msg/DiagnosticArray` | `diagnostics` | 诊断名称、级别、文本 |
| `text` | `std_msgs/msg/String` | `bt_status` | 展示已有行为树日志/状态文本 |
| `clock` | `rosgraph_msgs/msg/Clock` | `clock` | 显示仿真时间（秒） |

**QoS 注意**：传感器或 odom 可能是 `best_effort`；诊断一般是 `reliable`。订阅端必须根据实际发布端设置兼容的 QoS，否则看不到消息。若没有实体位置 Topic，可以删掉对应配置。不要照抄不存在的 Topic。

支持的自定义消息：目前**没有自动解码任意自定义消息**。适配新类型时在 `ros_interface.py` 的 `TYPE_BY_ADAPTER` 与 `message_to_event()` 增加只读映射，并确保消息包可 import。不要把这些协议逻辑写进 UI 或 SQLite 模块。

## 5. 数据流与线程模型

```text
原项目仿真 / Nav2 / 行为树（独立 ROS2 进程）
              |
           DDS Topic
              |
    ROS2 Executor Thread
    ros_interface.py
              |
   Event（只包含基础类型）
              |
   bounded Queue[maxsize]
              |
     GUI Main Thread
   StateStore.apply()   <- 唯一实时状态写入者
       |          |
       v          v
 Pygame.draw   StorageWriter.offer(Event/Snapshot)
                        |
                bounded Writer Queue
                        |
                 SQLite Writer Thread
                 WAL + transactions
                        |
                    platform.db
                        |
                  offline Replay
```

- `StateStore` **仅在 GUI 主线程**执行归约；`ros_interface.py` 不直接访问 GUI 数据。
- `StateStore.snapshot()` 输出可序列化 `dict`，供渲染/写入/回放复用。
- `Event` 表示一条有效输入更新；`Snapshot` 表示某时刻完整状态。写入间隔由 `storage.snapshot_hz` 控制。
- `StorageWriter` 单独持有 SQLite 连接，采用 WAL，批量提交。主线程不执行 SQLite 写入。
- **两个队列都是有界的**；满时丢弃新数据并增加 `ROS drops` / `DB drops` 计数。平台更侧重观察与测试，不保证原始高频数据无损。要无损留存原始 ROS2 数据请在原工程另行执行 `ros2 bag record -s mcap ...`。
- 事件时间戳 `received_at` 是平台机器的墙钟时间；`sim_time` 由 `/clock` 提供，属于展示字段。由于两个时间基准不同，当前版本**没有实现跨进程严格因果排序**。

## 6. SQLite 数据结构

SQLite 文件：`data/platform.db`（可改配置）。

```sql
runs(id, name, started, ended)
events(id, run_id, ts, source, kind, payload)
snapshots(id, run_id, ts, revision, payload)
```

- `runs`：每次启动记录、开始与结束时间。
- `events`：归约成功的输入更新，payload 使用 JSON。
- `snapshots`：当前状态序列化后的 JSON；界面以此离线回放。
- 查询模式采用独立 SQLite 只读连接；持久化只通过独立写线程执行。
- 当前回放通过顺序读取全部快照到内存。大规模记录建议引入分页检索及按时间戳的索引。

### 数据完整性边界

SQLite 能保证已提交事务的一致性，但两个异步队列溢出、进程强制退出、磁盘空间不足均可能损失记录。UI 显示运行期间的丢弃计数。**此项目不是合规级/无损录制器。**

## 7. 地图坐标说明

将原三维仿真平台现有地图导出为一张俯视 PNG，填入 `map.image`。同时配置图像对应的 `x_min/x_max/y_min/y_max`（米）。渲染时默认：世界 x 向右、y 向上，图像顶部对应 `y_max`。必须确保与 Topic 中位置的 `frame_id` 使用同一个地图坐标系，且没有旋转/翻转；否则需要增加 TF 坐标转换或校准矩阵。

平台**不导入/运行 3D 模型，不做点云、碰撞、运动学计算**。

## 8. 代码验收与后续

```bash
python3 -m compileall -q .
python3 -m unittest discover -s tests -v
```

- 核心 Python 代码可以不依赖 ROS2 就进行单元测试。
- GUI 需要有 Pygame 可用的桌面/显示环境；在无图形环境可设置 `SDL_VIDEODRIVER=dummy` 做有限的启动烟雾测试。
- 完整 ROS2 实时集成还需要你实际 Topic 名称、发布端 QoS、自定义 msg 包和具体地图坐标。
- 不包含现场控制指令、自动导航命令、打击/交战决策策略的闭环执行。
