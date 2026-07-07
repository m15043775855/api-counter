# -*- coding: utf-8 -*-
"""
gunicorn 生产配置。

并发模型说明：
- 本服务的瓶颈是「等待外部接口响应」（IO 密集），不是 CPU 密集。
- 因此用「多进程 + 多线程」组合：workers 个进程，每个进程 threads 个线程。
- 总并发能力 ≈ workers * threads 个请求同时处理。

注意：
- 计数器/配额是「进程内内存 + SQLite 持久化」。多进程下每个进程有独立的内存计数器，
  但都读写同一个 SQLite 文件。为保证多进程配额准确，扣减以数据库为准（见 counter 的持久化）。
- 如果要严格的多进程强一致，建议 workers=1 + 多线程（threads 调大），
  这样所有请求共享同一个内存计数器，配额绝对精确。
"""
import os

# 加载 .env（若存在），让 BIND/THREADS/WORKERS 等配置从 .env 读取
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))
except ImportError:
    pass

# 绑定地址
bind = os.environ.get('BIND', '0.0.0.0:5001')

# 进程数：IO 密集型服务，1 个进程即可（配合多线程）；
# 若追求吞吐可设为 CPU 核数，但要注意多进程配额一致性
workers = int(os.environ.get('WORKERS', '1'))

# 每个进程的线程数：处理并发请求的关键，外部接口慢就调大。
# 本服务是 IO 密集型（大部分时间在等第三方接口响应），线程可以开大，
# 默认 128，即单进程最多同时处理 128 个请求。可用环境变量 THREADS 覆盖。
threads = int(os.environ.get('THREADS', '128'))

# 使用 gthread 工作模式（多线程）
worker_class = 'gthread'

# 单个 worker 处理请求超时（秒），要大于外部接口最大超时
timeout = int(os.environ.get('GUNICORN_TIMEOUT', '60'))

# 优雅重启
graceful_timeout = 30

# 日志
accesslog = '-'
errorlog = '-'
loglevel = 'info'
