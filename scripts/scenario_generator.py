#!/usr/bin/env python3
"""
场景生成器 - 使用 LLM 自动生成测试场景
"""

import json
import os
import sys
from pathlib import Path

# 添加父目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

# 尝试导入 OpenClaw 的 LLM 调用（如果有的话）
try:
    from scripts.auto_optimize import WORKSPACE
except ImportError:
    WORKSPACE = Path.home() / ".openclaw" / "workspace-cortana"


class ScenarioGenerator:
    """AI 驱动的场景生成器"""
    
    def __init__(self, model=None):
        self.model = model or os.environ.get("OPENCLAW_MODEL", "minimax-portal/MiniMax-M2.5")
    
    def generate(self, skill_capability, existing_failures=None, num_scenarios=5):
        """
        基于 Skill 能力生成测试场景
        
        Args:
            skill_capability: Skill 的能力描述
            existing_failures: 之前失败的场景列表
            num_scenarios: 生成场景数量
        
        Returns:
            list: 场景列表
        """
        prompt = self._build_prompt(skill_capability, existing_failures, num_scenarios)
        
        # 调用 LLM（这里需要集成实际的 LLM 调用）
        response = self._call_llm(prompt)
        
        # 解析响应
        scenarios = self._parse_response(response)
        
        return scenarios
    
    def _build_prompt(self, capability, failures, num_scenarios):
        """构建场景生成 prompt"""
        
        failures_section = ""
        if failures:
            failures_section = f"""
之前失败的场景（需要针对性改进）:
{json.dumps(failures, indent=2, ensure_ascii=False)}
"""
        
        prompt = f"""
你是测试场景生成器。请根据以下 Skill 的核心能力，
生成 {num_scenarios} 个测试场景。

## Skill 能力
{capability.get('description', capability.get('name', ''))}

{failures_section}

## 要求
1. 包含"正常情况"场景（常见用例）
2. 包含"边界/极限"场景（极端条件）
3. 包含"隐含"场景（容易被忽略但重要）
4. 覆盖不同维度：输入格式、数据规模、环境条件、并发等

## 输出格式（JSON）
```json
{{
    "scenarios": [
        {{
            "name": "场景名称（简短英文）",
            "description": "具体任务描述（中文）",
            "difficulty": "easy/medium/hard",
            "category": "normal/edge_case/hidden",
            "test_input": "测试输入描述",
            "expected_output": "预期输出描述"
        }}
    ]
}}
```

只输出 JSON，不要其他内容。
"""
        return prompt
    
    def _call_llm(self, prompt):
        """调用 LLM"""
        # 这里需要集成实际的 LLM 调用
        # 可以通过环境变量或配置获取 API
        
        # 示例：使用 curl 调用本地 LLM
        # 实际实现应该根据环境配置
        
        print("  [场景生成器] 需要配置 LLM 调用...")
        
        # 返回模拟响应
        return self._mock_response()
    
    def _parse_response(self, response):
        """解析 LLM 响应"""
        try:
            data = json.loads(response)
            return data.get('scenarios', [])
        except json.JSONDecodeError:
            # 尝试提取 JSON 部分
            import re
            match = re.search(r'\{[\s\S]*\}', response)
            if match:
                data = json.loads(match.group())
                return data.get('scenarios', [])
            
            print(f"  [警告] 无法解析 LLM 响应")
            return []
    
    def _mock_response(self):
        """模拟 LLM 响应（用于测试）"""
        return json.dumps({
            "scenarios": [
                {
                    "name": "normal_basic",
                    "description": "使用基础功能完成常规任务",
                    "difficulty": "easy",
                    "category": "normal",
                    "test_input": "常规输入",
                    "expected_output": "成功结果"
                },
                {
                    "name": "edge_large_input",
                    "description": "处理大规模输入数据",
                    "difficulty": "medium",
                    "category": "edge_case",
                    "test_input": "大规模数据",
                    "expected_output": "部分成功或超时处理"
                },
                {
                    "name": "edge_malformed",
                    "description": "处理格式错误的输入",
                    "difficulty": "medium",
                    "category": "edge_case",
                    "test_input": "异常格式",
                    "expected_output": "优雅失败或自动修复"
                },
                {
                    "name": "hidden_concurrent",
                    "description": "并发多个请求",
                    "difficulty": "hard",
                    "category": "hidden",
                    "test_input": "并发请求",
                    "expected_output": "正确处理竞态条件"
                },
                {
                    "name": "hidden_network_issue",
                    "description": "网络不稳定时的行为",
                    "difficulty": "hard",
                    "category": "hidden",
                    "test_input": "网络异常",
                    "expected_output": "重试或降级"
                }
            ]
        })


def main():
    """测试场景生成器"""
    generator = ScenarioGenerator()
    
    capability = {
        'name': 'test-skill',
        'description': '这是一个测试 Skill，用于处理各种输入并返回结果'
    }
    
    scenarios = generator.generate(capability, num_scenarios=5)
    
    print("生成的场景:")
    print(json.dumps(scenarios, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
