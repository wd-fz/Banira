# 部署生命周期实施记录

## P0 · 版本契约与历史基线

- 历史基线为 `v0.2.0`，源码 `87d9603`，Alembic `92530ab46fa1`。原部署使用 `banira-server:local`，默认项目为 `banira`，卷为 `banira_data`、`banira_caddy-data`、`banira_caddy-config`。容器内维护命令位于 `/opt/banira/scripts/manage.py`。 [历史发行版](https://github.com/wd-fz/Banira/releases/tag/v0.2.0)
- 发布流水线生成 `release-manifest.json`。归档同时承载部署配置。清单的结构与允许值由 JSON Schema 和宿主机校验器约束。镜像索引字段在进入 P1 后填入。 [Schema](../specifications/release-manifest.schema.json)
- `PYTHONPATH=deploy python3 -m unittest discover -s deploy/tests` 本地通过 4 项清单、SemVer、摘要和归档类型测试。已用校验通过的 `v0.2.0` 归档，在 SQLite 写入并读回 2 个账号、2 个作业版本、1 份冻结名单、答卷、答案、成绩和附件，前后指纹一致。`bash scripts/verify_history.sh` 在 CI 的独立 Compose 项目重复验证。
