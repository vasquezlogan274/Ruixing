# LUCKIN AI 点单台 · Streamlit Community Cloud 版

聊天式瑞幸点单应用：选门店、搜索实时菜单、选择规格、购物车、语音点单、订单预览、真实下单、微信支付二维码、订单状态/取餐码。

这个目录是一个**可以直接推到 GitHub 并从 Streamlit Community Cloud 部署**的独立仓库，不依赖旧的 Flask 本地服务，也不需要二维码页/公网隧道。

![Streamlit 点单台](docs/preview.png)

## 功能

- **门店选择**：城市/商圈预设 + 附近门店列表，按营业状态和距离排序。
- **实时菜单**：调用瑞幸官方 MCP 的 `searchProductForMcp`。
- **规格选择**：读取 `queryProductDetailInfo` 属性树，通过 `switchProduct` 链式切换杯型、温度、咖啡豆、浓度、糖度等。
- **购物车与核价**：`previewOrder` 获取到手价、优惠、预计取餐时间。
- **语音点单**：`st.audio_input` 录音 → 内存中 WAV → 本地 Whisper tiny 离线识别 → 自动搜索/选规格/加购。音频**仅用于识别，不写入磁盘、不保存音频文件**。
- **真实下单**：确认后调用 `createOrder`，使用官方返回的 `payOrderUrl` 在服务端生成微信支付二维码。
- **订单状态/取餐码**：查询 `queryOrderDetailInfo`，支持取消未支付订单。
- **Streamlit Cloud 友好**：Token 放 Secrets、状态放 `st.session_state`、二维码在服务端生成。

## 本地运行

```powershell
cd streamlit_cloud

python -m venv .venv
.venv\Scripts\activate

pip install -r requirements.txt

copy .streamlit\secrets.toml.example .streamlit\secrets.toml
# 编辑 .streamlit\secrets.toml，填入真实 Token

streamlit run streamlit_app.py
```

浏览器打开 `http://localhost:8501`。

### 不创建虚拟环境也可以

```powershell
pip install -r requirements.txt
copy .streamlit\secrets.toml.example .streamlit\secrets.toml
streamlit run streamlit_app.py
```

Windows 下配置好 Secrets 后，也可以直接双击 `run_local.bat`。

### Secrets 格式

`.streamlit/secrets.toml`：

```toml
LUCKIN_MCP_TOKEN = "你的瑞幸 MCP Token"

# 可选
# LUCKIN_MCP_URL = "https://gwmcp.lkcoffee.com/order/user/mcp"
```

Token 获取：[open.lkcoffee.com/mcp](https://open.lkcoffee.com/mcp)  
官方文档：[open.lkcoffee.com/docs](https://open.lkcoffee.com/docs)

> `.streamlit/secrets.toml` 已在 `.gitignore` 中，不要提交。

## 部署到 Streamlit Community Cloud

### 1. 推送到 GitHub

把 `streamlit_cloud/` 目录中的文件作为仓库根目录推送到 GitHub：

```text
streamlit_app.py
luckin_mcp.py
requirements.txt
.streamlit/config.toml
.streamlit/secrets.toml.example
models/...
docs/...
README.md
.gitignore
```

不要提交 `.streamlit/secrets.toml`。

### 2. 创建 Streamlit App

1. 打开 [share.streamlit.io](https://share.streamlit.io/)。
2. 使用 GitHub 登录。
3. 点击 **New app**。
4. 选择仓库和分支。
5. **Main file path** 填：

```text
streamlit_app.py
```

6. 打开 **Advanced settings**，建议 Python 3.12。
7. 在 **Secrets** 中粘贴：

```toml
LUCKIN_MCP_TOKEN = "你的瑞幸 MCP Token"
```

8. 点击 **Deploy**。

部署完成后，Streamlit 会给出一个 `https://<app-name>.streamlit.app` 地址。打开就是点单程序本身，不需要再生成二维码或跳转页。

## 语音点单

1. 打开主页面中的 **🎙️ 语音点单**。
2. 点击录音，允许浏览器麦克风权限。
3. 说：

```text
大杯冰美式少甜
```

4. 点击 **识别并点单**。
5. 系统自动识别、搜索饮品、应用杯型/温度/糖度、加入购物车。
6. 说/确认 `确认下单`（或点击结算按钮）生成付款码。

语音实现：

- `st.audio_input` 默认 16 kHz 单声道 WAV；
- 音频字节在内存中转换成 numpy 数组；
- `faster-whisper` 加载仓库内的 Whisper tiny CTranslate2 模型，完全离线识别；
- 音频只进入当前 Streamlit 进程内存，识别后立即丢弃；不写入磁盘、不保存音频文件；
- 第一次识别会加载约 72 MB 模型，可能需要几秒；之后 `st.cache_resource` 复用。

限制：

- 语音识别准确率受麦克风、口音、环境噪声影响；
- 语音失败时直接在底部输入框输入文字即可；
- Streamlit Cloud 免费实例 CPU 有限，短句识别通常几秒；如果超时，可改用文字；
- 真实下单仍建议核对页面上的门店、规格、金额。

## 架构

```text
Streamlit UI (streamlit_app.py)
  │  st.session_state: 门店、购物车、消息、订单
  │
  ├─ 文字/语音 → 搜索商品 → 选规格 → 购物车
  │
  ├─ luckin_mcp.py
  │     └─ 瑞幸官方 MCP（JSON-RPC 2.0 / Streamable HTTP）
  │           queryShopList / searchProductForMcp /
  │           queryProductDetailInfo / switchProduct /
  │           previewOrder / createOrder / queryOrderDetailInfo / cancelOrder
  │
  └─ qrcode + Pillow → 服务端生成付款二维码
```

## 项目结构

```text
streamlit_cloud/
├─ streamlit_app.py          # Streamlit UI / 状态 / 语音 / 下单
├─ run_local.bat             # Windows 本地启动快捷方式
├─ luckin_mcp.py             # 瑞幸 MCP 客户端与数据整理
├─ requirements.txt
├─ packages.txt              # Streamlit Cloud 系统依赖（libgomp1）
├─ .streamlit/
│  ├─ config.toml
│  └─ secrets.toml.example
├─ models/
│  ├─ README.md
│  └─ whisper-tiny/          # 离线中文语音模型
├─ docs/preview.png
├─ .gitignore
└─ README.md
```

## 已知限制

- **无法读取浏览器 GPS**：Streamlit Cloud 在服务器端运行，不能直接调用访客浏览器定位。使用城市/商圈预设选择附近门店；这是 Streamlit 架构限制。
- **Streamlit 免费实例无持久化**：购物车、订单记录在 `st.session_state`，刷新/新会话会清空；订单本身在瑞幸侧仍然存在。
- **公网应用**：Streamlit Community Cloud 的免费应用默认公开，任何拿到地址的人都能使用同一个瑞幸 Token 下单。请只在可信范围分享；如对外开放，建议加访问控制（企业 SSO/OIDC 或前置代理）。
- **真实订单**：点击「确认下单」/语音确认后会创建真实订单。未支付订单可尝试取消，已支付退款以瑞幸规则为准。
- **模型文件较大**：`model.bin` 约 72 MB，低于 GitHub 100 MB 单文件限制；仓库体积约 75 MB，首次部署会慢一些。
- **语音模型为 tiny**：为了控制仓库体积，使用的是 Whisper tiny；复杂商品名/嘈杂环境可能识别不佳，可改用文字输入或换成更大的模型（修改 `WHISPER_DIR`）。

## 验证记录

- `luckin_mcp.py` 已用真实接口验证门店、商品、详情、规格切换、双杯预览。
- Streamlit AppTest 验证：聊天搜索「生椰拿铁」→ 选规格「超大杯」→ 加入购物车 → 去结算，页面无异常。
- 用 Windows 中文 TTS 生成「大杯冰美式少甜」测试 Whisper tiny，识别结果完全一致。
- 未在测试中点击真实「确认下单」，避免产生扣款。

## License

代码可自由修改自用。`models/whisper-tiny` 来源于 OpenAI Whisper / Systran faster-whisper，MIT 许可；`qrcode` 使用 BSD 许可。
