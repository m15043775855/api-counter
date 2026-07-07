# 阿里云 ECS 部署手册 — API 计数网关

本手册把 `api-counter` 部署到阿里云 ECS（假设系统为 CentOS/Alibaba Cloud Linux 或 Ubuntu）。
架构：客户/浏览器 → Nginx(80/443) → gunicorn(127.0.0.1:5001) → Flask 应用 → 第三方接口。

---

## 一、准备工作

### 1.1 阿里云安全组放行端口
在 ECS 控制台 → 安全组 → 入方向，放行：
- **80**（HTTP）、**443**（HTTPS，如果配域名证书）
- **22**（SSH，通常已开）
- ⚠️ **不要**对公网放行 5001，网关只让 Nginx 本机访问，更安全。

### 1.2 登录服务器
```bash
ssh root@你的ECS公网IP
```

---

## 二、安装运行环境

> ⚠️ 系统自带的 python3 可能是 3.6（Alibaba Cloud Linux 3 / CentOS），版本太低跑不了
> （本项目要求 Python ≥ 3.8）。下面单独装一个高版本 Python，不动系统默认的。

### Alibaba Cloud Linux 3 / CentOS 8+（用 dnf）
```bash
# 优先装 3.11
dnf install -y python3.11 python3.11-pip nginx git

# 若上面报错找不到 python3.11，改装 3.8：
# dnf install -y python38 nginx git
```

确认装上的高版本（下一步创建虚拟环境要用它）：
```bash
python3.11 --version    # 或 python3.8 --version
```

> 说明：Alibaba Cloud Linux 3 基于 RHEL8，用 `dnf`，不是 `apt`。
> venv 模块已内置在 python 里，无需单独安装 python3-venv。

### Ubuntu（如果你用的是 Ubuntu 系统）
```bash
apt update && apt install -y python3 python3-venv python3-pip nginx git
python3 --version
```

---

## 三、上传代码

### 方式 A：git（推荐）
```bash
mkdir -p /opt && cd /opt
git clone <你的仓库地址> api-counter
cd api-counter
```

### 方式 B：本地打包上传
本地执行（在 api-counter 目录）：
```bash
# 打包时排除 venv、数据库、缓存
tar --exclude='venv' --exclude='data' --exclude='__pycache__' -czf api-counter.tar.gz .
scp api-counter.tar.gz root@你的ECS公网IP:/opt/
```
服务器执行：
```bash
mkdir -p /opt/api-counter && tar -xzf /opt/api-counter.tar.gz -C /opt/api-counter
cd /opt/api-counter
```

---

## 四、创建运行用户和虚拟环境

```bash
# 创建非 root 运行用户（安全）
useradd -r -s /sbin/nologin appuser || true

cd /opt/api-counter

# 用上一步装的高版本 python 创建虚拟环境（装了 3.11 就用 python3.11，装了 3.8 就用 python3.8）
python3.11 -m venv venv

# 确认 venv 里是高版本（应显示 3.11.x 或 3.8.x，不是 3.6）
./venv/bin/python --version

# 装依赖（全用 venv 里的 pip，跟系统默认 python3.6 无关）
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt

# 创建数据目录（SQLite 数据库存这里）
mkdir -p data

# 目录归属给运行用户
chown -R appuser:appuser /opt/api-counter
```

---

## 五、配置环境变量（关键）

```bash
cd /opt/api-counter
cp .env.example .env

# 生成一个随机 SECRET_KEY
./venv/bin/python -c "import secrets;print(secrets.token_hex(32))"
```

编辑 `.env`（`vi .env`），至少改这几项：
```
APP_ENV=production
SECRET_KEY=上一步生成的随机字符串
ADMIN_PASSWORD=你的管理员强密码
SESSION_COOKIE_SECURE=false     # 配了 HTTPS 再改 true
```

> ⚠️ APP_ENV=production 时如果没设 SECRET_KEY，服务会拒绝启动，这是有意的安全保护。

改完权限：
```bash
chmod 600 .env && chown appuser:appuser .env
```

---

## 六、注册为系统服务（开机自启 + 崩溃自动重启）

```bash
# 复制 systemd 单元文件
cp /opt/api-counter/deploy/api-counter.service /etc/systemd/system/

# 若你的部署路径不是 /opt/api-counter，编辑该文件里的 WorkingDirectory / ExecStart

systemctl daemon-reload
systemctl enable api-counter
systemctl start api-counter

# 查看状态
systemctl status api-counter
# 查看日志
journalctl -u api-counter -f
```

本机验证网关起来了：
```bash
curl -I http://127.0.0.1:5001/
```

---

## 七、配置 Nginx 反向代理

```bash
cp /opt/api-counter/deploy/nginx.conf.example /etc/nginx/conf.d/api-counter.conf
# 编辑 server_name 改成你的域名或公网IP
vi /etc/nginx/conf.d/api-counter.conf

# 测试配置并重载
nginx -t && systemctl restart nginx
systemctl enable nginx
```

浏览器访问 `http://你的域名或IP`，应能看到管理后台登录页，用 admin + 你设的 ADMIN_PASSWORD 登录。

---

## 八、（可选但推荐）配置 HTTPS

客户要传 API Key，明文 HTTP 会被截获，强烈建议上 HTTPS：
1. 阿里云申请免费 SSL 证书（或用 certbot），下载 Nginx 格式证书；
2. 证书传到 `/etc/nginx/ssl/`；
3. 用 `nginx.conf.example` 里注释的 HTTPS 段替换 HTTP 段；
4. `.env` 里 `SESSION_COOKIE_SECURE=true`，重启：`systemctl restart api-counter nginx`。

---

## 九、数据备份

数据全在 `/opt/api-counter/data/api_counter.db`（SQLite 单文件），定期备份即可：
```bash
# 手动备份
cp /opt/api-counter/data/api_counter.db /opt/backup/api_counter_$(date +%F).db

# 加到 crontab 每天凌晨备份（crontab -e）
0 3 * * * cp /opt/api-counter/data/api_counter.db /opt/backup/api_counter_$(date +\%F).db
```

---

## 十、更新代码后重新部署

```bash
cd /opt/api-counter
git pull                                   # 或重新上传覆盖
./venv/bin/pip install -r requirements.txt # 依赖有变动时
systemctl restart api-counter              # 重启生效
```

> systemd 会干净地停掉旧进程再起新的，不用手动 pkill。

---

## 常见问题

- **服务起不来**：`journalctl -u api-counter -n 50` 看报错。多半是 `.env` 没配 SECRET_KEY，或 data 目录没权限。
- **502 Bad Gateway**：网关没起来或端口不对，检查 `systemctl status api-counter` 和 Nginx 里的 proxy_pass 端口。
- **中文乱码**：接口已配 `ensure_ascii=False`，返回真实 UTF-8，浏览器/客户端正常显示。
- **配额不准**：确保 `WORKERS=1`（多进程会各算各的内存计数器）。
- **`apt: command not found`**：Alibaba Cloud Linux / CentOS 用 `dnf`，不是 `apt`。
- **python 版本还是 3.6**：确认创建 venv 时用的是 `python3.11`（或 `python3.8`），不是 `python3`。可用 `./venv/bin/python --version` 核对。
- **Nginx 502 且日志报 `Permission denied` 连 127.0.0.1:5001**：
  这是 RHEL 系（含 Alibaba Cloud Linux）的 SELinux 默认禁止 Nginx 发起网络连接。执行放行：
  ```bash
  setsebool -P httpd_can_network_connect 1
  systemctl restart nginx
  ```
- **dnf 找不到 nginx 包**：先启用 EPEL：`dnf install -y epel-release` 再装。
