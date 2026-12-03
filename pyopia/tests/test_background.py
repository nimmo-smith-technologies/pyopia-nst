import numpy as np
import pytest

import pyopia.background


def run(step, images):
    data = {}
    results = []
    for im in images:
        data['imraw'] = im
        data['skip_next_steps'] = False
        imbg_used = data.get('imbg')  # the background the image is corrected with, before the stack is shifted
        step(data)
        if not data['skip_next_steps']:
            results.append((imbg_used.copy(), data['im_corrected'].copy()))
    return data, results


def images_8bit(n, shape=(40, 30, 3), seed=0):
    rng = np.random.default_rng(seed)
    return [rng.integers(0, 256, shape, dtype=np.uint8).astype(np.float64) / 255 for _ in range(n)]


@pytest.mark.parametrize('shift', ['accurate', 'fast', 'pass'])
@pytest.mark.parametrize('window', [1, 3, 5])
def test_compact_stack_matches_float_mean(shift, window):
    images = images_8bit(window + 12)
    step = pyopia.background.CorrectBackgroundAccurate(bgshift_function=shift, average_window=window)
    data, results = run(step, images)

    assert data['bgstack'][0].dtype == np.uint8
    assert len(data['bgstack']) == window
    # the same moving mean computed from the float64 images, as the step did before
    for i, (imbg, imc) in enumerate(results):
        start = 0 if shift == 'pass' else i
        stack = images[start:start + window]
        expected_bg = np.mean(stack, axis=0)
        np.testing.assert_allclose(imbg, expected_bg, rtol=0, atol=1e-15)
        expected_c = pyopia.background.correct_im_accurate(expected_bg, images[window + i])
        np.testing.assert_allclose(imc, expected_c, rtol=0, atol=1e-14)


def test_integer_sum_does_not_drift():
    images = images_8bit(2000, shape=(8, 8, 3), seed=1)
    step = pyopia.background.CorrectBackgroundAccurate(bgshift_function='accurate', average_window=5)
    data, _ = run(step, images)
    assert np.array_equal(data['bgsum'], np.sum(data['bgstack'], axis=0, dtype=np.int64))


def test_sum_is_wide_enough_for_a_long_window():
    images = images_8bit(300, shape=(4, 4), seed=2)
    step = pyopia.background.CorrectBackgroundAccurate(bgshift_function='accurate', average_window=300)
    data, _ = run(step, images)
    assert data['bgsum'].dtype == np.uint32
    np.testing.assert_allclose(data['imbg'], np.mean(images, axis=0), rtol=0, atol=1e-15)


def test_other_images_are_kept_as_floats():
    rng = np.random.default_rng(3)
    images = [rng.random((20, 20)) for _ in range(8)]
    step = pyopia.background.CorrectBackgroundAccurate(bgshift_function='accurate', average_window=3)
    data, results = run(step, images)
    assert 'bgsum' not in data
    assert data['bgstack'][0].dtype == np.float64
    np.testing.assert_array_equal(results[-1][0], np.mean(images[4:7], axis=0))


def test_8bit_check_rejects_values_outside_the_range():
    assert pyopia.background.to_uint8_frame(np.full((4, 4), 2.0)) is None
    assert pyopia.background.to_uint8_frame(np.full((4, 4), -1 / 255)) is None
    assert pyopia.background.to_uint8_frame(np.full((4, 4), 0.5)) is None
    assert pyopia.background.to_uint8_frame(np.full((4, 4), 128 / 255)).max() == 128


def test_blocked_8bit_check_matches_unblocked():
    im = images_8bit(1, shape=(1000, 7))[0]
    frame = pyopia.background.to_uint8_frame(im, block_rows=64)
    assert np.array_equal(frame / 255, im)


def test_integer_images_are_not_taken_as_8bit_frames():
    mask = np.zeros((4, 4), dtype=np.uint8)
    mask[0, 0] = 1
    assert pyopia.background.to_uint8_frame(mask) is None


def test_restarting_the_stack_drops_the_old_sum():
    step = pyopia.background.CorrectBackgroundAccurate(bgshift_function='accurate', average_window=2)
    data, _ = run(step, images_8bit(5))
    data['bgstack'] = []  # a caller restarts the build
    new = images_8bit(2, seed=9)
    for im in new:
        data['imraw'] = im
        step(data)
    np.testing.assert_allclose(data['imbg'], np.mean(new, axis=0), rtol=0, atol=1e-15)
    # and a float stack set from outside is used as it is
    data['bgstack'] = [new[0], new[1]]
    data['imbg'] = np.mean(data['bgstack'], axis=0)
    data['imraw'] = new[0]
    step(data)
    np.testing.assert_allclose(data['imbg'], np.mean([new[1], new[0]], axis=0), rtol=0, atol=1e-15)
