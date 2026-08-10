# 为 Axiom Quant 做贡献

感谢你愿意改进 Axiom Quant。这个项目重视可复现的研究结果、清晰的数据来源和小而可审查的变更。

## 开始之前

- Bug 与功能建议请使用对应的 GitHub Issue 模板。
- 涉及安全或凭证泄露的问题请遵循 [安全政策](SECURITY.md)，不要创建公开 Issue。
- 提交代码即表示你同意遵守 [社区行为准则](CODE_OF_CONDUCT.md)，并按 [MIT License](LICENSE) 授权你的贡献。

## 本地开发

```powershell
git clone https://github.com/zhang-haichao/axiom-quant.git
cd axiom-quant
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。真实 TuShare Token 只应放在本机环境变量中，不能写入源码、测试、截图、日志或提交记录；配置项参见 [.env.example](.env.example)。

## 提交变更

1. 从最新的 `main` 创建主题分支。
2. 先写或更新测试，再实现最小必要变更。
3. 同步更新受影响的文档和示例。
4. 提交前运行完整验证：

```powershell
python -m pytest -q
python -m compileall -q app tests scripts
node --check static\app.js
```

Commit Message 使用 `<emoji> <type>(scope): 中文摘要`，正文说明 `Why`、`Why this works` 和 `Remaining`。Pull Request 应保持单一逻辑边界，并如实列出未验证范围与已知限制。

## 数据与策略贡献

- 不要提交下载行情、回测报告、数据库、Token 或个人自选策略。
- 新数据源必须保留来源标记、失败语义和演示数据边界，不能用合成行情冒充真实行情。
- 新策略必须说明信号时点、成交时点、参数和适用范围，并覆盖无交易、空数据和多股票场景。

## 研究免责声明

Axiom Quant 用于软件工程与量化研究，不构成投资建议。贡献者应避免在文档、代码或示例中承诺收益、保证准确性或淡化回测偏差。
