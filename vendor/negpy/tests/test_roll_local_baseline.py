import numpy as np

from negpy.features.exposure.normalization import LOCAL_POOL_FRAMES, local_dye_baselines, pool_dye_slopes


def _roll(n: int, curve: float) -> tuple[np.ndarray, np.ndarray]:
    """n frames across three stops; blue follows luma on a curve of strength `curve`."""
    rng = np.random.default_rng(3)
    lum = np.linspace(-2.0, -1.0, n)
    floors = np.stack([lum - 0.2, lum, lum + 0.3 + curve * (lum + 1.5) ** 2], axis=1)
    ceils = floors + 1.0
    return floors + rng.normal(0, 0.002, floors.shape), ceils


def test_a_short_roll_takes_the_whole_roll_fit():
    floors, ceils = _roll(LOCAL_POOL_FRAMES - 2, 0.0)
    local, outliers = local_dye_baselines(floors, ceils)
    whole, slope, _ = pool_dye_slopes(floors, ceils)
    assert not outliers.any()
    assert all(tuple(b.floors) == tuple(whole.floors) and tuple(b.ceils) == tuple(whole.ceils) and s == slope
               for b, s in local)


def test_each_frame_reads_the_roll_near_its_exposure():
    floors, ceils = _roll(30, 0.4)
    local, _ = local_dye_baselines(floors, ceils)
    whole, slope, _ = pool_dye_slopes(floors, ceils)
    w = np.array([0.2974, 0.6273, 0.0753])

    def blue_error(base, k, i):
        df = floors[i] @ w - np.asarray(base.floors) @ w
        return abs(base.floors[2] + k[2] * df - floors[i, 2])

    ends = (0, len(floors) - 1)
    local_err = max(blue_error(local[i][0], local[i][1], i) for i in ends)
    whole_err = max(blue_error(whole, slope, i) for i in ends)
    assert local_err < whole_err / 3


def test_a_frame_the_roll_describes_badly_keeps_its_own_color():
    from negpy.features.exposure.normalization import trusted_roll_bounds

    floors, ceils = _roll(30, 0.0)
    rng = np.random.default_rng(7)
    floors = floors + rng.normal(0, 0.01, floors.shape)       # an ordinary roll's scatter
    odd = floors.copy()
    odd[5, 2] += 0.08                                          # one frame's blue well off its neighbours
    trusted, outliers = trusted_roll_bounds(odd, ceils)
    trust = np.array([t for _, t in trusted])
    assert trust[5] < 0.5 < np.median(trust)
    b, t = trusted[5]
    read_own = np.hstack([odd[5], ceils[5]])
    got = np.hstack([b.floors, b.ceils])
    assert np.abs(got - read_own).max() < 0.08 * (1 - t) + 0.03   # it stays near its own measurement


def test_a_blank_frame_at_the_end_of_a_roll_takes_no_roll_color():
    from negpy.features.exposure.normalization import trusted_roll_bounds

    floors, ceils = _roll(24, 0.0)
    floors = np.vstack([floors, [[-0.05, -0.05, -0.05]]])     # the unexposed end of the film: all base
    ceils = np.vstack([ceils, [[0.0, 0.0, 0.0]]])
    trusted, outliers = trusted_roll_bounds(floors, ceils)
    assert outliers[-1] and trusted[-1][1] == 0.0
    assert all(t > 0.0 for _, t in trusted[:-1])


def test_a_frame_sure_of_its_grays_keeps_its_own_color():
    from negpy.features.exposure.normalization import ROLL_OWN_SURE, ROLL_OWN_UNSURE, trusted_roll_bounds

    floors, ceils = _roll(20, 0.0)
    rng = np.random.default_rng(11)
    floors = floors + rng.normal(0, 0.01, floors.shape)
    confidence = [0.9] * 20
    confidence[3] = ROLL_OWN_UNSURE - 0.1                    # no grays to go by: the roll stands in
    confidence[4] = (ROLL_OWN_SURE + ROLL_OWN_UNSURE) / 2     # half sure: half the roll
    confidence[5] = None                                      # none found at all
    trusted, _ = trusted_roll_bounds(floors, ceils, confidence)
    trust = [t for _, t in trusted]
    assert trust[0] == 0.0 and trust[10] == 0.0
    b, _ = trusted[0]
    assert np.allclose(b.floors, floors[0]) and np.allclose(b.ceils, ceils[0])
    assert trust[3] > 0.5 and trust[5] > 0.5
    assert 0.0 < trust[4] < trust[3]


def test_a_nearly_blank_frame_keeps_its_own_color():
    from negpy.features.exposure.normalization import trusted_roll_bounds

    floors, ceils = _roll(20, 0.0)
    ceils[7] = floors[7] + 0.2                                # a frame of night sky: almost no range
    trusted, _ = trusted_roll_bounds(floors, ceils, [0.3] * 20)
    assert trusted[7][1] == 0.0
