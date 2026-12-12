# 10–12 分钟演示视频脚本

## 录制前

```powershell
python scripts/run_all_checks.py
python scripts/run_stage8_demo.py
```

准备窗口：

- 终端；
- `docs/ARCHITECTURE.md`；
- `experiments/evidence/2026-12-09/demo/SUMMARY.md`；
- `experiments/evidence/2026-12-09/demo/diff.patch`；
- `experiments/evidence/2026-12-12/stage9/aggregated.csv`；
- 四张 Stage 9 SVG 图。

## 时间线

### 0:00–1:00 项目定位

说明 AegisRT 不是聊天应用，而是管理 Agent 生命周期、进程、上下文、IPC、checkpoint 和 cgroup 的 Runtime。

### 1:00–2:30 架构

展示：

```text
agentctl -> Runtime -> Worker -> MockLLM/tools
```

强调 Runtime 唯一写任务状态，Worker 返回结构化结果。

### 2:30–4:00 DAG 与调度

运行或展示 `agentctl run-all` 的 DAG 示例，说明：

- 依赖满足才 READY；
- 关键路径、prefix、priority、arrival 排序；
- 失败传递 BLOCKED。

### 4:00–5:30 上下文与 IPC

展示 context stats 与 mailbox 测试：

- SHA-256 block ID；
- zlib；
- fork 复制引用；
- unacked replay 和 dedupe。

### 5:30–7:30 checkpoint 与副作用

展示恢复实验：

```text
kill_at_step=3
resumed_from=2
steps_executed=2
checkpoint_step=4
```

展示 effect journal 防重复工具调用。

### 7:30–9:00 cgroup OOM

展示 openEuler 证据：

- `memory.max=64M`；
- OOM 任务 `FAILED`；
- 健康 Agent `SUCCEEDED`；
- `oom_kill=1`；
- 残留 cgroup 为 0。

### 9:00–11:00 完整代码审查 Demo

运行：

```powershell
python scripts/run_stage8_demo.py
```

展示：

- Planner；
- 四个 Reviewer 并发；
- Fixer 补丁；
- Tester 真实测试；
- Reporter；
- Reviewer crash 后 8/8 成功；
- 两次 digest 一致。

### 11:00–12:00 实验结论和限制

展示：

- 并发中位数加速比约 3.19x；
- checkpoint 只重跑 2 步；
- cgroup 5/5 隔离；
- CriticalPath 调度收益很小，作为负结果说明。

## 录制检查

- 视频覆盖 DAG、上下文、恢复、OOM 和应用；
- 不展示密码、私钥或个人 token；
- 命令与仓库当前版本一致；
- 录制完成后保存文件名、日期、机器和 commit hash。
