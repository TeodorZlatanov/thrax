package org.thrax.yamcs;

import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;

import org.yamcs.AbstractYamcsService;
import org.yamcs.archive.EventRecorder;
import org.yamcs.yarch.Stream;
import org.yamcs.yarch.StreamSubscriber;
import org.yamcs.yarch.Tuple;

/**
 * Passes on the events Yamcs writes to the stream of an instance as it was before a restart.
 *
 * <p>Yamcs's event API (org.yamcs.http.api.EventsApi, 5.13.7 and master on 2026-12-13) keeps, for
 * as long as the server runs, the stream it first wrote an instance's events to. Restarting the
 * instance alone, as each Scenario run does, closes that stream and opens another, so the API goes
 * on answering 200 while its events are neither archived nor raise an alarm. A closed stream still
 * calls its subscribers, so this one hands the event to the stream that is open now.
 */
public class EventStreamRelay extends AbstractYamcsService implements StreamSubscriber {

    /** Each instance's open event stream; static, since it has to outlive the instance. */
    private static final ConcurrentMap<String, Stream> OPEN = new ConcurrentHashMap<>();

    @Override
    protected void doStart() {
        Stream events = findStream(EventRecorder.REALTIME_EVENT_STREAM_NAME);
        events.addSubscriber(this);
        OPEN.put(yamcsInstance, events);
        notifyStarted();
    }

    /** Stays subscribed: it is after the instance stops that there is something to pass on. */
    @Override
    protected void doStop() {
        notifyStopped();
    }

    @Override
    public void onTuple(Stream writtenTo, Tuple event) {
        Stream open = OPEN.get(yamcsInstance);
        if (open != writtenTo) {
            open.emitTuple(event);
        }
    }
}
