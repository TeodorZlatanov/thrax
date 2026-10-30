from thrax.spacecraft_model.figures import load_spacecraft_model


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
