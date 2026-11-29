# Runbook: FastErrorBudgetBurn (Multi-Window SLO Alert)

- **Alert Name:** `FastErrorBudgetBurn` / `ApiGatewayHighErrorBurnRate`
- **SLO Target:** `99.5%` Availability over 30 days (`Error Budget = 0.5% = 0.005`)
- **Severity:** `critical` (Fast Burn 14.4x) / `warning` (Slow Burn 6x)

---

## 1. Understanding Burn Rate Math
With a **99.5% 30-day Availability SLO**, our total allowed failure budget over 30 days (43,200 minutes) is **0.5%** (~216 minutes of 100% downtime, or 0.5% of total requests failing).

| Burn Rate | Error Rate (at 99.5% SLO) | Time to Exhaust 30d Budget | Short / Long Windows | Severity |
| :---: | :---: | :---: | :---: | :---: |
| **14.4x** | `7.2%` | **2 days** (2% budget in 1h) | `5m` and `1h` | `critical` (Page) |
| **6.0x** | `3.0%` | **5 days** (5% budget in 6h) | `30m` and `6h` | `warning` (Ticket) |
| **1.0x** | `0.5%` | **30 days** | `30d` | Baseline (Healthy) |

**Why dual windows (e.g., `5m` AND `1h`)?**
Alerting only on `1h` causes slow alert reset after recovery. Alerting only on `5m` pages on short blips. Requiring *both* short and long windows to exceed the threshold catches real incidents fast AND resolves quickly once mitigated.

## 2. Error Budget Policy Table
| Remaining 30d Error Budget | Operational Policy |
| :---: | :--- |
| **> 50%** | Normal feature velocity; standard deployments allowed. |
| **20% – 50%** | Heightened review; require canary validation before rollout. |
| **< 20%** | **Deployment Freeze** for non-reliability changes; prioritize bug fixes & resilience. |
| **0% (Exhausted)** | Full freeze + mandatory blameless postmortem + architecture review. |

## 3. Immediate Actions
1. Follow `runbooks/high-error-rate.md` to stop active 5xx error burn immediately.
2. Check current remaining budget in Grafana (`ContainerOps - RED Metrics, SLOs & Live Error Logs` dashboard).
3. Announce freeze status if remaining 30-day budget drops below 20%.
