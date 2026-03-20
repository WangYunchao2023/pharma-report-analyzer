# Auto-Optimize-Skills v1.1.0

自动优化其他 Skills 的框架。通过场景生成、迭代测试、多维评估来提升 Skill 的泛化能力。

## 核心特性

### 1. 隐藏新版本
- 不覆盖原版 Skill
- 创建 `{原名}-auto-optimized` 版本
- 标记 `.hidden`，不会被 agent 自动加载

### 2. 差异化场景生成
- 自动分析能力，确定任务维度
- 组合生成，确保场景不重复
- 支持人工添加测试任务

### 3. 多维判断机制
- **系统判断**：执行是否报错、返回是否为空
- **AI 判断**：理解任务目标，评估完成度
- **人工指引**：用户可预设判断规则

## 快速开始

### 调用示例

```
请使用 auto-optimize-skills，对 ~/.openclaw/workspace-cortana/ 下的 web-access skill 进行优化。保留原版本。
```

### 命令行

```bash
python3 ~/.openclaw/workspace-cortana/skills/auto-optimize-skills/scripts/auto_optimize.py \
    ~/.openclaw/workspace-cortana/skills/web-access \
    --max-rounds 3 \
    --threshold 0.90 \
    --task-seed "访问CDE,查询2024年发布|访问FDA,查找药品审评" \
    --judge-rules "调用搜索工具交叉验证"
```

## 参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `skill_path` | 目标 Skill 路径 | 必填 |
| `--max-rounds` | 最大迭代轮数 | 3 |
| `--threshold` | 收敛成功率阈值 | 0.90 |
| `--task-seed` | 人工任务（多个用 `\|` 分隔） | 无 |
| `--judge-rules` | 人工判断规则 | 无 |

## 差异化场景示例

```
✅ 第1个：访问CDE，查询指导原则
✅ 第2个：访问FDA，查询药品审评指南
✅ 第3个：访问CDE，查询3月9号发布的指导原则
✅ 第4个：访问CDE，查找与"糖尿病"相关的指导原则
✅ 第5个：访问FDA，查找生物制品相关指南

❌ 错误：第3个"CDE查询3月9日"，第4个"CDE查询3月11日"（重复）
```

## 输出结构

```
~/.openclaw/skills/
├── web-access/                      # 原版（不变）
│
└── web-access-auto-optimized/       # 新版本（隐藏）
    ├── .hidden                      # 隐藏标记
    ├── SKILL.md                     # 优化后的版本
    └── .optimize/
        ├── original_SKILL.md        # 原版备份
        ├── test_scenarios.json      # 任务场景
        ├── test_results.json        # 测试结果
        ├── judgments.json           # 判断配置
        ├── optimization_report.json  # 优化报告
        └── report.md               # Markdown 报告
```

## 判断机制

用户可以预设判断规则，例如：

```bash
--judge-rules "调用搜索工具交叉验证"
```

系统会综合以下判断：
1. **人工指引**（最高优先级）
2. **AI 判断**
3. **系统判断**

## 当前限制

- 场景执行是模拟的（需要集成实际调用）
- LLM 调用是模拟的（需要配置 API）
- 人工判断需要在执行时交互输入

需要进一步集成到实际的 Skill 执行环境中。
