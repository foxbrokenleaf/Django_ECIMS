"""BOM 缺口分析：把 BOM 需求与当前库存对比。"""

from collections import OrderedDict


def analyze_bom(bom):
    """返回 BOM 的逐元件缺口与汇总。"""
    grouped = OrderedDict()
    unmatched = []
    items = list(bom.items.select_related("component"))

    for item in items:
        if item.component_id is None:
            unmatched.append({
                "id": item.pk,
                "name": item.raw_name,
                "model_number": item.raw_model,
                "manufacturer": item.manufacturer,
                "quantity": item.quantity,
                "reference": item.reference,
                "remark": item.remark,
            })
            continue

        component = item.component
        entry = grouped.setdefault(component.pk, {
            "component": component,
            "required": 0,
            "references": [],
            "remarks": [],
        })
        entry["required"] += item.quantity
        if item.reference:
            entry["references"].append(item.reference)
        if item.remark:
            entry["remarks"].append(item.remark)

    rows = []
    shortage_lines = 0
    total_shortage = 0
    total_suggested = 0

    for entry in grouped.values():
        component = entry["component"]
        required = entry["required"]
        stock = component.stock_quantity
        safety = component.safety_stock

        shortage = max(required - stock, 0)
        suggested = max(required + safety - stock, 0)
        if shortage > 0:
            status = "shortage"
            shortage_lines += 1
            total_shortage += shortage
        elif stock < safety:
            status = "below_safety"
        else:
            status = "ok"
        total_suggested += suggested

        rows.append({
            "component_id": component.pk,
            "uid": str(component.uid),
            "name": component.name,
            "model_number": component.model_number,
            "manufacturer": component.manufacturer,
            "package": component.package,
            "required_quantity": required,
            "stock_quantity": stock,
            "safety_stock": safety,
            "unit": component.unit,
            "shortage": shortage,
            "suggested_purchase": suggested,
            "status": status,
            "references": "、".join(entry["references"]),
            "remarks": "；".join(entry["remarks"]),
            "storage_location": component.storage_location,
            "supplier": component.supplier,
        })

    rows.sort(key=lambda row: (row["status"] != "shortage", -row["shortage"], row["name"]))

    return {
        "rows": rows,
        "unmatched": unmatched,
        "summary": {
            "item_count": len(items),
            "matched_items": len(items) - len(unmatched),
            "unmatched_items": len(unmatched),
            "component_count": len(rows),
            "shortage_components": shortage_lines,
            "total_shortage": total_shortage,
            "suggested_purchase_total": total_suggested,
        },
    }
