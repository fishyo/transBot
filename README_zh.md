# transBot

[English](README.md) | [简体中文](README_zh.md) | [更新日志](CHANGELOG.md)

通过 Telegram 管理 Transmission 下载任务的机器人，支持磁力链接与 `.torrent` 文件添加、目录选择、任务管理、磁盘容量查看与完成通知。

## 功能

- 发送单条或多条磁力链接、HTTP 种子链接或 `.torrent` 文件添加任务。
- 通过内联键盘浏览保存目录或新建子目录。
- 通过 `/manage` 按状态筛选、暂停、继续、重命名或删除任务（可选是否删除数据）。
- 通过 `/status` 查看下载与做种速度、进度、Peers 数与磁盘剩余空间。
- 通过 `/turtle` 开关海龟限速模式。
- 任务完成后推送 Telegram 通知，可选配置 SMTP 邮件通知。
- 通过 `ALLOWED_USER_IDS` 白名单限制可操作的用户 ID。

## 常用命令

| 命令 | 说明 |
| :--- | :--- |
| `/status` | 查看传输速度、活跃任务与磁盘空间 |
| `/manage` | 打开任务管理面板（筛选、改名、暂停、删除） |
| `/dirs` | 查看默认目录、最近路径或浏览文件夹 |
| `/turtle` | 切换海龟限速模式 |
| `/help` | 查看帮助说明 |
| `/cancel` | 取消当前对话操作 |

## 部署与运行

1. 复制 `.env.example` 为 `.env`，填写 `TELEGRAM_TOKEN`、`ALLOWED_USER_IDS` 与 Transmission RPC 配置。
2. 使用 Docker Compose 启动：

```bash
docker compose up -d
```

或使用 Python 3.12+ 本地运行：

```bash
pip install -r requirements.txt
python main.py
```

## 开发与测试

```bash
pip install -r requirements-dev.txt
ruff check main.py bot tests
TELEGRAM_TOKEN="123456:dummy_token_for_testing" python -m pytest
```
