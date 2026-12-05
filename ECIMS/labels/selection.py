"""标签打印/导出列表：保存在 session 中的元件选择清单。"""

from components.models import Component

SESSION_KEY = "label_component_list"
MAX_LIST_SIZE = 500


def _clean_ids(values):
    ids = []
    for value in values or []:
        try:
            pk = int(value)
        except (TypeError, ValueError):
            continue
        if pk > 0 and pk not in ids:
            ids.append(pk)
    return ids


def get_list_ids(request):
    return _clean_ids(request.session.get(SESSION_KEY, []))


def get_list_count(request):
    return len(get_list_ids(request))


def get_list_components(request):
    """返回列表中的启用元件；自动清理已删除/停用的 ID。"""
    ids = get_list_ids(request)
    if not ids:
        return []
    components = {
        component.pk: component
        for component in Component.objects.filter(
            pk__in=ids, is_active=True,
        ).select_related("category")
    }
    ordered = [components[pk] for pk in ids if pk in components]
    if len(ordered) != len(ids):
        request.session[SESSION_KEY] = [component.pk for component in ordered]
    return ordered


def add_to_list(request, values):
    """把元件加入列表，返回（新增数量, 跳过数量）。"""
    candidates = _clean_ids(values)
    if not candidates:
        return 0, 0

    active_ids = set(
        Component.objects.filter(
            pk__in=candidates, is_active=True,
        ).values_list("pk", flat=True)
    )
    current = get_list_ids(request)
    added = 0
    skipped = 0
    for pk in candidates:
        if pk not in active_ids:
            skipped += 1
            continue
        if pk in current:
            skipped += 1
            continue
        if len(current) >= MAX_LIST_SIZE:
            skipped += 1
            continue
        current.append(pk)
        added += 1

    if added:
        request.session[SESSION_KEY] = current
    return added, skipped


def remove_from_list(request, value):
    try:
        pk = int(value)
    except (TypeError, ValueError):
        return False
    current = get_list_ids(request)
    if pk not in current:
        return False
    current.remove(pk)
    request.session[SESSION_KEY] = current
    return True


def clear_list(request):
    request.session.pop(SESSION_KEY, None)
