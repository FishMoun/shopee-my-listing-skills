#!/usr/bin/env python3
"""按同款各 SKU 的包装重量计算平均重量及共用 SLS 卖家藏价。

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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="计算同款 SKU 的算术平均包装重量及共用 SLS 卖家藏价。"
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

        average_kg = sum(weights_kg, Decimal("0")) / Decimal(len(weights_kg))
        average_g = average_kg * Decimal("1000")
        billed_steps = int(
            (average_g / step_g).to_integral_value(rounding=ROUND_CEILING)
        )
        hidden_fee = (Decimal(billed_steps) * fee_per_step).quantize(
            CENT, rounding=ROUND_HALF_UP
        )

        result = {
            "market": rates["market"],
            "currency": rates["currency"],
            "channel": args.channel,
            "channel_label": rate["label"],
            "sku_count": len(weights_kg),
            "input_weights_kg": [compact_decimal(item) for item in weights_kg],
            "average_weight_kg": compact_decimal(average_kg),
            "average_weight_g": compact_decimal(average_g),
            "step_g": compact_decimal(step_g),
            "rate_per_step_myr": compact_decimal(fee_per_step),
            "billed_steps": billed_steps,
            "seller_sls_hidden_fee_myr": f"{hidden_fee:.2f}",
            "formula": (
                f"ceil({compact_decimal(average_g)} / {compact_decimal(step_g)})"
                f" × {compact_decimal(fee_per_step)}"
                f" = {hidden_fee:.2f} {rates['currency']}"
            ),
            "shared_by_all_skus": True,
            "source_url": rate["source_url"],
            "recorded_on": rate["recorded_on"],
            "recorded_in": rate["recorded_in"],
            "recheck_before_store_publish": bool(
                rate.get("recheck_before_store_publish", True)
            ),
            "warning": (
                "本结果按本地费率记录估算。正式发布到马来站店铺前，"
                "须核对当前渠道、货类、计费日期和最新官方费率。"
            ),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f"错误：{exc}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
