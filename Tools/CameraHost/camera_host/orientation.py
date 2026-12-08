"""预览与网页使用同一顺时针角度约定。"""


def validate_rotation(degrees):
    if type(degrees) is not int or degrees not in (0, 90, 180, 270):
        raise ValueError("画面方向必须是 0、90、180 或 270 度")
    return degrees


def rotated_image(image, degrees):
    """返回旋转副本；源图像始终保留，避免多次旋转累积损失。"""
    validate_rotation(degrees)
    if not degrees:
        return image
    from PySide6.QtGui import QTransform
    return image.transformed(QTransform().rotate(degrees))
