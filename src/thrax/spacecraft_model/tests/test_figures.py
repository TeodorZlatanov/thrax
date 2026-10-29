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

    assert model.power.platform_draw_safe_mode.watts == 6.0
    assert model.safe_mode.low_state_of_charge_pct.value == 20
    assert model.safe_mode.watchdog_hours.value == 48
    for source in (
        model.power.platform_draw_safe_mode.source,
        model.safe_mode.low_state_of_charge_pct.source,
        model.safe_mode.watchdog_hours.source,
    ):
        assert source.name.startswith("Thrax assumption")
