"""LUCKIN AI 点单台 — Streamlit Community Cloud 版。

功能：门店选择、实时菜单、规格选择、购物车、语音点单、订单预览、
真实下单、微信支付二维码、订单状态/取餐码。
"""

from __future__ import annotations

import io
import os
import re
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import qrcode
import streamlit as st
from faster_whisper import WhisperModel

from luckin_mcp import (
    DEFAULT_ENDPOINT,
    LuckinClient,
    LuckinError,
    detail_view,
    order_view,
    preview_view,
    product_view,
    shop_view,
    status_view,
)

st.set_page_config(
    page_title="LUCKIN AI 点单台",
    page_icon="☕",
    layout="wide",
    initial_sidebar_state="expanded",
)

CITIES = [
    {"label": "上海 · 人民广场", "city": "上海", "longitude": 121.4737, "latitude": 31.2304},
    {"label": "北京 · 国贸", "city": "北京", "longitude": 116.4610, "latitude": 39.9087},
    {"label": "深圳 · 福田中心", "city": "深圳", "longitude": 114.0579, "latitude": 22.5431},
    {"label": "广州 · 天河城", "city": "广州", "longitude": 113.3245, "latitude": 23.1291},
    {"label": "杭州 · 西湖", "city": "杭州", "longitude": 120.1551, "latitude": 30.2741},
    {"label": "成都 · 春熙路", "city": "成都", "longitude": 104.0817, "latitude": 30.6571},
    {"label": "南京 · 新街口", "city": "南京", "longitude": 118.7838, "latitude": 32.0419},
    {"label": "武汉 · 江汉路", "city": "武汉", "longitude": 114.2920, "latitude": 30.5830},
]
CITY_BY_LABEL = {city["label"]: city for city in CITIES}
CN_TZ = timezone(timedelta(hours=8))

CSS = """
<style>
.stApp {
  background:
    radial-gradient(circle at 95% 0%, rgba(40, 87, 255, 0.08), transparent 32%),
    linear-gradient(180deg, #fbf8f2 0%, #f5efe5 100%);
}
.block-container { padding-top: 1.4rem; padding-bottom: 7rem; max-width: 1240px; }
section[data-testid="stSidebar"] {
  background: #fffdf9;
  border-right: 1px solid #e7ded0;
}
section[data-testid="stSidebar"] .block-container { padding-top: 1.2rem; }
.luckin-brand {
  padding: 18px 16px;
  border-radius: 20px;
  color: #f9f4e9;
  background:
    radial-gradient(circle at 100% 0%, rgba(74, 119, 255, 0.5), transparent 38%),
    linear-gradient(145deg, #112c52, #07182e);
  box-shadow: 0 14px 32px rgba(10, 27, 51, 0.2);
  margin-bottom: 15px;
}
.luckin-brand .mark {
  display: inline-grid; place-items: center;
  width: 36px; height: 36px; border-radius: 12px;
  color: #0b2240; background: linear-gradient(145deg, #fff8eb, #e4bd7a);
  font-family: Georgia, serif; font-size: 21px; font-style: italic;
  margin-bottom: 10px;
}
.luckin-brand .name { font-weight: 800; letter-spacing: .14em; font-size: 14px; }
.luckin-brand .sub { color: rgba(249, 244, 233, .55); font-size: 8px; letter-spacing: .12em; margin-top: 3px; }
.luckin-brand h2 {
  margin: 13px 0 6px; font-size: 22px; line-height: 1.25; letter-spacing: -.04em;
  font-family: "Segoe UI", "PingFang SC", sans-serif;
}
.luckin-brand h2 em { color: #e8ba68; font-family: Georgia, serif; font-weight: 400; }
.luckin-brand p { margin: 0; color: rgba(249, 244, 233, .48); font-size: 9px; }
.hero {
  position: relative;
  padding: 25px 28px;
  border-radius: 26px;
  color: #f9f4e9;
  background:
    radial-gradient(circle at 92% 10%, rgba(78, 126, 255, .55), transparent 35%),
    linear-gradient(135deg, #112c52 0%, #0a1f3c 64%, #07182e 100%);
  box-shadow: 0 18px 42px rgba(9, 26, 51, .16);
  overflow: hidden;
  margin-bottom: 18px;
}
.hero::after {
  content: "L";
  position: absolute; right: 35px; top: -18px;
  font-family: Georgia, serif; font-style: italic; font-size: 155px;
  color: rgba(232, 186, 104, .11); line-height: 1;
}
.hero .eyebrow { color: rgba(232, 186, 104, .9); font-size: 8px; letter-spacing: .2em; font-weight: 700; }
.hero h1 { margin: 10px 0 6px; font-size: clamp(30px, 4vw, 43px); line-height: 1.1; letter-spacing: -.055em; }
.hero h1 em { color: #e8ba68; font-family: Georgia, serif; font-weight: 400; }
.hero p { margin: 0; color: rgba(249, 244, 233, .58); font-size: 10px; letter-spacing: .06em; }
.hero .pill {
  display: inline-block; margin-top: 14px; padding: 6px 9px;
  border: 1px solid rgba(255,255,255,.16); border-radius: 999px;
  color: rgba(249,244,233,.7); font-size: 8px;
}
.panel-title { margin: 4px 0 10px; font-size: 16px; font-weight: 700; letter-spacing: -.02em; }
.muted { color: #7f8b9d; font-size: 10px; line-height: 1.7; }
.price { font-size: 20px; font-weight: 800; letter-spacing: -.035em; color: #0b1a30; }
.price small { font-size: 9px; color: #9ba2ad; font-weight: 400; text-decoration: line-through; margin-left: 4px; }
.shop-card {
  padding: 12px 13px; border: 1px solid #e5dacb; border-radius: 13px;
  background: #faf5ec; margin: 8px 0 12px;
}
.shop-card strong { display: block; font-size: 12px; line-height: 1.4; }
.shop-card span { display: block; color: #7f8b9d; font-size: 9px; margin-top: 3px; }
.cart-line { padding: 8px 0; border-bottom: 1px solid #f0e8dd; }
.cart-line:last-child { border-bottom: 0; }
.cart-name { font-size: 11px; font-weight: 600; line-height: 1.35; }
.cart-spec { color: #8a95a6; font-size: 8.5px; margin-top: 3px; line-height: 1.4; }
.cart-price { font-size: 11px; font-weight: 700; margin-top: 4px; }
div[data-testid="stChatMessage"] {
  border: 1px solid rgba(229, 218, 202, .9);
  border-radius: 18px;
  background: rgba(255, 253, 249, .9);
  padding: 10px 13px;
  box-shadow: 0 4px 16px rgba(32, 26, 18, .04);
}
div[data-testid="stChatMessage"] p { font-size: 12px; line-height: 1.65; }
div[data-testid="stChatInput"] textarea { font-size: 12px; }
div[data-testid="stButton"] > button {
  border-radius: 10px;
  border-color: #ddd1c0;
  font-size: 10px;
  min-height: 34px;
}
div[data-testid="stButton"] > button[kind="primary"] {
  background: #2857ff; border-color: #2857ff; color: #fff;
}
div[data-testid="stMetric"] {
  background: #fffdf9; border: 1px solid #e7ded0; border-radius: 13px; padding: 8px 10px;
}
div[data-testid="stMetricValue"] { font-size: 21px; letter-spacing: -.04em; }
div[data-testid="stExpander"] { border-color: #e2d7c8; border-radius: 12px; background: #fffdf9; }
.voice-note { color: #8a95a6; font-size: 9px; line-height: 1.6; }
.stAlert { font-size: 10px; }
[data-testid="stToolbar"] { display: none; }
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def get_secret(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name, default)
    except Exception:
        value = os.environ.get(name, default)
    return str(value).strip() if value else default


TOKEN = get_secret("LUCKIN_MCP_TOKEN")
ENDPOINT = get_secret("LUCKIN_MCP_URL", DEFAULT_ENDPOINT)
WHISPER_DIR = Path(__file__).resolve().parent / "models" / "whisper-tiny"
VOICE_PROMPT = (
    "瑞幸咖啡点单。常见词：大杯、超大杯、特大杯、中杯、冰、热、美式、拿铁、"
    "生椰拿铁、果茶、少甜、不另外加糖、标准甜、确认下单、取消、去结算。"
)


@st.cache_resource(show_spinner=False)
def get_client(token: str, endpoint: str) -> LuckinClient:
    return LuckinClient(token=token, endpoint=endpoint)


@st.cache_resource(show_spinner=False)
def get_whisper_model() -> WhisperModel:
    return WhisperModel(str(WHISPER_DIR), device="cpu", compute_type="int8")


def money(value: float | int | None) -> str:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        number = 0
    if abs(number - round(number)) < 0.005:
        return f"¥{number:.0f}"
    return f"¥{number:.2f}".rstrip("0").rstrip(".")


def shop_label(shop: dict) -> str:
    distance = shop.get("distance")
    distance_text = f"{distance:.2f}km" if isinstance(distance, (int, float)) else "附近"
    return f"{shop['name']} · {distance_text}"


def init_state() -> None:
    defaults = {
        "city_label": CITIES[0]["label"],
        "shops": [],
        "shops_city": "",
        "shop": None,
        "cart": [],
        "messages": [],
        "preview": None,
        "preview_sig": None,
        "preview_error": "",
        "spec_product": None,
        "spec_detail": None,
        "show_checkout": False,
        "payment_order": None,
        "orders": [],
        "voice_nonce": 0,
        "voice_armed": False,
        "voice_last_text": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def append_message(role: str, text: str, kind: str = "text", products=None) -> None:
    message = {"role": role, "text": text, "kind": kind}
    if products is not None:
        message["products"] = products
    st.session_state.messages.append(message)


def ensure_shops(client: LuckinClient) -> None:
    city_label = st.session_state.city_label
    if st.session_state.shops_city == city_label and st.session_state.shops:
        return
    city = CITY_BY_LABEL[city_label]
    with st.spinner("正在查询附近门店…"):
        raw = client.query_shops(city["longitude"], city["latitude"])
    shops = [shop_view(item, (city["longitude"], city["latitude"])) for item in raw]
    shops.sort(
        key=lambda item: (
            0 if item.get("open") else 1,
            item.get("distance") if isinstance(item.get("distance"), (int, float)) else 999,
        )
    )
    st.session_state.shops = shops
    st.session_state.shops_city = city_label
    st.session_state.shop = None
    st.session_state.cart = []
    st.session_state.preview = None
    st.session_state.preview_sig = None
    st.session_state.show_checkout = False
    st.session_state.voice_armed = False
    st.session_state.spec_product = None


def get_saved_shop_id(shop: dict | None) -> int | None:
    return shop.get("deptId") if shop else None


def cart_signature() -> tuple:
    if not st.session_state.shop or not st.session_state.cart:
        return ()
    return (
        st.session_state.shop.get("deptId"),
        tuple(
            (item["productId"], item["skuCode"], int(item["amount"]))
            for item in st.session_state.cart
        ),
    )


def ensure_preview(client: LuckinClient, force: bool = False) -> dict | None:
    if not st.session_state.shop or not st.session_state.cart:
        st.session_state.preview = None
        st.session_state.preview_sig = None
        st.session_state.preview_error = ""
        return None
    signature = cart_signature()
    if not force and signature == st.session_state.preview_sig and st.session_state.preview:
        return st.session_state.preview
    try:
        with st.spinner("正在核对价格…"):
            raw = client.preview(
                st.session_state.shop["deptId"],
                [
                    {
                        "productId": item["productId"],
                        "skuCode": item["skuCode"],
                        "amount": int(item["amount"]),
                    }
                    for item in st.session_state.cart
                ],
            )
        st.session_state.preview = preview_view(raw)
        st.session_state.preview_sig = signature
        st.session_state.preview_error = ""
    except LuckinError as exc:
        st.session_state.preview = None
        st.session_state.preview_sig = None
        st.session_state.preview_error = exc.message
    return st.session_state.preview


def add_to_cart(product: dict, amount: int = 1) -> None:
    sku = str(product.get("skuCode") or "")
    if not sku:
        st.error("该商品暂无可售规格。")
        return
    key = f"{product['productId']}:{sku}"
    existing = next((item for item in st.session_state.cart if item["key"] == key), None)
    if existing:
        existing["amount"] = min(20, int(existing["amount"]) + amount)
    else:
        st.session_state.cart.append(
            {
                "key": key,
                "productId": int(product["productId"]),
                "name": str(product.get("name") or "瑞幸饮品"),
                "skuCode": sku,
                "image": str(product.get("image") or ""),
                "amount": min(20, max(1, amount)),
                "unitPrice": float(product.get("price") or 0),
                "originalUnitPrice": float(product.get("originalPrice") or 0),
                "additionDesc": str(product.get("additionDesc") or product.get("defaultSpec") or ""),
            }
        )
    st.session_state.preview = None
    st.session_state.preview_sig = None
    st.toast("已加入购物车", icon="☕")


def preview_line_for(sku: str) -> dict | None:
    preview = st.session_state.preview
    if not preview:
        return None
    return next((line for line in preview.get("items", []) if line["skuCode"] == sku), None)


def clean_voice_query(text: str) -> str:
    query = text
    query = re.sub(r"[，。！？、,.!?；;：:]", " ", query)
    query = re.sub(r"([0-9]+|[一二两三四五六七八九十]+)\s*杯", " ", query)
    query = re.sub(
        r"(来一杯|来两杯|帮我|给我|我要|我想喝|我想|再来|还要|点一杯|点一?杯|要一?杯|买一?杯|喝一杯|喝|买|点|要|来)",
        " ",
        query,
    )
    query = re.sub(r"(特大杯|超大杯|大杯|中杯|少冰|去冰|常温|冰|热)", " ", query)
    query = re.sub(r"(不另外加糖|不加糖|无糖|少少甜|少甜|微甜|标准甜|标准糖)", " ", query)
    query = re.sub(
        r"(意式拼配|深烘拼配|埃塞金烘|云南深烘|加单份浓缩|默认浓度|气泡|无气泡)", " ", query
    )
    query = re.sub(r"(请|谢谢|一下|吧|呢|啊|的|了|和|跟|还有|再)", " ", query)
    query = re.sub(r"\s+", " ", query).strip()
    if not query:
        query = re.sub(r"([0-9]+|[一二两三四五六七八九十]+)\s*杯", " ", text).strip()
    return query


def parse_quantity(text: str) -> int:
    match = re.search(r"([0-9]+|[一二两三四五六七八九十]+)\s*杯", text)
    if not match:
        return 1
    raw = match.group(1)
    if raw.isdigit():
        return min(20, max(1, int(raw)))
    mapping = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if raw == "十":
        return 10
    if raw.startswith("十"):
        return 10 + mapping.get(raw[1], 0)
    if raw.endswith("十"):
        return mapping.get(raw[0], 1) * 10
    if "十" in raw:
        left, right = raw.split("十", 1)
        return min(20, mapping.get(left, 1) * 10 + mapping.get(right, 0))
    return mapping.get(raw, 1)


def apply_voice_specs(selections: dict, detail: dict, text: str) -> None:
    def choose(group_key: str, value: str) -> None:
        group = next((item for item in detail.get("attributes", []) if group_key in item["name"]), None)
        if not group:
            return
        option = next((item for item in group["options"] if item["name"] == value and item["available"]), None)
        if option:
            selections[group["name"]] = option["name"]

    temperature = re.search(r"(冰|热)", text)
    if temperature:
        choose("温度", temperature.group(1))
    cup = re.search(r"(特大杯|超大杯|大杯|中杯)", text)
    if cup:
        choose("杯型", cup.group(1))
    sugar = re.search(r"(不另外加糖|不加糖|无糖|少少甜|少甜|微甜|标准甜)", text)
    if sugar:
        value = "不另外加糖" if sugar.group(1) in ("不加糖", "无糖") else sugar.group(1)
        choose("糖", value)
    bean = re.search(r"(意式拼配|深烘拼配|埃塞金烘|云南深烘)", text)
    if bean:
        choose("咖啡豆", bean.group(1))
    concentration = re.search(r"(加单份浓缩)", text)
    if concentration:
        choose("浓度", concentration.group(1))


def transcribe_audio(audio) -> str:
    raw = audio.getvalue() if hasattr(audio, "getvalue") else audio.read()
    with wave.open(io.BytesIO(raw), "rb") as wav:
        channels = wav.getnchannels()
        sample_rate = wav.getframerate()
        sample_width = wav.getsampwidth()
        frames = wav.readframes(wav.getnframes())
    if sample_width != 2:
        raise ValueError("录音格式不是 16-bit PCM WAV。")
    samples = np.frombuffer(frames, dtype=np.int16)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)
    audio_data = samples.astype(np.float32) / 32768.0
    if sample_rate != 16000 and len(audio_data):
        # st.audio_input 默认 16k；这里做一个简单的线性重采样兜底。
        target_length = int(round(len(audio_data) * 16000 / sample_rate))
        audio_data = np.interp(
            np.linspace(0, len(audio_data) - 1, target_length, dtype=np.float32),
            np.arange(len(audio_data), dtype=np.float32),
            audio_data,
        ).astype(np.float32)
    segments, _ = get_whisper_model().transcribe(
        audio_data,
        language="zh",
        beam_size=5,
        vad_filter=False,
        initial_prompt=VOICE_PROMPT,
    )
    text = "".join(segment.text for segment in segments).strip()
    return re.sub(r"[，。！？、,.!?；;：:\s]+", "", text)


def render_brand() -> None:
    st.markdown(
        """
        <div class="luckin-brand">
          <div class="mark">L</div>
          <div class="name">LUCKIN</div>
          <div class="sub">AI 点单台 · STREAMLIT</div>
          <h2>把想喝的，<br><em>说给我听。</em></h2>
          <p>官方实时菜单 · 到店自取 · 语音点单</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar(client: LuckinClient) -> None:
    with st.sidebar:
        render_brand()
        st.selectbox("城市 / 商圈", [city["label"] for city in CITIES], key="city_label")
        st.caption("Streamlit Cloud 运行在服务器端，无法读取浏览器 GPS；请选择城市/商圈，门店会按距离排列。")
        try:
            ensure_shops(client)
        except LuckinError as exc:
            st.error(exc.message)
            st.stop()
        if st.button("刷新附近门店", key="refresh_shops", width="stretch"):
            st.session_state.shops_city = ""
            st.rerun()

        if not st.session_state.shops:
            st.warning("当前区域没有查询到门店，请换一个城市。")
        else:
            shops = st.session_state.shops
            labels = [shop_label(shop) for shop in shops]
            current_id = get_saved_shop_id(st.session_state.shop)
            index = next((i for i, shop in enumerate(shops) if shop["deptId"] == current_id), 0)
            selected_label = st.selectbox(
                "取餐门店",
                labels,
                index=index,
                key=f"shop_select_{st.session_state.city_label}",
            )
            selected_shop = shops[labels.index(selected_label)]
            old_shop_id = current_id
            st.session_state.shop = selected_shop
            if old_shop_id and old_shop_id != selected_shop["deptId"]:
                st.session_state.cart = []
                st.session_state.preview = None
                st.session_state.preview_sig = None
                st.session_state.show_checkout = False
                st.session_state.voice_armed = False
                st.toast("已切换门店，购物车已清空", icon="📍")
            shop = st.session_state.shop
            st.markdown(
                f"""<div class="shop-card">
                  <strong>{shop['name']}</strong>
                  <span>{shop['address']}</span>
                  <span>距你约 {shop['distance'] if shop['distance'] is not None else '—'} km ·
                  {shop['workTime']} · {shop['workStatus']}</span>
                </div>""",
                unsafe_allow_html=True,
            )

        st.divider()
        st.markdown("#### 🛒 我的饮品")
        if not st.session_state.cart:
            st.caption("购物车还是空的。和咖啡师说一句想喝的，或在右侧选规格。")
        else:
            for item in list(st.session_state.cart):
                with st.container(border=True):
                    top = st.columns([5, 1])
                    with top[0]:
                        st.markdown(f"**{item['name']}**")
                        st.caption(item["additionDesc"] or "默认规格")
                    if top[1].button("✕", key=f"remove_{item['key']}", help="移除"):
                        st.session_state.cart = [
                            current for current in st.session_state.cart if current["key"] != item["key"]
                        ]
                        st.session_state.preview = None
                        st.session_state.preview_sig = None
                        st.session_state.voice_armed = False
                        st.rerun()
                    qty = st.number_input(
                        "数量",
                        min_value=1,
                        max_value=20,
                        value=int(item["amount"]),
                        key=f"qty_{item['key']}",
                        label_visibility="collapsed",
                    )
                    if int(qty) != int(item["amount"]):
                        item["amount"] = int(qty)
                        st.session_state.preview = None
                        st.session_state.preview_sig = None
                        st.session_state.voice_armed = False
                    line = preview_line_for(item["skuCode"])
                    line_total = line["lineTotal"] if line else item["unitPrice"] * item["amount"]
                    st.caption(f"小计 {money(line_total)}")

            preview = ensure_preview(client)
            if st.session_state.preview_error:
                st.warning(f"价格预览失败：{st.session_state.preview_error}")
            elif preview:
                st.markdown(
                    f"""<div class="cart-line">
                      <div class="cart-spec">商品原价 {money(preview['totalInitialPrice'])}</div>
                      <div class="cart-spec">已优惠 {money(preview['privilegeMoney'])}</div>
                      <div class="cart-price">合计 {money(preview['discountPrice'])}</div>
                    </div>""",
                    unsafe_allow_html=True,
                )
                if preview.get("aboutTimeText"):
                    st.caption(f"预计取餐时间：{preview['aboutTimeText']}")
            if st.button("去结算", type="primary", width="stretch", disabled=not preview):
                st.session_state.show_checkout = True
                st.session_state.payment_order = None
                st.rerun()

        with st.expander("我的订单"):
            if not st.session_state.orders:
                st.caption("还没有通过本应用创建的订单。")
            else:
                for index, order in enumerate(st.session_state.orders):
                    st.markdown(
                        f"**{order.get('deptName', '瑞幸咖啡')}**  \n"
                        f"{order.get('createdAt', '')} · {order.get('status', '待支付')}  \n"
                        f"订单 {order.get('orderId', '')[-8:]} · {money(order.get('amount'))}"
                    )
                    actions = st.columns(2)
                    if order.get("payUrl") and order.get("status") != "已取消":
                        if actions[0].button("付款码", key=f"history_pay_{index}"):
                            st.session_state.payment_order = order
                            st.rerun()
                    if actions[1].button("刷新状态", key=f"history_status_{index}"):
                        try:
                            status = status_view(client.order_status(order["orderId"]))
                            order["status"] = status["status"]
                            order["takeCode"] = status["takeCode"]
                            if status["takeCode"]:
                                st.toast(f"取餐码：{status['takeCode']}", icon="✅")
                            st.rerun()
                        except LuckinError as exc:
                            st.error(exc.message)


def render_product_cards(products: list[dict], prefix: str) -> None:
    columns = st.columns(3)
    for index, product in enumerate(products[:6]):
        with columns[index % 3]:
            with st.container(border=True):
                if product.get("image"):
                    try:
                        st.image(product["image"], width="stretch")
                    except Exception:
                        st.markdown("### ☕")
                else:
                    st.markdown("### ☕")
                st.markdown(f"**{product['name']}**")
                st.caption(product.get("defaultSpec") or "官方实时菜单")
                st.markdown(
                    f'<span class="price">{money(product["price"])}'
                    f'<small>{money(product["originalPrice"])}</small></span>',
                    unsafe_allow_html=True,
                )
                if st.button("选规格", key=f"pick_{prefix}_{product['productId']}", width="stretch"):
                    st.session_state.spec_product = product
                    st.session_state.spec_detail = None
                    st.rerun()


def render_spec_panel(client: LuckinClient) -> None:
    product = st.session_state.spec_product
    if not product:
        return
    if not st.session_state.shop:
        st.warning("请先选择取餐门店。")
        return
    if not st.session_state.spec_detail or st.session_state.spec_detail.get("productId") != product["productId"]:
        try:
            with st.spinner("正在读取官方规格…"):
                raw = client.product_detail(st.session_state.shop["deptId"], product["productId"])
            st.session_state.spec_detail = detail_view(raw)
        except LuckinError as exc:
            st.error(exc.message)
            if st.button("关闭", key="close_spec_error"):
                st.session_state.spec_product = None
                st.rerun()
            return

    detail = st.session_state.spec_detail
    with st.container(border=True):
        st.markdown('<div class="panel-title">选择规格</div>', unsafe_allow_html=True)
        left, right = st.columns([1, 2.4])
        with left:
            if detail.get("image"):
                try:
                    st.image(detail["image"], width="stretch")
                except Exception:
                    st.markdown("### ☕")
        with right:
            st.markdown(f"### {detail['name']}")
            st.caption(detail.get("additionDesc") or "选择你喜欢的杯型、温度和甜度")
            st.markdown(f'<span class="price">{money(detail["price"])}</span>', unsafe_allow_html=True)
            selections = {}
            for group in detail.get("attributes", []):
                options = [option for option in group["options"] if option.get("available")] or group["options"]
                if not options:
                    continue
                names = [option["name"] for option in options]
                selected = next((option["name"] for option in options if option.get("selected")), names[0])
                value = st.selectbox(
                    group["name"],
                    names,
                    index=names.index(selected) if selected in names else 0,
                    key=f"spec_{detail['productId']}_{group['name']}",
                )
                selections[group["name"]] = value
            qty = st.number_input(
                "数量",
                min_value=1,
                max_value=20,
                value=1,
                key=f"spec_qty_{detail['productId']}",
            )
            actions = st.columns([1, 1])
            if actions[0].button("加入购物车", type="primary", width="stretch"):
                try:
                    with st.spinner("正在确认规格…"):
                        configured_raw = client.configure(
                            st.session_state.shop["deptId"],
                            detail["productId"],
                            detail["skuCode"],
                            [
                                {"attributeName": group, "value": value}
                                for group, value in selections.items()
                            ],
                            int(qty),
                        )
                        configured = detail_view(configured_raw)
                    add_to_cart(configured, int(qty))
                    st.session_state.voice_armed = False
                    st.session_state.spec_product = None
                    st.session_state.spec_detail = None
                    st.rerun()
                except LuckinError as exc:
                    st.error(exc.message)
            if actions[1].button("取消", width="stretch"):
                st.session_state.spec_product = None
                st.session_state.spec_detail = None
                st.rerun()


def render_checkout_panel(client: LuckinClient) -> None:
    if not st.session_state.show_checkout:
        return
    if not st.session_state.cart or not st.session_state.shop:
        st.session_state.show_checkout = False
        return
    preview = ensure_preview(client)
    if not preview:
        st.warning(st.session_state.preview_error or "无法获取订单预览，请返回重试。")
        if st.button("关闭", key="close_checkout_no_preview"):
            st.session_state.show_checkout = False
            st.rerun()
        return

    with st.container(border=True):
        st.markdown('<div class="panel-title">确认订单 · 到店自取</div>', unsafe_allow_html=True)
        shop = st.session_state.shop
        st.markdown(
            f"""<div class="shop-card"><strong>{shop['name']}</strong>
            <span>{shop['address']} · {shop['workTime']}</span></div>""",
            unsafe_allow_html=True,
        )
        for item in preview["items"]:
            st.markdown(
                f"**{item['name']}** × {item['amount']}  \n"
                f"<span class='muted'>{item['additionDesc']}</span> · {money(item['lineTotal'])}",
                unsafe_allow_html=True,
            )
        st.markdown(
            f"商品原价 {money(preview['totalInitialPrice'])} · "
            f"优惠 {money(preview['privilegeMoney'])} · **应付 {money(preview['discountPrice'])}**"
        )
        remark = st.text_input("订单备注（选填）", max_chars=80, key="checkout_remark")
        st.warning("确认后将创建真实订单。支付完成后门店才开始制作。")
        actions = st.columns([1, 1])
        if actions[0].button("确认下单", type="primary", width="stretch"):
            with st.spinner("正在创建订单…"):
                if create_order_now(client, remark=remark):
                    st.rerun()
        if actions[1].button("返回", width="stretch"):
            st.session_state.show_checkout = False
            st.rerun()


def create_order_now(client: LuckinClient, remark: str = "") -> bool:
    if not st.session_state.shop or not st.session_state.cart:
        return False
    shop = st.session_state.shop
    cart = [dict(item) for item in st.session_state.cart]
    list_payload = [
        {"productId": item["productId"], "skuCode": item["skuCode"], "amount": int(item["amount"])}
        for item in cart
    ]
    try:
        with st.spinner("正在创建订单…"):
            raw, preview_raw = client.create_order(
                shop["deptId"],
                list_payload,
                shop["longitude"],
                shop["latitude"],
                remark=remark,
            )
            order = order_view(raw)
            preview = preview_view(preview_raw)
    except LuckinError as exc:
        append_message("assistant", f"下单失败：{exc.message}")
        st.error(exc.message)
        return False

    saved = {
        **order,
        "deptName": shop["name"],
        "items": preview["items"],
        "createdAt": datetime.now(CN_TZ).strftime("%m/%d %H:%M"),
        "status": "待支付" if order["needPay"] else "已下单",
        "takeCode": "",
    }
    st.session_state.orders.insert(0, saved)
    st.session_state.payment_order = saved
    st.session_state.cart = []
    st.session_state.preview = None
    st.session_state.preview_sig = None
    st.session_state.show_checkout = False
    st.session_state.voice_armed = False
    append_message(
        "assistant",
        f"订单已创建，等待支付。\n\n订单号：{saved['orderId']}\n"
        f"应付：{money(saved['amount'])}\n请扫描下方二维码完成支付。",
    )
    st.toast("订单已创建", icon="✅")
    return True


def render_payment_panel(client: LuckinClient) -> None:
    order = st.session_state.payment_order
    if not order:
        return
    with st.container(border=True):
        st.markdown('<div class="panel-title">扫码支付</div>', unsafe_allow_html=True)
        left, right = st.columns([1, 1.6])
        with left:
            pay_url = order.get("payUrl") or order.get("payQrCodeUrl")
            if pay_url:
                try:
                    image = qrcode.make(pay_url)
                    st.image(image, width=260)
                except Exception:
                    st.warning("二维码生成失败，请到瑞幸 App 查看订单。")
            else:
                st.warning("官方未返回支付链接，请到瑞幸 App 查看订单。")
        with right:
            st.markdown(f"### 应付 {money(order.get('amount'))}")
            st.caption(f"{order.get('deptName', '')} · 订单 {order.get('orderId', '')}")
            if order.get("takeCode"):
                st.success(f"取餐码：{order['takeCode']}")
            if order.get("status") == "已取消":
                st.info("订单已取消。")
            else:
                st.info("请使用微信扫一扫完成支付。支付完成后点击下方按钮刷新状态。")
            actions = st.columns(2)
            if actions[0].button("我已完成支付", type="primary", width="stretch"):
                try:
                    status = status_view(client.order_status(order["orderId"]))
                    order["status"] = status["status"]
                    order["takeCode"] = status["takeCode"]
                    if status["paid"]:
                        st.success(f"支付成功！取餐码：{status['takeCode'] or '制作中'}")
                    else:
                        st.warning(f"当前状态：{status['status']}，尚未检测到支付。")
                    st.rerun()
                except LuckinError as exc:
                    st.error(exc.message)
            if actions[1].button("取消订单", width="stretch"):
                try:
                    client.cancel_order(order["orderId"])
                    order["status"] = "已取消"
                    st.toast("订单已取消", icon="✅")
                    st.rerun()
                except LuckinError as exc:
                    st.error(exc.message)
            if st.button("关闭支付面板", width="stretch"):
                st.session_state.payment_order = None
                st.rerun()


def render_voice_box(client: LuckinClient) -> None:
    with st.expander("🎙️ 语音点单 · 不保存音频文件", expanded=False):
        st.markdown(
            '<div class="voice-note">录音只在内存中用于识别，不写入磁盘、不保存音频文件；'
            "使用随仓库携带的 Whisper 离线模型，第一次识别会加载模型，可能需要几秒。"
            "识别需要浏览器允许麦克风；Streamlit Cloud 默认 HTTPS。</div>",
            unsafe_allow_html=True,
        )
        audio = st.audio_input(
            "点击录音",
            key=f"voice_audio_{st.session_state.voice_nonce}",
            label_visibility="collapsed",
        )
        if st.button("识别并点单", type="primary", disabled=audio is None):
            try:
                with st.spinner("正在识别语音…"):
                    text = transcribe_audio(audio)
                if not text:
                    st.warning("没有识别到内容，请再说一次。")
                else:
                    st.session_state.voice_last_text = text
                    append_message("user", f"🎙 {text}")
                    handle_voice_prompt(client, text)
                    st.session_state.voice_nonce += 1
                    st.rerun()
            except Exception as exc:
                st.error(f"语音识别失败：{exc}。也可以直接在下方输入文字点单。")
        if st.session_state.voice_last_text:
            st.caption(f"上次识别：{st.session_state.voice_last_text}")


def search_products(client: LuckinClient, query: str) -> list[dict]:
    if not st.session_state.shop:
        return []
    raw = client.search_products(st.session_state.shop["deptId"], query)
    return [product_view(item) for item in raw]


def handle_text_prompt(client: LuckinClient, text: str) -> None:
    text = text.strip()
    if not text:
        return
    append_message("user", text)
    plain = re.sub(r"[，。！？、,.!?；;：:\s]+", "", text)
    if re.search(r"(确认下单|去结算|结算|付款|支付|下单)", plain):
        if not st.session_state.cart:
            append_message("assistant", "购物车还是空的，先选一杯吧。")
        else:
            st.session_state.show_checkout = True
            st.session_state.payment_order = None
            append_message("assistant", "已打开结算页，请核对金额后点击「确认下单」。")
        return
    if re.search(r"(清空购物车|清空)", plain):
        st.session_state.cart = []
        st.session_state.preview = None
        st.session_state.preview_sig = None
        st.session_state.voice_armed = False
        append_message("assistant", "购物车已清空。")
        return
    if re.search(r"(取消|不要了)", plain):
        st.session_state.show_checkout = False
        st.session_state.voice_armed = False
        append_message("assistant", "已取消当前操作，购物车会保留。")
        return
    if re.search(r"(我的订单|取餐码|订单状态)", plain):
        append_message("assistant", "订单记录在左侧「我的订单」里，可以查看付款码或刷新取餐码。")
        return
    if re.search(r"(门店|换一家|附近)", plain):
        append_message("assistant", "请在左侧选择城市和取餐门店，附近门店会按距离排列。")
        return
    if not st.session_state.shop:
        append_message("assistant", "请先在左侧选择取餐门店。")
        return
    try:
        with st.spinner("正在搜索菜单…"):
            products = search_products(client, text)
            if not products:
                simplified = clean_voice_query(text)
                if simplified and simplified != text:
                    products = search_products(client, simplified)
    except LuckinError as exc:
        append_message("assistant", f"菜单读取失败：{exc.message}")
        return
    if not products:
        append_message("assistant", f"没有找到「{text}」相关的饮品，换一个说法试试。")
        return
    append_message(
        "assistant",
        f"按「{text}」找到 {len(products)} 款。选一款，点击「选规格」加入购物车。",
        kind="products",
        products=products,
    )


def handle_voice_prompt(client: LuckinClient, text: str) -> None:
    plain = re.sub(r"[，。！？、,.!?；;：:\s]+", "", text)
    if not plain:
        append_message("assistant", "没有听清，请再说一次。")
        return
    if re.search(r"(确认下单|确认|下单吧|去支付|付款吧)", plain):
        if not st.session_state.shop:
            append_message("assistant", "请先在左侧选择取餐门店。")
        elif not st.session_state.cart:
            append_message("assistant", "购物车还是空的，请先告诉我想喝什么。")
        elif st.session_state.voice_armed:
            if create_order_now(client):
                pass
        else:
            st.session_state.show_checkout = True
            st.session_state.payment_order = None
            append_message("assistant", "已打开结算页，请核对金额后点击「确认下单」。")
        return
    if re.search(r"(清空购物车|清空)", plain):
        st.session_state.cart = []
        st.session_state.preview = None
        st.session_state.preview_sig = None
        st.session_state.voice_armed = False
        append_message("assistant", "购物车已清空。")
        return
    if re.search(r"(取消|不要了|算了)", plain):
        st.session_state.voice_armed = False
        append_message("assistant", "已取消这次语音确认，购物车会保留。")
        return
    if re.search(r"(去结算)", plain):
        st.session_state.show_checkout = True
        append_message("assistant", "已打开结算页。")
        return
    if not st.session_state.shop:
        append_message("assistant", "请先在左侧选择取餐门店。")
        return
    query = clean_voice_query(text)
    if not query:
        append_message("assistant", "没有听清饮品名称，请说「大杯冰美式少甜」这样完整的句子。")
        return
    quantity = parse_quantity(text)
    try:
        with st.spinner("正在按语音找饮品…"):
            products = search_products(client, query)
            if not products:
                append_message("assistant", f"没有找到「{query}」相关的饮品，换一种说法试试。")
                return
            product = products[0]
            raw_detail = client.product_detail(st.session_state.shop["deptId"], product["productId"])
            detail = detail_view(raw_detail)
            selections = {}
            for group in detail.get("attributes", []):
                option = next((item for item in group["options"] if item["selected"]), None)
                if option is None:
                    option = next((item for item in group["options"] if item["available"]), None)
                if option:
                    selections[group["name"]] = option["name"]
            apply_voice_specs(selections, detail, text)
            configured_raw = client.configure(
                st.session_state.shop["deptId"],
                detail["productId"],
                detail["skuCode"],
                [{"attributeName": group, "value": value} for group, value in selections.items()],
                quantity,
            )
            configured = detail_view(configured_raw)
        add_to_cart(configured, quantity)
        preview = ensure_preview(client)
        total = preview["discountPrice"] if preview else configured["price"] * quantity
        st.session_state.voice_armed = True
        alternatives = ""
        if len(products) > 1:
            alternatives = "；还找到：" + "、".join(item["name"] for item in products[1:3])
        append_message(
            "assistant",
            f"已按语音加入购物车：**{configured['name']}** × {quantity}\n"
            f"{configured.get('additionDesc') or ''}\n"
            f"当前合计 {money(total)}。说「确认下单」生成付款码{alternatives}。",
        )
        st.toast("语音加购成功", icon="🎙")
    except LuckinError as exc:
        append_message("assistant", f"语音点单失败：{exc.message}")


def render_quick_actions(client: LuckinClient) -> None:
    st.caption("快速开始")
    columns = st.columns(4)
    shortcuts = [
        ("生椰拿铁", "生椰拿铁"),
        ("标准美式", "美式"),
        ("清爽果茶", "果茶"),
        ("看新品", "新品"),
    ]
    for index, (label, query) in enumerate(shortcuts):
        if columns[index].button(label, key=f"quick_{index}", width="stretch"):
            handle_text_prompt(client, query)
            st.rerun()


def render_chat(client: LuckinClient) -> None:
    if not st.session_state.messages:
        append_message(
            "assistant",
            "下午好，我是你的瑞幸 AI 咖啡师。\n\n"
            "先在左侧选择取餐门店，然后告诉我想喝什么，例如「冰美式」「生椰拿铁」。\n\n"
            "也可以点上方「语音点单」直接说话；本应用不保存音频文件。",
        )
    for index, message in enumerate(st.session_state.messages):
        avatar = "🧑" if message["role"] == "user" else "☕"
        with st.chat_message(message["role"], avatar=avatar):
            st.markdown(message["text"])
            if message.get("kind") == "products":
                render_product_cards(message.get("products", []), prefix=f"msg{index}")
    prompt = st.chat_input("告诉咖啡师你想喝什么…")
    if prompt:
        handle_text_prompt(client, prompt)
        st.rerun()


def main() -> None:
    init_state()
    if not TOKEN:
        st.error("还没有配置瑞幸 MCP Token。")
        st.markdown("### Streamlit Community Cloud 配置")
        st.code('LUCKIN_MCP_TOKEN = "你的瑞幸 MCP Token"', language="toml")
        st.markdown(
            "在 Streamlit Cloud 的 **App settings → Secrets** 中粘贴上面的内容；"
            "本地运行时复制 `.streamlit/secrets.toml.example` 为 `.streamlit/secrets.toml`。"
        )
        st.stop()

    client = get_client(TOKEN, ENDPOINT)
    render_sidebar(client)

    st.markdown(
        """
        <div class="hero">
          <div class="eyebrow">LUCKIN COFFEE · AI ORDER</div>
          <h1>今天，<em>喝点什么？</em></h1>
          <p>官方实时菜单 · 到店自取 · 语音点单</p>
          <span class="pill">LUCKIN AI · STREAMLIT</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    render_quick_actions(client)
    render_voice_box(client)
    render_spec_panel(client)
    render_checkout_panel(client)
    render_payment_panel(client)
    render_chat(client)


if __name__ == "__main__":
    main()
