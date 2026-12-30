from nodes import nodes_image


def test_compute_size_one_to_one_two_megapixels():
    w, h = nodes_image.compute_size("1:1", 2.0, 32)
    assert (w, h) == (1408, 1408)


def test_compute_size_snaps_to_multiple():
    w, h = nodes_image.compute_size("16:9", 2.0, 32)
    assert w % 32 == 0 and h % 32 == 0


def test_compute_size_clamps_extreme_ratio_to_eight_to_one():
    w, h = nodes_image.compute_size("21:9", 2.0, 32)
    assert w / h <= 8.0


def test_compute_size_clamps_total_pixels_to_upper_bound():
    w, h = nodes_image.compute_size("1:1", 4.0, 32)
    assert w * h <= 2048 * 2048


def test_compute_size_clamps_total_pixels_to_lower_bound():
    w, h = nodes_image.compute_size("1:1", 0.25, 32)
    assert w * h >= 512 * 512
