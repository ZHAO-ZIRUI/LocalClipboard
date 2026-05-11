# LocalClipboard

一个用于内网环境的纯文本临时剪贴板。相同 Token 进入同一个剪贴板房间，不同 Token 的内容互相隔离。内容只保存在后端内存中，服务重启后清空。

## 启动后端

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## 启动前端

```bash
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

默认前端开发地址是 `http://localhost:5174`。同一内网设备访问时，将 `localhost` 替换为运行前端机器的内网 IP。

如需指定后端地址：

```bash
VITE_API_BASE=http://192.168.1.10:8000 npm run dev -- --host 0.0.0.0
```

## Docker 打包

构建 `0.1.1` 镜像：

```bash
docker build -t local-clipboard:0.1.1 .
```

运行容器：

```bash
docker run --rm -p 8888:8000 local-clipboard:0.1.1
```

容器启动后，本机访问 `http://localhost:8888/`。同一内网设备访问时使用：

```text
http://<运行机器内网IP>:8888/
```
