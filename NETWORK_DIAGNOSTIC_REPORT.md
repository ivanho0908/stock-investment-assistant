# GPT-4o APIConnectionError — Credential-Free Network Diagnosis

Date: 2026-11-17 (Asia/Hong_Kong). Scope: diagnostics only; **no Key reads, authenticated HTTP requests, OpenAI SDK network requests, paid calls or model completions**.

## Conclusion

Historical root cause classification: **H — insufficient evidence to establish the exact 2026-11-16 underlying exception**. The old audit retained APIConnectionError but discarded its HTTPX/httpcore/socket cause chain. That Python process has exited, so the actual underlying exception cannot be reconstructed from that record.

The strongest current evidence is **execution-environment-dependent network visibility**: DNS fails in the default restricted execution scope, whereas an authorized network scope resolves the host, completes verified TLS and receives HTTP 401 with Python HTTPX and curl. A transient or environment-specific transport problem is plausible; neither is proven as the exact historical cause. There is no evidence here that the Key is invalid, billing is insufficient or GPT-4o is unavailable.

**Current unauthenticated network prerequisites pass. No local runtime fix was indicated or applied. No Mac VPN, Proxy, DNS or TLS-trust setting was changed.** This is not a successful real GPT-4o test.

## 1. Historical request and SDK configuration

Source: original audit `logs/50cf7134-2f67-4f3c-baae-3dc3c5efb2d5.json`, existing failure report and original Client/controller source.

- Requested model: gpt-4o; official Base URL is explicitly `https://api.openai.com/v1`.
- Actual acceptance controller passes `max_retries=0`; audit reservation and intent both record zero. The reusable Client's default remains two retries, but it was overridden for this acceptance.
- Live timeout: `httpx.Timeout(20.0, connect=5.0)`; connect=5 seconds, read/write/pool=20 seconds.
- Recorded outer exception: APIConnectionError. No HTTP response/status, response ID, returned model or usage.
- Elapsed: 5.195744958 seconds. This is close to the connect limit, but does not prove ConnectTimeout.
- Installed SDK source `_base_client.py` maps HTTPX timeout exceptions to APITimeoutError, and other exceptions to APIConnectionError, preserving the lower error as `__cause__` while alive. The saved historical audit did not serialize that cause. A connection reset, TLS failure, proxy issue or another non-timeout connection error can also occur around five seconds.
- No nonofficial Base URL or explicit custom proxy is configured in the Client. No relevant proxy/Base-URL/certificate environment variable names were present in the diagnostic process. The API Key file was **not opened** to inspect any overrides.

Reference: [OpenAI error-code guide](https://developers.openai.com/api/docs/guides/error-codes). APIConnectionError describes a connection problem; it is not an authentication/billing diagnosis.

## 2. Actual free probes

Executed with no Authorization/Cookie/API-Key headers, no SDK and no .env load. Only the fixed unauthenticated `GET https://api.openai.com/v1/models` was sent. Redirects and retries were disabled; response bodies were not recorded. Curl used `-q` and `--no-netrc`, so user config/netrc could not inject credentials. TLS certificate and hostname verification stayed enabled.

| Probe | Result | Time / evidence |
|---|---|---|
| Default restricted scope DNS | Failed: socket.gaierror, errno 8 | 0.00242 s; not evidence of Mac-wide DNS failure |
| Authorized network scope DNS | Resolved api.openai.com | 0.00743 s; IPv4 198.18.0.121 |
| TCP + certifi verified TLS | Success, TLSv1.3 | TCP 0.00905 s; verified handshake completed by 1.29574 s |
| Python HTTPX normal environment transport | HTTP **401** | 0.55623 s; no Authorization |
| Python HTTPX trust_env=False | HTTP **401** | 1.71724 s; no Authorization |
| curl, no config/netrc | HTTP **401**, curl exit 0 | 1.11379 s transfer; ssl_verify_result=0 |

HTTP 401 is the expected unauthenticated reachability result. It demonstrates the API's HTTPS path was reached; it does not validate a Key, account billing, model entitlement, chat completion or response cost. `trust_env=False` disables HTTPX's explicit environment/system-proxy lookup for that client; it does **not** bypass OS routing, a transparent tunnel or VPN.

Evidence JSON: `reports/network_diagnostics_20261117/network.json` and `restricted_scope_dns.json`.

## 3. Proxy, certificates and service status

- macOS SystemConfiguration has HTTP and HTTPS proxy flags enabled. SOCKS, PAC and auto-discovery were not enabled. Raw proxy endpoints and PAC details were not logged.
- An additional **local-only** inspection of `urllib.request.getproxies()` confirmed HTTP/HTTPS proxy entries pointing to loopback and no userinfo credentials in those URLs. Endpoint addresses/ports were not saved.
- Installed HTTPX source `_utils.get_environment_proxies()` calls urllib's `getproxies()`. Python's macOS implementation falls back to SystemConfiguration. Therefore absence of HTTP_PROXY/HTTPS_PROXY environment variables does **not** mean HTTPX has no proxy.
- DNS returned an address in 198.18.0.0/15, which IANA designates for benchmarking, not ordinary globally reachable addressing. This is compatible with a local virtual-DNS/tunnel arrangement, but does not identify a particular app or prove misconfiguration. All verified HTTPS probes succeeded through the current network path. [IANA registry](https://www.iana.org/assignments/iana-ipv4-special-registry)
- Python: OpenSSL 3.5.9, HTTPX 0.28.1, httpcore 1.0.9, certifi 2026.10.23. Curl: 8.7.1 with SecureTransport/LibreSSL 3.3.6.
- Certifi bundle and system-default CA paths exist. The certifi SSL context loaded 118 CA certificates; CERT_REQUIRED and hostname verification were enabled. Both Python and system curl validated the HTTPS certificate successfully.
- [Official OpenAI Status](https://status.openai.com/) reported fully operational/no known system issues when checked. Aggregate current status cannot rule out a prior transient incident or a region/customer-specific route problem.

## 4. Evidence-based A–H classification

| Category | Assessment |
|---|---|
| A DNS | Confirmed failure in today's restricted execution scope; authorized scope DNS succeeds. Historical DNS failure is unproven. |
| B Proxy | System proxy exists and Python can discover it; no present failure observed. Historical proxy availability is unknown. |
| C TLS verification | Current Python and curl verification succeed. No evidence supporting a CA/hostname repair. |
| D ConnectTimeout | Historical 5.20 seconds is suggestive only. Missing cause and APIConnectionError rather than explicit APITimeoutError prevent confirmation. |
| E Read/interruption | Possible historical cause, not established. Current HTTP responses arrive below two seconds. |
| F SDK configuration | Official URL and actual zero retries confirmed; no configuration error found. |
| G Network/service side | Transient routing/service interruption remains possible. Current official status and free probes are healthy. |
| H Insufficient evidence | **Final historical root-cause classification.** Current environment dependence is observed, not retroactively proven as the earlier cause. |

## 5. Minimal safe action and verification

No change to the working Client/Transport, VPN, Proxy, certificates, DNS or timeout was justified. In particular, do not disable verification, add blind retries, increase timeouts as a supposed root-cause repair, or change models.

Added only:

- `scripts/diagnose_network.py`: reusable unauthenticated-only probe, strict method/URL/header guard, safe curl configuration, no response/exception strings or credential files in output; new failures capture class-only cause chains.
- `tests/test_network_diagnostics.py`: offline tests for header/URL rejection, no credential copying, certificate/DNS/timeout classifications, 401 interpretation, proxy credential avoidance, safe curl options and zero-retry Mock initialization.
- This report and diagnostic evidence; README_B/DEVELOPMENT_LOG receive a dated status update.

All existing tests were rerun with `PYTHON_DOTENV_DISABLED=1`, `LLM_MODE=mock`, `ALLOW_PAID_API_CALLS=false`. The installed dotenv version explicitly honors the disabled flag **before opening the file**. Unit fixtures use synthetic temporary SDK transports only, never real credentials or outbound model calls.

Results:

- **162 Python tests passed**, including all existing tests and new diagnostic checks; **8 unittest subtests passed**.
- Person A verifier: **19 acceptance checks and 25 regression tests passed**.
- **8 frontend state assertions passed**.
- Existing dependency deprecation warnings only; no test failure.
- SHA checks confirm the original Client/controller, Baseline config/Prompt/hash and budget ledger were not changed. Original A data/source/config hashes remain valid.
- .env was inspected by metadata only (exists/0600), never opened, hashed or modified. No real Key content was read or placed in a request, report or terminal output.
- The retained **US$0.00156** reservation remains unchanged. This task adds **zero authenticated/model requests** and does not resolve the original provider-side charge uncertainty.

## 6. Readiness and explicit stop

No Mac network-setting adjustment is currently required by these results. Keep the current working network path. A future test must run in an execution context with granted network access; the restricted context currently cannot resolve the target.

From a network perspective, the prerequisites for considering a new minimal test are met. Operationally, the old round remains stopped and its original intent/failure files must remain intact. Before any new credential-bearing request, obtain the owner's **new explicit approval**, create a separately identified attempt, recheck applicable pricing and remaining budget, retain the unknown-cost reservation and keep retries zero. A successful unauthenticated GET is not permission to invoke GPT-4o and does not guarantee a model POST will succeed.

**Diagnosis complete. No authenticated retest has been or will be launched automatically.**
