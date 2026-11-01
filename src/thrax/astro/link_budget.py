"""The link budget, either way: the signal's strength at the receiver, and the Frames it loses.

The downlink runs from the spacecraft to a station, the uplink from a station to the spacecraft;
the same budget works out both.
"""

import math
from dataclasses import dataclass

BOLTZMANN_J_PER_K = 1.380649e-23
DOWNLINK_FRAME_OCTETS = 256
"""A Telemetry Frame's length; one wrong bit loses the whole Frame, so a longer one is lost more."""
PATCH_FLOOR_DBI = -10.0
"""A patch's gain far off boresight, where its back lobes take over (Thrax assumption)."""


@dataclass(frozen=True)
class Transmitter:
    """The sending radio: the spacecraft's on the downlink, a station's on the uplink.

    `antenna_gain_dbi` is in dBic for a station's circularly polarised Yagi.
    """

    frequency_mhz: float
    power_dbm: float
    antenna_gain_dbi: float
    data_rate_bps: float


@dataclass(frozen=True)
class Receiver:
    """The receiving system: a station's on the downlink, the spacecraft's on the uplink.

    `losses_db` is every loss along the path other than free space: polarisation, atmosphere and
    ionosphere, pointing and cable, added together.
    """

    antenna_gain_dbic: float
    system_noise_temperature_k: float
    losses_db: float
    required_eb_n0_db: float
    implementation_loss_db: float


@dataclass(frozen=True)
class LinkBudget:
    """Each step of the budget at one range, in dBW, dB and dB-Hz.

    `eb_n0_db` is the signal-to-noise ratio the screens show. `frame_loss_probability` runs
    from 0 (every Frame decoded) to 1 (none).
    """

    eirp_dbw: float
    path_loss_db: float
    received_power_dbw: float
    carrier_to_noise_density_db_hz: float
    eb_n0_db: float
    link_margin_db: float
    frame_loss_probability: float


def free_space_path_loss_db(range_km: float, frequency_mhz: float) -> float:
    """Return the free-space path loss in dB; 32.45 dB folds 4π/c into km and MHz."""
    return 20 * math.log10(range_km) + 20 * math.log10(frequency_mhz) + 32.45


def frame_loss_probability(
    eb_n0_db: float, implementation_loss_db: float, *, frame_octets: int = DOWNLINK_FRAME_OCTETS
) -> float:
    """Return the probability that at least one bit of a `frame_octets` Frame is wrong.

    The bit error rate is a non-coherent discriminator receiver's, ½ e^(-x/2), with x the
    Eb/N0 less the implementation loss, as a ratio.
    """
    x = 10 ** ((eb_n0_db - implementation_loss_db) / 10)
    bit_error_rate = 0.5 * math.exp(-x / 2)
    return -math.expm1(frame_octets * 8 * math.log1p(-bit_error_rate))


def qpsk_frame_loss_probability(
    eb_n0_db: float, implementation_loss_db: float, *, frame_octets: int
) -> float:
    """Return the probability that at least one bit of a QPSK `frame_octets` Frame is wrong.

    The bit error rate is coherent QPSK's, ½ erfc(√x), with x the Eb/N0 less the implementation
    loss, as a ratio: 1e-5 at 9.6 dB.
    """
    x = 10 ** ((eb_n0_db - implementation_loss_db) / 10)
    bit_error_rate = 0.5 * math.erfc(math.sqrt(x))
    return -math.expm1(frame_octets * 8 * math.log1p(-bit_error_rate))


def patch_gain_dbi(
    off_boresight_deg: float, *, boresight_dbi: float, beamwidth_deg: float
) -> float:
    """Return a patch antenna's gain `off_boresight_deg` from its boresight, in dBi.

    The textbook parabolic beam: 3 dB down at half the beamwidth, 12(θ/beamwidth)² dB down at θ,
    and no lower than -10 dBi, where the pattern's back lobes take over (Thrax assumption).
    """
    return max(boresight_dbi - 12 * (off_boresight_deg / beamwidth_deg) ** 2, PATCH_FLOOR_DBI)


def link_budget(
    range_km: float,
    transmitter: Transmitter,
    receiver: Receiver,
    *,
    qpsk_frame_octets: int | None = None,
) -> LinkBudget:
    """Return the link budget between two radios `range_km` apart, for a Telemetry Frame.

    With `qpsk_frame_octets`, the Frames are S-band's: QPSK, that many octets long.
    """
    eirp_dbw = transmitter.power_dbm - 30 + transmitter.antenna_gain_dbi
    path_loss_db = free_space_path_loss_db(range_km, transmitter.frequency_mhz)
    received_power_dbw = eirp_dbw - path_loss_db - receiver.losses_db + receiver.antenna_gain_dbic
    noise_density_dbw_per_hz = 10 * math.log10(
        BOLTZMANN_J_PER_K * receiver.system_noise_temperature_k
    )
    carrier_to_noise_density_db_hz = received_power_dbw - noise_density_dbw_per_hz
    eb_n0_db = carrier_to_noise_density_db_hz - 10 * math.log10(transmitter.data_rate_bps)
    return LinkBudget(
        eirp_dbw=eirp_dbw,
        path_loss_db=path_loss_db,
        received_power_dbw=received_power_dbw,
        carrier_to_noise_density_db_hz=carrier_to_noise_density_db_hz,
        eb_n0_db=eb_n0_db,
        link_margin_db=eb_n0_db - (receiver.required_eb_n0_db + receiver.implementation_loss_db),
        frame_loss_probability=frame_loss_probability(eb_n0_db, receiver.implementation_loss_db)
        if qpsk_frame_octets is None
        else qpsk_frame_loss_probability(
            eb_n0_db, receiver.implementation_loss_db, frame_octets=qpsk_frame_octets
        ),
    )
