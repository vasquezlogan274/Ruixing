"""瑞幸官方 MCP 客户端与数据整理，供 Streamlit 应用使用。

只使用 requests，不依赖旧版 Flask 服务。
"""

from __future__ import annotations

import json
import math
import re
import threading
from datetime import datetime, timedelta, timezone

import requests

DEFAULT_ENDPOINT = "https://gwmcp.lkcoffee.com/order/user/mcp"
PROTOCOL_VERSION = "2025-06-18"


class LuckinError(Exception):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.message = message
        self.code = code


class LuckinClient:
    def __init__(self, token: str, endpoint: str = DEFAULT_ENDPOINT, timeout: int = 30):
        self.token = token.strip()
        self.endpoint = endpoint.strip() or DEFAULT_ENDPOINT
        self.timeout = timeout
        self.session = requests.Session()
        self._lock = threading.Lock()
        self._initialized = False
        self._session_id: str | None = None
        self._request_id = 0

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {self.token}",
            "User-Agent": "luckin-ai-streamlit/1.0",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _post(self, payload: dict, timeout: int | None = None) -> tuple[dict, dict]:
        try:
            response = self.session.post(
                self.endpoint,
                json=payload,
                headers=self._headers(),
                timeout=(5, timeout or self.timeout),
            )
        except requests.Timeout as exc:
            raise LuckinError("连接瑞幸 MCP 超时，请稍后重试。") from exc
        except requests.RequestException as exc:
            raise LuckinError(f"无法连接瑞幸 MCP：{exc}") from exc

        if response.status_code in (401, 403):
            raise LuckinError("瑞幸 Token 无效或已过期，请检查 Streamlit Secrets。", response.status_code)
        if response.status_code >= 500:
            raise LuckinError(f"瑞幸 MCP 返回 HTTP {response.status_code}，请稍后重试。", response.status_code)
        if response.status_code >= 400:
            raise LuckinError(f"瑞幸 MCP 返回 HTTP {response.status_code}。", response.status_code)

        text = response.text or ""
        if not text.strip():
            return {}, dict(response.headers)

        if text.lstrip().startswith("{"):
            try:
                return json.loads(text), dict(response.headers)
            except json.JSONDecodeError as exc:
                raise LuckinError("瑞幸 MCP 返回了无法解析的 JSON。") from exc

        events = []
        for block in text.split("\n\n"):
            data_lines = [line[5:].lstrip() for line in block.splitlines() if line.startswith("data:")]
            if not data_lines:
                continue
            try:
                events.append(json.loads("\n".join(data_lines)))
            except json.JSONDecodeError:
                continue
        if not events:
            raise LuckinError("瑞幸 MCP 返回了非预期响应。")
        return events[-1], dict(response.headers)

    def _initialize(self) -> None:
        if self._initialized:
            return
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "luckin-streamlit", "version": "1.0.0"},
            },
        }
        data, headers = self._post(payload)
        if "error" in data:
            raise LuckinError("瑞幸 MCP 初始化失败。")
        session_id = headers.get("Mcp-Session-Id") or headers.get("mcp-session-id")
        if session_id:
            self._session_id = session_id
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._initialized = True

    def call(self, tool: str, arguments: dict) -> object:
        if not self.token:
            raise LuckinError("未配置 LUCKIN_MCP_TOKEN。")
        with self._lock:
            self._initialize()
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        }
        outer, _ = self._post(payload, timeout=45 if tool == "createOrder" else self.timeout)
        if "error" in outer:
            raise LuckinError(str((outer.get("error") or {}).get("message") or "瑞幸 MCP 调用失败。"))
        result = outer.get("result") or {}
        content = result.get("content") or []
        text = ""
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                text = part.get("text") or ""
                break
        if result.get("isError"):
            raise LuckinError(text[:300] or "瑞幸工具执行失败。")
        if not text:
            raise LuckinError("瑞幸 MCP 返回空结果。")
        try:
            envelope = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LuckinError("瑞幸 MCP 返回非 JSON 工具结果。") from exc
        if isinstance(envelope, str):
            try:
                envelope = json.loads(envelope)
            except json.JSONDecodeError as exc:
                raise LuckinError("瑞幸 MCP 返回无法解析的工具结果。") from exc
        if not isinstance(envelope, dict):
            return envelope
        code = envelope.get("code", 0)
        if code not in (0, "0", None):
            raise LuckinError(str(envelope.get("msg") or "瑞幸服务返回错误。"), code if isinstance(code, int) else None)
        if envelope.get("success") is False:
            raise LuckinError(str(envelope.get("msg") or "瑞幸服务返回错误。"))
        return envelope.get("data")

    def query_shops(self, longitude: float, latitude: float) -> list[dict]:
        data = self.call("queryShopList", {"longitude": longitude, "latitude": latitude})
        return data if isinstance(data, list) else []

    def search_products(self, dept_id: int, query: str) -> list[dict]:
        try:
            data = self.call("searchProductForMcp", {"deptId": dept_id, "query": query})
        except LuckinError as exc:
            simplified = re.sub(
                r"(大杯|超大杯|特大杯|中杯|冰|热|标准糖|少甜|少少甜|微甜|不另外加糖|无糖)",
                " ",
                query,
            )
            simplified = re.sub(r"\s+", " ", simplified).strip()
            if not simplified or simplified == query:
                raise exc
            data = self.call("searchProductForMcp", {"deptId": dept_id, "query": simplified})
        return data if isinstance(data, list) else []

    def product_detail(self, dept_id: int, product_id: int) -> dict:
        data = self.call("queryProductDetailInfo", {"deptId": dept_id, "productId": product_id})
        if not isinstance(data, dict):
            raise LuckinError("未找到该商品。")
        return data

    def configure(
        self,
        dept_id: int,
        product_id: int,
        sku_code: str,
        selections: list[dict],
        amount: int = 1,
    ) -> dict:
        detail = self.product_detail(dept_id, product_id)
        current = detail
        current_sku = detail.get("skuCode") or sku_code
        if not current_sku:
            raise LuckinError("该商品暂无可售规格。")
        for selection in selections:
            attrs = current.get("productAttrs") or []
            group = next(
                (item for item in attrs if item.get("attributeName") == selection.get("attributeName")),
                None,
            )
            if group is None:
                continue
            option = next(
                (
                    item
                    for item in (group.get("productSubAttrs") or [])
                    if item.get("attributeName") == selection.get("value")
                ),
                None,
            )
            if option is None:
                raise LuckinError(f"「{selection.get('value')}」暂时不可选。")
            if option.get("selected"):
                continue
            if option.get("canSelected") in (0, False):
                raise LuckinError(f"「{selection.get('value')}」暂时售罄。")
            switched = self.call(
                "switchProduct",
                {
                    "deptId": dept_id,
                    "productId": product_id,
                    "skuCode": current_sku,
                    "amount": amount,
                    "attrOperationParam": {
                        "attributeId": group.get("attributeId"),
                        "subAttr": {"attributeId": option.get("attributeId"), "operation": 3},
                    },
                },
            )
            if not isinstance(switched, dict) or not switched.get("skuCode"):
                raise LuckinError("规格切换失败，请重试。")
            if not switched.get("pictureUrl"):
                switched["pictureUrl"] = detail.get("pictureUrl") or ""
            current = switched
            current_sku = str(switched["skuCode"])
        return current

    def preview(self, dept_id: int, product_list: list[dict]) -> dict:
        data = self.call("previewOrder", {"deptId": dept_id, "productList": product_list})
        if not isinstance(data, dict):
            raise LuckinError("订单预览失败。")
        return data

    def create_order(
        self,
        dept_id: int,
        product_list: list[dict],
        longitude: float,
        latitude: float,
        remark: str = "",
    ) -> tuple[dict, dict]:
        preview = self.preview(dept_id, product_list)
        coupons = preview.get("couponCodeList") or []
        args = {
            "deptId": dept_id,
            "productList": product_list,
            "longitude": longitude,
            "latitude": latitude,
        }
        if coupons:
            args["couponCodeList"] = coupons
        if remark:
            args["remark"] = remark
        try:
            order = self.call("createOrder", args)
        except LuckinError as exc:
            if "超时" in exc.message or "无法连接" in exc.message:
                raise LuckinError(
                    "下单请求传输异常，订单可能已创建。请先到瑞幸 App 查看订单，切勿重复下单。"
                ) from exc
            raise
        if not isinstance(order, dict):
            raise LuckinError("下单返回为空，请在瑞幸 App 核对订单。")
        return order, preview

    def order_status(self, order_id: str) -> dict:
        data = self.call("queryOrderDetailInfo", {"orderId": order_id})
        if not isinstance(data, dict):
            raise LuckinError("未查询到订单。")
        return data

    def cancel_order(self, order_id: str) -> object:
        return self.call("cancelOrder", {"orderId": order_id})


# ---------------------------------------------------------------------------
# 数据整理
# ---------------------------------------------------------------------------


def haversine(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    radius = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    )
    return round(2 * radius * math.asin(math.sqrt(a)), 2)


def shop_view(raw: dict, origin: tuple[float, float] | None = None) -> dict:
    longitude = raw.get("longitude")
    latitude = raw.get("latitude")
    distance = raw.get("distance")
    if distance is None and origin and longitude is not None and latitude is not None:
        try:
            distance = haversine(origin[0], origin[1], float(longitude), float(latitude))
        except (TypeError, ValueError):
            distance = None
    status = str(raw.get("workStatus") or "")
    return {
        "deptId": raw.get("deptId"),
        "name": raw.get("deptName") or "瑞幸咖啡",
        "address": raw.get("address") or "",
        "longitude": longitude,
        "latitude": latitude,
        "distance": distance,
        "number": raw.get("number") or "",
        "workTime": f"{raw.get('workTimeStart') or '--:--'}–{raw.get('workTimeEnd') or '--:--'}",
        "workStatus": status or "营业时间以门店为准",
        "open": ("营业" in status and "休息" not in status and "打烊" not in status) if status else True,
    }


def attrs_view(product: dict) -> list[dict]:
    groups = []
    for attr in product.get("productAttrs") or []:
        options = []
        for sub in attr.get("productSubAttrs") or []:
            options.append(
                {
                    "id": sub.get("attributeId"),
                    "name": sub.get("attributeName") or "",
                    "price": float(sub.get("price") or 0),
                    "selected": bool(sub.get("selected")),
                    "available": sub.get("canSelected") not in (0, False),
                }
            )
        groups.append(
            {
                "id": attr.get("attributeId"),
                "name": attr.get("attributeName") or "",
                "options": options,
            }
        )
    return groups


def selected_specs(attrs: list[dict], fallback_first: bool = False) -> list[dict]:
    result = []
    for group in attrs:
        chosen = next((item for item in group["options"] if item["selected"]), None)
        if chosen is None and fallback_first and group["options"]:
            chosen = group["options"][0]
        if chosen:
            result.append({"group": group["name"], "name": chosen["name"]})
    return result


def product_view(raw: dict, include_attrs: bool = False) -> dict:
    attrs = attrs_view(raw)
    specs = selected_specs(attrs, fallback_first=not include_attrs)
    tags = raw.get("tags") or []
    if not isinstance(tags, list):
        tags = []
    product = {
        "productId": raw.get("productId"),
        "name": raw.get("productName") or "瑞幸咖啡",
        "image": raw.get("pictureUrl") or "",
        "skuCode": raw.get("skuCode") or "",
        "price": float(raw.get("estimatePrice") or 0),
        "originalPrice": float(raw.get("initialPrice") or 0),
        "tags": [str(tag) for tag in tags],
        "defaultSpec": "/".join(item["name"] for item in specs),
        "additionDesc": "",
    }
    if include_attrs:
        product["attributes"] = attrs
        product["specs"] = specs
        product["additionDesc"] = "/".join(item["name"] for item in specs)
    return product


def detail_view(raw: dict) -> dict:
    product = product_view(raw, include_attrs=True)
    return product


def preview_view(raw: dict) -> dict:
    shop = raw.get("shopInfo") or {}
    grouped: dict[tuple, dict] = {}
    for item in raw.get("productInfoList") or []:
        key = (item.get("productId"), item.get("skuCode"), item.get("additionDesc") or "")
        amount = int(item.get("amount") or 1)
        unit = float(item.get("estimatePrice") or 0)
        if key not in grouped:
            grouped[key] = {
                "productId": item.get("productId"),
                "name": item.get("name") or "",
                "skuCode": item.get("skuCode") or "",
                "amount": 0,
                "additionDesc": item.get("additionDesc") or "",
                "image": item.get("breviaryPicUrl") or item.get("bigPicUrl") or "",
                "lineTotal": 0.0,
            }
        grouped[key]["amount"] += amount
        grouped[key]["lineTotal"] += unit * amount
    items = []
    for item in grouped.values():
        item["lineTotal"] = round(item["lineTotal"], 2)
        item["unitPrice"] = round(item["lineTotal"] / item["amount"], 2) if item["amount"] else 0.0
        items.append(item)
    about = raw.get("aboutTime")
    return {
        "discountPrice": float(raw.get("discountPrice") or 0),
        "totalInitialPrice": float(raw.get("totalInitialPrice") or 0),
        "privilegeMoney": float(raw.get("privilegeMoney") or 0),
        "aboutTime": about,
        "aboutTimeText": format_timestamp(about),
        "shop": {
            "deptId": shop.get("deptId"),
            "name": shop.get("deptName") or "",
            "address": shop.get("address") or "",
            "number": shop.get("number") or "",
            "longitude": shop.get("longitude"),
            "latitude": shop.get("latitude"),
        },
        "items": items,
        "itemCount": sum(item["amount"] for item in items),
    }


def format_timestamp(value: object) -> str:
    if not isinstance(value, (int, float)) or value <= 0:
        return ""
    try:
        stamp = float(value)
        if stamp > 10_000_000_000:
            stamp /= 1000
        return datetime.fromtimestamp(stamp, tz=timezone(timedelta(hours=8))).strftime("%H:%M")
    except (OverflowError, OSError, ValueError):
        return ""


def order_view(raw: dict) -> dict:
    return {
        "orderId": str(raw.get("orderIdStr") or raw.get("orderId") or ""),
        "payUrl": str(raw.get("payOrderUrl") or ""),
        "payQrCodeUrl": str(raw.get("payOrderQrCodeUrl") or ""),
        "amount": float(raw.get("discountPrice") or 0),
        "needPay": bool(raw.get("needPay", True)),
        "tradeNo": raw.get("tradeNo"),
    }


def status_view(raw: dict) -> dict:
    take = raw.get("takeMealCodeInfo") or {}
    shop = raw.get("shopInfo") or {}
    status_raw = raw.get("orderStatus")
    try:
        status_code = int(status_raw) if status_raw is not None else None
    except (TypeError, ValueError):
        status_code = None
    names = {10: "待支付", 20: "已下单", 30: "制作中", 60: "等待取餐", 80: "已完成", 100: "已取消"}
    return {
        "orderId": str(raw.get("orderId") or ""),
        "status": raw.get("orderStatusName") or names.get(status_code, "处理中"),
        "statusCode": status_code,
        "takeCode": take.get("code") or "",
        "paidAmount": float(raw.get("orderPayAmount") or 0),
        "shopName": shop.get("deptName") or "",
        "paid": status_code not in (None, 10, 100),
    }
