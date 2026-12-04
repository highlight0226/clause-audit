# legacy · 旧版实现

这里保存早期基于 Python 的实现，仅作参考或特殊场景备选。**日常使用请回到项目根目录双击 `start.bat`。**

- `server.py`：旧版 Python HTTP 服务，带 `/api/*` 接口和上传会话，与当前「纯静态服务 + 浏览器目录句柄」架构不兼容。如需运行：`python legacy/server.py`。
- `config.example.json`：旧版配置样例。当前架构不使用 `config.json`；加载过的标准只在浏览器页面会话内保存，重启后清空。

这两个文件不参与推荐启动流程，复制给别人时可以一并带走，也可以删掉。
