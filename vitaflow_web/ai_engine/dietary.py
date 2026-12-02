DIETARY_OPTIONS = {
    "vegetarian": {
        "label": "Ưu tiên món chay",
        "categories": frozenset({"Chay", "Tinh bột", "Rau củ", "Trái cây"}),
    },
}


def normalize_preferences(values):
    if not isinstance(values, (list, tuple, set)):
        raise ValueError("Danh sách lựa chọn ăn uống không hợp lệ.")
    normalized = tuple(dict.fromkeys(str(value) for value in values))
    unknown = set(normalized) - set(DIETARY_OPTIONS)
    if unknown:
        raise ValueError("Có lựa chọn ăn uống không được hỗ trợ.")
    return normalized
