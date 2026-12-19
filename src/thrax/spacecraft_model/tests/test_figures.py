import pytest

from thrax.astro.image_geometry import Optics
from thrax.spacecraft_model.figures import MODEL_FILES, load_spacecraft_model


def test_the_uplink_and_the_spacecraft_receiver_load_with_their_provenance():
    model = load_spacecraft_model()

    assert model.radio.uplink_frequency_mhz.value == model.radio.frequency_mhz.value == 401.360
    assert model.radio.uplink_data_rate_bps.value == 9600
    assert model.receiver.antenna_gain_dbi.value == 0.0
    assert model.receiver.system_noise_temperature_k.value == 1000
    for figure in (
        model.radio.uplink_frequency_mhz,
        model.radio.uplink_data_rate_bps,
        model.receiver.system_noise_temperature_k,
    ):
        assert figure.source.name.startswith("Thrax assumption")
    assert model.receiver.antenna_gain_dbi.source.url


def test_the_safe_mode_figures_load_with_their_provenance():
    model = load_spacecraft_model()

    assert model.power.rest_of_platform_draw_safe_mode.watts == 3.9
    assert model.safe_mode.low_state_of_charge_pct.value == 20
    assert model.safe_mode.watchdog_hours.value == 48
    for source in (
        model.power.rest_of_platform_draw_safe_mode.source,
        model.safe_mode.low_state_of_charge_pct.source,
        model.safe_mode.watchdog_hours.source,
    ):
        assert source.name.startswith("Thrax assumption")


def test_the_attitude_figures_load_with_their_provenance():
    attitude = load_spacecraft_model().attitude

    assert attitude.body.mass_kg == 12.0
    assert attitude.inertia_kg_m2.value == (0.167, 0.126, 0.061)
    assert attitude.reaction_wheels.momentum_nms == 0.0162
    assert attitude.reaction_wheels.speed_rpm == 6000
    assert attitude.magnetorquer_dipole_am2.value == 0.2
    assert attitude.disturbance_torque_nm.value == 2e-7
    assert attitude.detumble_above_deg_per_s.value == 3.0
    assert attitude.detumble_until_deg_per_s.value == 0.5
    for source in (attitude.inertia_kg_m2.source, attitude.disturbance_torque_nm.source):
        assert source.name.startswith("Thrax assumption")
    assert attitude.reaction_wheels.source.url


def test_the_16u_s_inertia_is_that_of_a_uniform_box():
    """An independent hand calculation, m (a² + b²) / 12 about each axis.

    Long axis: 32 x (0.0512 + 0.0512) / 12 = 0.273. The others: 32 x (0.0512 + 0.2061) / 12
    = 0.686.
    """
    attitude = load_spacecraft_model("16U").attitude

    assert attitude.body.size_mm == (226.3, 226.3, 454.0)
    assert attitude.body.mass_kg == 32
    assert attitude.inertia_kg_m2.value == (0.686, 0.686, 0.273)


def test_the_16u_s_imager_gives_the_published_gsd_and_swath():
    """EnduroSat publishes 1.5 m and 14 km from 500 km; 500 km x 3.2 µm / 1067 mm = 1.4995 m."""
    imager = load_spacecraft_model("16U").imager
    optics = Optics(
        focal_length_mm=imager.focal_length_mm.value,
        pixel_pitch_um=imager.pixel_pitch_um.value,
        pixels_across=int(imager.pixels_across.value),
    )

    gsd_m = 500_000 * optics.pixel_angle_rad

    assert gsd_m == pytest.approx(1.4995, abs=0.0001)
    assert gsd_m * optics.pixels_across / 1000 == pytest.approx(14.0, abs=0.01)


def test_every_model_shares_the_off_nadir_limit():
    """Imaging Opportunities and Image quality are judged by one limit for the whole fleet."""
    limits = {load_spacecraft_model(name).imager.off_nadir_limit_deg.value for name in MODEL_FILES}

    assert limits == {30}


@pytest.mark.parametrize(
    ("name", "inertia"),
    [("3U", (0.0357, 0.0357, 0.00567)), ("8U", (0.209, 0.176, 0.0497))],
)
def test_the_3u_s_and_8u_s_inertia_are_those_of_uniform_boxes(name, inertia):
    """An independent hand calculation, m (a² + b²) / 12 about each axis.

    3U: 3.4 / 12 x (0.0100 + 0.1159) = 0.0357, and 3.4 / 12 x (0.0100 + 0.0100) = 0.00567.
    8U: 9.75 / 12 x (0.0512 + 0.2061) = 0.209, x (0.0100 + 0.2061) = 0.176, and
    x (0.0100 + 0.0512) = 0.0497.
    """
    attitude = load_spacecraft_model(name).attitude

    a, b, c = (side / 1000 for side in attitude.body.size_mm)
    twelfth = attitude.body.mass_kg / 12
    box = (twelfth * (b**2 + c**2), twelfth * (a**2 + c**2), twelfth * (a**2 + b**2))
    assert attitude.inertia_kg_m2.value == inertia
    assert box == pytest.approx(inertia, rel=0.005)


def test_the_3u_s_imager_gives_the_mantis_s_published_gsd_and_swath():
    """Dragonfly publishes 16 m and 32 km from 500 km; 500 km x 5.5 µm / 172 mm = 15.99 m."""
    imager = load_spacecraft_model("3U").imager

    gsd_m = 500_000 * imager.pixel_pitch_um.value / imager.focal_length_mm.value / 1000

    assert gsd_m == pytest.approx(15.99, abs=0.01)
    assert gsd_m * imager.pixels_across.value / 1000 == pytest.approx(32, abs=0.1)
