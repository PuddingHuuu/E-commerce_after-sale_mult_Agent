# -*- coding: utf-8 -*-
"""工单类型判定 —— 纯规则查表，不含任何模型调用。

用法：
    facts = build_facts(ticket, order)          # 从 ORM 对象抽事实
    decision = decide(problem_type, facts, user_wants)

设计原则：
  1. 同样的输入永远同样的输出，不依赖模型
  2. 缺关键事实时宁可转人工，也不猜
  3. 每条结论都带 policy_ref，能指回知识库条款

对齐说明：
  - 工单类型与 app/core/constants.py 的 TICKET_TYPE_LABELS 保持一致
  - 判定依据（policy_ref）与 knowledge_base/policies 下的条款一一对应
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

TicketType = Literal[
    "refund_only", "return_refund", "exchange", "repair",
    "logistics", "urge_shipment", "order_modify", "cancel_order",
    "invoice", "reject", "clarify", "other",
]

FreightPayer = Literal["merchant", "buyer", "insurance", "none"]

# 特殊类目：非质量问题一律不受理
SPECIAL_CATEGORIES = {"食品", "贴身衣物", "定制", "虚拟"}

# 类目关键词表 —— 数据库没有 category 字段，先靠商品名推测
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "食品": ("零食", "坚果", "水果", "生鲜", "酒", "饮料", "食品", "礼盒", "茶叶",
             "咖啡", "奶茶", "饼干", "面包", "巧克力", "糕点"),
    "贴身衣物": ("内裤", "内衣", "袜子", "文胸", "泳衣"),
    "定制": ("定制", "客制化", "订制", "刻字", "印字"),
    "虚拟": ("软件", "会员", "卡券", "兑换码", "激活码", "课程"),
    "数码": ("耳机", "手机", "键盘", "音箱", "数据线", "充电", "电脑", "平板", "相机",
             "显示器", "屏幕", "电视", "鼠标", "手表", "路由器", "打印机", "投影",
             "冰箱", "洗衣机", "空调", "电饭煲", "扫地机"),
}

# 默认保修月数 —— 数据库没有保修字段，按类目给个约定值（可改）
DEFAULT_WARRANTY_MONTHS: dict[str, int] = {
    "数码": 12,
    "食品": 0,
    "贴身衣物": 3,
    "定制": 3,
    "虚拟": 0,
    "普通": 12,
}

# 赔付金额转人工阈值
HUMAN_AMOUNT_RATIO = 0.3      # 超过实付 30%
HUMAN_AMOUNT_ABS = 200.0      # 或超过 200 元

# 物流停滞判定
LOGISTICS_STALE_DAYS = 3

# 超时补偿区间（知识库：5–20 元，且不超过商品总价）
COMPENSATION_MIN = 5.0
COMPENSATION_MAX = 20.0


@dataclass
class OrderFacts:
    """判定工单类型所需的事实。全部来自订单记录或上游抽取，不含猜测。"""

    shipping_status: str = "unshipped"       # unshipped / shipped / delivered
    order_status: str = ""
    payment_status: str = "paid"             # unpaid / paid / refunding / refunded / closed
    received_at: datetime | None = None      # 签收时间
    shipped_at: datetime | None = None       # 发货时间
    updated_at: datetime | None = None       # 订单最后更新时间（物流停滞的近似依据）
    paid_amount: float = 0.0                 # 实付金额
    product_names: list[str] = field(default_factory=list)
    category_hint: str | None = None         # 商品主数据提供的类目；为空时回退商品名推断
    human_damage: bool | None = None         # 是否疑似人为损坏
    damage_severity: str | None = None       # 轻微 / 严重
    product_intact: bool | None = None       # 是否完好、可二次销售
    has_shipping_insurance: bool = False     # 是否买了运费险
    available_specs: list[str] = field(default_factory=list)  # 该商品可换的规格
    warranty_months: int | None = None       # 保修月数，None 则按类目默认
    compliance_flags: list[str] = field(default_factory=list)  # excess_claim / pii_request ...
    sign_time_estimated: bool = False        # 签收时间是否为估算值
    now: datetime | None = None              # 注入当前时间，方便测试

    # ---- 派生属性 ----
    @property
    def _now(self) -> datetime:
        return self.now or datetime.now()

    @property
    def days_since_sign(self) -> int | None:
        """签收距今几天。未签收返回 None，判定时按'缺事实'处理。"""
        if self.received_at is None:
            return None
        return (self._now - self.received_at).days

    @property
    def category(self) -> str:
        """从商品名推断类目。

        一单多商品时可能命中多个类目，此时返回「混合」，规则层按普通商品处理。
        宁可放宽，也不要把「咖啡 + 显示器」这种单子误判成食品类而错误拒赔。
        """
        if self.category_hint:
            return self.category_hint
        text = " ".join(self.product_names)
        hits = [cat for cat, words in CATEGORY_KEYWORDS.items() if any(w in text for w in words)]
        if not hits:
            return "普通"
        if len(hits) > 1:
            return "混合"
        return hits[0]

    @property
    def months_since_sign(self) -> int | None:
        if self.received_at is None:
            return None
        return (self._now - self.received_at).days / 30.0

    @property
    def in_warranty(self) -> bool | None:
        """是否在保修期内。未签收无法判断，返回 None。"""
        months = self.months_since_sign
        if months is None:
            return None
        limit = self.warranty_months
        if limit is None:
            limit = DEFAULT_WARRANTY_MONTHS.get(self.category, 12)
        return months <= limit

    @property
    def logistics_stale_days(self) -> int | None:
        """物流停滞天数。没有轨迹表，用订单最后更新时间近似。"""
        if self.shipping_status != "shipped":
            return None
        base = self.updated_at or self.shipped_at
        if base is None:
            return None
        return (self._now - base).days


@dataclass
class Decision:
    ticket_type: TicketType
    freight_payer: FreightPayer
    sla_hours: int
    need_human: bool
    policy_ref: str
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "ticket_type": self.ticket_type,
            "freight_payer": self.freight_payer,
            "sla_hours": self.sla_hours,
            "need_human": self.need_human,
            "policy_ref": self.policy_ref,
            "reason": self.reason,
        }


def _reject(ref: str, reason: str, freight: FreightPayer = "none") -> Decision:
    """不予受理：直接打回，不占人工。"""
    return Decision("reject", freight, 0, False, ref, reason)


def _human(ref: str, reason: str) -> Decision:
    return Decision("other", "none", 0, True, ref, reason)


def decide(
    problem_type: str,
    facts: OrderFacts,
    user_wants: str = "未表态",
) -> Decision:
    """按规则表判定工单类型。problem_type 由分类 Agent 给出，六类之一。"""

    # ---------- 0. 全局优先级：合规红线 ----------
    if facts.compliance_flags:
        return _reject("合规底线", f"命中合规标记：{'、'.join(facts.compliance_flags)}")

    # 信息不足时先追问，而不是直接转人工或打回
    if user_wants == "澄清":
        return Decision("clarify", "none", 0, False, "需补充信息", "需要用户补充问题细节或凭证")

    # 未付款订单优先按“取消/修改”处理，不进入退款或售后实物流程
    if facts.payment_status == "unpaid" or facts.order_status == "pending_payment":
        if user_wants in ("取消", "退"):
            return Decision(
                "cancel_order", "none", 0, False,
                "未付款取消", "订单尚未付款，取消后不会产生退款",
            )
        if user_wants == "改" or (
            problem_type == "订单履约" and user_wants == "换"
        ):
            return Decision(
                "order_modify", "none", 12, False,
                "订单修改", "生成修改单，更新收货信息或商品规格",
            )
        return Decision(
            "clarify", "none", 0, False,
            "需补充信息", "订单尚未付款，需要确认是取消订单还是先完成支付",
        )

    days = facts.days_since_sign
    special = facts.category in SPECIAL_CATEGORIES

    # ---------- 1. 质量问题 ----------
    if problem_type == "质量问题":
        if facts.human_damage is True:
            return _reject("人为损坏不予保修", "疑似人为损坏，需人工核实凭证")

        # 到手即碎、严重破损，不依赖天数
        if facts.damage_severity == "严重" and facts.shipping_status == "delivered":
            t: TicketType = "exchange" if user_wants == "换" else "return_refund"
            return Decision(t, "merchant", 24, False, "破损·严重", "补发或全额退款，运费商家承担")

        if days is None:
            if facts.shipping_status != "delivered":
                return _human(
                    "订单尚未签收",
                    "该订单还未签收，无法判断售后期；请签收后再申请，或转人工核实是否提前损坏",
                )
            return _human("缺少签收时间", "订单已送达但未记录签收时间，需人工核实")

        if days <= 15:
            if user_wants in ("换", "退"):
                t = "exchange" if user_wants == "换" else "return_refund"
                return Decision(t, "merchant", 24, False, "15天质量问题换货", "运费商家承担")
            return _human("用户诉求不明确", "质量问题但未说明要换还是要退")

        if facts.in_warranty:
            return Decision("repair", "merchant", 48, False, "保修规则", "超15天但保修期内，安排维修")
        return _reject("超保修期", "超过15天且超出保修期，可付费维修", freight="buyer")

    # ---------- 2. 发错货 ----------
    if problem_type == "发错货":
        if facts.shipping_status != "delivered":
            return _human("尚未签收", "发错货需在收货后确认实物")
        if user_wants == "退":
            return Decision("return_refund", "merchant", 24, False, "发错货→退货退款", "运费商家承担")
        return Decision("exchange", "merchant", 24, False, "发错货→优先补发", "24小时内发出")

    # ---------- 3. 退换货申请（无理由） ----------
    if problem_type == "退换货申请":
        # 未发货订单不应受 7 天/特殊类目限制，可直接取消退款
        if facts.shipping_status == "unshipped":
            if user_wants in ("退", "取消"):
                return Decision(
                    "refund_only", "none", 24, False,
                    "未发货退款", "订单尚未发货，可直接取消并原路退款",
                )
            if user_wants == "换":
                # 未发货的换颜色/换尺码本质是改规格，生成修改单即可
                return Decision(
                    "order_modify", "none", 12, False,
                    "未发货改规格", _spec_reason(facts),
                )
            return Decision(
                "clarify", "none", 0, False,
                "需补充信息", "订单尚未发货，请确认是取消订单还是修改收货信息/规格",
            )
        if special:
            return _reject("特殊商品不支持退换", f"{facts.category}类商品非质量问题不受理")
        if days is None:
            # 未发货：7 天无理由尚未起算，直接按取消订单处理
            if facts.shipping_status == "unshipped":
                return Decision("refund_only", "none", 24, False, "未发货取消", "商品尚未发出，可直接取消并原路退款")
            if facts.shipping_status != "delivered":
                return _human("订单在途", "商品已在途中，退换需先拦截包裹或签收后再申请")
            return _human("缺少签收时间", "订单已送达但未记录签收时间，需人工核实")
        if days > 7:
            return _reject("超过7天无理由", f"签收第{days}天，超过7天")
        if facts.product_intact is False:
            return _reject("不满足完好标准", "已拆封或影响二次销售")

        freight: FreightPayer = "insurance" if facts.has_shipping_insurance else "buyer"
        t = "exchange" if user_wants == "换" else "return_refund"
        reason = _spec_reason(facts) if t == "exchange" else "运费由买家承担（有运费险走保险）"
        return Decision(t, freight, 48, False, "7天无理由", reason)

    # ---------- 4. 订单履约（未发货阶段） ----------
    if problem_type == "订单履约":
        if facts.shipping_status != "unshipped":
            return _human("货已发出", "已发货后的改地址、取消需转物流处理，不属于订单履约")
        if user_wants == "催":
            return Decision("urge_shipment", "none", 24, False, "催发货", "通知仓库并回复预计发货时间")
        if user_wants in ("改", "换"):
            # 未发货阶段的"换颜色/换尺码"本质是改规格，不是售后换货
            return Decision("order_modify", "none", 12, False, "订单修改", "生成修改单，由仓库更新收货信息或商品规格")
        if user_wants in ("取消", "退"):
            return Decision("refund_only", "none", 24, False, "未发货退款", "未发货可直接取消并原路退款")
        # 模型明确说"没说清要干什么"时，交给人工确认，不替用户猜
        return _human("履约诉求不明确", "未说明是催发货、改信息还是取消，需人工确认")

    # ---------- 5. 维修 / 保修（已并入质量问题，保留兼容） ----------
    if problem_type == "维修/保修":
        if facts.in_warranty is None:
            return _human("缺少签收时间", "无法判断是否在保修期内")
        if facts.human_damage is True:
            return _reject("人为损坏不予保修", "可付费维修", freight="buyer")
        if facts.in_warranty:
            return Decision("repair", "merchant", 48, False, "保修规则", "保修期内，往返运费商家承担")
        return _reject("超保修期", "已超出保修期，可付费维修", freight="buyer")

    # ---------- 5. 物流未收到 ----------
    if problem_type == "物流未收到":
        if facts.shipping_status == "unshipped":
            # 分类说物流、订单说没发货，信息矛盾，交给人核实
            return _human("订单尚未发货", "用户描述物流问题，但订单显示未发货，信息矛盾需核实")
        if facts.shipping_status == "delivered" and facts.received_at is None:
            return _human("签收状态存疑", "订单显示已送达但缺少签收时间，需核实签收凭证")

        stale = facts.logistics_stale_days
        if stale is not None and stale > LOGISTICS_STALE_DAYS:
            # 停滞超过阈值，先催件；确认丢件再补发或退款
            return Decision("logistics", "merchant", 24, False, "物流停滞", f"已停滞{stale}天，联系快递核实")
        if user_wants == "退":
            return Decision("return_refund", "merchant", 24, False, "物流异常→退款", "确认丢件后全额退款")
        return Decision("logistics", "merchant", 24, False, "物流跟进", "持续跟进直至送达")

    # ---------- 6. 发票与凭证 ----------
    if problem_type == "发票与凭证":
        if "invoice_fraud" in facts.compliance_flags:
            return _reject("合规底线", "要求虚开发票金额")
        return Decision("invoice", "none", 48, False, "发票规则", "按开票信息开具，电子票24h内")

    # ---------- 7. 其他：违规打回，信息不足则追问 ----------
    if problem_type == "其他":
        if user_wants == "拒绝" or facts.compliance_flags:
            return _reject("合规底线", "申请原因不合规，例如索要他人信息、超额索赔或要求违规操作")
        return Decision(
            "clarify", "none", 0, False,
            "需补充信息", "暂时无法识别具体诉求，需要用户补充问题描述或凭证",
        )

    # ---------- 8. 兜底 ----------
    return _human("规则未覆盖", f"问题类型 {problem_type} 未命中任何规则")


def _spec_reason(facts: "OrderFacts") -> str:
    """换货结论里说明该商品有哪些规格可换，不再凭空判断"无规格"。"""
    specs = [s for s in facts.available_specs if s]
    if not specs:
        return "按用户要求换货，运费由买家承担"
    if len(specs) == 1:
        return f"该商品仅有「{specs[0]}」一个规格，如需更换款式可申请退货退款"
    return "可选规格：" + "、".join(specs[:5])


def _fallback_received_at(received_at, shipping_status, fallback):
    """签收时间缺失时用订单更新时间近似，避免为一个空字段把工单甩给人工。"""
    if received_at is not None:
        return received_at
    if shipping_status == "delivered":
        return fallback
    return None


def build_facts(
    order: Any,
    *,
    items: list[Any] | None = None,
    human_damage: bool | None = None,
    damage_severity: str | None = None,
    product_intact: bool | None = None,
    compliance_flags: list[str] | None = None,
    category_hint: str | None = None,
    warranty_months: int | None = None,
    available_specs: list[str] | None = None,
    now: datetime | None = None,
) -> OrderFacts:
    """从 ORM 的 Order 对象构建事实。上游抽取出来的信号通过关键字参数传入。

    items 用于售后按订单项收敛：传入时只使用这些订单项，缺省为整单。
    """
    items = items if items is not None else (getattr(order, "items", None) or [])
    _received = getattr(order, "received_at", None)
    _estimated = (
        _received is None
        and getattr(order, "shipping_status", "unshipped") == "delivered"
        and (getattr(order, "updated_at", None) or getattr(order, "shipped_at", None)) is not None
    )
    return OrderFacts(
        shipping_status=getattr(order, "shipping_status", "unshipped"),
        order_status=getattr(order, "order_status", ""),
        payment_status=getattr(order, "payment_status", "paid"),
        received_at=_fallback_received_at(
            getattr(order, "received_at", None),
            getattr(order, "shipping_status", "unshipped"),
            getattr(order, "updated_at", None) or getattr(order, "shipped_at", None),
        ),
        shipped_at=getattr(order, "shipped_at", None),
        updated_at=getattr(order, "updated_at", None),
        paid_amount=float(getattr(order, "paid_amount", 0) or 0),
        product_names=[getattr(i, "product_name", "") for i in items],
        category_hint=category_hint,
        human_damage=human_damage,
        damage_severity=damage_severity,
        product_intact=product_intact,
        has_shipping_insurance=False,   # TODO: 订单表补字段后改为读取
        available_specs=list(available_specs or []),
        warranty_months=warranty_months,
        compliance_flags=compliance_flags or [],
        sign_time_estimated=bool(_estimated),
        now=now,
    )


def _parse_dt(value: Any) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def build_facts_from_snapshot(
    snapshot: dict[str, Any],
    *,
    products: list[dict[str, Any]] | None = None,
    human_damage: bool | None = None,
    damage_severity: str | None = None,
    product_intact: bool | None = None,
    compliance_flags: list[str] | None = None,
    now: datetime | None = None,
) -> OrderFacts:
    """从 order_ops.query 的快照构建事实，并用商品主数据覆盖类目/保修。

    多类目订单返回「混合」，保修期回退类目默认值，避免拿最严格类目误拒赔。
    """
    items = snapshot.get("items") or []
    categories = {
        str(product.get("category"))
        for product in (products or [])
        if product.get("category")
    }
    category_hint: str | None = None
    warranty_months: int | None = None
    if len(categories) == 1:
        category_hint = next(iter(categories))
        warranties = [
            int(product["warranty_months"])
            for product in (products or [])
            if product.get("warranty_months") is not None
        ]
        if warranties:
            warranty_months = min(warranties)
    elif len(categories) > 1:
        category_hint = "混合"

    _estimated = (
        _parse_dt(snapshot.get("received_at")) is None
        and snapshot.get("shipping_status", "unshipped") == "delivered"
    )
    return OrderFacts(
        shipping_status=snapshot.get("shipping_status", "unshipped"),
        order_status=snapshot.get("order_status", ""),
        payment_status=snapshot.get("payment_status", "paid"),
        received_at=_fallback_received_at(
            _parse_dt(snapshot.get("received_at")),
            snapshot.get("shipping_status", "unshipped"),
            _parse_dt(snapshot.get("updated_at") or snapshot.get("created_at")),
        ),
        shipped_at=_parse_dt(snapshot.get("shipped_at")),
        updated_at=_parse_dt(snapshot.get("updated_at") or snapshot.get("created_at")),
        paid_amount=float(snapshot.get("paid_amount") or 0),
        product_names=[str(item.get("product_name") or "") for item in items],
        category_hint=category_hint,
        human_damage=human_damage,
        damage_severity=damage_severity,
        product_intact=product_intact,
        has_shipping_insurance=False,
        warranty_months=warranty_months,
        compliance_flags=compliance_flags or [],
        sign_time_estimated=bool(_estimated),
        now=now,
    )


__all__ = [
    "OrderFacts", "Decision", "decide", "build_facts", "build_facts_from_snapshot",
    "SPECIAL_CATEGORIES", "DEFAULT_WARRANTY_MONTHS",
]
