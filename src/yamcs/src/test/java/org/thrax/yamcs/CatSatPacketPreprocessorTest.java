package org.thrax.yamcs;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.ByteBuffer;
import java.util.HexFormat;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.yamcs.TmPacket;
import org.yamcs.utils.TimeEncoding;

class CatSatPacketPreprocessorTest {

    /** A real CatSat beacon of type 1, as SatNOGS kept it: generated 2026-11-01 07:09:30 UTC. */
    static final byte[] BEACON = HexFormat.of().parseHex(
            "83e78001010102029a76ee6ae6e5aa0001017f13016ae6e5aaaa6b6ae6e5aa00" +
            "013fc1001500004390f2076ae6e5aa00050197000100000000fbc36ae6e5aa00" +
            "0800008f92033fa0ffac4f056ae6e5aa00090056000a00070006000500060011" +
            "00520006be66a63b4be3f9b8");

    /** SatNOGS's reception time for it: 2026-11-01 07:09:31.250 UTC. */
    static final long RECEIVED_UNIX_MILLIS = 1793516971250L;

    @BeforeAll
    static void setUpTime() {
        TimeEncoding.setUp();
    }

    static byte[] withPrefix(long unixMillis, byte[] packet) {
        return ByteBuffer.allocate(8 + packet.length).putLong(unixMillis).put(packet).array();
    }

    @Test
    void takesOffThePrefixAndTimesThePacketFromItsBeaconAndSatnogs() {
        TmPacket datagram = new TmPacket(TimeEncoding.getWallclockTime(), withPrefix(RECEIVED_UNIX_MILLIS, BEACON));

        TmPacket timed = new CatSatPacketPreprocessor("thrax-replay-test").process(datagram);

        assertArrayEquals(BEACON, timed.getPacket());
        assertEquals(1793516970000L, TimeEncoding.toUnixMillisec(timed.getGenerationTime()));
        assertEquals(RECEIVED_UNIX_MILLIS, TimeEncoding.toUnixMillisec(timed.getReceptionTime()));
        assertEquals(RECEIVED_UNIX_MILLIS, TimeEncoding.toUnixMillisec(timed.getEarthReceptionTime().getMillis()));
        assertFalse(timed.isInvalid());
    }

    @Test
    void aDatagramTooShortForTheOnboardTimeIsInvalid() {
        byte[] tooShort = withPrefix(RECEIVED_UNIX_MILLIS, new byte[] {(byte) 0x83, (byte) 0xe7, (byte) 0x80, 0x01, 0x01});
        TmPacket datagram = new TmPacket(TimeEncoding.getWallclockTime(), tooShort);

        TmPacket processed = new CatSatPacketPreprocessor("thrax-replay-test").process(datagram);

        assertTrue(processed.isInvalid());
    }
}
