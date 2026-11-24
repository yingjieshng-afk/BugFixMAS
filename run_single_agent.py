import os
from pathlib import Path
from deepseek_harness import DeepSeekHarness

# 项目目录
project_dir = Path.home() / "BugFixMAS"

# Harness 配置目录
dsh_home = project_dir / ".dsh-home"

# Agent 工作目录
workspace = project_dir / "workspace" / "bug_demo"

# 检查 API Key
if not os.getenv("DASHSCOPE_API_KEY"):
    raise RuntimeError("未检测到 DASHSCOPE_API_KEY")

# 确认任务文件存在
assert (workspace / "stats.py").exists()
assert (workspace / "test_stats.py").exists()

task = """
你是一名专业的软件缺陷修复工程师。

当前任务：修复 Python 项目中的 average 函数。

请严格按照以下步骤执行：

1. 阅读 stats.py，理解当前函数实现。
2. 阅读 test_stats.py，理解测试要求。
3. 运行 python -m unittest -v，确认当前测试失败。
4. 分析失败原因。
5. 只允许修改 stats.py，不允许修改 test_stats.py。
6. 修复 Bug，要求：
   - 输入非空列表时，正常返回算术平均值。
   - 输入空列表时，返回 0.0。
7. 再次运行 python -m unittest -v。
8. 检查最终代码。

注意：
- 不要删除测试。
- 不要通过修改测试来掩盖问题。
- 不要修改无关文件。
- 不要只给出修改建议，必须实际修改代码。
- 所有操作仅针对当前工作目录中的测试项目。

最后用中文汇报：
1. Bug 原因。
2. 修改了哪个文件。
3. 修改了什么内容。
4. 测试结果。
5. 是否成功修复。
"""

print("正在启动单智能体软件修复任务...")
print("工作目录：", workspace)

with DeepSeekHarness(
    dsh_home=str(dsh_home),
    cwd=str(workspace),
    profile="sdk",
    provider="bailian",
    model="deepseek-v4.1-flash",
) as harness:

    result = harness.run(
        task,
        session_id="bugfixmas-single-001",
    )

    print("\n========== Agent 修复报告 ==========")
    print(result.final_response)

    print("\n========== 执行状态 ==========")
    print(result.finish_reason)

print("\n单智能体任务结束。")
