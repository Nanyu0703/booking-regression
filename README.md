# 预约系统的状态回归检查器

预约接口返回 HTTP 200，名额仍然可能算错。这个项目通过 HTTP 重放一组多步预约场景，在每次操作后查询服务状态，同时检查响应、预约名单和名额规则。遇到回归时，终端报告会显示实际操作、HTTP 响应、状态快照及断言差异。

## 本地运行

在包含本 README 的目录中运行。需要 Python 3.7 或更新版本，全部使用标准库。检查器会在运行期间启动使用随机端口的本地模拟服务。

```sh
python -m booking_regression
python -m booking_regression --profile duplicate-cancel
python -m unittest discover -s tests -v
```

正常版本应显示 `4 passed, 0 failed`，退出码为 `0`。预置错误版本应显示 `3 passed, 1 failed`，退出码为 `1`。`unittest` 会验证每种预置错误是否在预期的场景触发正确的断言。

## 演示

先跑正常版本，再用 `--profile duplicate-cancel` 重放相同场景。容量为 1 时，Alice 预约后取消，名额恢复到 1。第二次取消仍返回预期的 `HTTP 200 already_cancelled`，查询却显示剩余名额变成了 2。

```text
  3. cancel(alice) -> HTTP 200 already_cancelled
     state: capacity=1, remaining=2, active_users=[]
  remaining-within-capacity: expected '<= 1', observed 2
  Shortest replay from this scenario:
  1. cancel(alice) -> HTTP 200 already_cancelled
     state: capacity=1, remaining=2, active_users=[]
  remaining-within-capacity: expected '<= 1', observed 2
```

最短重放说明，即使从未预约，取消也会错误地增加名额。原始三步序列保留了用户场景，单步重放则缩小了排查范围。

| 运行配置 | 预期现象 |
| --- | --- |
| `healthy` | 四个场景通过，包括取消后另一位用户可预约 |
| `duplicate-cancel` | 重复取消错误地增加名额，剩余量超过容量 |
| `overbooking` | 满员后仍接受新预约，剩余量为负 |
| `duplicate-reserve` | 重复预约又扣了一次名额，名单人数与剩余量对不上 |

## 设计取舍

- **逐步查状态。** 对预约操作比较 HTTP 状态码和业务结果，对状态检查容量、名单和名额。核心不变量是「剩余名额 + 已预约人数 = 容量」。即使错误稍后被另一次操作抵消，也能在首次出现时报告。
- **固定场景优先。** 四个场景保留明确的业务预期，便于读报告和稳定复跑。生成式测试能覆盖更多顺序，代价是要维护独立的状态模型，并处理生成范围和重放种子。
- **缩短的是既有失败轨迹。** 对不变量失败，从空状态按长度尝试原失败前缀的保序子序列，保留触发同一条不变量的最短序列。这个穷举适合首版的短场景，场景变长后可以换成预算受限的删除尝试，只保证找到更短的复现。操作结果和预期名单随上下文变化，因此这两类失败保留原始轨迹。
- **每次重放独立。** 每个场景和缩短尝试使用新的内存状态。首版证据覆盖串行预约规则。并发抢位和持久化恢复需要各自的测试环境与验证方法。

推送或开 PR 后，GitHub Actions 会运行正常服务的 CLI 检查，以及验证三种预置错误的测试。预置错误被正确发现时，测试任务成功。正常服务发生回归或预置错误未被正确识别时，测试任务失败。
