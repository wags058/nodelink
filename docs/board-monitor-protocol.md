# Board Monitor telemetry (v1)

A read-only service for device-originated MCU temperature, supply voltage, and
receiver RSSI. These are independent of the LumaSeq playback/control service.

- Service: 8e7b0010-6c3a-4d2f-9b51-2e8f0a6c4d90
- Sample characteristic: 8e7b0011-6c3a-4d2f-9b51-2e8f0a6c4d90
- Properties: Read and Notify; no commands or writes.
- Cadence: approximately one sample per second.
- Size: 20 bytes, fitting an ordinary 23-byte ATT MTU.
- Multibyte fields: little endian.

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 1 | Version, currently 1 |
| 1 | 1 | Validity bits: temperature=1, VDD=2, RSSI=4 |
| 2 | 2 | Signed chip temperature in hundredths of a degree Celsius |
| 4 | 2 | Unsigned MCU supply voltage in millivolts |
| 6 | 1 | Signed board-received RSSI in dBm |
| 7 | 1 | Reserved, must be zero |
| 8 | 4 | Unsigned sample sequence, wraps modulo 2^32 |
| 12 | 8 | Unsigned board uptime in milliseconds |

Missing/failed readings clear their validity bit and encode zero. A valid zero
temperature or RSSI remains distinct from an unavailable reading. Temperature
uses the MCU's die sensor; hundredths are a wire unit, not a claim of sensor
accuracy. VDD is the application's supply rail, not USB input voltage or battery
percentage. RSSI is obtained by the firmware from HCI Read RSSI on its active
connection: it describes signals received by the board from its peer, not
advertisement RSSI measured on the PC or an estimate of distance.

Connected-peer RSSI requires CONFIG_BT_CTLR_CONN_RSSI=y in prj.conf.

A dedicated 2 KB, priority-7 thread samples the Zephyr temperature and ADC
drivers and reads connection RSSI through the Bluetooth host. ADC channel 0
uses the internal VDD input, internal reference, 1/4 gain, and 12-bit conversion.
Calibration occurs on the first sample and every 60 samples. Sensor failures
leave other metrics usable. Notifications target the sampled connection;
disconnect invalidates cached metrics and prevents old-connection RSSI from
being published to a replacement peer. Sampling does not issue LED commands
or block the sequencer application thread.

NodeLink discovers the service as the optional board.monitor profile. Older
firmware retains its existing features and does not show Board Monitor.
Malformed telemetry is diagnosed without terminating the control connection.
Duplicate/out-of-order sequence values are ignored; a backwards source clock
requires reconnect. Reconnect clears the monitor history.

The UI converts the received Celsius temperature to Fahrenheit for the value,
thermometer, history, and minimum/maximum display. The wire format remains Celsius.
The UI contains a thermometer, VDD dial, RSSI bars, and a 60-second history
for each reading. History is bounded to 180 entries. Unknown values show --;
after 3.5 seconds without a new packet, the last received values are marked
Stale and their gauges are muted. Graphs use source uptime, do not invent
intermediate samples, and leave gaps across unavailable readings or long
delivery gaps. RSSI strength labels are qualitative, not calibrated distances.
Live repaint/staleness timers stop while the panel is hidden.

The firmware and Python decoder share this golden packet:
010783ff0807bd00040302010807060504030201

It represents -1.25 C, 1800 mV, -67 dBm, sequence 0x01020304,
and uptime 0x0102030405060708 ms.
