# code-optimize

代码与工程优化 skill 集合：覆盖面向 agent 规则的可执行化收敛，以及近期改动代码的质量精简清理。

| Skill | 作用 |
| --- | --- |
| `code-optimize:rules-to-code` | 审计仓库中面向智能体的非结构化文本，先以可执行代码、类型、lint 与测试替换可强制执行规则并精简文字，再通过盲法消融验证剩余文本是否值得占用上下文窗口；仅在用户显式调用时运行（`disable-model-invocation: true`） |
| `code-optimize:code-simplify` | 审查近期改动代码的复用性、简洁度、效率与抽象层级（四维度并行，无子 agent 工具时自动降级单轮内联），直接应用不改变行为的安全清理；不排查正确性 Bug；仅在用户显式调用时运行（`disable-model-invocation: true`） |

## 安装

```bash
/plugin install code-optimize@maguowei-plugins
```

## 使用

在目标仓库中显式调用：

```bash
/code-optimize:rules-to-code
/code-optimize:code-simplify
```

## 来源

- `code-optimize:rules-to-code` 指令源自 <https://x.com/poteto/status/2128595523787431957>。
- `code-optimize:code-simplify` 改编自 Claude Code 内置 `/simplify` 技能。
