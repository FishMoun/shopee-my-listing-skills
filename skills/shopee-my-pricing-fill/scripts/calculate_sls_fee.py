#!/usr/bin/env python3
"""按同款各 SKU 的申报包装重量分别计算 SLS 卖家藏价。

脚本只读取同目录下的本地费率文件，不访问网络。费率有记录日期，
正式发布到马来站店铺前仍须核对最新官方口径。
"""

from __future__ import annotations

import argparse
import json
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path


RATES_PATH = Path(__file__).with_name("sls_my_standard_rates.json")
DEFAULT_CHANNEL = "standard_goods_standard_delivery"
CENT = Decimal("0.01")


def compact_decimal(value: Decimal) -> str:
    """去掉无意义的尾随零，同时避免科学计数法。"""
    return format(value.normalize(), "f")


def parse_positive_decimal(raw: str, label: str) -> Decimal:
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{label}不是有效数字：{raw}") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError(f"{label}必须是大于 0 的有限数字：{raw}")
    return value


def load_rate(channel: str) -> tuple[dict, dict]:
    try:
        with RATES_PATH.open("r", encoding="utf-8") as handle:
            rates = json.load(handle)
    except OSError as exc:
        raise ValueError(f"无法读取本地费率文件：{RATES_PATH}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"本地费率文件 JSON 格式无效：{RATES_PATH}") from exc

    channels = rates.get("channels", {})
    if channel not in channels:
        available = ", ".join(sorted(channels))
        raise ValueError(f"未收录渠道 {channel}，本地可用渠道：{available}")
    return rates, channels[channel]


def calculate_fee(
    weight_g: Decimal,
    step_g: Decimal,
    fee_per_step: Decimal,
) -> tuple[int, Decimal]:
    billed_steps = int(
        (weight_g / step_g).to_integral_value(rounding=ROUND_CEILING)
    )
    hidden_fee = (Decimal(billed_steps) * fee_per_step).quantize(
        CENT, rounding=ROUND_HALF_UP
    )
    return billed_steps, hidden_fee


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="按同款每个 SKU 的申报包装重量分别计算 SLS 卖家藏价。"
    )
    parser.add_argument(
        "--weights-kg",
        nargs="+",
        required=True,
        metavar="KG",
        help="同款每个 SKU 的单件包装重量，单位 kg，每个 SKU 传一次",
    )
    parser.add_argument(
        "--channel",
        default=DEFAULT_CHANNEL,
        help=f"本地费率文件中的渠道键，默认 {DEFAULT_CHANNEL}",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        weights_kg = [
            parse_positive_decimal(raw, "包装重量")
            for raw in args.weights_kg
        ]
        rates, rate = load_rate(args.channel)

        step_g = parse_positive_decimal(str(rate["step_g"]), "计费档克数")
        fee_per_step = parse_positive_decimal(
            str(rate["fee_per_step_myr"]), "每档藏价"
        )

        sku_calculations = []
        for sku_index, weight_kg in enumerate(weights_kg, start=1):
            weight_g = weight_kg * Decimal("1000")
            billed_steps, hidden_fee = calculate_fee(
                weight_g, step_g, fee_per_step
            )
            sku_calculations.append(
                {
                    "sku_index": sku_index,
                    "weight_kg": compact_decimal(weight_kg),
                    "weight_g": compact_decimal(weight_g),
                    "billed_steps": billed_steps,
                    "seller_sls_hidden_fee_myr": f"{hidden_fee:.2f}",
                    "formula": (
                        f"ceil({compact_decimal(weight_g)} / "
                        f"{compact_decimal(step_g)}) × "
                        f"{compact_decimal(fee_per_step)} = "
                        f"{hidden_fee:.2f} {rates['currency']}"
                    ),
                }
            )

        fees = [Decimal(item["seller_sls_hidden_fee_myr"]) for item in sku_calculations]
        minimum_fee = min(fees)
        maximum_fee = max(fees)

        result = {
            "market": rates["market"],
            "currency": rates["currency"],
            "channel": args.channel,
            "channel_label": rate["label"],
            "pricing_basis": "per_sku_actual_weight",
            "sku_count": len(weights_kg),
            "input_weights_kg": [compact_decimal(item) for item in weights_kg],
            "step_g": compact_decimal(step_g),
            "rate_per_step_myr": compact_decimal(fee_per_step),
            "sku_calculations": sku_calculations,
            "hidden_fee_range_myr": {
                "minimum": f"{minimum_fee:.2f}",
                "maximum": f"{maximum_fee:.2f}",
            },
            "all_skus_same_hidden_fee": minimum_fee == maximum_fee,
            "source_url": rate["source_url"],
            "recorded_on": rate["recorded_on"],
            "recorded_in": rate["recorded_in"],
            "recheck_before_store_publish": bool(
                rate.get("recheck_before_store_publish", True)
            ),
            "warning": (
                "每个 SKU 按自身申报重量独立估算，输入顺序必须与 SKU 列表一致。"
                "正式发布到马来站店铺前，必须读取店铺确认页实际藏价并核对差异原因；"
                "平台可能按最高重量统一收取，若实际高于预估并导致已审核价格未达目标，"
                "停止提交、复算并重新取得价格确认。"
            ),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f"错误：{exc}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
