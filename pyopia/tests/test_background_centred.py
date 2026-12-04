import numpy as np
import pytest

import pyopia.background


def centred_setup(tmp_path, n, shape=(10, 8, 3), seed=0):
    rng = np.random.default_rng(seed)
    images = [rng.integers(0, 256, shape, dtype=np.uint8) for _ in range(n)]
    for i, im in enumerate(images):
        np.save(tmp_path / f'im{i:02d}.npy', im)
    return [im.astype(np.float64) / 255 for im in images], str(tmp_path / 'im*.npy')


def load_npy(filename):
    return np.load(filename).astype(np.float64) / 255


def run_centred(files, pattern, images, window, load=load_npy):
    # as in the pipeline: a new step object for every image, and the data kept between images
    data = {'raw_files': pattern}
    backgrounds = []
    for f, im in zip(files, images):
        data.update(filename=f, imraw=im)
        pyopia.background.CorrectBackgroundCentred(load_function=load, average_window=window)(data)
        backgrounds.append(data['imbg'])
    return data, backgrounds


@pytest.mark.parametrize('window', [1, 2, 4])
def test_centred_background_uses_nearest_files_without_the_image_itself(tmp_path, window):
    images, pattern = centred_setup(tmp_path, 9)
    files = sorted(str(p) for p in tmp_path.glob('im*.npy'))
    data, backgrounds = run_centred(files, pattern, images, window)
    for i, bg in enumerate(backgrounds):
        neighbours = list(pyopia.background.nearest_either_side(i, 9))[:window]
        assert i not in neighbours
        np.testing.assert_allclose(bg, np.mean([images[j] for j in neighbours], axis=0), rtol=0, atol=1e-15)
    assert len(data['bgcentred']['cache']) <= 2 * window + 1  # files no later image needs are dropped


def test_centred_background_is_one_sided_at_the_ends():
    assert list(pyopia.background.nearest_either_side(0, 5)) == [1, 2, 3, 4]
    assert list(pyopia.background.nearest_either_side(4, 5)) == [3, 2, 1, 0]
    assert list(pyopia.background.nearest_either_side(2, 5)) == [1, 3, 0, 4]


def test_centred_background_leaves_out_an_unreadable_file(tmp_path):
    images, pattern = centred_setup(tmp_path, 5)
    files = sorted(str(p) for p in tmp_path.glob('im*.npy'))
    (tmp_path / 'im01.npy').write_bytes(b'not an array')
    data = {'raw_files': pattern, 'filename': files[0], 'imraw': images[0]}
    pyopia.background.CorrectBackgroundCentred(load_function=load_npy, average_window=2)(data)
    np.testing.assert_allclose(data['imbg'], np.mean(images[2:4], axis=0), rtol=0, atol=1e-15)


def test_centred_background_loads_each_file_once_through_the_pipeline_pattern(tmp_path):
    images, pattern = centred_setup(tmp_path, 9)
    files = sorted(str(p) for p in tmp_path.glob('im*.npy'))
    loaded = []

    def counting_load(filename):
        loaded.append(filename)
        return load_npy(filename)

    run_centred(files, pattern, images, 3, load=counting_load)
    assert sorted(loaded) == files
