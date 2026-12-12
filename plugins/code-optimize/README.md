# code-optimize

代码与工程优化 skill 集合，把冗余或靠文字兜底的工程约定收敛为简洁、可机械验证的代码、类型、lint 与测试。

| Skill | 作用 |
| --- | --- |
| `code-optimize:rules-to-code` | 审计仓库中面向智能体的非结构化文本，先以可执行代码、类型、lint 与测试替换可强制执行规则并精简文字，再通过盲法消融验证剩余文本是否值得占用上下文窗口；仅在用户显式调用时运行（`disable-model-invocation: true`） |

## 安装

```bash
/plugin install code-optimize@maguowei-plugins
```

## 使用

在目标仓库中显式调用：

```bash
/code-optimize:rules-to-code
```

## 来源

- `code-optimize:rules-to-code` 指令源自 <https://x.com/poteto/status/2128595523787431957>。
