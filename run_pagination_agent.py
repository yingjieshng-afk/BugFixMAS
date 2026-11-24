import os
from pathlib import Path
from deepseek_harness import DeepSeekHarness

# 项目路径
project_dir = Path.home() / "BugFixMAS"

# Harness 配置
dsh_home = project_dir / ".dsh-home"

# 本次实验工作目录
workspace = project_dir / "workspace" / "pagination_demo"

# 检查 API Key
if not os.getenv("DASHSCOPE_API_KEY"):
    raise RuntimeError("未检测到 DASHSCOPE_API_KEY")

# 检查任务文件
assert (workspace / "pagination.py").exists()
assert (workspace / "test_pagination.py").exists()

task = """
你是一名专业的软件缺陷修复工程师。

当前任务：修复分页函数中的逻辑错误。

请按以下步骤执行：

1. 阅读 pagination.py。
2. 阅读 test_pagination.py。
3. 执行 python -m unittest -v，复现测试失败。
4. 分析分页逻辑错误的根本原因。
5. 只允许修改 pagination.py。
6. 不允许修改或删除测试文件。
7. 修复分页逻辑。
8. 再次执行 python -m unittest -v。
9. 检查最终代码和测试结果。

功能要求：
- page 从 1 开始。
- page_size 表示每页的数据数量。
- 第一页应返回第 1 至第 10 条记录。
- 第二页应返回第 11 至第 20 条记录。
- 第十页应返回第 91 至第 100 条记录。

注意：
必须实际修改代码，而不是只提供修改建议。

最后用中文汇报：
1. Bug 的根本原因。
2. 修改了哪个文件。
3. 修改了什么。
4. 修复前测试结果。
5. 修复后测试结果。
6. 是否成功修复。
"""

print("========== EXP-002 开始 ==========")
print("模型：DeepSeek V4.1 Flash")
print("架构：Single Agent")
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
        session_id="bugfixmas-pagination-001",
    )

    print("\n========== Agent 修复报告 ==========")
    print(result.final_response)

    print("\n========== 执行状态 ==========")
    print(result.finish_reason)

print("\n========== EXP-002 结束 ==========")
