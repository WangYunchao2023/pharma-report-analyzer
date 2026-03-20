#!/usr/bin/env python3
"""
结果评估器 - 使用 LLM 评估测试结果
"""

import json
import os
import sys
from pathlib import Path
from datetime import datetime


class ResultEvaluator:
    """AI 驱动的结果评估器"""
    
    def __init__(self, model=None):
        self.model = model or os.environ.get("OPENCLAW_MODEL", "minimax-portal/MiniMax-M2.5")
    
    def evaluate(self, task, result, scenario):
        """
        评估单个测试结果
        
        Args:
            task: 原始任务描述
            result: 执行结果
            scenario: 测试场景
        
        Returns:
            dict: 评估结果 {passed, score, issues, suggestions}
        """
        prompt = self._build_prompt(task, result, scenario)
        
        # 调用 LLM
        response = self._call_llm(prompt)
        
        # 解析响应
        evaluation = self._parse_response(response)
        
        return evaluation
    
    def evaluate_batch(self, results):
        """
        批量评估结果
        
        Args:
            results: [(scenario, result), ...]
        
        Returns:
            dict: 批量评估结果
        """
        evaluations = []
        
        for scenario, result in results:
            eval_result = self.evaluate(
                scenario.get('description', ''),
                result,
                scenario
            )
            evaluations.append({
                'scenario': scenario,
                'result': result,
                'evaluation': eval_result,
                'passed': eval_result.get('passed', False)
            })
        
        # 统计
        total = len(evaluations)
        passed = sum(1 for e in evaluations if e['passed'])
        
        return {
            'total': total,
            'passed': passed,
            'failed': total - passed,
            'success_rate': passed / total if total > 0 else 0,
            'evaluations': evaluations,
            'failures': [e for e in evaluations if not e['passed']]
        }
    
    def should_stop(self, history, threshold=0.95):
        """
        判断是否应该停止迭代
        
        Args:
            history: 历史评估结果
            threshold: 成功率阈值
        
        Returns:
            tuple: (should_stop, reason)
        """
        if not history:
            return False, "暂无历史数据"
        
        # 最新的成功率
        latest = history[-1]
        if latest['success_rate'] >= threshold:
            return True, f"成功率 {latest['success_rate']:.1%} >= {threshold:.1%}"
        
        # 检查最近N轮是否有改进
        recent = history[-3:] if len(history) >= 3 else history
        if len(recent) >= 3:
            improvement = recent[-1]['success_rate'] - recent[0]['success_rate']
            if improvement < 0.01:
                return True, f"连续改进幅度 < 1%，改进停滞"
        
        # 检查是否达到最大轮数
        # 这个由调用方判断
        
        return False, "未达到收敛条件"
    
    def _build_prompt(self, task, result, scenario):
        """构建评估 prompt"""
        
        prompt = f"""
你是测试结果评估器。请评估以下测试是否通过。

## 测试场景
- 名称: {scenario.get('name', 'unknown')}
- 描述: {scenario.get('description', '')}
- 难度: {scenario.get('difficulty', 'medium')}
- 类别: {scenario.get('category', 'normal')}

## 原始任务
{task}

## 执行结果
{json.dumps(result, indent=2, ensure_ascii=False) if isinstance(result, dict) else str(result)}

## 评估标准
1. 任务完成度：结果是否完成了任务要求？
2. 质量：输出质量是否达标？
3. 错误处理：是否有未处理的错误？

## 输出格式（JSON）
```json
{{
    "passed": true/false,
    "score": 0-100,
    "issues": ["问题1", "问题2"],
    "suggestions": ["改进建议1", "改进建议2"],
    "reason": "简要评估理由"
}}
```

只输出 JSON，不要其他内容。
"""
        return prompt
    
    def _call_llm(self, prompt):
        """调用 LLM"""
        # 这里需要集成实际的 LLM 调用
        print("  [评估器] 需要配置 LLM 调用...")
        
        # 返回模拟响应
        return self._mock_response()
    
    def _parse_response(self, response):
        """解析 LLM 响应"""
        try:
            data = json.loads(response)
            return data
        except json.JSONDecodeError:
            import re
            match = re.search(r'\{[\s\S]*\}', response)
            if match:
                data = json.loads(match.group())
                return data
            
            print(f"  [警告] 无法解析评估响应")
            return {
                'passed': False,
                'score': 0,
                'issues': ['解析失败'],
                'suggestions': ['请手动检查'],
                'reason': '响应解析失败'
            }
    
    def _mock_response(self):
        """模拟 LLM 响应"""
        return json.dumps({
            "passed": True,
            "score": 90,
            "issues": [],
            "suggestions": [],
            "reason": "任务成功完成"
        })


def main():
    """测试评估器"""
    evaluator = ResultEvaluator()
    
    scenario = {
        'name': 'test_scenario',
        'description': '测试场景描述',
        'difficulty': 'medium',
        'category': 'normal'
    }
    
    result = {
        'success': True,
        'output': '测试输出',
        'error': None
    }
    
    evaluation = evaluator.evaluate('测试任务', result, scenario)
    
    print("评估结果:")
    print(json.dumps(evaluation, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
