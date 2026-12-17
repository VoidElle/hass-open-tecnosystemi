# Polaris 5X local TCP polling, cloud deferral and watchdog recovery

## Scope and summary

This note explains why the local coordinator deliberately polls slowly, even when individual JSON requests normally complete in a few tens of milliseconds. It is based on reverse engineering the Polaris 5XL STM32 application firmware **5.0.17** and on local/network captures and follow-up monitoring from 13–16 December 2026. Firmware 5.0.15 and 5.0.16 were also examined for selected comparisons; the precise timing and control-flow findings below should not be assumed identical across all releases or hardware revisions.

The principal finding is an application-level interaction, not merely a slow TCP server: an ordinary local JSON command in mode 2 reloads a 60-count cloud-work deferral timer (approximately **62 seconds**). Repeated local traffic can prevent new cloud reports from being scheduled. A separate recovery counter can force Wi-Fi reinitialization after approximately **36 minutes** without the designated successful cloud report. Some ESP8266 driver paths can then block for longer than the STM32 independent watchdog allows. This is a strong, binary-supported explanation for the observed frequency-dependent network interruptions, but the complete sequence from missing cloud report to hardware watchdog expiry has not been observed in a single correlated trace.

All C excerpts are **reverse-engineered representations**, not vendor source. Function/field names are descriptive; addresses identify the original 5.0.17 Thumb instructions or RAM locations. Except where noted, these are partial semantic reconstructions, not standalone compilable firmware or claims of byte-for-byte C equivalence. The original scheduler has also been reconstructed in reference-derived assembly and verified in a hybrid full-image build; the readable C model is not itself a byte-matching replacement.

## 1. Architecture: the CU is not a conventional TCP application server

The STM32 (consistent with an STM32L1 Cortex-M3) runs the HVAC application, JSON command dispatcher, Wi-Fi state machine and watchdog refresh. An ESP8266 AT-compatible Wi-Fi coprocessor handles the network stack, with the STM32 controlling it through UART. The exact ESP module firmware/SDK version has not been recovered.

```text
Home Assistant -- TCP/1235 -- ESP8266 -- UART / AT commands -- STM32
                                 |                              |
                                 +-- cloud MQTT/TLS             +-- HVAC tasks
                                                                +-- JSON dispatch
                                                                +-- IWDG refresh
```

The CU exposes a plaintext TCP JSON service on port 1235. The client sends a command and PIN in a JSON object; for example, `stato_r` followed by `stato_zona` for each healthy zone. There is no explicit application message delimiter in the captured requests. TCP is a byte stream, not a JSON message transport: a segment or read is not necessarily a complete JSON document.

The STM32 firmware contains the AT command families `AT+CIPMUX=`, `AT+CIPSERVER=1,`, `AT+CIPSEND=` and `AT+CIPCLOSE=`. In normal ESP-AT operation, multiple-link mode enables the TCP server, incoming data is delivered as `+IPD` with a link number and length, and replies are sent using `AT+CIPSEND=<link>,<length>` followed by the payload. The ESP can acknowledge TCP data (and respond to network traffic) independently of whether the STM32 has executed the JSON command. A TCP ACK is therefore not an application acknowledgment.

Firmware 5.0.17 additionally contains `AT+CIPSERVERMAXCONN=` at 0x0803E20C; the string is absent from the inspected .15/.16 images. The call at 0x080256E2 passes 1 to the command constructor 0x08028F58, which sends the prefix, ASCII digit and CRLF. This call is in the WIFI_GO_OFFLINE handler. It is direct evidence of a one-client configuration in that path, **not** proof that every online initialization path sets this limit.

```c
/* 0x080256DE–0x080256E2, simplified call in WIFI_GO_OFFLINE */
esp_set_server_max_connections(esp, 1);

/* 0x08028F58, partial reconstruction of command construction */
void esp_set_server_max_connections(Esp *esp, unsigned n)
{
    char digit = '0' + n;
    /* Operation setup omitted. */
    uart_submit("AT+CIPSERVERMAXCONN=", 20);
    uart_submit(&digit, 1);
    uart_submit("\r\n", 2);
}
```

### Receive and reply handling

The ESP event parser at 0x08028980 consumes UART lines and incoming payload. The +IPD handling around 0x08027CDE–0x08027D0E extracts the link ID, records it at driver offset +0xEA, initializes a per-link record (stride 0x74) and uses shared receive RAM at 0x20004144. The parser can return when no data is available, even during an incomplete payload. The normal epilogue clears its reentrancy guard and invokes general and per-link event dispatchers.

The inspected per-link dispatcher at 0x0802843C iterates with a bound of one local link; this is a property of that STM32 routine, not a statement about the ESP silicon's maximum socket count. A pending local receive is dispatched at 0x0802861A to the JSON wrapper 0x0800DC8C. The JSON parser/dispatcher at 0x0800DA34/0x0800D964 selects the command handler. The reply is built in shared RAM 0x20001408 and submitted by 0x08029308. This is asynchronous: the helper sets operation 0x24, sends the AT request, saves a pending link-descriptor pointer at driver offset +0x140 and returns. Its busy path processes the parser once and returns 6; it does not call the synchronous wait routine described later.

```c
/* 0x08029308 — semantic excerpt, not recovered original signature */
int begin_local_reply(Esp *esp, Link *link, unsigned length)
{
    if (esp->active_operation != 0) {
        esp_parse_events(esp);
        return 6;                       /* busy */
    }

    /* Formatting and operation bookkeeping simplified. */
    esp->active_operation = 0x24;
    submit_cipsend_command(link, length);
    esp->pending_link = link;            /* +0x140 */
    return 0;                           /* initiation, not delivery */
}
```

The ordinary response path does not require the TCP connection to close before the main loop can proceed. In the absence of pending events the parser returns through 0x08028EBC, the link dispatcher returns at 0x08028444, and the Wi-Fi state machine reaches its epilogue at 0x08026C80. A healthy idle session therefore does not intrinsically block the STM32 watchdog refresh. This is why a short pause between commands on a single connection can be useful.

A separate deferred-response path exists: when state at 0x20003ED4 is 1, the JSON wrapper sets it to 2 and saves a link descriptor at 0x20003ED8. Routine 0x0800DDE4 later handles state 3, builds a response in shared RAM and sends through the saved descriptor. It is not established that ordinary zone reads use this special path. Link IDs can be reused, and no generation tag was seen in the inspected send initiation routine; the lifetime of pending sends and CLOSED-event cleanup remains to be fully traced.

## 2. Why TCP concurrency and rapid reconnection are fragile

The generic ESP8266 AT interface has finite socket and buffer resources, asynchronous notifications and serialized AT operations. Espressif documents the need to enable multiple-connection mode for server operation, the server connection-limit command, numeric link identifiers, and active/passive receive handling. Its ESP8266 v2.2 documentation also describes a default receive window of 5760 bytes for passive receive and smaller per-transfer limits than other supported ESP devices. Those are reference SDK characteristics, not measurements of this CU's firmware. In particular, passive-receive-specific CLOSED notification behavior must not be assumed to apply to the observed +IPD path without confirming the configured mode.

The more specific weakness here is the **CU's STM32-side driver design**: one active ESP operation, shared UART transport for both local TCP and cloud MQTT, shared JSON buffers, one inspected local event slot, reusable link IDs and pending descriptor pointers. Network completion, UART notification handling, and application reply completion are separate events. This leaves little tolerance for overlapping requests, competing clients, or a reconnect while previous work is still pending. There is no evidence sufficient to attribute the faults to a particular ESP8266 lwIP bug or to TCP itself.

Historical issue observations found that immediate successive *separate* TCP connections failed on the second exchange in 5/5 trials; 0.5-second gaps were mixed, whereas 1-, 2- and 5-second gaps succeeded in the reported 15/15 trials at each tested setting. Two serial status commands on the same connection succeeded in the reported trials even without a deliberate gap. These were limited read-only tests, not a controlled simultaneous-socket experiment.

Captures also showed a timed-out zone-detail request followed by a **zone-detail JSON response on a new connection whose request was for CU status**. This cannot be explained by ordinary retransmission of an old TCP stream. It points to stale application reply handling; the exact routing/cleanup fault has not yet been established. A normal FIN exchange proves TCP teardown at the network layer, not that STM32-side pending work or descriptors are already cleared.

Consequently, use a single session for a poll, issue one command at a time, wait for the corresponding complete reply, validate its type/zone when available, and close gracefully. Serialize control commands and polls per CU, and leave a minimum gap between sessions. A host timeout, shorter receive buffer, or forced socket reset does not cure firmware-side blocking or necessarily cancel a pending response.

## 3. Local commands defer cloud work for about 62 seconds

In 5.0.17, the local JSON wrapper (0x0800DC8C) processes the command and updates a last-activity timestamp (Wi-Fi structure +0x20). On the ordinary response path, when the mode byte at 0x20003208 is 2, instructions 0x0800DCDC–0x0800DCE0 store 60 in the 16-bit field at 0x2000333E (Wi-Fi base 0x20003330 + 0x0E). The special deferred response path can bypass this. It is a **per-command** reload, not a per-connection timeout.

```c
/* Relevant part of 0x0800DC8C; ordinary local response path only. */
void handle_local_json(Link *link)
{
    process_json_input();               /* parser/dispatch; details omitted */
    wifi->last_activity = HAL_GetTick(); /* +0x20; separate timestamp */

    if (mode_byte == 2)
        wifi->cloud_defer = 60;         /* uint16_t at 0x2000333E */

    begin_local_reply(esp, link, reply_length);
}
```

In WIFI_MQTT_OK, at 0x080269D0–0x080269D6, a nonzero value branches to the common Wi-Fi epilogue, bypassing subsequent cloud-work scheduling. The counter is decremented at 0x08021CC2–0x08021CCC in a slow timer cascade.

```c
/* 0x08026920, WIFI_MQTT_OK — selected gate, not the whole handler */
void wifi_mqtt_ok(void)
{
    /* Earlier state handling can advance existing operations. */
    if (wifi->cloud_defer != 0)
        return;                        /* common state-machine epilogue */

    /* Subsequent cloud work/report scheduling. */
}

/* 0x08021CC2–0x08021CCC, slow timer pass */
if (wifi->cloud_defer != 0)
    --wifi->cloud_defer;
```

The gate delays **new** work in this part of the handler; it does not disable all MQTT processing, transport activity, Wi-Fi events or TCP. Existing cloud operations and network keepalives may continue.

### Deriving the timer period from the binary

TIM2 is initialized at 0x0803013C–0x08030154 with prescaler register 32 and auto-reload register 1000. The recovered clock setup (0x0802FC88, bus dividers at 0x0802FCDE–0x0802FCF2) selects nominal 12 MHz HSE, PLL multiply by 8 and divide by 3, giving a nominal 32 MHz timer input clock. The TIM2 callback at 0x08021AAC advances three nested counters (reload 9; zero triggers the next counter) at 0x08021B04–0x08021B16, 0x08021B48–0x08021B5A and 0x08021B74–0x08021B8C. Thus one slow pass occurs per 1000 TIM2 interrupts.

```text
TIM2 interrupt = (32 + 1) × (1000 + 1) / 32,000,000
               = 1.03228125 ms
Slow tick      = 1000 × TIM2 interrupt = 1.03228125 s
Cloud deferral = 60 × slow tick ≈ 61.94 s
```

These are nominal configured-clock calculations, with approximately one slow tick of phase uncertainty. They are not measurements of the oscillator or proof that all runtime clock assumptions always hold.

Even if a poll is completed in a few seconds, its last local JSON command restarts the entire countdown. Closing the connection does not clear it. A 60-second polling period is therefore too close to (and nominally below) the deferral time; a batch of multiple requests further reduces the quiet gap. A 300 ms delay between zone reads cannot solve this long-timescale scheduling problem.

## 4. A separate cloud-progress recovery timer

The same slow timer callback contains a mode-2 recovery path at 0x08021B80–0x08021BE8. It increments a 16-bit counter at 0x200033F8 and compares it against 2100 (0x834). At count 2101 it clears 0x54 bytes of Wi-Fi state, sets state 0 (WIFI_RESET) with a source-like tag 0x26F, and resets the counter.

A second counter at 0x200033F6 has a threshold greater than 1800 and requests periodic work through Wi-Fi offset +0x10. The following excerpt expresses the relevant effects; it omits other timer work and the exact relative order of the two branches.

```c
/* 0x08021B80–0x08021BE8, selected slow-timer logic */
if (mode_halfword == 2) {
    if (++cloud_recovery_counter > 2100) { /* uint16_t, 0x200033F8 */
        memset(wifi, 0, 0x54);
        set_wifi_state(0, 0x26F);         /* 0x08025398 */
        cloud_recovery_counter = 0;
    }

    if (++periodic_work_counter > 1800) { /* uint16_t, 0x200033F6 */
        wifi->work_requested = 1;        /* +0x10 */
        periodic_work_counter = 0;
    }
}
```

The recovery counter is not cleared by arbitrary local requests, generic MQTT traffic or a TCP ACK. The parser recognizes `+MQTTPUB:OK` at 0x08027B24–0x08027B5E, clears the active operation and sets event bit 0x20. Event dispatch at 0x08028776–0x0802878A invokes callback 0x0800DE5C. At 0x0800DE82–0x0800DE98, that callback clears both counters **only if** Wi-Fi offset +0x34 equals 3. The full status-report builder at 0x0800E944 returns 3 and the caller stores this report type at +0x34 (0x0801005C / 0x080100F4). The full report has additional phase handling not reproduced here.

```c
/* 0x0800DE5C, relevant successful publish callback effects */
void mqtt_publish_ok(void)
{
    wifi->last_activity = HAL_GetTick();
    /* Other callback and report-phase effects omitted. */
    if (wifi->report_type == 3) {        /* +0x34 */
        periodic_work_counter = 0;
        cloud_recovery_counter = 0;
    }
}
```

Thus a successful designated status-report publication, rather than just an apparently connected MQTT socket, can reset the recovery clock.

| Timer | Nominal time | Effect |
| --- | ---: | --- |
| 60 slow ticks | 61.94 s | Gate on new cloud work after a local command |
| 900 slow ticks | 15 min 29 s | Another cloud-work timing path (0x08021D3C–0x08021D40) |
| 1801 slow ticks | 30 min 59 s | Periodic work request |
| 2101 slow ticks | 36 min 08.8 s | Clear Wi-Fi state and request WIFI_RESET |

These timers have distinct roles. In particular, the recovery counter does not directly invoke a main-MCU hardware reset. WIFI_RESET is handled by the normal Wi-Fi state machine (case at 0x0802540A), which drives an ESP reset-like GPIO and clears driver state. It can restart the network coprocessor without restarting the STM32.

There is also a separate 75-minute activity timeout (0x08026950–0x08026978, 4,500,000 HAL milliseconds) and an error-count threshold greater than 8 in MQTT_OK. Local JSON activity updates that timeout's reference timestamp, so it is not the fixed approximately 36-minute event seen in the captures.

## 5. How the STM32 independent watchdog can be triggered

The recovered main scheduler has the Wi-Fi state-machine call before the independent watchdog (IWDG) refresh. There are also conditional HVAC/peripheral work groups before the refresh. In the reconstruction, the normal loop starts at 0x08023F9E; the Wi-Fi call is unconditional along that path. The following abridged C model follows the reconstructed scheduler's ordering; exceptional software-reset branches are not shown.

```c
/* Abridged from reconstructed 5.0.17 scheduler control flow. */
for (;;) {
    /* 0x08023FC2 -> 0x080253A4 */
    wifi_state_machine();

    if (periodic_countdown == 0) {
        /* Four periodic task calls and countdown bookkeeping. */
        service_periodic_tasks();
    }
    if (queue_service_eligible())
        service_at_most_one_queue_entry();
    if (other_task_pending())
        service_other_task();

    /* 0x08023FF6 -> 0x08033134, handle 0x20006F94 */
    refresh_independent_watchdog();
}
```

The IWDG initialization (0x0802FC5C -> 0x080330EA) uses prescaler /256 and reload 4095. The refresh routine writes 0xAAAA. With nominal STM32L1 LSI frequency 37 kHz:

```text
IWDG interval = (4095 + 1) × 256 / 37,000
              ≈ 28.34 s
```

Actual time depends on the independent LSI oscillator. Only one direct call to the refresh routine was found in the initial linear disassembly; other indirect paths have not been exhaustively excluded. There is no refresh in the directly inspected blocking wait loops.

### Synchronous ESP operation wait

The ESP driver instance at 0x20003024 has these recovered fields:

| Offset | Meaning |
| --- | --- |
| +0x04 | Active operation, zero when idle |
| +0x0C | Operation start tick |
| +0x10 | ESP driver tick |
| +0x18 | Operation timeout in driver ticks |
| +0x151 | Flags including parser reentrancy guard (mask 0x10) |
| +0x158 | Guard wait threshold |
| +0x15A | Operation result/status |

The synchronous wait at 0x08028F40 repeatedly invokes the parser until the active operation clears. The parser (0x080289A2–0x080289BA) installs a default timeout of 30000 ticks when none is set and checks elapsed ticks.

```c
/* 0x08028F40 — semantic reconstruction */
void wait_for_esp_operation(Esp *esp)
{
    while (esp->active_operation != 0)
        esp_parse_events(esp);
    esp->result = 0;                     /* not proof of success */
}

/* 0x080289A2–0x080289BA — timeout part of parser */
if (esp->timeout == 0)
    esp->timeout = 30000;
if ((uint32_t)(esp->tick - esp->operation_start) > esp->timeout)
    esp->active_operation = 0;
```

The ESP tick is advanced from TIM2 via 0x08021ADC–0x08021AE0 -> 0x08028300, so the nominal 30000-tick limit is about **30.97 seconds** — longer than the nominal 28.34-second IWDG interval. A stopped timer would also prevent this timeout from advancing. Not every AT operation takes this path or has this timeout.

Verified synchronous waits include ESP initialization (0x08029738, waits at 0x080297F2 / 0x0802980E with a 30000-tick timeout assigned earlier), MQTT connection (0x080265A0 / 0x080266C6), and MQTT cleanup (0x0802A2EE). Outer state-machine retry deadlines cannot preempt an already-blocking inner call.

### Unbounded UART submission loop

A second hazard is even simpler. This C candidate is directly reconstructed from the eight-instruction body of the helper at 0x0802A31C (excluding prologue/epilogue):

```c
#include <stdint.h>
extern unsigned char esp_uart_handle[];
extern int esp_uart_transmit_it(void *handle, const uint8_t *data,
                                uint16_t length);

void esp_tx_wait_candidate(const uint8_t *data, uint16_t length)
{
    while (esp_uart_transmit_it(esp_uart_handle, data, length) != 0) {
    }
}
```

The original calls 0x0802C2EE with handle 0x20007198 and repeats while the result is nonzero (0x0802A32C–0x0802A32E). That callee behaves like HAL_UART_Transmit_IT: it checks UART state/lock and arguments, installs a transmit buffer and enables the TX interrupt on success. A normal busy return can clear when an interrupt finishes the previous transfer; a persistent busy/error condition can make the wrapper spin indefinitely. There is no delay, deadline or watchdog feed in this loop. This same helper is used by local send/close and cloud publish/cleanup paths.

The parser also has a tick-based reentrancy-guard wait around 0x08028A3E–0x08028A4A (threshold initialized to 1000). A healthy timer bounds this wait; a stalled timer is another possible obstruction.

### Putting the mechanisms together

```text
Frequent local JSON commands
        |
        v  confirmed in 5.0.17 binary
60-count cloud-work gate repeatedly reloaded
        |
        v  inferred under sustained traffic
Designated successful cloud report delayed/missed
        |
        v  confirmed recovery logic, if counter reaches 2101
Wi-Fi state cleared; WIFI_RESET requested (~36 min)
        |
        v  possible, not established for each incident
ESP initialization/MQTT/UART blocks main-loop progress
        |
        v  if IWDG refresh is missed long enough
STM32 independent watchdog reset
```

The first recovery is a software-managed network recovery, sometimes informally called a network watchdog. It is not the STM32 hardware IWDG. An ESP-side watchdog or deliberate ESP restart could also account for a network interruption without an STM32 restart. There are other main-loop tasks and explicit software-reset paths, so the reconstructed waits are credible hazards rather than exclusive explanations.

## 6. Network observations supporting the model

- On the investigated five-zone 5XL running 5.0.17, interruptions with a sharp decrease in TCP SYN-ACK initial sequence number (ISN) recurred roughly every 36 minutes at 10-, 30- and 60-second polling, despite very different numbers of exchanges. The overnight 60-second phase was particularly regular, about 36 min 35–36 s between observed low-ISN connections. Other intervals were near 36 min 06–19 s. This is consistent with the nominal 36 min 08.8 s recovery timer plus recovery and observation delays; it is not an exact measurement of that timer. The time-driven recurrence is less consistent with a simple per-connection resource leak.
- A subsequent morning capture at the 120-second baseline (14 December, 08:18–09:44 CET) contained 42 full successful polls, 252 matching status/zone replies and one manual diagnostic; no observed local ISN reset or TCP RST. It retained the same cloud TCP/TLS connection with periodic keepalive-like traffic and larger exchanges about every 15–16 minutes. The encrypted contents cannot be assigned to a specific MQTT report. Stability since the last observed low ISN was about 3 h 56 min, subject to capture gaps.
- The diagnostic command `read_stato_r` returned `reset = "INDEPENDENT WATCHDOG RESET"`. The firmware reads RCC_CSR at 0x40023834 (handler 0x080240E8; IWDG flag 0x20000000), saves the reset cause, then translates it for the diagnostic response via 0x0802415C. This independently establishes that the STM32 previously experienced an IWDG reset. It does not timestamp every reset or prove the cloud-recovery path caused it.
- `ONLINE` is elapsed whole minutes since the last handled WIFI CONNECTED event, not necessarily MCU uptime or MQTT session duration. Its reference timestamp is written at 0x0800C72C; the diagnostic calculation is at 0x0800EA82–0x0800EA96. The captured diagnostic's value of 206 minutes at 09:14:13 CET placed the association event in the same approximately one-minute window as the last overnight low ISN. This corroborates a Wi-Fi reconnection, not conclusively a simultaneous STM32 reset.
- Increasing the host timeout from 3 to 20 seconds did not eliminate the periodic failures. Normal zone responses were often around 44 ms, with occasional approximately 1.5-second delays. Those delays do not by themselves establish which CU task was active.

No UART trace captured the full proposed causal chain. No firmware modifications or deliberate watchdog disabling were needed for this analysis.

### Follow-up stability testing (15–16 December 2026)

The follow-up on the same five-zone 5XL (5.0.17) used the 90-second local polling configuration, 300 ms intra-session pacing, a one-second minimum gap between sessions and a 20-second local request timeout. The earlier approximately 36-minute recurring interruptions were not the pattern seen in the follow-up. The owner reported satisfactory operation by 17 December and considered the polling change ready for review. This is field validation on one CU, not a claim that the firmware is fault-free or a controlled population-wide comparison.

The subsequent observations distinguish several kinds of residual network/application events:

- Three isolated probable TCP-stack reinitializations on 15–16 December (05:44, 14:56 and 07:52 CET respectively) followed cloud exchanges by about 27–29 seconds. No outstanding local JSON request was identified at onset in the earlier analysis; diagnostic MQTT counters survived. The 16 December morning connection refusal recovered on the coordinator's delayed retry. The evidence is compatible with another firmware recovery or blocking path, not proof of an STM32 reboot or a recurrence of the 36-minute cloud starvation timer.
- Short MQTT reconnects around 22:02 on 15 December and 09:32 on 16 December showed a different pattern, with a cloud exchange, TLS closure and a new connection. A normal cloud reconnect need not imply loss of local control.
- On 16 December a temporary MQTT observation proxy decoded a successful `stato_sync` publication and PUBACK at 09:35, subsequent keepalives, and successful incoming `StartSt` methods. This directly confirms that cloud status publication and incoming cloud commands can continue during the longer-polling experiment. It does not prove that the STM32 processed every publish acknowledgment or that every report cleared the recovery counter. The direct and proxied phases are not interchangeable for rate/latency comparisons.
- At 16:13:51 CET on 16 December a valid zone-3 detail read received a bare `{"res":4}` just after a decoded `StartSt` request, successful cloud response and PUBACK. CU status and the first two zone reads had succeeded; HA closed the session normally and the next poll at approximately 16:15:21 succeeded, with continued MQTT keepalives and no reported ONLINE reset. This is an example of a recoverable partial poll failure, not evidence of a watchdog reset. The owner also reported a brief diagnostic-entity availability issue during follow-up monitoring; that observation should not be equated with loss of climate control or used to claim that all diagnostic availability issues have been fixed by this branch.

Static inspection after the collision identified an additional firmware limitation. Incoming local TCP payloads, incoming MQTT payloads and outgoing MQTT payload preparation all reference RAM at `0x20004144`. The local event dispatcher can defer a pending receive while another ESP operation is active; the MQTT publish continuation copies its response into that same storage. A later local dispatch can therefore potentially parse overwritten bytes. The common JSON dispatcher has an initial command/PIN validation branch at `0x0800D9A0` that emits a bare `res=4`, before appending the command echo. An unknown command or an internal zone-handler error normally follows the echo instead.

```c
/* Simplified ownership hazard, not a captured execution trace. */
local_rx.payload = shared_payload;   /* 0x20004144 */
mqtt_rx.payload = shared_payload;
mqtt_tx.payload = shared_payload;
/* MQTT publish continuation (0x08028358 -> 0x0800C62C): */
memcpy(mqtt_tx.payload, json_response, strlen(json_response));
/* A pending local descriptor can still reference shared_payload. */
```

The aliasing, copy and conditional dispatch skip are verified in the firmware; the precise overwrite ordering and bytes consumed by the parser in this incident are not. Missing JSON fields are not guaranteed to return `res=4` because the inspected validation path lacks visible null guards. Serializing HA requests cannot eliminate asynchronous cloud arrivals. Treat a malformed or mismatched response as a transient failure: preserve previous valid details, end the detail batch, and allow the next scheduled poll to recover instead of immediately reconnecting or interpreting a bare error as proof of an unsupported command.

The follow-up supports retaining the 90-second default and bounded recovery policy. Exact aggregate poll counts, failure rates and total uninterrupted uptime for the final monitoring snapshots are not reported here; the public summary is limited to the documented capture observations and owner acceptance. Rare firmware-side events remain possible.

## 7. Implications for Home Assistant polling

The important quantity is the **actual interval from the last local command of one batch to the first local command of the next**, including all clients and forced refreshes. If the poll start-to-start interval is P and the first-to-last-command span is B, the nominal unblocked cloud scheduling opportunity is approximately:

```text
quiet time = P - B
cloud scheduling opportunity ≈ max(0, P - B - 61.94 s)
```

For an illustrative two-second command batch, assuming no additional local commands:

| Poll start-to-start interval | Quiet time | Nominal cloud scheduling opportunity |
| ---: | ---: | ---: |
| 10 s | 8 s | 0 s |
| 30 s | 28 s | 0 s |
| 60 s | 58 s | 0 s |
| 90 s | 88 s | about 26 s |
| 120 s | 118 s | about 56 s |

This is a scheduling budget, not a guarantee of completing a cloud report; timer phase, retries, cloud latency and other CU work also matter. Home Assistant's actual scheduling cadence need not be exactly start-to-start.

The [Polaris coordinator](../custom_components/open_pico/polaris_coordinator.py) on this branch currently uses:

- **90 s fixed local polling interval** (`_LOCAL_SCAN_INTERVAL`): above the recovered deferral time with a useful nominal margin. The initial sustained capture baseline was **120 s**; the subsequent 90-second field trial was satisfactory to the owner, with the isolated events described above. This remains a compromise rather than a universal minimum.
- **300 ms between status and zone reads** (`_POLL_COMMAND_DELAY`): allows normal parser/main-loop progress within one connection without extra TCP handshakes. It is an experimental short-timescale pacing measure, not a fix for cloud starvation.
- **1 s minimum gap between exchanges** (`_MIN_TCP_GAP`) and a per-CU lock: avoid overlapping sessions and immediate reconnections. Use one session for the entire poll, skip errored zones and abort the detail batch at the first failure.
- **20 s local request timeout**: accommodates occasional slow replies without repeatedly opening new connections. It is a host-side bound, not a guarantee of matching every firmware timeout or preventing a CU watchdog reset.
- **Bounded recovery**: one transport attempt per exchange, cached zone details on a detail failure, reject explicitly mismatched zone IDs, and a 15-second delayed status retry only on a timeout after successful setup. The retry is a failure-recovery exception, not the normal polling cadence. A successful status update remains useful even if the detail batch aborts.
- **Setup/reconfigure pacing**: after successful local configuration validation, wait one second before creating or updating the entry so a newly initialized coordinator cannot immediately reopen the recently closed connection.

The lock does not coordinate the official app, other integrations or other hosts. User commands, post-write refreshes and occasional retries can shorten the actual cloud-work window. Avoid continuous forced refreshes and extra diagnostic polling; a 90-second periodic setting alone cannot enforce a 62-second quiet interval in the presence of other local traffic. The cloud backend polling interval is separate and is not governed by this local TCP timer.

For troubleshooting, use the existing serialized session for occasional `read_stato_r` diagnostics where supported; record timestamps, reset reason, ONLINE, MQTTtx/rx and actual poll quiet gaps. MQTTtx counts attempts (increment before send), not necessarily successful cloud delivery. A repeated reset reason or ONLINE decrease alone cannot establish a fresh MCU reboot. Correlate with passive TCP/cloud captures and, ideally, UART/state-machine logs. Continue monitoring the 90-second baseline for rare failures and compare independently recorded intervals if investigating regressions. Use the cloud connection if local instability persists; do not assume faster local polling or repeated retries will help.

## References and reproducibility

- [Upstream connection instability discussion, issue #27](https://github.com/VoidElle/hass-open-tecnosystemi/issues/27) — observed local connection failures and pacing experiments.
- [Espressif ESP-AT User Guide, ESP8266 v2.2 TCP/IP AT commands](https://docs.espressif.com/projects/esp-at/en/release-v2.2.0.0_esp8266/AT_Command_Set/TCP-IP_AT_Commands.html) and [TCP/IP examples](https://docs.espressif.com/projects/esp-at/en/release-v2.2.0.0_esp8266/AT_Command_Examples/TCP-IP_AT_Examples.html) — reference for AT server, send, close and link behavior, not an identification of the installed ESP build.
- [STMicroelectronics RM0038 reference manual](https://www.st.com/resource/en/reference_manual/cd00240193.pdf) — STM32L1 IWDG, RCC and timer registers.

The firmware-specific findings above were derived from the original Polaris 5XL 5.0.17 S-record application image (flash base 0x0800A000, reset handler 0x08030890) and subsequent reconstruction of the scheduler and driver functions. Addresses are absolute, with the Thumb bit cleared for function locations. The public note intentionally includes only relevant reconstructed excerpts and summarized measurements; it does not redistribute the original firmware, private captures or local credentials.
