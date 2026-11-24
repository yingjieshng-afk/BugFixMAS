import os
from pathlib import Path
from deepseek_harness import DeepSeekHarness

# 1. 设置项目目录
project_dir = Path.home() / "BugFixMAS"

# 2. 设置 Harness 配置目录
dsh_home = project_dir / ".dsh-home"

# 3. 设置 Agent 工作目录
workspace = project_dir / "workspace"
workspace.mkdir(parents=True, exist_ok=True)

# 4. 检查 API Key
if not os.getenv("DASHSCOPE_API_KEY"):
    raise RuntimeError("没有检测到阿里云 API Key")

print("正在启动 DeepSeek Harness...")
print("模型：deepseek-v4.1-flash")

# 5. 创建 Harness 实例
with DeepSeekHarness(
    dsh_home=str(dsh_home),
    cwd=str(workspace),
    profile="sdk",
    provider="bailian",
    model="deepseek-v4.1-flash",
) as harness:

    # 6. 发送测试任务
    result = harness.run(
        "请用中文介绍一下你自己，并解释什么是软件 Bug。",
        session_id="bugfixmas-smoke-test",
    )

    # 7. 输出结果
    print("\n========== 模型回复 ==========")
    print(result.final_response)

    print("\n========== 执行状态 ==========")
    print(result.finish_reason)

print("\nHarness 测试结束。")
