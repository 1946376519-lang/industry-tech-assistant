# 五人浏览器试用的服务器交付包

这是可检查的自托管配置和源码打包工具。当前没有服务器、域名或已发布地址；未执行 Docker 构建、GPU 容器推理、TLS 签发、外网或五台电脑验收。Linux 容器中的 CUDA/驱动、设备显存、镜像依赖和实际网络仍须在选定服务器上核实。

## 使用方式与边界

成员在 Windows/Mac 的现代浏览器中打开同一个可信 HTTPS 地址，分别使用 `member1` 至 `member5` 的个人凭据。成员不用安装 Python、CUDA、BGE 或下载模型。每人的项目保存在自己的浏览器中，并可导出后交给负责人汇总；这些凭据控制入口，不提供服务器端个人项目空间或协作数据库。浏览器清理数据、换设备或换站点域名会影响本机存档，应先导出。

服务器目标是安装 NVIDIA 驱动及 NVIDIA Container Toolkit 的 Linux x86_64 GPU 主机，并有 Docker Engine、Docker Compose **2.30.0 或更新版本**、可用磁盘和足够显存。这里不承诺最低显存、五人吞吐量或容器工业性能。仅 BGE 使用 GPU；它沿用固定权重、FP16、批量3、512 token 上限和原评分阈值，不训练模型。

入口为 Caddy HTTPS 反向代理：所有应用路径（页面、资源、API、`/healthz`、`/api/model-usage`、文档路径）均经过同一个 BasicAuth。HTTP 80 只用于证书流程及转 HTTPS；不要在 HTTP 上发送凭据。只发布 80/443，不发布 8000/8765 或 Caddy 管理端口。服务器防火墙也只允许所需入口和受限管理员 SSH；不要另开 app/BGE 直连入口。

app 只有一个进程，BGE 也只有一个进程。BGE 绑定 app 私有网络命名空间的 `127.0.0.1:8765`，满足现有客户端的 loopback 限制；不是面向用户的服务。app 另有出站网络以访问现有 DeepSeek、OpenAlex 和 CNIPA。离线 BGE 不主动下载权重。位于中国大陆的主机能否连通镜像仓库、Python/CUDA 依赖源、证书机构及各上游，必须另行实测；本包不保证网络可达，也不配置代理或替换数据源。

app 接受私有连接上的代理头以保留 HTTPS 重定向；这依赖于 app 没有公开端口、私网没有不可信容器、且 Caddy 重置客户端的转发头。不要将其他服务接入这些网络或额外发布 app 端口。若网络拓扑改变，应先把可信代理来源收紧到实际 Caddy 地址/网段再重新验收。

## 生成与核对交付 ZIP（开发机）

在最终 UI 验证后，从仓库根目录执行；Windows 可将 `python` 换为 `.\.venv\Scripts\python.exe`：

```text
python deploy/package.py build --output outputs/team-deployment/source-bundle.zip
python deploy/package.py verify outputs/team-deployment/source-bundle.zip
```

输出 ZIP、同名 `.sha256`，以及 ZIP 内的 `BUNDLE-MANIFEST.json`（逐文件大小和 SHA-256）。已有输出不会覆盖。可在另一台管理机用 `sha256sum -c source-bundle.zip.sha256` 核对传输，再运行包内校验脚本。校验只说明文件与清单一致，不构成来源认证或语义准确率证明。

打包采用运行源码白名单：app/BGE 顶层 Python、公开静态资源、两份依赖说明和列明的 deploy 文件。它不递归复制仓库；拒绝符号链接/目录联接的运行文件，并排除 `.env`、`.git`、`.venv`、outputs/output、演示材料与测试夹具目录、模型、私有导出和本机配置。Dockerfile 各自还有默认拒绝的构建上下文白名单。源码内主动写入的秘密或放入公开静态目录的资料仍需要开发者负责；本工具不声称能识别任意正文中的秘密。

最终UI采用已确认的 UI/UX Pro Max 工作台。本地样式和完整 ES Modules 模块图统一从 `/assets/20261025-paper-recovery/` 加载（包含流式评分、来源状态诊断和已有论文本地重排）；不依赖外部字体或 CDN。上一版 `/assets/20261025-workbench/` 已撤下，旧 `workbench.css` 不进入新交付包。保留 `/assets/20261025-uipro-live/`、`/assets/20261025-uipro/`、`/assets/20261025-complete-demo/`、`/assets/20261025-team-trial/` 和 `/static/` 作为兼容入口。升级时应整体替换页面和静态资源，并重启 app，不能只覆盖首页或单独替换一个模块。`app/static/workbench.mjs` 和 `app/static/workbench-summary.mjs` 继续承担导航与真实状态投影；`app/static/uipro.css` 与 `app/static/paper-recovery.mjs` 均为必需资源，构建或清单校验发现缺失时会拒绝交付包。服务器验收需同时确认新版 `app.mjs`、`workbench.mjs`、`workbench-summary.mjs`、`paper-recovery.mjs` 和 `uipro.css` 返回200且类型正确，旧模块缓存不应影响新版入口。独立预览的 `app.js` 与合成材料不进入正式程序或部署包。

## 管理员配置（选定服务器后）

1. 将经核对的源码包解压到服务器专用目录。由管理员在仓库外建立权限700的私有目录，将 `deploy/examples/` 中三份示例分别复制为该目录的 `compose.env`、`app.env`、`auth.env`，权限均设600。不要把私有文件、完整 `docker inspect`、完整 Compose 配置或服务器环境日志放回仓库/交付 ZIP。
2. 取得实际域名和可信 TLS 条件，将域名 DNS 指向该服务器，并让证书机构可达 80/443。将 `SITE_DOMAIN` 改为该域名，`PRIVATE_CONFIG_DIR` 和 `BGE_WEIGHTS_DIR` 改为真实绝对 Linux 路径。不要用示例域名或普通远程 HTTP；同源 HTTPS 是页面中 `crypto.subtle` 原文校验及本机项目流程的必要条件。若只有局域网或私有域名，需另外落实所有成员信任的证书与远程入口，不能把局域网地址当作外网地址。
3. 在服务器外部缓存/传输既有 `BAAI/bge-reranker-v2-m3` 固定修订 `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` 的七个文件；不要改用仓库最新权重。`bge_service/engine.py` 会核对每个文件的大小和 SHA-256。挂载目录需可被容器 UID10001读取，但不得允许容器写入；模型文件不在源码包中。传输模型与安装镜像依赖是管理员阶段，不会发生在成员浏览器。
4. 为每个人设置不同的长密码。在有官方 Caddy 镜像的管理机执行以下命令，交互输入密码，每人重复一次；把生成的 bcrypt 哈希粘到私有 `auth.env` 对应行。不要把明文密码写入命令参数、源码或示例。固定用户名分别为 `member1`…`member5`。原始环境文件不加引号、不转义 `$`；Compose 使用 `format: raw` 保留 bcrypt 字符。

```text
docker run --rm -it caddy:2.11.7-alpine caddy hash-password --algorithm bcrypt
```

5. 先将 `app.env` 的模型密钥留空，可启动手工工作流并做零付费验收。只有管理员在获得实际模型调用授权后才在私有 `app.env` 配置 DeepSeek 和可选 OpenAlex 密钥。不要配置其他环境覆盖项。
6. 运行本地预检（只读配置，不输出密码/密钥/哈希）：

```text
python deploy/check_config.py --private-dir /实际私有目录
```

预检拒绝缺失/重复/明文/占位哈希、重复环境字段、非私有文件权限及额外的运行预算覆盖项。它只验证 bcrypt 结构和五份哈希不同，不证明明文密码质量；管理员需确保每人密码不同。预检不查询域名、证书、GPU、文件权属映射或上游。

## 启动与零付费验收（管理员）

下列命令是准备好的操作步骤，本轮未执行。先核对 GPU 驱动及 Container Toolkit；再检查 Compose 配置并构建。将 `/实际私有目录` 换为真实路径：

```text
docker compose --env-file /实际私有目录/compose.env -f deploy/compose.yaml config --quiet
docker compose --env-file /实际私有目录/compose.env -f deploy/compose.yaml build
docker compose --env-file /实际私有目录/compose.env -f deploy/compose.yaml run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
docker compose --env-file /实际私有目录/compose.env -f deploy/compose.yaml up -d
docker compose --env-file /实际私有目录/compose.env -f deploy/compose.yaml ps
```

`compose.yaml` 是有效 JSON 形式的 YAML，便于无额外依赖做本地配置检查。BGE 首次启动会读取约2.3GB固定文件进行哈希核对及加载，需等待其健康检查就绪；app 的健康不代表 BGE 已就绪。镜像构建会在服务器下载依赖，但不包含模型下载命令。Python 基础镜像目前固定3.12系列、直接依赖固定版本；传递依赖和镜像 digest 尚未做真实服务器发布锁定，验证后应记录实际镜像 digest 与运行版本。Torch 目标为官方 CUDA12.8 索引的2.10.0，engine 会进一步要求实际版本为 `2.10.0+cu128`；Transformers为4.57.6。不能把宿主机旧实测结果写成本次 GPU 容器验收。

上线前逐项核对：

- 不带凭据访问 HTTPS 的 `/`、任意静态模块、`/healthz`、`/api/config-status`、`/api/model-usage`、`/openapi.json` 和任意 API 均应401；错误凭据也应401。服务器的8000/8765端口必须无法外部连接。
- 五个账号各自通过浏览器的 HTTPS 证书检查及认证；确认 `window.isSecureContext` 和 `Boolean(crypto.subtle)` 为真。页面所有 API 使用同一源，不增加跨域直连或跳过 TLS。
- 读取 `/healthz`、`/api/retrieval-status`、`/api/model-usage`、`/api/paper-source-status` 和 `/api/patent-source-status`：这些 GET 不调用付费模型；两个来源状态接口也不访问上游。确认 BGE 显示固定模型/修订、CUDA/FP16；费用保护启用、并发1、每日预算2元；新账本初始调用0，升级应延续已有记录。空密钥时 AI 操作应报告未配置；不要通过真实模型请求做连通性探测。
- 用已有公开论文记录验证“使用当前检索主题→仅重排已有论文”：即使数据库额度耗尽，仍应可在本地BGE就绪时重排，逐批显示真实分数并保留缺摘要原因；不调用OpenAlex或DeepSeek，不改变原获取时间、查询与覆盖范围。停止或失败须保留已完成批次，不混入旧分数。
- 完成五人分别新建/保存/刷新恢复/导出/导入的浏览器检查。认证账号不能隔离同一浏览器源下的本机存档，公共电脑须使用不同浏览器配置文件。
- 用授权的检索材料验收 NDJSON 事件逐行到达；Caddy 已设置 `flush_interval -1`、不设置 `response_buffers`、关闭压缩，不能再加会聚合 NDJSON 的 CDN/代理。客户端断开时此低延迟模式可能让后端继续完成请求；不要把关页等同于取消外部用量。

## 费用与数据保留

五个用户**共用**一个北京时间每日2元的保守费用保护、每日100次上限、有界等待队列和单并发；不是每人2元，也不是平台实账。发送前预留，超时/取消/未知结果保留预留，无自动重试。预算路径固定 `/runtime/model-runtime/ledger.sqlite3`，落在持久卷 `industry-tech-assistant-runtime`。只允许一个app实例，不能扩worker/replica或启动另一套保护账本来绕开限制。

论文源站的额度/限流冷却状态和专利官方正文快照保存在单个app进程内。来源状态为未知或冷却到期，只表示尚未取得新的上游结果，不表示数据库已经恢复。重启会清空这些进程内状态和正文缓存，但不会重置供应商当天额度或持久化模型预算；不能靠重启恢复额度。

重启保留该卷及 Caddy `/data` 证书卷。不要执行 `docker compose down -v`、删除/替换账本或在同日复制空卷；这会破坏连续预算。管理员备份运行元数据也须私下保存。停机维护先停止入口并让活动请求结束，再停止服务、备份卷；恢复时继续同一份账本。更新 app 时同时重建 app/BGE 容器，使 BGE 重新加入 app 的网络命名空间，并保留现有命名卷。凭据撤销/轮换后需重建 Caddy 容器；管理员 API已关闭，不提供公开配置页面。

## 已核对的官方来源（2026-10-25）

- [Caddy BasicAuth](https://caddyserver.com/docs/caddyfile/directives/basic_auth)：哈希凭据、全站认证、必须使用安全传输。
- [Caddy reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)：低延迟不缓冲模式、零重试及其断开连接行为。
- [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https) 与 [官方 Docker 镜像](https://hub.docker.com/_/caddy)：HTTPS前提和持久化 `/data`，已核对2.11.7镜像标签。
- [Compose services](https://docs.docker.com/reference/compose-file/services/)：2.30起支持原样环境文件、共享服务网络命名空间、只读长格式挂载。
- [Compose GPU](https://docs.docker.com/compose/how-tos/gpu-support/) 与 [私有网络](https://docs.docker.com/reference/compose-file/networks/)：GPU预留要求与网络隔离。
- [Docker构建上下文](https://docs.docker.com/build/concepts/context/)：Dockerfile专用忽略规则。
- [Uvicorn设置](https://uvicorn.dev/settings/)：私有代理的转发头与HTTPS协议保留。
- [PyTorch官方历史版本](https://pytorch.org/get-started/previous-versions/)：2.10.0的CUDA12.8安装来源。
