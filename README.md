# FastAPI Boilerplate

基于 Python 3.14 和 FastAPI 的模块化单体后端模板。内置健康检查、OpenAPI 文档和结构化日志。MySQL、Redis、阿里云 OSS 和定时任务按需启用。

## 快速启动

本地开发依赖 [uv](https://docs.astral.sh/uv/) 和 Make。以下命令均在项目根目录执行。

```sh
make dev
```

uv 根据 [.python-version](.python-version) 选择 Python 版本，自动创建虚拟环境并按 [uv.lock](uv.lock) 同步依赖。默认使用清华 PyPI 镜像。首次启动无需创建 `.env` 或配置外部服务。

[Swagger UI](http://127.0.0.1:8000/docs) 和 [ReDoc](http://127.0.0.1:8000/redoc) 由应用直接提供，共用一份 [OpenAPI 定义](http://127.0.0.1:8000/openapi.json)。浏览器从 jsDelivr 加载页面脚本。

- [GET /health](http://127.0.0.1:8000/health) 检查服务存活状态，不访问外部依赖。
- [GET /ready](http://127.0.0.1:8000/ready) 并发检查已配置的 MySQL 和 Redis，每项超时 2 秒。任一检查失败返回 `503`，全部通过或均未配置时返回 `200`。OSS 和调度器不参与就绪检查。

## 新项目初始化

- [ ] 在 [pyproject.toml](pyproject.toml) 的 `[project]` 中设置 `name`、`version` 和 `description`。
- [ ] 执行 `uv lock`，将更新后的 `uv.lock` 与 `pyproject.toml` 一并提交。
- [ ] 在各环境的 TOML 文件中设置文档标题 `app.title`，并更新 [AppSettings.title](app/core/config/settings.py) 的默认值。
- [ ] 首次写入前确认 Redis 键前缀和 OSS 对象前缀。
- [ ] 更新 README 中的项目名称、简介和 Docker 镜像名。

Redis 和 OSS 默认按项目和环境隔离数据。生成前缀时，项目名转为小写，连续的点、下划线和连字符合并为一个连字符。

| 存储 | 默认前缀 | 覆盖变量 |
| --- | --- | --- |
| Redis | `项目名:环境` | `APP_REDIS_KEY_PREFIX` |
| OSS | `项目名/环境` | `APP_OSS_KEY_PREFIX` |

已有项目更名前，使用上述变量固定各环境的原有前缀，避免滚动发布期间新旧实例使用不同的锁，或已有对象键指向错误的目录。

## 开发命令

| 命令 | 用途 |
| --- | --- |
| `make dev` | 启动开发服务，监听 `app/` 下的 Python 文件和当前环境的 TOML 文件 |
| `make sync` | 按锁文件同步依赖 |
| `make setup` | 同步依赖并安装 [prek 提交钩子](prek.toml)，每个 Git 工作区执行一次（可选） |
| `make check` | 执行 Ruff 静态检查、格式检查和 ty 类型检查 |
| `make lint` / `make fmt-check` / `make type-check` | 分别执行单项检查 |
| `make fix` | 执行 Ruff 自动修复并格式化代码 |
| `make fmt` | 仅格式化代码 |

启用提交钩子后，Git 在提交前自动执行 `make check`，并按 Conventional Commits 规范校验提交信息。

## 环境配置

通过进程环境变量 `APP_ENV` 选择配置文件。本地默认为 `local`，Docker 镜像默认为 `prod`。执行 `APP_ENV=test make dev` 可在本地加载测试配置。

| `APP_ENV` | 配置文件 | API 文档 | 应用日志 |
| --- | --- | --- | --- |
| `local` | [env_local.toml](app/core/config/env_local.toml) | 开启 | DEBUG，文本 |
| `test` | [env_test.toml](app/core/config/env_test.toml) | 开启 | DEBUG，文本 |
| `prod` | [env_prod.toml](app/core/config/env_prod.toml) | 关闭 | INFO，JSON |

同一字段的配置优先级从高到低为 **进程环境变量 → 本地 `.env` → 环境 TOML → 模型默认值**。

- 仅 `local` 环境读取项目根目录的 `.env`。本地连接外部服务时，按 [.env.example](.env.example) 创建 `.env`，填写连接地址和凭据。
- 测试和生产环境通过部署平台注入环境变量。凭据不得写入 TOML 或提交到 Git。
- 修改 `.env`、进程环境变量或项目名后，重启服务。

`[app]` 下的字段使用 `APP_<字段名>`，其他分组使用 `APP_<分组名>_<字段名>`。

| TOML 字段 | 环境变量 | 用途 |
| --- | --- | --- |
| `app.api_prefix` | `APP_API_PREFIX` | 接口、探针和文档的公共路径前缀 |
| `app.api_docs_enabled` | `APP_API_DOCS_ENABLED` | 同时控制 Swagger UI、ReDoc 和 OpenAPI JSON |
| `log.level` | `APP_LOG_LEVEL` | 应用日志级别 |
| `mysql.pool_size` | `APP_MYSQL_POOL_SIZE` | 每个进程的 MySQL 连接池大小 |

## 模块开发

在 [app/modules/](app/modules/) 下按业务领域或独立功能创建子包。每个模块按需定义路由、请求与响应模型、服务和 ORM 模型。模块间通过公开服务协作。

[健康检查模块](app/modules/health/router.py) 在 `router.py` 中定义两个接口。仅 `/ready` 调用 [storage_ready()](app/core/storage/readiness.py) 检查存储服务。

| 开发任务 | 入口 |
| --- | --- |
| 注册模块路由 | [app/api/router.py](app/api/router.py) 中的 `api_router.include_router()` |
| 注入会话或客户端 | [app/api/dependencies.py](app/api/dependencies.py) 中的路由参数类型 |
| 注册数据库模型 | 在 [app/models/registry.py](app/models/registry.py) 中显式导入继承 `app.models.Base` 的模型 |
| 注册定时任务 | [app/tasks.py](app/tasks.py) 中的 `register_tasks()` |

[应用入口](app/main.py) 负责挂载路由、中间件和异常处理器。[lifespan](app/core/lifespan.py) 按顺序初始化日志、[共享资源](app/core/resources.py) 和调度器，停机时按相反顺序释放。

### 响应与异常

接口使用 [`ApiResponse[T]`](app/schemas/common.py) 统一响应格式。成功时 `code` 为 `0`，失败时与 HTTP 状态码一致。

**`GET /health` 成功响应**

```json
{"code":0,"message":"ok","data":{"status":"ok"}}
```

[异常处理器](app/api/exception_handlers.py) 根据异常类型设置 HTTP 状态码。响应头 `X-Request-ID` 用于关联访问日志。

- [业务异常](app/core/errors.py) `ServiceError`、`NotFoundError`、`ConflictError` 分别返回 `400`、`404`、`409`。异常消息直接返回客户端，禁止包含凭据或底层异常详情。
- 请求校验失败返回 `422`，`data` 包含字段路径和错误提示。
- 未处理异常返回 `500` 和通用错误消息。

## 存储与外部服务

### MySQL

设置 `APP_MYSQL_URL` 启用 MySQL。连接地址使用 `mysql+aiomysql://` 协议，用户名和密码中的特殊字符需进行 URL 编码。

- HTTP 请求通过 `SessionDep` 获取异步会话，同一请求内默认复用该会话。
- 定时任务通过 `resources.session_factory` 为每次执行创建独立会话。注册任务前需确认会话工厂已启用。
- 写入事务由业务代码显式提交。

### 数据库迁移

[Alembic](migrations/env.py) 执行在线迁移时仅校验 MySQL 配置，使用独立短连接。迁移前确认目标环境、数据库和已注册的模型。

1. 执行 `make db-current` 查看当前迁移版本。
2. 执行 `make db-revision message="add initial tables"` 生成迁移脚本。
3. 审核 [migrations/versions/](migrations/versions/) 下的变更后，执行 `make db-upgrade` 升级至最新版本。

自动生成时仅比较已注册的表，跳过空变更。删除整表需手动编写迁移脚本。生产环境由部署流程统一执行迁移，避免多个应用进程并发升级。

### Redis

设置 `APP_REDIS_URL` 启用 Redis。普通连接使用 `redis://`，TLS 连接使用 `rediss://`。

连接空闲超过 30 秒后，客户端在下一条命令前执行 `PING`。通过 `redis.health_check_interval_seconds` 调整间隔，设为 `0` 可关闭检查。共享客户端默认不自动重试失败的命令，避免重复写入。

| 路由依赖 | 用途 | 键名 |
| --- | --- | --- |
| `RedisDep` | 原始 Redis 客户端 | 调用方指定完整键名 |
| `CacheDep` | 文本缓存，默认有效期 300 秒 | `前缀:cache:名称` |
| `LockDep` | 分布式锁，默认租期 30 秒 | `前缀:lock:名称` |

[分布式锁](app/core/distributed_lock.py) 默认立即尝试获取，持锁期间自动续期。锁被占用时抛出 `LockBusyError`，调用方负责处理锁竞争和任务取消。

### 阿里云 OSS

通过 `ObjectStorageDep` 注入 [对象存储服务](app/core/storage/oss.py)。连接参数见 [.env.example](.env.example)。

- 必填项为 `APP_OSS_REGION`、`APP_OSS_BUCKET`、`APP_OSS_ACCESS_KEY_ID` 和 `APP_OSS_ACCESS_KEY_SECRET`。
- STS 临时凭据需同时配置 `APP_OSS_SECURITY_TOKEN`。
- 上传和下载签名共用访问域名。`APP_OSS_CUSTOM_DOMAIN` 仅支持已绑定 Bucket 的 HTTPS 域名。

使用 [`generate_object_key()`](app/core/storage/object_key.py) 生成带 UUID 的相对对象键。数据库仅保存相对键，存储层自动添加环境前缀。

`put_object()` 以私有权限上传并返回 SDK 的 `PutObjectResult`。业务层校验读取权限后调用 `signed_get_url()` 生成下载链接。链接默认有效期为 900 秒，签名过程不检查对象是否存在。

### 出站 HTTP

`HttpClientDep` 提供进程内共享的 HTTPX 客户端，由应用统一关闭。向可信服务传递请求 ID 时，在单次请求中指定 [`headers=request_id_headers()`](app/core/http.py)，避免修改共享客户端的默认请求头。

## 定时任务

在 [`register_tasks()`](app/tasks.py) 中注册异步函数，通过 `cron` 指定五段式表达式，或通过 `interval_seconds` 指定执行间隔。默认时区为 `Asia/Shanghai`，可通过 `APP_SCHEDULER_TIMEZONE` 覆盖。

| `APP_SCHEDULER_MODE` | 调度方式 |
| --- | --- |
| `off` | 关闭调度，默认值 |
| `local` | 各进程独立执行已注册的任务 |
| `distributed` | 连接同一 Redis 且使用相同锁前缀的进程竞争调度权，仅持锁进程调度任务 |

分布式模式下，[调度器](app/core/scheduler.py) 在 Redis 连接失败后自动重试。新实例从接管时刻开始调度，不追补此前遗漏的任务。调度循环因其他异常退出时，当前进程记录 `scheduler.disabled` 并停止调度。故障排除后需重启该进程。

任务应保证幂等，在 `finally` 中释放资源，并继续传播 `CancelledError`。

## 日志

通过 [`logger`](app/core/logging/logger.py) 记录业务日志。消息支持普通文本和固定事件名。需要按事件统计或告警时，建议使用固定事件名，将变量作为关键字参数传入。

```python
import logging

from app.core.logging import logger

logger.info("订单创建成功", order_id=1024)
logger.info("order.created", order_id=1024)
logger.log(logging.WARNING, "order.payment_pending", order_id=1024)
```

- 固定级别使用 `debug()`、`info()`、`warning()`、`error()` 或 `critical()`。动态指定级别使用 `log(level, message, ...)`。
- 在 `except` 中使用 `logger.exception("order.create_failed", order_id=order_id)`，以 `ERROR` 级别记录当前异常。其他级别可通过 `exc_info=True` 附带堆栈。
- 结构化字段值限字符串、数字、布尔值或 `None`。禁止记录原始凭据和完整请求体。

`logger` 在调用标准库前对消息、业务字段和异常堆栈进行[脱敏](app/core/logging/masking.py)。JSON 日志分别使用 `message`、`fields` 和 `exception` 保存这三项内容。

业务日志（`app`）与访问日志（`app.access`）通过 `request_id` 关联。访问日志记录路由模板，无法获取模板时记录 `unmatched`。

每次执行定时任务都会生成独立的 `request_id`。任务失败时，可通过该 ID 关联任务日志与 APScheduler 输出的异常堆栈。

默认输出到控制台。设置 `APP_LOG_FILE_ENABLED=true` 后，同时写入 `logs/app.log`。

- 文件按 UTC 日期和大小轮转，默认保留 30 天的归档。文件大小达到 `log.max_size`（默认 100 MB）后，在下一条日志写入前轮转，单个文件可能超过该阈值。
- 文件队列只保存脱敏后的文本。队列满时丢弃新增的文件日志副本，控制台输出不受影响。
- 应用关闭时，`lifespan` 最多等待文件写入线程 5 秒。超时后记录告警并继续关闭流程。进程退出可能耗时更长，尚未写入的日志可能丢失。

## 部署

### Docker

镜像默认使用生产配置。以下命令将容器端口 `8000` 映射到宿主机的 `127.0.0.1:8000`。

```sh
docker build -t fastapi-boilerplate .
docker run --rm -p 127.0.0.1:8000:8000 fastapi-boilerplate
```

在另一终端检查服务状态。默认配置下，`/health` 返回 `200`。模板未注册根路由，生产环境默认关闭文档，因此 `/` 和 `/docs` 均返回 `404`。

```sh
curl -i http://127.0.0.1:8000/health
```

验证 [Swagger UI](http://127.0.0.1:8001/docs) 时，使用同一镜像加载测试配置，将宿主机端口设为 `8001`。

```sh
docker run --rm -e APP_ENV=test -p 127.0.0.1:8001:8000 fastapi-boilerplate
```

容器默认运行一个 Uvicorn 进程。挂载日志目录时，为容器用户 `10001:10001` 授予写权限。内置[存活探针](scripts/healthcheck.py)直连容器内的 8000 端口，自动读取应用路径前缀。就绪探针由部署平台配置。

### Nginx 反向代理

外部请求路径为 `/api/health`，后端监听 `127.0.0.1:8000`。根据 Nginx 转发给后端的路径选择一组配置。

#### 保留前缀（推荐）

```nginx
location /api/ {
    # /api/health → /api/health
    proxy_pass http://127.0.0.1:8000;
}
```

在 TOML 的 `[app]` 下设置 `api_prefix = "/api"`，或设置 `APP_API_PREFIX=/api`。无需设置 `UVICORN_ROOT_PATH`。通过 Nginx 和直连后端时均使用 `/api/health`。

#### 移除前缀

```nginx
location /api/ {
    # /api/health → /health
    proxy_pass http://127.0.0.1:8000/;
}
```

`proxy_pass` 末尾的 `/` 替换匹配到的 `/api/`。后端保持 `api_prefix = ""`，不设置 `APP_API_PREFIX`。直连后端的探针访问 `/health`。

在启动进程或容器中设置 `UVICORN_ROOT_PATH=/api`，供 FastAPI 生成带外部前缀的文档链接和重定向地址。Uvicorn 不读取应用的 `.env` 文件。

`APP_API_DOCS_ENABLED=true` 时，两种配置的外部文档路径均为 `/api/docs`、`/api/redoc` 和 `/api/openapi.json`。
