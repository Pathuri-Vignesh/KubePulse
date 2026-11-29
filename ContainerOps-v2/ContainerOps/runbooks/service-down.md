# Runbook: ServiceDown / PodCrashLooping

- **Alert Names:** `ServiceDown`, `PodCrashLooping`
- **Severity:** `critical` (ServiceDown) / `warning` (PodCrashLooping)
- **Trigger:** `up{namespace="containerops"} == 0` for `1m` OR `>2` container restarts in `10m`.
- **Owner:** Platform SRE

---

## 1. Immediate Impact Assessment (First 60 Seconds)
Verify whether all replicas are down (full outage) or a single pod is flapping (degraded capacity):

```bash
kubectl get pods -n containerops -o wide
kubectl get endpoints -n containerops
```

## 2. Diagnostic Triage
Inspect pod events, exit codes (`OOMKilled` = Exit Code 137, `Error` = Exit Code 1), and previous container logs:

```bash
# Replace <pod-name> with the failing pod
kubectl describe pod -n containerops <pod-name>
kubectl logs -n containerops <pod-name> --previous --tail=100
```

Check Loki for logs right before restart:
```logql
{namespace="containerops", pod="<pod-name>"} | json | level=~"ERROR|WARNING"
```

### Root Cause Matrix
| Symptom | Likely Cause | Action |
| :--- | :--- | :--- |
| `OOMKilled` (Exit 137) | Memory leak or `limits.memory` too low | Increase `resources.limits.memory` in deployment YAML; profile Python memory. |
| `ImagePullBackOff` | Wrong Docker Hub tag or rate limit | Verify `image:` tag in deployment and Docker Hub visibility. |
| `CreateContainerConfigError` | Missing ConfigMap or Secret | Re-apply `kubernetes/configmaps/app-config.yaml`. |
| Readiness Probe Failed (`/readyz`) | Redis or downstream dependency unreachable | Check `kubectl get pods -n containerops -l app=redis`. |

## 3. Mitigation & Rollback
If the outage began immediately after a new image release, execute an immediate rollback:

```bash
kubectl rollout history deployment/<service-name> -n containerops
kubectl rollout undo deployment/<service-name> -n containerops
kubectl rollout status deployment/<service-name> -n containerops
```

## 4. Verification of Recovery
- All pods show `1/1 Running` in `kubectl get pods -n containerops`.
- Prometheus `up{namespace="containerops"}` returns `1` for all endpoints.
- Alertmanager sends a `RESOLVED` notification.

## 5. Escalation Matrix
- **0–10 min:** On-call DevOps/SRE Engineer executes triage & rollback.
- **10–20 min:** Escalate to Service Owner if rollback does not restore `up == 1`.
