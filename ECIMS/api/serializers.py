"""API 输出结构：把模型转换成移动端友好的 JSON。"""


def _datetime(value):
    return value.isoformat(timespec="seconds") if value else None


def user_payload(user):
    return {
        "id": user.pk,
        "username": user.username,
        "email": user.email,
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
        "is_active": user.is_active,
        "date_joined": _datetime(user.date_joined),
        "last_login": _datetime(user.last_login),
    }


def category_payload(category):
    return {
        "id": category.pk,
        "name": category.name,
        "code": category.code,
        "parent_id": category.parent_id,
        "full_path": category.full_path,
        "is_active": category.is_active,
    }


def stock_record_payload(record):
    return {
        "id": record.pk,
        "record_type": record.record_type,
        "record_type_display": record.get_record_type_display(),
        "quantity": record.quantity,
        "quantity_after": record.quantity_after,
        "unit_price": str(record.unit_price),
        "batch_number": record.batch_number,
        "storage_location": record.storage_location,
        "remark": record.remark,
        "operator": record.operator.username if record.operator_id else None,
        "created_at": _datetime(record.created_at),
    }


def component_payload(component, request=None, include_records=False):
    category = component.category
    file_url = None
    if request is not None and component.datasheet:
        file_url = request.build_absolute_uri(component.datasheet.url)
    image_url = None
    if request is not None and component.image:
        image_url = request.build_absolute_uri(component.image.url)

    payload = {
        "id": component.pk,
        "uid": str(component.uid),
        "name": component.name,
        "model_number": component.model_number,
        "category": category_payload(category),
        "manufacturer": component.manufacturer,
        "description": component.description,
        "package": component.package,
        "mount_type": component.mount_type,
        "mount_type_display": component.get_mount_type_display(),
        "value": component.value,
        "tolerance": component.tolerance,
        "voltage_rating": component.voltage_rating,
        "power_rating": component.power_rating,
        "extra_specs": component.extra_specs,
        "stock_quantity": component.stock_quantity,
        "safety_stock": component.safety_stock,
        "unit": component.unit,
        "is_low_stock": component.is_low_stock,
        "storage_location": component.storage_location,
        "batch_number": component.batch_number,
        "reference_price": str(component.reference_price),
        "supplier": component.supplier,
        "is_active": component.is_active,
        "created_by": component.created_by.username if component.created_by_id else None,
        "created_at": _datetime(component.created_at),
        "updated_at": _datetime(component.updated_at),
        "datasheet_url": file_url,
        "image_url": image_url,
    }

    if include_records:
        payload["stock_records"] = [
            stock_record_payload(record)
            for record in component.stock_records.select_related("operator")[:20]
        ]
    return payload


def _component_brief(component):
    if component is None:
        return None
    return {
        "id": component.pk,
        "uid": str(component.uid),
        "name": component.name,
        "model_number": component.model_number,
    }


def requisition_payload(apply_obj):
    related = getattr(apply_obj, "related_outbound", None)
    return {
        "id": apply_obj.pk,
        "apply_no": apply_obj.apply_no,
        "display_no": getattr(
            apply_obj, "display_apply_no", apply_obj.apply_no,
        ),
        "kind": apply_obj.apply_kind,
        "status": apply_obj.status,
        "status_display": apply_obj.get_status_display(),
        "applicant": (
            apply_obj.applicant.username if apply_obj.applicant_id else None
        ),
        "component": _component_brief(apply_obj.component),
        "custom_name": getattr(apply_obj, "custom_name", ""),
        "custom_model": getattr(apply_obj, "custom_model", ""),
        "quantity": apply_obj.quantity,
        "reason": getattr(apply_obj, "reason", ""),
        "purpose": getattr(apply_obj, "purpose", ""),
        "related_outbound": (
            {"id": related.pk, "apply_no": related.apply_no}
            if related is not None else None
        ),
        "reviewer": (
            apply_obj.reviewer.username if apply_obj.reviewer_id else None
        ),
        "review_note": apply_obj.review_note,
        "created_at": _datetime(apply_obj.created_at),
        "reviewed_at": _datetime(apply_obj.reviewed_at),
    }


def label_template_payload(template):
    return {
        "id": template.pk,
        "name": template.name,
        "description": template.description,
        "width_mm": str(template.width_mm),
        "height_mm": str(template.height_mm),
        "font_name": template.font_name,
        "margin_mm": str(template.margin_mm),
        "line_spacing_mm": str(template.line_spacing_mm),
        "font_scale": str(template.font_scale),
        "include_qr": template.include_qr,
        "qr_content": template.qr_content,
        "qr_content_display": template.get_qr_content_display(),
        "qr_size_mm": str(template.qr_size_mm),
        "qr_position": template.qr_position,
        "qr_position_display": template.get_qr_position_display(),
        "gap_type": template.gap_type,
        "gap_type_display": template.get_gap_type_display(),
        "gap_mm": str(template.gap_mm),
        "show_value": template.show_value,
        "show_package": template.show_package,
        "show_stock": template.show_stock,
        "show_location": template.show_location,
        "show_batch": template.show_batch,
        "show_manufacturer": template.show_manufacturer,
        "show_category": template.show_category,
        "default_copies": template.default_copies,
        "is_default": template.is_default,
        "is_active": template.is_active,
        "created_at": _datetime(template.created_at),
        "updated_at": _datetime(template.updated_at),
    }


def label_print_record_payload(record):
    return {
        "id": record.pk,
        "batch_id": str(record.batch_id),
        "component_id": record.component_id,
        "component_name": record.component_name,
        "component_model": record.component_model,
        "component_uid": (
            str(record.component_uid) if record.component_uid else None
        ),
        "template_id": record.template_id,
        "template_name": record.template_name,
        "copies": record.copies,
        "printer_name": record.printer_name,
        "status": record.status,
        "status_display": record.get_status_display(),
        "message": record.message,
        "operator": record.operator.username if record.operator_id else None,
        "created_at": _datetime(record.created_at),
    }


def bom_summary_payload(bom, item_count=None):
    return {
        "id": bom.pk,
        "name": bom.name,
        "description": bom.description,
        "source_name": bom.source_name,
        "source_format": bom.source_format,
        "item_count": item_count if item_count is not None else bom.items.count(),
        "created_by": bom.created_by.username if bom.created_by_id else None,
        "created_at": _datetime(bom.created_at),
        "updated_at": _datetime(bom.updated_at),
    }


def bom_detail_payload(bom, analysis):
    payload = bom_summary_payload(bom, analysis["summary"]["item_count"])
    payload["mapping"] = bom.mapping
    payload["summary"] = analysis["summary"]
    payload["items"] = analysis["rows"]
    payload["unmatched"] = analysis["unmatched"]
    return payload
