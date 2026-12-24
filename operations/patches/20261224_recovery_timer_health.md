# Timer health checks for staged collectors

The health check now compares each timer's configured trigger with its expected service. It accepts a next activation from either a calendar schedule or a monotonic schedule. An empty next activation is expected while the timer is running its designated service. A waiting timer without a next activation, or a timer pointing to an unexpected service, raises a warning.

The watchdog now checks the separate notice lifecycle and synchronization timers as well as the collector timers. It uses the existing scheduling cadence.

Seven isolated scheduling cases passed. In the first normal scheduled check after the update, all seven configured services matched, the watchdog reported zero warnings, and the synchronized health snapshot matched the source SHA-256. These checks cover scheduling and replication. Procurement integrity requires its own evidence.

If the health snapshot stops updating, check the synchronization timer and its last service result before trusting the previous snapshot.
