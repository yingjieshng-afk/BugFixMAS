def average(values):
    """
    计算列表的平均值。
    如果列表为空，应该返回 0.0。
    """
    if not values:
        return 0.0
    return sum(values) / len(values)
