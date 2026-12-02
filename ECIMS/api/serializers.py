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
