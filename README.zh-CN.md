# ReleaseCheck · 开源发版前一站式静态体检器

准备打 Release Tag 前，用离线脚本把最常见的发版低级失误一次排空：`pyproject.toml` 和 `__init__.py` 版本号不一致、`CHANGELOG.md` 忘了写目标版本或残留占位符、缺 `LICENSE`/CI/忽略清单、误提交 `.env` 或超大二进制文件。

ReleaseCheck 是一个智能体 Skill 加离线 Python 静态审计器，绝不执行仓库代码，也不自动改写 git 状态。

## 一分钟体验

```sh
python skills/release-check/scripts/release_check.py audit demo/repo --version 0.2.0 --out demo/preview
```

合成仓库（`demo/repo/`）故意埋入了版本号不一致（`0.2.0` vs `0.1.9`）、缺失 `0.2.0` 更新日志与占位符、缺 `LICENSE`/`.gitignore`/CI 以及误留 `.env`。检查结果为 **5 个 ERROR、3 个 WARN**，退出码为 `2`。输出：`release_inventory.csv`、`report.json`、`report.html`。

## 让智能体使用

把 `skills/release-check` 复制到 `$CODEX_HOME/skills`、`~/.codex/skills` 或 `.claude/skills`。然后：

> 用 $release-check 在打 v0.2.0 标签前检查这个仓库的版本号一致性、CHANGELOG 覆盖、卫生文件和超大二进制。

## 范围与限制

- 离线、只用 Python 3.9+ 标准库；不执行代码，也不会自动打标签或推送。
- 与完整单元测试和人工 `git diff` 复核配合使用。

## 许可证

MIT。`demo/` 中所有文件均为合成示例。
