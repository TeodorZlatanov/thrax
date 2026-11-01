package org.thrax.yamcs;

import java.nio.ByteBuffer;
import java.util.Arrays;

import org.yamcs.TmPacket;
import org.yamcs.YConfiguration;
import org.yamcs.tctm.PacketPreprocessor;
import org.yamcs.time.Instant;
import org.yamcs.utils.TimeEncoding;

/**
 * Times a CatSat Frame as a Replay sends it: behind 8 octets of SatNOGS's reception time, in
 * milliseconds since 1970, comes the CSP packet as CatSat sent it.
 *
 * <p>The prefix is taken off, and becomes both the reception time and the earth reception time:
 * when a SatNOGS station heard the Frame, not when the Replay sent it. The generation time is
 * CatSat's own, the Unix seconds in the first element header, which every beacon type starts with
 * at the packet's octet 11. A datagram too short to hold that is marked invalid and never decoded.
 */
public class CatSatPacketPreprocessor implements PacketPreprocessor {

    /** The reception-time prefix the Replay adds, in octets. */
    public static final int PREFIX_LENGTH = 8;

    /** Where the first element header's Unix seconds sit, in octets from the CSP packet's start. */
    public static final int ONBOARD_TIME_OFFSET = 11;

    /** The shortest CSP packet that holds the beacon header and the onboard time. */
    public static final int SHORTEST_PACKET = ONBOARD_TIME_OFFSET + 4;

    public CatSatPacketPreprocessor(String yamcsInstance) {
    }

    public CatSatPacketPreprocessor(String yamcsInstance, YConfiguration config) {
    }

    @Override
    public TmPacket process(TmPacket datagram) {
        byte[] bytes = datagram.getPacket();
        if (bytes.length < PREFIX_LENGTH + SHORTEST_PACKET) {
            datagram.setInvalid();
            return datagram;
        }
        ByteBuffer buffer = ByteBuffer.wrap(bytes);
        long receivedUnixMillis = buffer.getLong(0);
        long onboardUnixSeconds = Integer.toUnsignedLong(buffer.getInt(PREFIX_LENGTH + ONBOARD_TIME_OFFSET));

        long received = TimeEncoding.fromUnixMillisec(receivedUnixMillis);
        long generated = TimeEncoding.fromUnixMillisec(onboardUnixSeconds * 1000);
        byte[] packet = Arrays.copyOfRange(bytes, PREFIX_LENGTH, bytes.length);
        // CSP carries no sequence count, so every packet counts as 0.
        TmPacket timed = new TmPacket(received, generated, 0, packet);
        timed.setEarthReceptionTime(Instant.get(received));
        timed.setLink(datagram.getLink());
        return timed;
    }
}
