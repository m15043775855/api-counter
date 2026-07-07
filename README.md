# API Call Counter - 外部接口调用计数服务

独立的 Python + Flask 微服务，封装外部 HTTP 接口调用并记录调用次数，支持并发请求。

## 功能

- 🔗 统一封装外部 HTTP 调用（GET / POST）
- 🔢 线程安全的调用次数计数（threading.Lock）
- 💾 调用记录持久化（SQLite）
- 📊 调用统计查询接口（按接口名、时间范围）
- 🔄 应用重启自动恢复计数器

## 快速启动

```bash
cd api-counter

# 安装依赖
pip install -r requirements.txt

# 启动开发服务器
python run.py
```

访问 http://localhost:5000

## API 接口

### 1. 代理调用外部接口

```
POST /api/call
Content-Type: application/json

{
  "api_name": "天气API",
  "url": "https://api.example.com/weather",
  "method": "GET",
  "headers": {},
  "params": {"city": "北京"}
}
```

### 2. 查询调用统计

```
GET /api/stats                          # 所有接口统计
GET /api/stats?api_name=天气API          # 指定接口统计
GET /api/stats?start_time=2024-01-01&end_time=2024-12-31  # 时间范围
```

### 3. 查询调用记录明细

```
GET /api/stats/records                  # 所有记录
GET /api/stats/records?api_name=天气API&page=1&size=20
```

## 技术栈

- Python 3.8+
- Flask 2.3
- Flask-SQLAlchemy（ORM）
- SQLite（数据库）
- requests（HTTP 客户端）
- threading.Lock（并发安全）

## 并发能力说明

**本服务支持并发请求。** 计数、扣费、并发限制都是线程安全的（`threading.Lock`），
高并发下不会超扣或少扣（已通过 100 并发压测验证）。

- **开发环境**：`python run.py` 已开启多线程（`threaded=True`），可并发处理请求，但性能有限。
- **生产环境**：用 gunicorn 多线程模式，并发能力更强。

因为本服务的瓶颈是「等待外部接口响应」（IO 密集型），推荐 **单进程 + 多线程** 模式：
- 所有请求共享同一个内存计数器，配额绝对精确
- 多线程可同时转发大量外部请求

## 生产部署

```bash
# 推荐：用配置文件启动（单进程 + 32 线程）
gunicorn -c gunicorn_conf.py wsgi:app

# 或手动指定线程数
gunicorn -w 1 --threads 32 -b 0.0.0.0:5001 wsgi:app
```

可通过环境变量调整并发：
- `THREADS=64` 提高单进程并发线程数（外部接口越慢，应调越大）
- `WORKERS=1` 建议保持 1，确保配额内存计数器强一致

## 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| DATABASE_URL | 数据库连接 | sqlite:///data/api_counter.db |
| EXTERNAL_CALL_TIMEOUT | 外部调用超时（秒） | 10 |
| LOG_LEVEL | 日志级别 | INFO |
