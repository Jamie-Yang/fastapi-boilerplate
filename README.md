# FastAPI Boilerplate

基于 Python 3.14 的模块化单体后端模板。默认提供存活、就绪探针和本地 API 文档。未配置 MySQL、Redis 或阿里云 OSS 时也能启动。

## 本地启动

准备 Git、uv 和 Make。项目通过 `.python-version` 选择 Python 3.14，uv 默认使用清华 PyPI 镜像。在仓库根目录执行以下命令。

```sh
make setup
make dev
```

`make setup` 按锁文件同步依赖并安装 prek 提交钩子。使用 Git 工作区才能安装钩子，只需要同步依赖时用 `make sync`。

- [Swagger UI](http://127.0.0.1:8000/docs) 和 [ReDoc](http://127.0.0.1:8000/redoc) 使用同一份 [OpenAPI 定义](http://127.0.0.1:8000/openapi.json)。
- [GET /health](http://127.0.0.1:8000/health) 检查 HTTP 服务能否响应，不访问外部依赖。
- [GET /ready](http://127.0.0.1:8000/ready) 并发检查已配置的 MySQL 和 Redis，每项超时预算为 2 秒。任一探测失败返回 503，二者都未配置时返回 200。OSS 和调度器不参与就绪判断。

## 从模板创建新项目

- [ ] 在 [pyproject.toml](pyproject.toml) 的 `[project]` 中修改 `name` 和 `description`，确认初始版本 `version`。
- [ ] 执行 `uv lock` 更新 [uv.lock](uv.lock)，将它与 `pyproject.toml` 一起提交。`make setup` 和 `make dev` 都会检查锁文件是否与项目配置一致。
- [ ] 在 [本地](app/core/config/env_local.toml)、[测试](app/core/config/env_test.toml)、[生产](app/core/config/env_prod.toml) 的 `[app]` 配置中修改文档标题 `title`，并更新 [settings.py](app/core/config/settings.py) 中的默认值 `AppSettings.title`。
- [ ] 首次写入前确认 Redis 键前缀 `项目名:环境` 和 OSS 对象前缀 `项目名/环境`。生成前缀时，项目名会转为小写，连续的点、下划线和短横线统一替换为一个短横线。
- [ ] 更新 README 的标题、项目简介和 Docker 命令中的镜像名 `fastapi-boilerplate`。

**已有数据的项目改名时**，先用 `APP_REDIS_KEY_PREFIX` 和 `APP_OSS_KEY_PREFIX` 固定各环境原有的前缀。否则滚动发布时新旧实例可能使用不同的锁，原有相对对象键也会指向其他目录。

## 环境与配置

通过进程变量 `APP_ENV` 选择环境。相同字段的优先级从高到低依次为进程环境变量、本地 `.env` 和环境 TOML。

| 环境 | 选择方式 | 配置 | API 文档 | 应用日志 |
| --- | --- | --- | --- | --- |
| 本地 | `make dev` | [env_local.toml](app/core/config/env_local.toml) | 开启 | DEBUG 文本 |
| 测试 | `APP_ENV=test make dev` | [env_test.toml](app/core/config/env_test.toml) | 开启 | DEBUG 文本 |
| 生产 | `APP_ENV=prod`，也是容器默认值 | [env_prod.toml](app/core/config/env_prod.toml) | 关闭 | INFO JSON |

只在本地需要连接外部服务时，将 [.env.example](.env.example) 复制为 `.env`，取消相应注释并填写实际值。测试和生产环境通过部署平台注入连接地址和凭据。不要将凭据写入 TOML 或提交到 Git。

`make dev` 监听 `app/` 下的 Python 文件和当前环境的 TOML。更改 `.env`、项目名或进程变量后重新启动。环境变量以 `APP_` 开头，应用字段直接写为 `APP_API_DOCS_ENABLED`，其他分组写为 `APP_LOG_LEVEL`、`APP_MYSQL_POOL_SIZE` 等。

### 反向代理

下表以外部访问 `/api/health` 为例。一个前缀只配置一次。

| 网关转发给服务的路径 | `APP_API_PREFIX` | `UVICORN_ROOT_PATH` | 直连后端的探针路径 |
| --- | --- | --- | --- |
| `/api/health` | `/api` | 不设置 | `/api/health` |
| `/health` | 留空 | `/api` | `/health` |

服务前缀同时作用于接口、探针和文档。网关移除前缀时，Uvicorn 通过 `root_path` 告知框架外部路径，供文档和重定向使用。将 `UVICORN_ROOT_PATH` 传给启动进程，应用读取的 `.env` 对 Uvicorn 启动参数无效。

## 添加模块

在 [app/modules](app/modules/) 下按业务领域或独立功能建包。可以参考 [健康检查模块](app/modules/health/router.py)，在模块的 `router.py` 中定义接口，再到 [app/api/router.py](app/api/router.py) 注册路由。

健康检查模块只定义 `/health` 和 `/ready` 两个接口，复用 [存储探测逻辑](app/core/storage/readiness.py)。业务模块按需添加请求与响应模型、服务和 ORM 模型，模块之间通过公开服务协作。

| 入口 | 职责 |
| --- | --- |
| [app/main.py](app/main.py) | 创建应用、挂载中间件、异常处理器和路由 |
| [app/api/router.py](app/api/router.py) | 通过 `include_router()` 挂载模块公开的路由 |
| [app/api/dependencies.py](app/api/dependencies.py) | 用类型注解在路由中注入会话、缓存、锁和共享客户端 |
| [app/core/lifespan.py](app/core/lifespan.py) | 管理日志、共享资源和调度器的启动与关闭顺序 |
| [app/core/resources.py](app/core/resources.py) | 创建和释放每个进程共享的客户端与会话工厂，供接口和定时任务复用 |
| [app/models/registry.py](app/models/registry.py) | 显式导入继承 `app.models.Base` 的模型，供 Alembic 识别 |
| [app/tasks.py](app/tasks.py) | 集中注册各业务模块提供的异步任务 |

接口使用 [`ApiResponse[T]`](app/schemas/common.py) 返回 `code`、`message` 和 `data`。成功时 `code` 为 0，失败时与 HTTP 状态码一致。业务层可以抛出 [ServiceError、NotFoundError 或 ConflictError](app/core/errors.py)，分别对应 400、404 和 409。错误消息会直接返回给调用方，只填写可公开的信息。

参数校验失败时，422 响应的 `data` 包含字段路径和提示。未预期的异常返回通用 500 提示，排查时通过响应头 `X-Request-ID` 关联访问日志。

## 按需启用资源

### MySQL 与迁移

设置 `APP_MYSQL_URL`，使用 `mysql+aiomysql://` 协议，用户名和密码中的特殊字符需要 URL 编码。接口通过 `SessionDep` 获取当前请求的异步会话。注册依赖 MySQL 的定时任务时，先确认 `resources.session_factory` 可用，每次执行任务时再创建独立会话。写入事务由业务代码显式提交。

注册模型后，先检查目标环境和数据库，再生成并审阅迁移脚本。

```sh
make db-current
make db-revision message="add initial tables"
# 审阅 migrations/versions/ 下的变更后再执行
make db-upgrade
```

在线迁移只校验 MySQL 配置，使用独立短连接。自动生成会跳过空变更，未注册的表不会自动生成删表操作。生产环境应由部署流程统一执行迁移，避免多个 worker 同时升级。

### Redis、缓存和分布式锁

设置 `APP_REDIS_URL`，使用 `redis://` 或启用 TLS 的 `rediss://`。默认键前缀为 `项目名:环境`，可在 `[redis]` 中通过 `key_prefix` 覆盖。

- `RedisDep` 提供原始客户端。直接操作 Redis 时由调用方管理键名。
- `CacheDep` 提供文本缓存，自动添加前缀及 `:cache:`，默认有效期 300 秒。
- `LockDep` 提供分布式锁，自动添加前缀及 `:lock:`。默认立即尝试获取，租约为 30 秒，持锁期间自动续期。调用方应处理锁竞争和任务取消。

### 定时任务

在 `register_tasks()` 中注册异步函数。固定间隔与五段式 cron 二选一。默认时区为 `Asia/Shanghai`，可通过 `APP_SCHEDULER_TIMEZONE` 调整。

| `APP_SCHEDULER_MODE` | 行为 |
| --- | --- |
| `off` | 默认关闭 |
| `local` | 每个进程都运行调度器 |
| `distributed` | 必须配置 Redis，共享锁前缀的进程竞争调度权 |

接管期间错过的任务不会补跑。任务需要自行保证幂等，在 `finally` 中清理资源并继续传播取消信号。Redis 故障会触发重试，调度循环遇到其他未预期异常会记录 `scheduler.disabled` 并停止本进程调度，恢复前需排查原因并重启该进程。

### 阿里云 OSS

按 [.env.example](.env.example) 设置地域、Bucket 和凭据，临时凭据需要同时配置安全令牌。通过 `ObjectStorageDep` 注入异步客户端封装。上传与签名共用访问域名，可用 `APP_OSS_CUSTOM_DOMAIN` 配置已绑定 Bucket 的 HTTPS 域名。

使用 [generate_object_key()](app/core/storage/object_key.py) 在业务目录中生成 UUID 相对键。数据库保存相对键，存储层自动添加 `项目名/环境` 前缀。`put_object()` 以私有权限上传并返回 SDK 的 `PutObjectResult`。业务层确认读取权限后调用 `signed_get_url()`，默认有效期为 900 秒。签名不会检查对象是否存在。

### 出站 HTTP 与日志

使用 `HttpClientDep` 复用 HTTPX 客户端。需要传递请求 ID 时，从 [app.core.http](app/core/http.py) 导入 `request_id_headers`，仅在调用可信服务的那一次请求传入 `headers=request_id_headers()`。共享客户端由应用关闭。

业务事件通过 `app.core.logging.event()` 记录，使用固定事件名和简单字段。避免传入完整请求体、凭据或签名链接。访问日志使用路由模板，未匹配路径显示为 `unmatched`。

默认输出到控制台。设置 `APP_LOG_FILE_ENABLED=true` 后，同时写入 `logs/app.log`，按 UTC 日期和大小轮转。文件队列满时丢弃新的文件副本，控制台仍正常输出。停机时应用最多等待写入线程 5 秒，超时会告警，进程退出时剩余记录可能丢失。

## 代码检查

`make check` 依次运行 Ruff 检查、格式检查和 ty 类型检查。`make fix` 修复可自动处理的问题，`make fmt` 格式化代码。提交钩子同时校验 Conventional Commits 格式。

## Docker 启动与验证

在仓库根目录构建镜像并启动容器。如果本机正在运行 `make dev`，先停止它以释放 8000 端口。

```sh
docker build -t fastapi-boilerplate .
docker run --rm -p 127.0.0.1:8000:8000 fastapi-boilerplate
```

镜像默认使用生产配置（`APP_ENV=prod`）。生产环境关闭了 API 文档，模板也没有注册根路由，所以 `/docs` 和 `/` 都会返回 404。服务启动后，在另一个终端请求 `/health`。如果设置了 `APP_API_PREFIX=/api`，请改用 `/api/health`。

```sh
curl -i http://127.0.0.1:8000/health
```

服务正常时会返回 HTTP 200 和以下 JSON 响应。

```json
{"code":0,"message":"ok","data":{"status":"ok"}}
```

要查看接口文档，可用同一镜像再启动一个测试容器，映射到本机 8001 端口，然后打开 [Swagger UI](http://127.0.0.1:8001/docs)。

```sh
docker run --rm -e APP_ENV=test -p 127.0.0.1:8001:8000 fastapi-boilerplate
```

镜像以非 root 用户运行，默认启动一个 Uvicorn 进程。容器的存活检查访问本地 8000 端口，并读取配置中的服务前缀。部署平台可另外配置就绪探针。启用文件日志并挂载目录时，确保 UID/GID `10001:10001` 对日志目录具有写权限。
