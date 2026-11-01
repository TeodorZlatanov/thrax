-- Every Frame Yamcs receives is kept (D8): the good ones, and the ones it rejected, such as a bad
-- CRC. The stream definitions have to match org.yamcs.tctm.ccsds.FrameStreamHelper.
create stream good_frame_stream(rectime timestamp, seq int, ertime hres_timestamp, scid int, vcid int, data binary)
create table if not exists good_frames(rectime timestamp, seq int, ertime hres_timestamp, scid int, vcid int, data binary, primary key(rectime, seq))
insert into good_frames select * from good_frame_stream

create stream bad_frame_stream(rectime timestamp, seq int, ertime hres_timestamp, data binary)
create table if not exists bad_frames(rectime timestamp, seq int, ertime hres_timestamp, data binary, primary key(rectime, seq))
insert into bad_frames select * from bad_frame_stream

-- File Downlink: the CFDP PDUs inside S-band's packets (APID 2045, no secondary header) go to the
-- CFDP service, and the PDUs it sends back go up as TC packets on the same APID, as Yamcs's own CFDP
-- example does. The postprocessor sets their sequence count and length and adds their CRC.
create stream cfdp_in as select substring(packet, 6) as pdu from tm_sband where extract_short(packet, 0) = 2045
create stream cfdp_out (gentime TIMESTAMP, entityId long, seqNum int, pdu binary)
insert into tc_realtime select gentime, 'cfdp-service' as origin, seqNum, '/yamcs/cfdp/upload' as cmdName, unhex('17FDC0000000') + pdu as binary from cfdp_out
